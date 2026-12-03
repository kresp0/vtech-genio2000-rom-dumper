#!/usr/bin/env python3
# SPDX-License-Identifier: 0BSD
"""PC-master cartridge receiver. Never writes cartridge memory."""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import struct
import sys
import time
import zlib
from v3frame import Frame, Decoder, MAX_PAYLOAD

BANK = 0x4000
RATES = (76800,9600)

class LinkError(RuntimeError): pass

class Link:
    def __init__(self,serial,timeout=1.2,retries=5):
        self.serial=serial; self.timeout=timeout; self.retries=retries
        self.decoder=Decoder(); self.session=0; self.seq=0; self.model=None
        self.requests=0; self.retries_used=0

    def request(self,t,expected,payload=b'',passno=0,src=0,off=0):
        self.requests+=1
        self.seq=(self.seq+1)&0xffff
        frame=Frame(t,self.session,passno,self.seq,src,off,payload)
        wire=b"\xff\xff"+frame.encode()
        for attempt in range(self.retries):
            if attempt: self.retries_used+=1
            self.serial.write(wire)
            if hasattr(self.serial,'flush'): self.serial.flush()
            deadline=time.monotonic()+self.timeout
            while time.monotonic()<deadline:
                for reply in self.decoder.feed(self.serial.read(max(1, min(512, getattr(self.serial,"in_waiting",512))))):
                    if reply.identity!=frame.identity: continue
                    if reply.type=='N':
                        raise LinkError(f'device rejected {t}: {reply.payload.hex()}')
                    if reply.type==expected: return reply.payload
            # Same request identity: the device's read operation is idempotent.
        raise LinkError(f'timeout: {t} seq={frame.seq} selector={src:02x} offset={off:04x}')

    def discover(self,preferred=76800):
        for rate in (preferred,*(r for r in RATES if r!=preferred)):
            self.serial.baudrate=rate
            self.decoder=Decoder()
            if hasattr(self.serial,'reset_input_buffer'): self.serial.reset_input_buffer()
            try:
                p=self.request('H','H')
                if len(p)==5 and p[0]==3 and p[1] in (1,2) and p[2]==2:
                    self.model=p[1]; return rate
            except LinkError: pass
        raise LinkError('no compatible cartridge firmware at 76800/9600 baud')

    def bind(self,mode=0):
        prior=self.session
        while self.session==prior or not self.session:
            self.session=secrets.randbelow(65535)+1
        self.request('h','A',bytes([mode]))

    def change_baud(self,rate):
        if rate not in RATES: raise ValueError('unsupported baud')
        if self.serial.baudrate==rate: return
        self.request('B','A',bytes([RATES.index(rate)]))
        self.serial.baudrate=rate
        self.decoder=Decoder()
        time.sleep(.02)  # let the final stop bit and device rate switch settle
        if self.status()[2]!=RATES.index(rate):
            raise LinkError('baud change not confirmed; use keyboard recovery or reset')

    def confirm(self): self.request('k','A',b'\x01')
    def status(self): return self.request('s','s')
    def read(self,passno,sel,off,n):
        p=self.request('b','d',struct.pack('<H',n),passno,sel,off)
        if len(p)!=n: raise LinkError('wrong data length')
        return p
    def verdict(self,ok): self.request('v','A',bytes([bool(ok)]))


def atomic_write(path,data):
    path=Path(path); tmp=path.with_name(path.name+'.tmp')
    with tmp.open('xb') as f: f.write(data)
    if path.exists(): raise FileExistsError(path)
    tmp.rename(path)


def digest(data):
    return {'size':len(data),'sha256':hashlib.sha256(data).hexdigest(),'crc32':f'{zlib.crc32(data)&0xffffffff:08x}'}


def infer_candidate(plan,bank_data):
    """Infer a possible selector-bit alias pattern, never a physical ROM size.

    Only complete, contiguous, aligned power-of-two scans with at least two
    distinct candidate pages qualify. All-identical data is inconclusive.
    """
    sels=sorted(plan); count=len(sels)
    if count<2 or count&(count-1) or sels[0]%count or sels!=list(range(sels[0],sels[0]+count)):
        return None
    alias_bits=[1<<i for i in range(count.bit_length()-1)
                if all(bank_data[s]==bank_data[s^(1<<i)] for s in sels)]
    mask=sum(alias_bits)
    layout=[s for s in sels if not s&mask]
    if not mask or len(layout)<2 or len({bank_data[s] for s in layout})!=len(layout): return None
    return {'selectors':layout,'possible_alias_bits':alias_bits,
            'note':'Candidate only: identical contents do not prove physical aliasing or ROM capacity.'}


