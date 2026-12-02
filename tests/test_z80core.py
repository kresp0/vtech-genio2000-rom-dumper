# SPDX-License-Identifier: 0BSD
# Copyright (C) 2026 Santiago Crespo
"""Standard Z80 instruction probes; no invented register-pair opcodes.
See the Zilog Z80 CPU User Manual, instruction set and opcode tables.
"""
from z80core import Z80
import pytest


def one(code, setup=None):
    """Assemble `code` at 0x0000, apply `setup`, execute exactly one step."""
    c = Z80()
    for i, b in enumerate(code):
        c.mem[i] = b
    c.pc = 0
    c.sp = 0xDFF0
    if setup:
        setup(c)
    c.step()
    return c


# ---- 16-bit ADD family (the destination/addend routing) ----

def test_f9_ld_sp_hl():
    c=one([0xf9],lambda c:c.set_hl(0x1234))
    assert c.hl==0x1234 and c.sp==0x1234


def test_39_add_hl_sp():
    def s(c):
        c.set_hl(0x0001); c.sp = 0x0002
    c = one([0x39], s)
    assert c.hl == 0x0003

def test_09_add_hl_bc():
    # ADD HL,BC = HL <- HL + BC (the first operand is the destination)
    def s(c):
        c.set_bc(0x0005); c.set_hl(0x0002)
    c = one([0x09], s)
    assert c.hl == 0x0007 and c.bc == 0x0005

def test_19_add_hl_de():
    # ADD HL,DE = HL + DE (scr_num's p = p*10 loop relies on this)
    def s(c):
        c.set_de(0x0005); c.set_hl(0x0002)
    c = one([0x19], s)
    assert c.hl == 0x0007 and c.de == 0x0005

def test_29_add_hl_hl():
    c = one([0x29], lambda c: c.set_hl(0x4000))
    assert c.hl == 0x8000

def test_ed22_not_standard_z80_add():
    with pytest.raises(SystemExit): one([0xed,0x22,0x00,0x40])


def test_ed52_sbc_hl_de():
    def s(c):
        c.set_hl(0x0100); c.set_de(0x0008)
    c = one([0xED, 0x52], s)
    assert c.hl == 0x00F8

# ---- 16-bit copies / moves ----

def test_49_ld_c_c():
    c=one([0x49],lambda c:c.set_bc(0x1234))
    assert c.bc==0x1234


def test_59_ld_e_c():
    def setup(c): c.set_bc(0x1234); c.set_de(0xabcd)
    c=one([0x59],setup)
    assert c.de==0xab34 and c.bc==0x1234


def test_eb_ex_de_hl():
    def s(c):
        c.set_de(0x1111); c.set_hl(0x2222)
    c = one([0xEB], s)
    assert c.de == 0x2222 and c.hl == 0x1111

def test_e9_jp_hl():
    c = one([0xE9], lambda c: c.set_hl(0x0042))
    assert c.pc == 0x0042

def test_21_ld_hl_n():
    c = one([0x21, 0x34, 0x12])
    assert c.hl == 0x1234

def test_31_ld_sp_n():
    c = one([0x31, 0x68, 0x80])
    assert c.sp == 0x8068

# ---- exchange AF,AF' ----

def _set_af_both(c):
    c.b, c.c, c.d, c.e, c.h, c.l, c.a, c.f = 1, 2, 3, 4, 5, 6, 0xA, 0x1
    c.b2, c.c2, c.d2, c.e2, c.h2, c.l2, c.a2, c.f2 = 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0xBB, 0x02

def test_d9_exx():
    c=one([0xd9],_set_af_both)
    assert (c.b,c.c,c.d,c.e,c.h,c.l,c.a,c.f)==(0x11,0x22,0x33,0x44,0x55,0x66,0xa,1)
    assert (c.b2,c.c2,c.d2,c.e2,c.h2,c.l2,c.a2,c.f2)==(1,2,3,4,5,6,0xbb,2)


def test_08_ex_af_af_prime():
    def s(c):
        c.a, c.f, c.a2, c.f2 = 0xA, 0x1, 0xBB, 0x2
    c = one([0x08], s)
    assert (c.a, c.f, c.a2, c.f2) == (0xBB, 0x2, 0xA, 0x1)

# ---- register-pair memory ops (BC/DE indirect) ----

def test_0a_ld_a_bc():
    def s(c):
        c.set_bc(0x3000); c.mem[0x3000] = 0x99
    c = one([0x0A], s)
    assert c.a == 0x99

def test_02_ld_bc_a():
    def s(c):
        c.set_bc(0x3000); c.a = 0x42
    c = one([0x02], s)
    assert c.mem[0x3000] == 0x42

