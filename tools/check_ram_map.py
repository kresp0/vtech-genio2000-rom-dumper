#!/usr/bin/env python3
# SPDX-License-Identifier: 0BSD
# Copyright (C) 2026 Santiago Crespo
"""Validate linker areas, fixed RAM ranges and exact patched bootstrap bytes.
This is a layout check, not a proof of runtime execution or hardware safety.
"""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cart_layout as L

def check_map(areas):
    bad = []
    code = areas.get('_CODE')
    if not code or code[0] != 0xC000:
        bad.append('_CODE does not start at 0xC000 (%s)' % (code,))
    elif code[1] > L.CODE_MAX:
        bad.append('_CODE %d B > %d' % (code[1], L.CODE_MAX))
    for a in ('_DATA', '_INITIALIZED', '_INITIALIZER', '_BSS', '_HEAP'):
        if a in areas and areas[a][1]:
            bad.append('%s present (%04X+%d B): the runtime must be a single flat block' % (a, *areas[a]))
    return bad, code

def parse_ram_header(path):
    """Parse every __at symbol of the RAM header -> {name: (start, size)}."""
    src = open(path).read()
    src = re.sub(r"CART_AT\((0x[0-9A-Fa-f]+)\)", r"__at \1", src)
    regs, bad = {}, []
    defines = {m.group(1): int(m.group(2), 0)
               for m in re.finditer(r'^#define\s+(\w+)\s+([0-9]+)\s*$', src, re.M)}
    # `static <type> [*] __at 0xNNNN [*]name[<n>];` — the star of a pointer may
    # sit in the type (`static byte * __at ...`) or between the address and the
    # name (`static byte __at 0xNNNN *fr_p;`); the array size is a literal or a
    # #define'd constant (RXBUF_SIZE, ...).  Sizes: array -> n, pointer -> 2,
    # word -> 2, byte -> 1.  The defs and externs sections must agree (the
    # duplicate check catches drift).
    pat = (r'(?:static|extern)\s+([a-z_]+)((?:\s*\*)?)\s*__at\s+(0x[0-9A-Fa-f]+)'
           r'(\s*\*)?\s*([A-Za-z_]\w*)(?:\[([0-9A-Za-z_]+)\])?;')
    for m in re.finditer(pat, src):
        typ, star1, addr, star2, name, arr = m.groups()
        a = int(addr, 16)
        is_ptr = bool(star1) or bool(star2)
        if arr is not None:
            if arr.isdigit():
                size = int(arr)
            elif arr in defines:
                size = defines[arr]
            else:
                bad.append('RAM header: %s array size %s does not resolve' % (name, arr))
                continue
        elif is_ptr or typ == 'word':
            size = 2
        else:
            size = 1
        if name in regs and regs[name] != (a, size):
            bad.append('RAM header: %s declared twice with different addresses/sizes' % name)
        regs[name] = (a, size)
    return regs, bad

def check_ram_map(regs, regions, sp_start=0xDFF0, sp_floor=L.SP_FLOOR, guard=8,
                  ram_lo=0xC000, ram_hi=0xDFFF):
    """Pairwise overlap of every symbol/region (ranges computed in Python),
    containment in 0xC000-0xDFFF, and the stack boundary + guard checks."""
    bad = []
    allregs = dict(regions)
    for name, v in regs.items():
        if name not in allregs:
            allregs[name] = v

    def overlap(a, b):
        # a, b are (start, size); ranges are computed, never hard-coded
        if a[0] < b[0] + b[1] and b[0] < a[0] + a[1]:
            return min(a[0] + a[1], b[0] + b[1]) - max(a[0], b[0])
        return 0

    names = sorted(allregs)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            ov = overlap(allregs[names[i]], allregs[names[j]])
            if ov:
                bad.append('OVERLAP %s <-> %s: %d B' % (names[i], names[j], ov))

    for name in names:
        a, s = allregs[name]
        if not (ram_lo <= a and a + s <= ram_hi + 1):
            bad.append('%s at %04X+%d outside %04X-%04X' % (name, a, s, ram_lo, ram_hi))
        if a >= L.EMU_HI and a + s > sp_floor:
            bad.append('%s ends %04X past the stack floor %04X' % (name, a + s, sp_floor))

    if 'scr_sh' in allregs:
        sh_end = allregs['scr_sh'][0] + allregs['scr_sh'][1]
        if sp_floor - sh_end < guard:
            bad.append('guard between scr_sh (ends %04X) and SP_FLOOR %04X is %d B (< %d)'
                       % (sh_end, sp_floor, sp_floor - sh_end, guard))
    if sp_start - sp_floor < 128:
        bad.append('stack room %d B < 128 B' % (sp_start - sp_floor))
    return bad