def backup(link,out,selectors,mode='raw',layout=None,size=BANK,progress=None,fs_report=False):
    """Two independent passes; retain originals, even on failure."""
    plan=list(selectors)
    if not plan or len(set(plan))!=len(plan) or any(not 0x80<=s<=0xff for s in plan):
        raise ValueError('invalid selector plan')
    if not 0<size<=BANK: raise ValueError('invalid bank size')
    if layout is not None and (not layout or any(s not in plan for s in layout)):
        raise ValueError('layout references unscanned selectors')
    if mode=='sram' and (plan!=[0x80,0x81] or size!=BANK):
        raise ValueError('Super Memoria requires both full pages, 80 and 81')
    out=Path(out); out.mkdir(parents=True,exist_ok=False)
    for p in (1,2): (out/f'pass{p}').mkdir()
    meta={'session':link.session,'mode':mode,'selectors':plan,'bank_size':size,'verified':False,'banks':{},'status':'PARTIAL'}
    start=time.monotonic(); done=0; total=2*len(plan)*size
    request_start=link.requests; retry_start=link.retries_used
    events=[]
    def log(msg):events.append(f'{time.monotonic()-start:.3f}s {msg}')
    try:
        for p in (1,2):
            log(f'Pass {p} started')
            for sel in plan:
                target=out/f'pass{p}'/f'{sel:02x}.bin'
                # Store exactly received bytes. An interrupted bank remains .partial.
                part=target.with_suffix('.partial')
                with part.open('xb') as f:
                    for off in range(0,size,MAX_PAYLOAD):
                        data=link.read(p,sel,off,min(MAX_PAYLOAD,size-off))
                        f.write(data); done+=len(data)
                        if progress: progress(p,sel,done,total,time.monotonic()-start)
                part.rename(target); log(f'Pass {p} selector {sel:02X}: {size} bytes received')
        verified=True; seen={}; bank_data={}
        for sel in plan:
            a=(out/'pass1'/f'{sel:02x}.bin').read_bytes(); b=(out/'pass2'/f'{sel:02x}.bin').read_bytes()
            same=a==b and len(a)==size
            info={'pass1':digest(a),'pass2':digest(b),'identical':same}
            if not same:
                info['first_differences']=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y][:32]
                verified=False
            else:
                info['identical_content_to']=[k for k,v in seen.items() if v==a]
                seen[sel]=a; bank_data[sel]=a
            meta['banks'][f'{sel:02x}']=info
        if verified:
            if mode=='sram':
                name='super_memoria_32K.bin'; data=bank_data[0x80]+bank_data[0x81]
                if fs_report:
                    from supermem_report import inspect_image
                    atomic_write(out/'filesystem_report.json',(json.dumps(inspect_image(data),indent=2)+'\n').encode())
            elif mode=='diagnostic':
                name='diagnostic_32B.bin'; data=b''.join(bank_data[s] for s in plan)
            else:
                # Preserve the complete selector scan, even if a candidate
                # layout is inferred or supplied by the operator.
                name='raw_scan.bin'; data=b''.join(bank_data[s] for s in plan)
                suggested=infer_candidate(plan,bank_data) if size==BANK else None
                if suggested:meta['inferred_candidate']=suggested
                chosen=layout or (suggested['selectors'] if suggested else None)
                if chosen is not None:
                    candidate=b''.join(bank_data[s] for s in chosen)
                    atomic_write(out/'cartridge_candidate.bin',candidate)
                    meta['candidate_layout']=chosen
                    meta['candidate_image']={'name':'cartridge_candidate.bin',**digest(candidate),
                        'physical_layout_confirmed':False,'source':'operator' if layout else 'content pattern'}
            atomic_write(out/name,data)
            meta['image']={'name':name,**digest(data)}
            meta['verified']=True; meta['status']='VERIFIED'
        else: meta['status']='UNVERIFIED'
        # The raw/partial files and bank map remain evidence even if the host
        # verdict ACK is lost. No physical-size claim follows from equality.
        atomic_write(out/'bank_map.json',(json.dumps({'selectors':plan,'banks':meta['banks'],
            'candidate':meta.get('inferred_candidate'),'note':'Content equality is not proof of physical aliasing.'},indent=2)+'\n').encode())
        checksums=''.join(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(out)}\n' for path in sorted(out.rglob('*.bin')))
        atomic_write(out/'SHA256SUMS',checksums.encode())
        log(meta['status']); link.verdict(verified)
        return meta
    except BaseException as e:
        meta['error']=str(e); log(f'ERROR: {e}')
        if meta['verified']: meta['status']='VERIFIED_HOST_ACK_FAILED'
        raise
    finally:
        meta['elapsed_seconds']=time.monotonic()-start
        meta['received_bytes']=done
        meta['requests']=link.requests-request_start; meta['retries']=link.retries_used-retry_start
        atomic_write(out/'transfer.log',('\n'.join(events)+'\n').encode())
        atomic_write(out/'session.json',(json.dumps(meta,indent=2)+'\n').encode())