def test_1a_ld_a_de():
    def s(c):
        c.set_de(0x2000); c.mem[0x2000] = 0x77
    c = one([0x1A], s)
    assert c.a == 0x77

def test_71_ld_hl_c():
    def setup(c): c.set_hl(0x2000); c.c=0x5a
    c=one([0x71],setup)
    assert c.mem[0x2000]==0x5a

def test_12_ld_de_a():
    def setup(c): c.set_de(0x2000); c.a=0x5a
    c=one([0x12],setup)
    assert c.mem[0x2000]==0x5a

def test_48_ld_c_b():
    c=one([0x48],lambda c:c.set_bc(0x1234)); assert c.bc==0x1212

def test_68_ld_l_b():
    def setup(c): c.set_bc(0x1234); c.set_hl(0xabcd)
    c=one([0x68],setup); assert c.hl==0xab12

def test_69_ld_l_c():
    def setup(c): c.set_bc(0x1234); c.set_hl(0xabcd)
    c=one([0x69],setup); assert c.hl==0xab34


def test_fe10_cp_greater():
    def s(c):
        c.a, c.f = 0x20, 0
    c = one([0xFE, 0x10], s)
    assert c.a == 0x20
    assert not (c.f & 0x40)          # no Z
    assert not (c.f & 0x01)          # no C
    assert c.f & 0x02                # N set

def test_fe30_cp_carry_sign():
    def s(c):
        c.a, c.f = 0x20, 0
    c = one([0xFE, 0x30], s)
    assert c.a == 0x20
    assert c.f & 0x01 and c.f & 0x80  # C + S

def test_fe20_cp_zero():
    def s(c):
        c.a, c.f = 0x20, 0
    c = one([0xFE, 0x20], s)
    assert c.a == 0x20
    assert c.f & 0x40 and not (c.f & 0x01)   # Z, no C

# ---- push / pop / ret ----

def test_f5_push_af():
    def s(c):
        c.a, c.f = 0xAA, 0x55
    c = one([0xF5], s)
    assert c.sp == 0xDFEE and c.mem[0xDFEE] == 0x55 and c.mem[0xDFEF] == 0xAA

def test_c5_push_bc():
    c = one([0xC5], lambda c: c.set_bc(0x1234))
    assert c.sp == 0xDFEE and c.mem[0xDFEE] == 0x34 and c.mem[0xDFEF] == 0x12

def test_c1_pop_bc():
    def s(c):
        c.mem[0xDFF0] = 0x34; c.mem[0xDFF1] = 0x12
    c = one([0xC1], s)
    assert c.bc == 0x1234 and c.sp == 0xDFF2

def test_f1_pop_af():
    def s(c):
        c.mem[0xDFF0] = 0x55; c.mem[0xDFF1] = 0xAA
    c = one([0xF1], s)
    assert c.af == 0xAA55 and c.sp == 0xDFF2

def test_c9_ret():
    def s(c):
        c.mem[0xDFF0] = 0x00; c.mem[0xDFF1] = 0x40
    c = one([0xC9], s)
    assert c.pc == 0x4000 and c.sp == 0xDFF2

# ---- ED block: LD rp,(nnnn) / LD (nnnn),rp and ADD SP,d8 ----

def test_ed38_not_standard_z80_add():
    with pytest.raises(SystemExit): one([0xed,0x38,0x0f])


def test_push_af_inc_sp_leaves_a():
    c=one([0xf5],lambda c:(setattr(c,'a',0x5a),setattr(c,'f',0x01)))
    c.mem[c.pc]=0x33; c.step()
    assert c.mem[c.sp]==0x5a


def test_ed6b_ld_hl_n():
    def s(c):
        c.mem[0x4000] = 0x34; c.mem[0x4001] = 0x12
    c = one([0xED, 0x6B, 0x00, 0x40], s)
    assert c.hl == 0x1234

def test_ed63_ld_n_hl():
    c = one([0xED, 0x63, 0x00, 0x40], lambda c: c.set_hl(0x5678))
    assert c.mem[0x4000] == 0x78 and c.mem[0x4001] == 0x56

def test_ed73_ld_n_sp():
    c = one([0xED, 0x73, 0x00, 0x40], lambda c: setattr(c, 'sp', 0xBEEF))
    assert c.mem[0x4000] == 0xEF and c.mem[0x4001] == 0xBE

def test_ed7b_ld_sp_n():
    def s(c):
        c.mem[0x4000] = 0x68; c.mem[0x4001] = 0x80
    c = one([0xED, 0x7B, 0x00, 0x40], s)
    assert c.sp == 0x8068
