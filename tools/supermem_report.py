#!/usr/bin/env python3
# SPDX-License-Identifier: 0BSD
"""Read-only inspection of a verified 32 KiB Super Memoria image.

Formats documented in vtech-genio2000/docs/firmware/SUPER_MEMORIA.md and
vtech-genio2000/docs/SMFS.md. Never formats, repairs or rewrites an image.
"""
import argparse
import json
from pathlib import Path
from gframe import crc16_fast

MAGIC=b'\x55\xaa\xee'
SMFS=MAGIC+b'SMFS\x01'


def inspect_image(data):
    if len(data)!=32768: raise ValueError('Super Memoria image must contain exactly 32768 bytes')
    report={'size':len(data),'format':'unknown','files':[],'warnings':[],'valid':None}
    if data.startswith(SMFS):
        kind='SMFS'; first=5; count=128; table=data[0x80:0x100]
        entries=(data[0x100+i*32:0x120+i*32] for i in range(32))
        stored=int.from_bytes(data[0xc:0xe],'little'); actual=crc16_fast(data[0x80:0x500])
        check={'type':'CRC16/CCITT-FALSE','stored':stored,'computed':actual,'matches':stored==actual}
        if table[:first]!=b'\xfe'*first: report['warnings'].append('SMFS metadata blocks are not marked FE')
    elif data.startswith(MAGIC) and data[6:8]==b'\xbb\x46':
        kind='VTech'; first=0; count=112; table=data[0x800:0x870]
        entries=(data[0x50+i*16:0x60+i*16] for i in range(112))
        # The firmware includes these exact ranges, not the entire 32 KiB.
        total=sum(data[0x4000:0x4000+16127])+sum(data[6:6+16112])
        stored_sum=int.from_bytes(data[4:6],'little'); stored_carry=data[3]
        check={'type':'VTech sum and carry count','stored':stored_sum,'computed':total&65535,
               'stored_carry':stored_carry,'computed_carry':(total>>16)&255,
               'matches':stored_sum==(total&65535) and stored_carry==((total>>16)&255)}
        if data[0x48]!=table.count(0): report['warnings'].append('Stored free-block count differs from the block table')
    else:
        report['warnings'].append('Unformatted, unsupported or unknown format; raw data preserved')
        return report
    report['format']=kind; report['checksum']=check
    if not check['matches']: report['warnings'].append('Metadata checksum does not match; directory information may be unreliable')
    used={}; names=set()
    for i,e in enumerate(entries):
        if not e[0]: continue
        smfs=kind=='SMFS'; name=e[:16 if smfs else 12].split(b'\0',1)[0].decode('latin-1')
        b=e[16 if smfs else 13]
        size=int.from_bytes(e[18:20] if smfs else e[14:16],'little' if smfs else 'big')
        item={'entry':i,'name':name,'size':size,'blocks':[],'warnings':[]}
        if name in names:item['warnings'].append('Duplicate name')
        names.add(name)
        if not smfs:item['type']={0:'BASIC',1:'text'}.get(e[12],f'unknown:{e[12]}')
        blocks=[]
        while b!=255:
            if not first<=b<count or b in blocks:
                item['warnings'].append(f'Invalid or cyclic block chain at {b:02X}');break
            blocks.append(b)
            if b in used:item['warnings'].append(f'Block {b:02X} also referenced by entry {used[b]}')
            used[b]=i
            nxt=table[b]
            if nxt==0:
                item['warnings'].append(f'Block {b:02X} is marked free');break
            b=nxt
        item['blocks']=blocks
        if len(blocks)*256<size:item['warnings'].append('Chain too short for recorded length')
        if len(blocks)!=max(1,(size+255)//256):item['warnings'].append('Unexpected number of allocated blocks')
        if smfs:
            payload=b''.join(data[b*256:(b+1)*256] for b in blocks)[:size]
            stored=int.from_bytes(e[20:22],'little'); actual=crc16_fast(payload)
            item['crc16']={'stored':stored,'computed':actual,'matches':len(payload)==size and stored==actual}
            if not item['crc16']['matches']:item['warnings'].append('File CRC does not match')
        report['files'].append(item)
    allocated={b for b in range(first,count) if table[b]!=0}
    report['allocated_blocks']=len(allocated); report['free_blocks']=count-first-len(allocated)
    report['unreferenced_allocated_blocks']=sorted(allocated-set(used))
    if report['unreferenced_allocated_blocks']:report['warnings'].append('Allocated blocks are not referenced by any directory entry')
    report['valid']=check['matches'] and not report['warnings'] and all(not x['warnings'] for x in report['files'])
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('image',type=Path); args=ap.parse_args()
    print(json.dumps(inspect_image(args.image.read_bytes()),indent=2))

if __name__=='__main__':main()
