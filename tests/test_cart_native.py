# SPDX-License-Identifier: 0BSD
"""Native C wire/command tests, not a substitute for SDCC/Z80 execution."""
import ctypes as C
from pathlib import Path
import subprocess
import struct
import pytest
from v3frame import Frame, Decoder
from gframe import stuff
from cart_dump_rx import Link, backup, LinkError
ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module',params=[1,2])
def lib(request,tmp_path_factory):
    so=tmp_path_factory.mktemp('native')/'cart.so'
    subprocess.run(['cc','-shared','-fPIC','-O2','-Wall','-Wextra',f'-DCART_MODEL={request.param}', '-I'+str(ROOT/'src/cart'),'-I'+str(ROOT/'third_party/vgldk/include'),str(ROOT/'tests/native_cart.c'),'-o',str(so)],check=True,capture_output=True)
    lib=C.CDLL(str(so)); lib.test_reads.restype=C.c_ulong
    lib.test_step.argtypes=[C.c_void_p,C.c_uint,C.c_void_p]
    lib.test_escape.argtypes=[C.c_ubyte,C.c_void_p]
    lib.test_init(); lib.model=request.param
    return lib

class MockSerial:
    baudrate=76800
    def __init__(self,lib): self.lib=lib; self.pending=b''; self.drop=0
    def write(self,data):
        b=C.create_string_buffer(280); n=self.lib.test_step(data,len(data),b)
        if self.drop: self.drop-=1
        else: self.pending+=b.raw[:n]
        return len(data)
    def read(self,n): data=self.pending[:n]; self.pending=self.pending[n:]; return data
    def flush(self): pass
    def reset_input_buffer(self): self.pending=b''

def test_all_256_escapes(lib):
    for i in range(256):
        b=C.create_string_buffer(4); n=lib.test_escape(i,b)
        assert b.raw[:n]==stuff(bytes([i]))

def test_protocol_and_safe_swap(lib):
    lib.test_init(); s=MockSerial(lib); link=Link(s,timeout=.005)
    assert link.discover()==76800 and link.model==lib.model
    link.bind(); assert link.status()[0]==0
    with pytest.raises(LinkError): link.read(1,0x80,0,1)
    assert lib.test_reads()==0
    # Malformed request produces no response and cannot access cartridge.
    wire=bytearray(Frame('b',link.session,1,1,0x80,0,b'\x01\0').encode()); wire[-2]^=1
    s.write(bytes(wire)); assert not s.read(512) and lib.test_reads()==0
    link.confirm(); assert link.status()[0]==1
    s.drop=1
    assert link.read(1,0x80,0,32)==bytes(range(32))
    assert lib.test_reads()==64 # lost response causes safe reread
    with pytest.raises(LinkError): link.read(1,0x7f,0,1)
    with pytest.raises(LinkError): link.read(1,0x80,0x3fff,2)
    with pytest.raises(LinkError): link.read(0,0x80,0,1)
    with pytest.raises(LinkError): link.verdict(True)
    assert link.read(2,0x80,0,32)==bytes(range(32))
    link.verdict(True); assert link.status()[0]==4
    link.bind(); assert link.status()[0]==0
    with pytest.raises(LinkError): link.read(1,0x80,0,1)

def test_double_read_and_output(lib,tmp_path):
    lib.test_init(); link=Link(MockSerial(lib),timeout=.005); link.discover(); link.bind(); link.confirm()
    mode='diagnostic' if lib.model==1 else 'supermemoria'; sels=[0x80] if lib.model==1 else [0x80,0x81]; size=32 if lib.model==1 else 0x4000
    out=tmp_path/'dump'; result=backup(link,out,sels,mode,size=size)
    assert result['verified']; assert lib.test_reads()==2*len(sels)*size
    image=(out/result['image']['name']).read_bytes()
    assert len(image)==len(sels)*size
    assert image[:32]==bytes(range(32))
    if lib.model==2: assert image[0x4000:0x4020]==bytes(range(17,49))
    assert link.status()[0]==4

def test_mismatch_never_verified(lib,tmp_path):
    lib.test_init(); link=Link(MockSerial(lib),timeout=.005); link.discover(); link.bind(); link.confirm()
    read=link.read
    def changed(p,s,o,n):
        if p==2 and o==0: lib.test_poke(s,0,123)
        return read(p,s,o,n)
    link.read=changed
    out=tmp_path/'mismatch'; result=backup(link,out,[0x80],'diagnostic' if lib.model==1 else 'raw',size=32 if lib.model==1 else 0x4000)
    assert not result['verified']; assert result['status']=='UNVERIFIED'
    assert result['banks']['80']['first_differences']==[0]
    assert not (out/'raw_scan.bin').exists(); assert link.status()[0]==3

def test_decoder_corruption_and_resync():
    f=Frame('d',123,1,0xc0,0xdb,0,bytes([0xc0,0xdb])*60)
    decoder=Decoder(); wire=f.encode(); assert len(wire)<=280
    assert decoder.feed(b'noise'+wire[:-1])==[]
    assert decoder.feed(wire[-1:])==[f]
    wrong=bytearray(wire); wrong[5]^=1
    assert decoder.feed(wrong+wire)==[f]
    assert decoder.errors>=1
