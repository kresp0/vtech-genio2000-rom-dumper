# SPDX-License-Identifier: 0BSD
"""Exercise the compiled UART code, not just frame hooks.

Cycle accounting is intentionally limited to the documented instructions in
these generated routines. The CPU interpreter is not modified. No analog
edge delays, bus wait states or oscillator deviations are modeled here.
"""
import pytest
from test_cart_machine import Machine
from cart_layout import EMBED
from gen_cart_serial import CLOCK


def uart_cpu(m, name):
    c=m.cpu
    c.hooks.clear()
    start=EMBED-0x8000
    c.mem[0xc000:0xc000+m.code_len]=m.image[start:start+m.code_len]
    c.pc=m.sym[name]; c.sp=0xdff0
    c.push(0)  # return sentinel
    return c


def timed_step(c):
    """T-states of UART instructions, according to the Z80 reference."""
    pc=c.pc; op=c.mem[pc]; op2=c.mem[pc+1]
    if op in (0x01,0x11,0x21,0x31): t=10
    elif op in (0x06,0x0e,0x16,0x1e,0x26,0x2e,0x3e,0xfe): t=7
    elif op in (0x32,0x3a): t=13
    elif op in (0x22,0x2a): t=16
    elif op in (0xd3,0xdb): t=11
    elif op in (0x0b,0x1b,0x23): t=6
    elif op==0xed and op2 in (0x4b,0x5b,0x6b,0x7b): t=20
    elif op==0xcb and op2==0x19: t=8  # RR C
    elif op in (0xc3,0xc2,0xca): t=10
    elif op==0xc9: t=10
    elif op==0xc8: t=11 if c.cond(1) else 5
    elif op in (0x18,0x20,0x28): t=12 if op==0x18 or c.cond(0 if op==0x20 else 1) else 7
    elif op in (0x46,0x4e,0x56,0x5e,0x66,0x6e,0x7e,0x70,0x71,0x72,0x73,0x74,0x75,0x77): t=7
    elif op in (0x00,0x0c,0x0d,0x14,0x15,0x1c,0x1d,0x2c,0x3c,0x3d,0x2f,0x9f,0xa0,0xaf,0xb0,0xb1,0xb2,0xb3,0xb7) or 0x40<=op<=0x7f and op!=0x76: t=4
    else: raise AssertionError(f'Unexpected UART opcode {op:02x} {op2:02x} at {pc:04x}')
    c.step(); return t


@pytest.mark.parametrize('rate',[76800,9600])
def test_real_uart_tx_all_bytes(rate):
    m=Machine('cartdump'); c=uart_cpu(m,f'_tx_{rate}')
    data=bytes(range(256)); ptr=m.sym['_txbuf']
    c.mem[ptr:ptr+len(data)]=data
    c.ww(m.sym['_tx_ptr'],ptr); c.ww(m.sym['_tx_len'],len(data))
    t=0; bits=[]; latches=[]
    def out(port,value):
        if port==0x10: bits.append((t,value&1))
        elif port==0x11: latches.append((t,value))
        else: raise AssertionError(f'Unexpected UART port {port}')
    c.io_out=out
    for _ in range(3000000):
        if c.pc==0:break
        t+=timed_step(c)
    else: raise AssertionError('UART TX did not return')
    assert c.sp==0xdff0
    assert len(bits)==len(latches)==10*len(data)
    for i,b in enumerate(data):
        edges=bits[i*10:(i+1)*10]; start=edges[0][0]
        # The Genio DATA0 pin is inverted relative to the port bit.
        expected=[1]+[1-((b>>j)&1) for j in range(8)]+[0]
        assert [x[1] for x in edges]==expected
        assert all(abs(time-start-j*CLOCK/rate)<=3 for j,(time,_) in enumerate(edges))
        assert all(v==255 for _,v in latches[i*10:(i+1)*10])
        if i+1<len(data):assert abs(bits[(i+1)*10][0]-start-10*CLOCK/rate)<=3


@pytest.mark.parametrize('rate',[76800,9600])
@pytest.mark.parametrize('phase',[0,17,37])
def test_real_uart_rx_waveform(rate,phase):
    m=Machine('cartdump'); c=uart_cpu(m,f'_rx_{rate}_a')
    # Exercise every byte value across two bursts (the RX buffer is 256 B;
    # a full buffer deliberately returns RS_FULL rather than a valid burst).
    data=bytes(range(128)) if phase!=37 else bytes(range(128,256))
    bits=[v for b in data for v in [0,*[(b>>j)&1 for j in range(8)],1]]
    c.ww(m.sym['_rx_idle'],3097)
    t=0; start=400+phase; bit=CLOCK/rate
    def read(port):
        assert port==0x11
        i=int((t-start)//bit)
        wire=bits[i] if 0<=i<len(bits) else 1
        return 0x20 if not wire else 0
    c.io_in=read
    c.io_out=lambda *args:pytest.fail('RX wrote to a port')
    for _ in range(3000000):
        if c.pc==0:break
        t+=timed_step(c)
    else: raise AssertionError('UART RX did not return')
    assert c.sp==0xdff0
    assert c.rb(m.sym['_rx_stat'])==1
    assert c.rb(m.sym['_rx_ferr'])==0
    assert c.rb(m.sym['_rx_cnt'])==len(data)
    ptr=m.sym['_rxbuf']; assert c.mem[ptr:ptr+len(data)]==data