def parse_rel(path):
    """sdas .rel (XL4 text) -> {area: (addr, bytes)} for ABS areas.  The `A`
    line gives the size and location: `A <area> size <hex> flags <hex> addr <hex>`
    (flags 8 = ABS; zero-size placeholder areas are skipped).  The data comes
    from the T records `T <off> <ah> <al> <addr> <data...>` where `ah al` is
    the area address, `off` the offset within the area and `addr` a
    relocatable offset (00 for the absolute areas)."""
    decl, mem = {}, {}
    for line in open(path):
        # XL4 text records are space-separated 2-hex fields; split them instead
        # of one big regex (a data-less T line has exactly 5 fields)
        f = line.split()
        if len(f) >= 8 and f[0] == 'A':
            # A <area> size <hex> flags <hex> addr <hex> (flags 8 = ABS;
            # zero-size placeholder areas like _HEADER/_STUB are skipped)
            if f[5] == '8' and int(f[7], 16):
                decl[f[1]] = (int(f[7], 16), int(f[3], 16))
        elif f[0] == 'T' and len(f) >= 5:
            # T <off> <ah> <al> <addr> <data...> (ah al = area address,
            # off = offset within the area, addr = relocatable offset, 00 for
            # the absolute areas)
            off = int(f[1], 16)
            a = int(f[2], 16) << 8 | int(f[3], 16)
            data = bytes.fromhex(''.join(f[5:]))
            for i, v in enumerate(data):
                mem[a + off + i] = v
    out = {}
    for name, (addr, sz) in decl.items():
        if not sz or any(x not in mem for x in range(addr, addr + sz)):
            continue
        out[name] = (addr, bytes(mem[x] for x in range(addr, addr + sz)))
    return out

def check_stub(rel):
    """Check the assembled (UNPATCHED) stub.  The relocation jump here is the
    source form `jp 0xC000` (the link address); tools/mkramcart.py rewrites
    its target bytes to the _main address in the final image, which
    check_image verifies separately (entry)."""
    bad = []
    # sdldz80 appends a digit suffix when an area name collides (_HEADER0, _STUB1)
    def find(prefix):
        for n, v in rel.items():
            if n.startswith(prefix) and v[0]:
                return v
        return None
    hdr = find('_HEADER')
    stub = find('_STUB')
    if not hdr or hdr[0] != 0x8000 or len(hdr[1]) != 0x10:
        bad.append('_HEADER not at 0x8000 with 16 B (%s)' % ((hdr[0], len(hdr[1])) if hdr else None,))
    if not stub or stub[0] != 0x8010:
        bad.append('_STUB not at 0x8010 (%s)' % ((stub[0], len(stub[1])) if stub else None,))
        return bad
    # overlap when the last stub byte (end-1) reaches EMBED: end > L.EMBED
    # fails; end == L.EMBED is the minimal clean 1-byte gap (current build:
    # end 0x8067, embed 0x8068)
    if stub[0] + len(stub[1]) > L.EMBED:
        bad.append('_STUB ends %04X: overlaps EMBED 0x%04X (tools/cart_layout.py), '
                   'where mkramcart.py re-embeds the runtime (the last %d B of '
                   'the stub would be overwritten)'
                   % (stub[0] + len(stub[1]) - 1, L.EMBED,
                      stub[0] + len(stub[1]) - L.EMBED))
    slots = 0
    i = 0
    while i + 2 < len(stub[1]):
        if stub[1][i:i + 3] == bytes([0x01, 0x00, 0x00]):
            slots += 1
            i += 3
        else:
            i += 1
    if slots != 2:
        bad.append('stub: expected exactly 2 patch slots (01 00 00), found %d' % slots)
    # Compare the real source pointers and preserve stub bytes in check_image.
    src = bytes([0x11, L.EMBED & 255, L.EMBED >> 8])
    if stub[1].count(src) != 2:
        bad.append('stub must contain two LD DE,EMBED source pointers')
    return bad


