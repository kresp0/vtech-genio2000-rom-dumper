# SPDX-License-Identifier: 0BSD
"""Synthetic builder fixtures in addition to the compiled-image tests."""
from pathlib import Path
import subprocess,sys
import cart_layout as L
import check_ram_map as C
ROOT=Path(__file__).resolve().parents[1]

def ihx_record(addr,data,t=0):
    body=bytes([len(data),addr>>8,addr&255,t])+bytes(data)
    return ':'+(body+bytes([-sum(body)&255])).hex().upper()+'\n'

def fixture(tmp,overlap=False):
    header=L.HDR_SIG+L.HDR_JP+bytes(9)
    # Synthetic layout, not executable code. Known patches and two copy pointers.
    stub=bytearray([0x00]*(L.EMBED-L.STUB_ADDR+1 if overlap else 110))
    for o in L.SLOT_OFFS: stub[o-1:o+2]=b'\x01\0\0'
    stub[L.JUMP_OFFS:L.JUMP_OFFS+3]=b'\xc3\0\xc0'
    ptr=b'\x11'+L.EMBED.to_bytes(2,'little')
    stub[10:13]=ptr;stub[35:38]=ptr
    code=b'\xf3\x18\xfe'
    rel=tmp/'crt.rel'
    parts=[]
    for name,addr,data in [('_HEADER0',L.HDR_ADDR,header),('_STUB1',L.STUB_ADDR,stub)]:
        parts.append(f'A {name} size {len(data):X} flags 8 addr {addr:X}\n')
        for i in range(0,len(data),16):
            a=addr+i
            parts.append(f'T 00 {a>>8:02X} {a&255:02X} 00 '+bytes(data[i:i+16]).hex(' ')+'\n')
    rel.write_text('XL4\n'+''.join(parts))
    ihx=tmp/'cart.ihx';text=''
    for addr,data in [(L.HDR_ADDR,header),(L.STUB_ADDR,stub),(L.EMU_LO,code)]:
        for i in range(0,len(data),16):text+=ihx_record(addr+i,data[i:i+16])
    ihx.write_text(text+ihx_record(0,b'',1))
    mp=tmp/'cart.map';mp.write_text(f'_CODE    {L.EMU_LO:08X}    {len(code):08X} = 3. bytes\n    {L.EMU_LO:08X} _main module\n')
    return [sys.executable,str(ROOT/'tools/mkramcart.py'),str(ihx),str(rel),str(mp),str(tmp/'8.bin'),str(tmp/'32.bin')],code

def test_ram_ranges():
    regs,bad=C.parse_ram_header(ROOT/'src/cart/cart_ram.h')
    assert len(regs)>=20 and not bad
    assert regs['rxbuf']==(L.EMU_HI,256)
    assert not C.check_ram_map(regs,{'code':(L.EMU_LO,L.CODE_MAX)})
    assert C.check_ram_map(regs,{'code':(L.EMU_LO,L.CODE_MAX+1)})

def test_builder_exact_sizes(tmp_path):
    cmd,code=fixture(tmp_path)
    r=subprocess.run(cmd,capture_output=True,text=True)
    assert r.returncode==0,r.stdout+r.stderr
    a=(tmp_path/'8.bin').read_bytes(); b=(tmp_path/'32.bin').read_bytes()
    assert len(a)==8192 and len(b)==32768 and b==a*4
    assert a[L.EMBED-L.CART_LO:L.EMBED-L.CART_LO+len(code)]==code

def test_overlap_rejected_before_output(tmp_path):
    cmd,_=fixture(tmp_path,True)
    r=subprocess.run(cmd,capture_output=True,text=True)
    assert r.returncode!=0 and 'overlap' in (r.stdout+r.stderr).lower()
    assert not (tmp_path/'8.bin').exists() and not (tmp_path/'32.bin').exists()
