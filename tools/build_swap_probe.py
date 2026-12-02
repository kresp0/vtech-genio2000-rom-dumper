#!/usr/bin/env python3
# SPDX-License-Identifier: 0BSD
"""Build a minimal, compiler-independent RAM hot-swap probe.

This is NOT cart_dump or the bidirectional cart_swap_test. It deliberately
has no UART or target reads. All executable bytes and LCD strings are in RAM
before the operator is asked to swap cartridges. The small byte emitter below
uses documented Z80 instructions, not a general assembler or a disassembler.
"""
from pathlib import Path
import argparse
import struct
import hashlib

ROM = 0x8000
ENTRY = 0x8010
EMBED = 0x8100
RAM = 0xC000
SP = 0xDFF0
LOGICAL = 0x2000
CLOCK = 6131790
ROWS = ("RAM SWAP PROBE", "REMOVE DUMPER", "INSERT TARGET", "LED BLINKS = ALIVE")
LCD_MAP = (0,1,2,3,8,9,10,11,12,13,14,15,24,25,26,27,28,29,30,31,
           64,65,66,67,72,73,74,75,76,77,78,79,88,89,90,91,92,93,94,95,
           4,5,6,7,16,17,18,19,20,21,22,23,32,33,34,35,36,37,38,39,
           68,69,70,71,80,81,82,83,84,85,86,87,96,97,98,99,100,101,102,103)


class Bytes:
    """Explicit machine bytes, labels for CALL/JP/JR only."""
    def __init__(self, base):
        self.base = base
        self.data = bytearray()
        self.labels = {}
        self.fix = []

    def emit(self, *values):
        self.data.extend(values)

    def word(self, opcode, value):
        self.emit(opcode, *struct.pack('<H', value))

    def label(self, name):
        assert name not in self.labels
        self.labels[name] = self.base + len(self.data)

    def absolute(self, opcode, label):
        self.fix.append((len(self.data) + 1, label, False))
        self.emit(opcode, 0, 0)

    def relative(self, opcode, label):
        self.fix.append((len(self.data) + 1, label, True))
        self.emit(opcode, 0)

    def finish(self):
        for p, label, rel in self.fix:
            dest = self.labels[label]
            if rel:
                delta = dest - (self.base + p + 1)
                if not -128 <= delta <= 127:
                    raise ValueError(f'JR out of range: {label}: {delta}')
                self.data[p] = delta & 255
            else:
                self.data[p:p+2] = struct.pack('<H', dest)
        return bytes(self.data)


def led(a, on):
    # IN A,(12h); AND DEh (clear power-off and LED bits); optionally OR 20h.
    a.emit(0xDB, 0x12, 0xE6, 0xDE)
    if on:
        a.emit(0xF6, 0x20)
    a.emit(0xD3, 0x12)


def delay(a, label):
    # LD BC,nn passed by caller; DEC BC / LD A,B / OR C / JR NZ / RET.
    a.label(label)
    a.emit(0x0B, 0x78, 0xB1)
    a.relative(0x20, label)
    a.emit(0xC9)


def wait(a, routine, count):
    assert 0 < count <= 65535
    a.word(0x01, count)          # LD BC,nn
    a.absolute(0xCD, routine)   # CALL delay


def runtime():
    a = Bytes(RAM)
    # Known LCD command/data ports and GL2000 four-row DDRAM map. The
    # 2 ms delay for every operation is deliberately conservative.
    for cmd in (0x01, 0x02, 0x06, 0x0C):
        a.emit(0x3E, cmd)       # LD A,n
        a.absolute(0xCD, 'lcd_cmd')
    last = -2
    for pos, char in enumerate(''.join(row.ljust(20) for row in ROWS)):
        addr = LCD_MAP[pos]
        if addr != last + 1:
            a.emit(0x3E, 0x80 | addr)
            a.absolute(0xCD, 'lcd_cmd')
        a.emit(0x3E, ord(char))
        a.absolute(0xCD, 'lcd_data')
        last = addr
    a.label('heartbeat')
    # Two 250 ms loops per half-period. Loop body 26 T except last pass.
    half = round(CLOCK / 4 / 26)
    for on in (True, False):
        led(a, on)
        wait(a, 'delay', half)
        wait(a, 'delay', half)
    a.absolute(0xC3, 'heartbeat')
    a.label('lcd_cmd')
    a.emit(0xD3, 0x0A)
    a.absolute(0xC3, 'lcd_wait')
    a.label('lcd_data')
    a.emit(0xD3, 0x0B)
    a.label('lcd_wait')
    a.word(0x01, round(CLOCK * 0.002 / 26))
    delay(a, 'delay')
    return a.finish()


def bootstrap(size):
    assert 0 < size < 0x1F00
    a = Bytes(ENTRY)
    a.emit(0xF3)                # DI
    a.word(0x31, SP)            # LD SP,nn
    a.word(0x21, EMBED)         # LD HL,nn (source)
    a.word(0x11, RAM)           # LD DE,nn (destination)
    a.word(0x01, size)          # LD BC,nn
    a.emit(0xED, 0xB0)          # LDIR
    a.word(0x21, EMBED)
    a.word(0x11, RAM)
    a.word(0x01, size)
    a.label('verify')
    a.emit(0x1A, 0xBE)          # LD A,(DE); CP (HL)
    a.relative(0x20, 'failure')
    a.emit(0x23, 0x13, 0x0B, 0x78, 0xB1)  # INC HL; INC DE; DEC BC; LD A,B; OR C
    a.relative(0x20, 'verify')
    a.word(0xC3, RAM)           # JP RAM
    a.label('failure')
    a.emit(0xAF)                # XOR A
    a.word(0x32, RAM)           # LD (nn),A; failure marker
    a.label('error_pattern')
    pulse = round(CLOCK * 0.1 / 26)
    for _ in range(2):
        led(a, True); wait(a, 'err_delay', pulse)
        led(a, False); wait(a, 'err_delay', pulse)
    for _ in range(3):
        wait(a, 'err_delay', round(CLOCK * 0.25 / 26))
    a.absolute(0xC3, 'error_pattern')
    delay(a, 'err_delay')
    return a.finish()


def build():
    code = runtime()
    stub = bootstrap(len(code))
    assert ENTRY + len(stub) <= EMBED
    assert EMBED + len(code) <= ROM + LOGICAL
    assert RAM + len(code) < SP
    image = bytearray(b'\xff' * LOGICAL)
    image[:7] = b'\x55\xaaYE\xc3\x10\x80'
    image[7:ENTRY-ROM] = bytes(ENTRY-ROM-7)
    image[ENTRY-ROM:ENTRY-ROM+len(stub)] = stub
    image[EMBED-ROM:EMBED-ROM+len(code)] = code
    return bytes(image), stub, code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--outdir', type=Path, default=Path('build/swap_probe'))
    args = parser.parse_args()
    image, stub, code = build()
    args.outdir.mkdir(parents=True, exist_ok=True)
    outputs = {'cart_swap_probe.cart.8kb.bin': image,
               'cart_swap_probe_AT28C256_32K.bin': image * 4}
    for name, data in outputs.items():
        (args.outdir / name).write_bytes(data)
        print(f'{name}: {len(data)} bytes; SHA256 {hashlib.sha256(data).hexdigest()}')
    print(f'Bootstrap: {len(stub)} B; runtime: {len(code)} B; embedded {EMBED:04X}; executes {RAM:04X}')


if __name__ == '__main__':
    main()