def check_image(d, code, stub, entry=None):
    bad = []
    if len(d) != L.CART_SIZE:
        bad.append('cart image is %d B, expected %d' % (len(d), L.CART_SIZE))
        return bad
    if d[:4] != L.HDR_SIG:
        bad.append('header 55 AA 59 45 missing')
    if d[L.JP_OFF:L.JP_OFF + 3] != L.HDR_JP:
        bad.append('JP 0x8010 missing at 0x8004')
    # the relocation-jump target bytes: mkramcart.py patches the stub's
    # `jp 0xC000` to the absolute _main address (entry); verify it
    if entry is not None:
        lo, hi = L.jump_abs()
        p = lo - L.CART_LO
        want = (entry & 0xFF, (entry >> 8) & 0xFF)
        if (d[p], d[p + 1]) != want:
            bad.append('relocation jump at 0x%04X targets %02X %02X, expected '
                       '_main %04X (%02X %02X)' % (lo, d[p], d[p + 1], entry, *want))
    if code:
        # the slots are the two operand bytes of each `ld bc, #0x0000` in the
        # stub (opcode 01 nn nn): cart_layout.slot_abs() is the LOW operand
        # address (current build 0x8015 / 0x802E), high operand = +1
        want = (code[1] & 0xFF, (code[1] >> 8) & 0xFF)
        for absa in L.slot_abs():
            p = absa - L.CART_LO
            if (d[p], d[p + 1]) != want:
                bad.append('patch slot 0x%04X = %02X %02X, expected %02X %02X'
                           % (absa, d[p], d[p + 1], *want))
        emb = L.EMBED - L.CART_LO          # image offset of the runtime block
        if L.EMBED + code[1] > L.CART_LO + L.CART_SIZE:
            bad.append('EMBED 0x%04X + len(_CODE) overruns the image' % L.EMBED)
        else:
            tail = d[emb + code[1]:L.CART_SIZE]
            if any(x != 0xFF for x in tail):
                bad.append('non-0xFF bytes after the runtime block (0x%04X+%d)'
                           % (L.EMBED, code[1]))
    if stub:
        # stub-intact check: the image stub (0x8010 .. stub end) must be
        # byte-identical to the .rel stub except the patched slot pairs (and
        # the relocation-jump target bytes, patched to _main) -- this proves
        # the failure handler survived the embed
        s0 = L.STUB_ADDR - L.CART_LO
        slot_offs = {x for o in L.SLOT_OFFS for x in (o, o + 1)}
        # stub-relative, both bytes of each slot pair; the jump target bytes
        # (low/high of the patched jp) differ from the .rel by design
        if entry is not None:
            jlo, jhi = L.jump_abs()
            slot_offs |= {jlo - L.STUB_ADDR, jhi - L.STUB_ADDR}
        n = min(len(stub[1]), len(d) - s0)
        for i in range(n):
            if i in slot_offs:
                continue          # the patched pairs differ by design
            if d[s0 + i] != stub[1][i]:
                bad.append('stub byte 0x%04X = %02X, expected %02X from .rel '
                           '(failure handler clobbered by the embed?)'
                           % (L.CART_LO + s0 + i, d[s0 + i], stub[1][i]))
                break
    return bad

def parse_map(path):
    """Parse an SDCC linker map -> {area: (addr, size)}.  The area table line is
    `NAME  ADDR  SIZE = DECIMAL. bytes (ATTRS)`: group(2) is the address and
    group(3) the size (the decimal column is redundant)."""
    areas = {}
    for line in open(path):
        m = re.match(r'^(_\w+)\s+([0-9A-F]{8})\s+([0-9A-F]{8})\s*=', line)
        if m:
            areas[m.group(1)] = (int(m.group(2), 16), int(m.group(3), 16))
    return areas

