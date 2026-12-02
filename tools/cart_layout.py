#!/usr/bin/env python3
# SPDX-License-Identifier: 0BSD
# Copyright (C) 2026 Santiago Crespo
"""
cart_layout.py - the single authoritative definition of the RAM-resident
cartridge image layout (cart_swap_test / cart_dump, VTech Genio 2000).
Every tool and test that touches the cartridge image imports these
constants instead of hard-coding them, so the layout cannot drift between
the builder (mkramcart.py), the checker (check_ram_map.py) and the
instrumented simulator (tests/test_cart_machine.py).

  0x8000  db  55 AA 59 45            firmware autostart signature
  0x8004  jp  0x8010
  0x8007  nop x 9
  0x8010  stub (src/cart/cart_crt0.s; exact size from assembler)
  0x8100  runtime block (CODELEN bytes; linked at 0xC000, re-embedded here
          by tools/mkramcart.py)

The stub MUST end before EMBED: mkramcart.py computes the assembled stub
size from the .rel and refuses to build (before writing any output) if the
stub would overlap the runtime embed (regression: the 2026-12 build with
EMBED = 0x8060 silently overwrote the last 7 stub bytes of rel_fail).
"""

# --- cartridge window (port 0x03 select; the only bank-port write) ---------
CART_LO = 0x8000
CART_HI = 0xC000              # exclusive
WINDOW_SIZE = CART_HI - CART_LO # 16 KiB aperture
CART_SIZE = 0x2000            # 8 KiB logical image, repeated 4 times in EEPROM

# --- fixed header + stub (src/cart/cart_crt0.s) ----------------------------
HDR_ADDR = 0x8000
HDR_SIZE = 0x10               # 16 B: 55 AA 59 45 + JP 0x8010 + 9 nops
HDR_SIG = bytes([0x55, 0xAA, 0x59, 0x45])
HDR_JP = bytes([0xC3, 0x10, 0x80])   # JP 0x8010 at HDR_ADDR + 4
JP_OFF = 0x04
STUB_ADDR = 0x8010
# patch slots of the stub: each is the two OPERAND bytes of a `ld bc, #0x0000`
# instruction (opcode 01 nn nn).  A scan of the .rel stub finds the instruction
# at offset o (the 01 opcode); the length is written to o+1 (low) and o+2
# (high).  SLOT_OFFS holds the stub-relative offset of each LOW operand byte, so
# slot_abs() is the absolute address of the low operand (high = +1):
# current build low operands at absolute 0x8015 and 0x802E
SLOT_OFFS = (0x05, 0x1E)
# relocation-jump slot: the stub's final `jp 0xC000` (opcode c3 at stub offset
# JUMP_OFFS, target bytes 00 c0).  0xC000 is where the block is LINKED, not
# where it STARTS (the first symbol in _CODE is a helper), so mkramcart.py
# rewrites the two target bytes to the absolute address of _main (from the
# linker map); the unpatched .rel stub keeps 00 c0.  jump_abs() is the
# absolute address of the target bytes (low, high).  Current build: 0x8041
# (opcode), target 0x8042/0x8043.
JUMP_OFFS = 0x31
JUMP_OPCODE = 0xC3


def jump_abs():
    """Absolute address of the relocation-jump target bytes (low, high)."""
    return (STUB_ADDR + JUMP_OFFS + 1, STUB_ADDR + JUMP_OFFS + 2)

# --- runtime embed in the cartridge image ----------------------------------
EMBED = 0x8100                # where the 0xC000 block is re-embedded
EMU_LO = 0xC000               # link address of the runtime (execution address)
EMU_HI = 0xD800               # the block must end at or before this
CODE_MAX = EMU_HI - EMU_LO    # 6144 B

# --- internal RAM (0xC000-0xDFFF) ------------------------------------------
RAM_LO = 0xC000
RAM_HI = 0xE000               # exclusive
SP_START = 0xDFF0
SP_FLOOR = 0xDB00

def stub_end(size):
    """Absolute end address (exclusive) of a stub of the given size in bytes."""
    return STUB_ADDR + size

def slot_abs():
    """Absolute addresses of the two stub patch slots."""
    return tuple(STUB_ADDR + o for o in SLOT_OFFS)

if __name__ == '__main__':
    print('cartridge image layout (authoritative):')
    print('  window   %04X-%04X (%d B)' % (CART_LO, CART_HI - 1, WINDOW_SIZE))
    print('  header   %04X (%d B) sig %s' % (HDR_ADDR, HDR_SIZE, HDR_SIG.hex()))
    print('  stub     %04X (ends before %04X; exact size from assembler)'
          % (STUB_ADDR, EMBED))
    print('  slots    %s' % ' '.join('%04X' % a for a in slot_abs()))
    print('  jp slot  target %04X %04X (patched to _main)' % jump_abs())
    print('  runtime  %04X+%d (<= %04X) embedded at %04X'
          % (EMU_LO, CODE_MAX, EMU_HI - 1, EMBED))
    print('  RAM      %04X-%04X, SP start %04X floor %04X'
          % (RAM_LO, RAM_HI - 1, SP_START, SP_FLOOR))
