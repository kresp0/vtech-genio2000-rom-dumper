# SPDX-License-Identifier: 0BSD
from supermem_report import inspect_image,SMFS
from cart_dump_rx import infer_candidate
from gframe import crc16_fast


def test_smfs_report_and_corruption():
    a=bytearray(32768); a[:8]=SMFS; a[0x80:0x85]=b'\xfe'*5
    a[0x85]=255; a[0x100:0x108]=b'TEST.BAS'
    a[0x110]=5; a[0x112:0x114]=(3).to_bytes(2,'little')
    a[0x500:0x503]=b'xyz'; a[0x114:0x116]=crc16_fast(b'xyz').to_bytes(2,'little')
    a[0xc:0xe]=crc16_fast(a[0x80:0x500]).to_bytes(2,'little')
    before=bytes(a); report=inspect_image(a)
    assert report['format']=='SMFS' and report['valid']
    assert report['files'][0]['crc16']['matches'] and bytes(a)==before
    a[0x500]^=1; assert not inspect_image(a)['valid']
    a[0x85]=5; report=inspect_image(a)
    assert not report['valid'] and report['files'][0]['warnings']


def test_vtech_report_and_unknown():
    a=bytearray(32768); a[:3]=b'\x55\xaa\xee';a[6:8]=b'\xbb\x46'
    a[0x48]=111; a[0x50:0x54]=b'TEST';a[0x5c:0x60]=b'\x01\x00\x00\x03'
    a[0x800]=255;a[0x1000:0x1003]=b'xyz'
    total=sum(a[0x4000:0x4000+16127])+sum(a[6:6+16112]);a[3]=total>>16;a[4:6]=(total&65535).to_bytes(2,'little')
    before=bytes(a);r=inspect_image(a)
    assert r['format']=='VTech' and r['valid'] and r['files'][0]['type']=='text' and bytes(a)==before
    a[0x1000]^=1;assert not inspect_image(a)['valid']
    assert inspect_image(bytes(32768))['format']=='unknown'


def test_candidate_only_for_consistent_alias_pattern():
    sels=list(range(0x80,0x90)); data={s:bytes([s&3])*16384 for s in sels}
    r=infer_candidate(sels,data)
    assert r['selectors']==[0x80,0x81,0x82,0x83] and r['possible_alias_bits']==[4,8]
    assert infer_candidate(sels,{s:b'\xff'*16384 for s in sels}) is None
    assert infer_candidate(sels,{s:bytes([s])*16384 for s in sels}) is None