def parse_map_syms(path):
    """Parse the global symbol table of an SDCC linker map -> {name: addr}.
    The symbol lines are indented `ADDR  NAME  MODULE` (ADDR is the ABSOLUTE
    link address, 8 hex digits in the 32-bit display); the area table lines
    start at column 0 and the section symbols (s__...) do not begin with _."""
    syms = {}
    for line in open(path):
        m = re.match(r'^\s+([0-9A-F]{8})\s+(_\w+)\s+\S+', line)
        if m:
            syms[m.group(2)] = int(m.group(1), 16)
    return syms

def check_compiled_ram_symbols(symfile,regs):
    """SDCC emits absolute __at variables in .sym, rather than global .map.
    Compare the actual compiled addresses with the sized declarations.
    """
    actual={}
    for line in open(symfile):
        m=re.match(r'^\s+_(\w+)\s+=\s+([0-9A-F]{8})\s*$',line)
        if m: actual[m[1]]=int(m[2],16)
    bad=[]
    for name,(expected,size) in regs.items():
        if name not in actual: bad.append(f'compiled absolute RAM symbol {name} missing from .sym')
        elif actual[name]!=expected: bad.append(f'compiled RAM symbol {name}: {actual[name]:04X} != {expected:04X}')
    return bad

def main(argv):
    mp, relp, cart, ramh = argv[1], argv[2], argv[3], argv[4]
    areas = parse_map(mp)
    bad, code = check_map(areas)
    syms = parse_map_syms(mp)
    entry = syms.get('_main')
    # the relocation-jump target: _main must exist and lie inside the runtime
    # block (0xC000 .. 0xC000+len(_CODE)-1)
    if code:
        if entry is None:
            bad.append('_main not found in the linker map symbol table '
                       '(the relocation jump target is undefined)')
        elif not (L.EMU_LO <= entry < L.EMU_LO + code[1]):
            bad.append('_main at %04X is outside the runtime block %04X-%04X '
                       '(the relocation jump would leave the block)'
                       % (entry, L.EMU_LO, L.EMU_LO + code[1] - 1))

    rel = parse_rel(relp)
    bad += check_stub(rel)
    # the stub bytes for the image integrity check (sdldz80 suffixes on name
    # collision: _STUB1)
    stub = None
    for n, v in rel.items():
        if n.startswith('_STUB') and v[1]:
            stub = v
            break

    regs, rb = parse_ram_header(ramh)
    bad += rb
    symfile=os.path.splitext(mp)[0]+'.sym'
    bad += check_compiled_ram_symbols(symfile,regs)
    # Sizes come from the fixed declarations; compiled symbol addresses must
    # agree. Check every region against the entire allocated code budget.
    bad += check_ram_map(regs, {"code_allocation": (L.EMU_LO, L.CODE_MAX)})
    if regs.get("rxbuf") != (L.EMU_HI, 256):
        bad.append("RX buffer must be page aligned and match UART generator")

    d = open(cart, 'rb').read()
    bad += check_image(d, code, stub, entry)

    # Do not linear-disassemble a mixed code/data block. That cannot prove
    # independence from the cartridge. Instruction-level execution tests do.

    for a, (s, n) in sorted(areas.items()):
        # the map file also lists _HEADER0/_STUB1 at address 0 (ABS areas are
        # placed by the .rel addr); the real ranges are printed from rel below
        if n and not re.match(r'_(HEADER|STUB)\d*$', a):
            print('  %-14s %04X-%04X (%d B)' % (a, s, s + n - 1, n))
    for a in sorted(rel):
        s, b = rel[a]
        print('  %-14s %04X-%04X (%d B)' % (a, s, s + len(b) - 1, len(b)))
    print('  %-14s %d RAM symbols (pairwise checked%s)'
          % ('ram syms', len(regs), ', no overlaps' if not any(x.startswith('OVERLAP') for x in bad) else ''))
    print('check_ram_map: ' + ('FAILED: ' + '; '.join(bad) if bad else 'OK'))
    return 1 if bad else 0

if __name__ == '__main__':
    sys.exit(main(sys.argv))
