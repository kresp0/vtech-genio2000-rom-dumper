#!/usr/bin/env python3
# SPDX-License-Identifier: 0BSD
# Copyright (C) 2026 Santiago Crespo
"""
mkramcart.py IHX REL MAP OUT8KB OUT32K
Builds the 8 KiB cartridge image (bytes 0x8000-0x9FFF) and the 32 KiB AT28C256
image (the 8 KiB image repeated 4 times, the layout used on the author's
hardware) from the .ihx of a RAM-resident program (cart_swap_test / cart_dump).

The runtime is linked AT its execution address 0xC000 (build.sh:
--code-loc 0xC000), so the .ihx must contain, and nothing else with data:
  * the absolute header area (0x8000-0x800F: 55 AA 59 45 + JP 0x8010 + NOPs)
  * the absolute relocation stub (0x8010+, see src/cart/cart_crt0.s; the
    assembled size is computed from the .rel, not assumed)
  * one flat runtime block starting at 0xC000, at most 6144 bytes
    (no _DATA / _INITIALIZED / _BSS: the runtime declares every variable at a
    fixed RAM address, see src/cart/cart_ram.h, so the image is code +
    constants only and the stub copies it whole to 0xC000)
The runtime block is re-embedded at EMBED (0x8100, tools/cart_layout.py) in
the cartridge image, and the stub is patched in two ways:
  * the two length slots (the `ld bc, #0x0000` instructions; located by
    scanning the .rel stub bytes for the pattern 01 00 00) get the runtime
    length, little endian, in the two OPERAND bytes;
  * the relocation jump (the stub's final `jp 0xC000`; the unpatched bytes
    c3 00 c0, exactly one, at the stub offset recorded in
    cart_layout.JUMP_OFFS) gets its target rewritten to the absolute address
    of _main from the MAP symbol table - 0xC000 is the LINK address of the
    block, not its entry (the first symbol in _CODE is a helper).
Everything else in the image is 0xFF.  Exits with code 1 if the .ihx / .rel /
.map do not match this shape - and if the assembled stub overlaps the runtime
embed, BEFORE any output file is written.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cart_layout as L
from check_ram_map import parse_rel, parse_map_syms, parse_map, check_map, check_stub, check_image


def parse_ihx(path):
    """Strict 16-bit Intel HEX reader. Do not silently truncate addresses."""
    mem = {}; base = 0; eof = False
    for ln, line in enumerate(open(path), 1):
        line=line.strip()
        if not line: continue
        if eof or not line.startswith(':'):
            raise SystemExit(f'{path}:{ln}: invalid record or data after EOF')
        body=bytes.fromhex(line[1:])
        if len(body)<5 or len(body)!=body[0]+5 or sum(body)&255:
            raise SystemExit(f'{path}:{ln}: invalid length/checksum')
        n,addr,t=body[0],int.from_bytes(body[1:3],'big'),body[3]; data=body[4:-1]
        if t==0:
            a=base+addr
            if a+n>0x10000: raise SystemExit('IHX address outside Z80 space')
            for i,v in enumerate(data):
                if a+i in mem: raise SystemExit(f'overlapping IHX record at {a+i:04X}')
                mem[a+i]=v
        elif t==1 and n==0: eof=True
        elif t in (2,4) and n==2 and addr==0:
            base=int.from_bytes(data,'big') << (4 if t==2 else 16)
        elif t in (3,5) and n==4: pass
        else: raise SystemExit(f'{path}:{ln}: unsupported record type {t}')
    if not eof: raise SystemExit('IHX EOF missing')
    return mem


def find_stub(rel):
    """The assembled stub from the .rel -> (addr, bytes) or None.  sdldz80
    appends a digit suffix when an area name collides (_STUB1)."""
    for n, (addr, data) in rel.items():
        if n.startswith('_STUB') and addr:
            return addr, data
    return None


def main():
    if len(sys.argv) != 6:
        raise SystemExit('usage: mkramcart.py IHX REL MAP OUT8KB OUT32K')
    ihx, relp, mapp, out8, out32 = sys.argv[1:6]
    mem = parse_ihx(ihx)
    rel = parse_rel(relp)
    bad,code = check_map(parse_map(mapp))
    bad += check_stub(rel)

    # --- the assembled stub (size from the .rel, never assumed) -------------
    stub = find_stub(rel)
    if not stub or stub[0] != L.STUB_ADDR:
        bad.append('assembled stub not at %04X in %s' % (L.STUB_ADDR, relp))
    # the stub must end before the runtime embed: a longer stub would be
    # silently overwritten by the embed below (checked BEFORE writing output)
    if stub and L.stub_end(len(stub[1])) > L.EMBED:
        bad.append('stub overlaps the runtime embed: stub ends at %04X but the '
                   'runtime is embedded at %04X (the last %d stub bytes would be '
                   'overwritten; shorten the stub or move EMBED in '
                   'tools/cart_layout.py)'
                   % (L.stub_end(len(stub[1])) - 1, L.EMBED,
                      L.stub_end(len(stub[1])) - L.EMBED))

    # --- the runtime block: contiguous from 0xC000, nothing after it ---------
    if L.EMU_LO not in mem:
        bad.append('no runtime byte at %04X (the runtime must be linked at %04X)'
                   % (L.EMU_LO, L.EMU_LO))
    codelen, block = 0, None
    if not bad:
        end = L.EMU_LO
        while end in mem:
            end += 1
        if end > L.EMU_HI:
            bad.append('runtime block %d bytes > %d (ends at %04X, must end <= %04X)'
                       % (end - L.EMU_LO, L.CODE_MAX, end - 1, L.EMU_HI - 1))
        else:
            block = bytes(mem[L.EMU_LO + i] for i in range(end - L.EMU_LO))
            codelen = end - L.EMU_LO
            if code != (L.EMU_LO,codelen):
                bad.append("map and IHX runtime size differ")
            stray = [a for a in mem if not (L.HDR_ADDR <= a < L.stub_end(len(stub[1])) or L.EMU_LO <= a < end)]
            if stray:
                bad.append('bytes after the runtime block at %04X' % min(stray))

    # --- relocation-jump target: _main from the map symbol table --------------
    # the stub's `jp 0xC000` is a LINK address, not an entry point (the first
    # symbol in _CODE is a helper); the jump is patched to _main below
    entry = None
    if not bad:
        entry = parse_map_syms(mapp).get('_main')
        if entry is None:
            bad.append('_main not found in the symbol table of %s (the '
                       'relocation jump target is undefined)' % mapp)
        elif not (L.EMU_LO <= entry < L.EMU_LO + codelen):
            bad.append('_main at %04X is outside the runtime block %04X-%04X '
                       '(the relocation jump would leave the block)'
                       % (entry, L.EMU_LO, L.EMU_LO + codelen - 1))

    # --- header + stub from the .ihx (absolute areas) -------------------------
    img = bytearray([0xFF]) * L.CART_SIZE   # 0x8000-0xBFFF, erased-EEPROM fill
    if not bad:
        stub_hi = L.stub_end(len(stub[1]))  # exclusive end of the stub
        # the gap between the stub end and EMBED (the 1 B at 0x8067 in the
        # current build) is NOT in the .ihx and must stay 0xFF in the image
        for a in range(L.HDR_ADDR, stub_hi):
            if a not in mem:
                bad.append('header/stub byte missing at %04X' % a)
        if not bad:
            for a in range(L.HDR_ADDR, stub_hi):
                img[a - L.CART_LO] = mem[a]
            if img[:4] != L.HDR_SIG:
                bad.append('header %s missing at %04X' % (L.HDR_SIG.hex(), L.HDR_ADDR))
            if img[L.JP_OFF:L.JP_OFF + 3] != L.HDR_JP:
                bad.append('JP 0x8010 missing at %04X (got %02X %02X %02X)'
                           % (L.HDR_ADDR + L.JP_OFF, img[L.JP_OFF], img[L.JP_OFF + 1], img[L.JP_OFF + 2]))

    # --- patch slots (01 00 00) + relocation jump (c3 00 c0) in the stub -----
    if not bad:
        slots = []
        i = 0
        s = stub[1]
        while i + 2 < len(s):
            if s[i:i + 3] == bytes([0x01, 0x00, 0x00]):
                slots.append(i)
                i += 3
            else:
                i += 1
        # the unpatched relocation jump c3 00 c0 (jp 0xC000): exactly one
        jps = [i for i in range(len(s) - 2)
               if s[i:i + 3] == bytes([L.JUMP_OPCODE, 0x00, 0xC0])]
        if len(slots) != 2:
            bad.append('expected 2 patch slots (01 00 00) in the stub, found %d at %s'
                       % (len(slots), ['%04X' % (L.STUB_ADDR + o) for o in slots]))
        elif [o + 1 for o in slots] != list(L.SLOT_OFFS):
            bad.append('patch slots at %s do not match cart_layout.SLOT_OFFS %s '
                       '(the stub layout changed: update tools/cart_layout.py)'
                       % (['%04X' % (L.STUB_ADDR + o + 1) for o in slots],
                          ['%04X' % (L.STUB_ADDR + o) for o in L.SLOT_OFFS]))
        elif len(jps) != 1:
            bad.append('expected exactly 1 relocation jump (c3 00 c0) in the '
                       'stub, found %d at %s (the stub layout changed: update '
                       'tools/cart_layout.py)'
                       % (len(jps), ['%04X' % (L.STUB_ADDR + o) for o in jps]))
        elif jps[0] != L.JUMP_OFFS:
            bad.append('relocation jump at stub offset %02X does not match '
                       'cart_layout.JUMP_OFFS %02X (the stub layout changed: '
                       'update tools/cart_layout.py)' % (jps[0], L.JUMP_OFFS))
        else:
            # a slot is the 3-byte instruction 01 nn nn (LD BC,#nnnn): the scan
            # offset o is the OPCODE byte, so the length goes in the two operand
            # bytes at o+1 (low) and o+2 (high) - never the opcode itself
            for o in slots:
                img[L.STUB_ADDR + o + 1 - L.CART_LO] = codelen & 0xFF
                img[L.STUB_ADDR + o + 2 - L.CART_LO] = (codelen >> 8) & 0xFF
            # the jump is c3 lo hi (JP lohi): patch the two TARGET bytes to the
            # absolute _main address - never the opcode
            jlo, jhi = L.jump_abs()
            img[jlo - L.CART_LO] = entry & 0xFF
            img[jhi - L.CART_LO] = (entry >> 8) & 0xFF
            img[L.EMBED - L.CART_LO:L.EMBED - L.CART_LO + codelen] = block
            print('  stub: %04X-%04X (%d B, from %s)'
                  % (stub[0], L.stub_end(len(stub[1])) - 1, len(stub[1]), relp))
            print('  runtime: %04X-%04X (%d B) linked at %04X, embedded at %04X, '
                  'patched at %s'
                  % (L.EMU_LO, L.EMU_LO + codelen - 1, codelen, L.EMU_LO, L.EMBED,
                     ' '.join('%04X' % (L.STUB_ADDR + o + 1) for o in slots)))
            print('  entry: _main %04X (relocation jump patched at %04X %04X)'
                  % (entry, jlo, jhi))

    if not bad:
        bad += check_image(img,code,stub,entry)
    if bad:
        print('mkramcart: FAILED: ' + '; '.join(bad))
        sys.exit(1)
    if len(img) != L.CART_SIZE or len(img) * 4 != 32768:
        raise SystemExit("unexpected EEPROM image size")
    open(out8, 'wb').write(bytes(img))
    with open(out32, 'wb') as f:
        for _ in range(4):
            f.write(bytes(img))
    print('mkramcart: OK (%s, %s)' % (out8, out32))


if __name__ == '__main__':
    main()