def selectors_arg(s):
    try:
        result=[int(x,16) for x in s.split(',')]
        if any(not 0x80<=x<=0xff for x in result): raise ValueError
        return result
    except ValueError: raise argparse.ArgumentTypeError('comma-separated hex selectors 80..FF')


def show_progress(p,sel,done,total,elapsed):
    speed=done/max(elapsed,0.001)
    eta=(total-done)/max(speed,0.001)
    line=f'Pass {p}/2 bank {sel:02X}: {done}/{total} B, {speed:.0f} B/s, ETA {eta:.0f}s'
    if sys.stdout.isatty():
        print('\r'+line+'\x1b[K',end='',flush=True)
    elif done==total:
        print(line,end='',flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--port',required=True)
    ap.add_argument('--baud',type=int,choices=RATES,help='preferred rate; default auto-detect (76800 first)')
    ap.add_argument('--output-dir',type=Path,default=Path('dumps'))
    ap.add_argument('--mode',choices=('auto','rom','sram','raw','diagnostic'),default='auto')
    ap.add_argument('--selectors',type=selectors_arg)
    ap.add_argument('--layout',type=selectors_arg,help='explicit candidate ROM bank order; duplicates allowed')
    ap.add_argument('--name',help='single session name; interactive confirmation still required')
    ap.add_argument('--fs-report',action='store_true',help='inspect a verified Super Memoria image locally, read-only')
    args=ap.parse_args()
    try: import serial
    except ImportError: ap.error('Install pyserial (Debian: python3-serial)')
    args.output_dir.mkdir(parents=True,exist_ok=True)
    with serial.Serial(args.port,args.baud or 76800,timeout=0.05,write_timeout=1) as ser:
        link=Link(ser); link.discover(args.baud or 76800)
        if link.model==1 and args.mode!='diagnostic': ap.error('diagnostic firmware: use --mode diagnostic')
        while True:
            link.bind({'auto':0,'raw':0,'diagnostic':0,'rom':1,'sram':2}[args.mode])
            if args.baud is not None and ser.baudrate!=args.baud:
                link.change_baud(args.baud)
            print(f'Device model {link.model}, {ser.baudrate} baud')
            print()
            print('Remove the dumper and insert the target cartridge.')
            print('If already inserted, leave it in place.')
            print('Swap only while the LED blinks slowly.')
            print('Hot swapping is risky. If frozen, restart and retry.')
            print('Keys: 7 = 76800, 9 = 9600, OFF = power off.')
            input('\nPress Enter when the target is ready: ')
            status=link.status()
            if status and status[0]==0: link.confirm()
            name=args.name or input('Cartridge name: ').strip()
            if not name or Path(name).name!=name or name in ('.','..'): raise ValueError('invalid name')
            mode=args.mode
            if mode=='auto':
                sig=link.read(1,0x80,0,8)
                mode='sram' if sig.startswith(b'\x55\xaa\xee') else 'raw'
                print(f'Candidate type: {mode}; signature {sig.hex()}. Presence and physical size are not proven.')
                answer=input('Accept candidate mode? [y/N] ').strip().lower()
                if answer!='y': mode=input('Choose raw or sram: ').strip().lower()
                if mode not in ('raw','sram'): raise ValueError('invalid mode')
            plan=args.selectors or ([0x80,0x81] if mode=='sram' else [0x80] if mode=='diagnostic' else list(range(0x80,0x90)))
            if mode=='sram' and plan!=[0x80,0x81]: raise ValueError('SRAM mode requires selectors 80,81')
            result=backup(link,args.output_dir/name,plan,mode,args.layout,32 if mode=='diagnostic' else BANK,show_progress,fs_report=args.fs_report)
            print('\n'+result['status'])
            if args.name or input('Dump another cartridge? [y/N] ').strip().lower()!='y':
                return 0 if result['verified'] else 2

if __name__=='__main__':
    try: raise SystemExit(main())
    except (LinkError,OSError,ValueError) as e:
        print(f'ERROR: {e}',file=sys.stderr); raise SystemExit(1)
