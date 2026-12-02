# SPDX-License-Identifier: 0BSD
"""Execute every stage-0 probe instruction, including the actual copy stub."""
from z80core import Z80
import build_swap_probe as p


def run_probe(corrupt=False):
    image, stub, code = p.build()
    c = Z80()
    c.mem[0x8000:0xc000] = image * 2
    c.mem[0xc000:0xe000] = bytes([0xa5]) * 0x2000
    c.pc = 0x8004
    c.sp = 0xdff0
    reads, writes, pcs, led, lcd = [], [], [], [], []
    state = {'ram': False, 'fault': False, 'port12': 0x97}
    old_rb = c.rb
    def rb(a):
        a &= 0xffff
        if 0x8000 <= a < 0xc000:
            if state['ram']:
                reads.append(a)
            if corrupt and a == p.EMBED + 5 and not state['fault']:
                state['fault'] = True
                return old_rb(a) ^ 1
        return old_rb(a)
    c.rb = rb
    c.write_hook = lambda a, v: writes.append((a, v)) if not 0xc000 <= a < 0xe000 else None
    c.io_in = lambda port: state['port12'] if port == 0x12 else 0xff
    def out(port, v):
        if port == 0x12:
            assert v & 1 == 0
            assert v & 0xde == 0x96
            state['port12'] = v
            led.append(v & 0x20 != 0)
        elif port in (0xa, 0xb):
            lcd.append((port, v))
        else:
            raise AssertionError(f'Unexpected port {port:02x}')
    c.io_out = out
    # Skip *only* the pure busy-wait routine when testing liveness; the
    # dedicated timing/loop test below executes the real delay instructions.
    # The entire bootstrap, LCD, LED and jumps remain real machine code.
    if not corrupt:
        delay_addr = p.RAM + len(code) - 6
        assert code[-6:] == bytes([0x0b,0x78,0xb1,0x20,0xfb,0xc9])
    else:
        delay_addr = p.ENTRY + len(stub) - 6
        assert stub[-6:] == bytes([0x0b,0x78,0xb1,0x20,0xfb,0xc9])
    # delay is independent of cartridge data; its real instructions are
    # also exercised in test_delay_machine_code.
    c.hooks[delay_addr] = lambda cpu: setattr(cpu, 'pc', cpu.pop())
    minsp = c.sp
    for _ in range(100000):
        if c.pc == p.RAM and not state['ram']:
            assert not corrupt
            assert c.mem[p.RAM:p.RAM+len(code)] == code
            state['ram'] = True
            # Remove bootstrap completely, later insert an unrelated cart.
            c.mem[0x8000:0xc000] = b'\xff' * 0x4000
        if state['ram']:
            assert p.RAM <= c.pc < p.RAM + len(code)
            if len(led) == 2:
                c.mem[0x8000:0xc000] = b'\x76' * 0x4000
        else:
            assert 0x8000 <= c.pc < p.EMBED
        assert not c.halted
        c.step()
        minsp = min(minsp, c.sp)
        if len(led) >= 8:
            break
    else:
        raise AssertionError('Heartbeat did not progress')
    assert not reads and not writes
    assert minsp > p.RAM + len(code)
    assert led == [True, False] * 4
    return c, state, lcd


def test_image_sizes_and_mirroring():
    image, stub, code = p.build()
    assert len(image) == 8192
    assert len(image * 4) == 32768
    assert image[:7] == b'\x55\xaaYE\xc3\x10\x80'
    assert p.ENTRY + len(stub) <= p.EMBED
    assert image[p.EMBED-p.ROM:p.EMBED-p.ROM+len(code)] == code


def test_boot_and_remove_and_replace():
    _, state, lcd = run_probe()
    assert state['ram']
    assert bytes(v for port, v in lcd if port == 0x0b) == ''.join(x.ljust(20) for x in p.ROWS).encode()
    addr = 0
    positions = []
    for port, val in lcd:
        if port == 0x0a and val & 0x80:
            addr = val & 0x7f
        elif port == 0x0b:
            positions.append(addr)
            addr += 1
    assert positions == list(p.LCD_MAP)


def test_relocation_failure_never_jumps_to_ram():
    c, state, lcd = run_probe(corrupt=True)
    assert not state['ram'] and state['fault'] and not lcd
    assert c.mem[p.RAM] == 0


def test_delay_machine_code():
    c = Z80()
    code = p.runtime()[-6:]
    c.mem[0xc000:0xc006] = code
    c.pc = 0xc000; c.sp = 0xdff0
    c.set_bc(100)
    c.push(0xc100)
    for _ in range(500):
        if c.pc == 0xc100:
            break
        c.step()
    assert c.pc == 0xc100 and c.bc == 0 and c.sp == 0xdff0
