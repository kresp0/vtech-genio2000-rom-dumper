# SPDX-License-Identifier: 0BSD
"""Run actual linked Z80 firmware; hook only UART and busy wait boundaries."""
from pathlib import Path
import re
import pytest
from z80core import Z80
from v3frame import Frame, Decoder
from cart_layout import EMBED, SP_FLOOR
ROOT=Path(__file__).resolve().parents[1]

class Machine:
    def __init__(self,target,corrupt=False):
        name={'swap':'cart_swap_test','cartdump':'cart_dump'}[target]
        base=ROOT/'build'/target/name
        self.image=base.with_suffix('.cart.8kb.bin').read_bytes()
        self.sym={}
        for line in base.with_suffix('.sym').read_text().splitlines():
            m=re.match(r'\s+0\s+(\S+)\s+([0-9A-F]{8})\s+G?R',line)
            if m:self.sym[m[1]]=0xc000+int(m[2],16)
            m=re.match(r'\s+(\S+)\s+=\s+([0-9A-F]{8})',line)
            if m:self.sym[m[1]]=int(m[2],16)
        self.cpu=c=Z80(); c.pc=0x8004; c.sp=0xdff0
        c.mem[0x8000:0xc000]=self.image*2
        c.mem[0xc000:0xe000]=b'\xa5'*8192
        self.code_len=int.from_bytes(self.image[0x15:0x17],'little')
        self.relocated=False; self.fault=False; self.corrupt=corrupt
        self.reads=[]; self.led=[]; self.output=[]; self.pending=b''; self.rx_calls=0
        self.key_mask=0; self.keys=set(); self.lcd_addr=0; self.lcd=bytearray(b" "*128)
        self.lcd_commands=[]; self.lcd_writes=[]
        self.poweroff_writes=[]
        self.panel_reads=[]
        self.tx_rates=[]; self.rx_rates=[]; self.rx_override=None
        self.selected=0x80; self.port12=0x97; self.minsp=c.sp
        self.banks={s:bytes((i+s-0x80)%256 for i in range(0x4000)) for s in (0x80,0x81)}
        orig=c.rb
        def rb(a):
            a &= 65535
            if 0x8000<=a<0xc000:
                if self.relocated:
                    assert self.selected in self.banks
                    self.reads.append((self.selected,a-0x8000))
                    return self.banks[self.selected][a-0x8000]
                if corrupt and a==EMBED+5 and not self.fault:
                    self.fault=True; return orig(a)^1
            return orig(a)
        c.rb=rb
        def write(a,v):
            assert 0xc000<=a<0xe000,hex(a)
            if self.relocated: assert a>=0xc000+self.code_len,hex(a)
        c.write_hook=write
        def out(p,v):
            assert p in (3,10,11,16,18),(p,v)
            if p==3:self.selected=v
            if p==16:
                assert not v&1
                self.key_mask=v
            if p==10:
                self.lcd_commands.append(v)
                if v&128:self.lcd_addr=v&127
                elif v==1:
                    self.lcd[:]=b" "*128
                    self.lcd_addr=0
                elif v==2:self.lcd_addr=0
            if p==11:
                self.lcd_writes.append((self.lcd_addr,v))
                self.lcd[self.lcd_addr]=v
                self.lcd_addr=(self.lcd_addr+1)&127
            if p==18:
                if v&1:
                    assert v==1
                    assert 'OFF' in self.keys
                    assert not self.poweroff_writes
                    self.poweroff_writes.append(v)
                    self.port12=v
                    return
                assert v&0xde==0x96
                self.port12=v; self.led.append(bool(v&32))
        c.io_out=out
        def input_port(p):
            if p==18:return self.port12
            if p==17:
                self.panel_reads.append(self.key_mask)
                if self.key_mask==0x80 and 'OFF' in self.keys:
                    return 0xfd
                return 0xff
            if p==16:
                for name,col,mask in [('INTRO',0x80,0x10),('9',0x20,2),('7',0x10,2)]:
                    if self.key_mask==col and name in self.keys:return 255^mask
            return 255
        c.io_in=input_port
        def tx(cpu,rate):
            self.tx_rates.append(rate)
            ptr=cpu.rw(self.sym['_tx_ptr']); n=cpu.rw(self.sym['_tx_len'])
            assert ptr==self.sym['_txbuf'] and 0<n<=280,(ptr,n)
            self.output.append(bytes(cpu.mem[ptr:ptr+n])); cpu.pc=cpu.pop()
        def rx(cpu,rate):
            self.rx_rates.append(rate)
            data=self.pending; self.pending=b''; self.rx_calls+=1
            ptr=self.sym['_rxbuf']; cpu.mem[ptr:ptr+len(data)]=data
            cpu.wb(self.sym['_rx_cnt'],len(data)); cpu.wb(self.sym['_rx_stat'],int(bool(data)) if self.rx_override is None else self.rx_override)
            cpu.wb(self.sym['_rx_ferr'],0); cpu.pc=cpu.pop()
        for suffix in ('76800','9600'):
            c.hooks[self.sym['_tx_'+suffix]]=lambda cpu,rate=int(suffix):tx(cpu,rate)
            c.hooks[self.sym['_rx_'+suffix+'_a']]=lambda cpu,rate=int(suffix):rx(cpu,rate)
        c.hooks[self.sym['_delay_ms']]=lambda cpu:setattr(cpu,'pc',cpu.pop())
    def run(self,stop,limit=500000):
        c=self.cpu
        for _ in range(limit):
            if stop():return
            if c.pc==self.sym['_main'] and not self.relocated:
                assert not self.corrupt
                assert c.mem[0xc000:0xc000+self.code_len]==self.image[EMBED-0x8000:EMBED-0x8000+self.code_len]
                self.relocated=True
                c.mem[0x8000:0xc000]=b'\xff'*0x4000
            assert not c.halted
            assert (0xc000<=c.pc<0xc000+self.code_len if self.relocated else 0x8000<=c.pc<EMBED),hex(c.pc)
            assert SP_FLOOR<=c.sp<=0xdff0,hex(c.sp)
            c.step(); self.minsp=min(c.sp,self.minsp)
        raise AssertionError(f'no progress PC={c.pc:04x} SP={c.sp:04x}')
    def screen(self):
        from sim_genio import GL4
        return [''.join(chr(self.lcd[i]) for i in GL4[r*20:(r+1)*20]) for r in range(4)]
    def request(self,frame):
        count=len(self.output); self.pending=b"\xff\xff"+frame.encode()
        self.run(lambda:len(self.output)>count)
        frames=Decoder().feed(self.output[-1]); assert len(frames)==1,self.output[-1].hex()
        assert frames[0].identity==frame.identity
        return frames[0]

@pytest.mark.parametrize('target,model',[('swap',1),('cartdump',2)])
def test_machine_protocol(target,model):
    m=Machine(target); m.run(lambda:m.rx_calls>=3)
    assert m.relocated and not m.reads and m.led
    title = "RAM SWAP TEST  76800" if model==1 else "CART DUMPER    76800"
    assert m.screen()==[s.ljust(20) for s in (
        title, "SWAP IF LED BLINKS.", "IF FROZEN, RETRY.", "*REMOVE DUMPER NOW*"
    )]
    assert m.lcd_commands.count(0x38)>=4
    from sim_genio import GL4
    assert [a for a,v in m.lcd_writes[-80:]]==list(GL4)
    assert m.lcd_commands[-80:]==[0x80|a for a in GL4]
    assert Decoder().feed(m.output[0])==[Frame('H',payload=bytes([3,model,2,0,0]))]
    assert m.request(Frame('h',42,payload=b'\0')).type=='A'
    assert m.request(Frame('b',42,1,1,0x80,0,b'\x20\0')).type=='N'
    assert not m.reads
    # INTRO must no longer confirm cartridge replacement.
    m.keys.add('INTRO'); tick=m.rx_calls
    m.run(lambda:m.rx_calls>=tick+3)
    m.keys.clear()
    assert m.request(Frame('s',42)).payload[0]==0
    assert not m.reads

    # Only an explicit host command confirms the target.
    assert m.request(Frame('k',42,payload=b'\1')).type=='A'
    assert m.request(Frame('s',42)).payload[0]==1
    assert m.screen()==[s.ljust(20) for s in (
        title, "TARGET CONFIRMED.", "WAITING FOR PC.", "DO NOT REMOVE."
    )]
    n=32 if model==1 else 120
    sel=0x80 if model==1 else 0x81
    for p in (1,2):
        reply=m.request(Frame('b',42,p,p,sel,0,n.to_bytes(2,'little')))
        assert reply.type=='d' and reply.payload==m.banks[sel][:n]
    assert m.reads==[(sel,i) for i in range(n)]*2
    assert m.screen()==[s.ljust(20) for s in (
        title, "READING, PLEASE WAIT", "", "   DO NOT REMOVE."
    )]
    assert m.request(Frame('v',42,payload=b'\1')).type=='A'
    assert m.request(Frame('s',42)).payload[0]==4
    assert m.screen()==[s.ljust(20) for s in (
        title, "   DUMP VERIFIED.", "START NEW DUMP ON PC", "OR OFF."
    )]
    assert m.lcd_commands[-80:]==[0x80|a for a in GL4]
    assert m.request(Frame('h',43,payload=b'\0')).type=='A'
    count=len(m.reads); tick=m.rx_calls
    m.run(lambda:m.rx_calls>=tick+4)
    assert len(m.reads)==count
    assert m.request(Frame('s',43)).payload[0]==0
    assert m.screen()==[s.ljust(20) for s in (
        title, "SWAP IF LED BLINKS.", "IF FROZEN, RETRY.", "*REMOVE DUMPER NOW*"
    )]
    m.banks[sel]=b'\xdb'*0x4000
    assert m.request(Frame('k',43,payload=b'\1')).type=='A'
    assert m.request(Frame('b',43,1,1,sel,0,n.to_bytes(2,'little'))).payload==b'\xdb'*n


def test_actual_link_full_supermemoria(tmp_path):
    from cart_dump_rx import Link, backup
    m=Machine('cartdump'); m.run(lambda:m.rx_calls>=3)
    class Serial:
        baudrate=76800
        pending=b''
        def reset_input_buffer(self):self.pending=b''
        def flush(self):pass
        def write(self,data):
            count=len(m.output); m.pending=data
            m.run(lambda:len(m.output)>count)
            self.pending+=m.output[-1]
            return len(data)
        def read(self,n):
            data,self.pending=self.pending[:n],self.pending[n:]; return data
    link=Link(Serial()); assert link.discover()==76800
    link.bind(2); assert not m.reads; link.confirm()
    result=backup(link,tmp_path/'backup',[0x80,0x81],'sram')
    assert result['verified'] and result['image']['size']==32768
    assert (tmp_path/'backup'/'super_memoria_32K.bin').read_bytes()==m.banks[0x80]+m.banks[0x81]
    assert m.reads==[(s,i) for s in (0x80,0x81) for i in range(0x4000)]*2
    assert link.status()[0]==4
    assert m.minsp>=SP_FLOOR


def test_compiled_stub_failure():
    m=Machine('swap',corrupt=True)
    # The actual failure handler delays are long; execute the first pair of
    # flashes and the next on transition with a generous instruction limit.
    m.run(lambda:len(m.led)>=5,limit=2500000)
    assert m.fault and not m.relocated and m.cpu.mem[0xc000]==0
    assert m.led[:5]==[True,False,True,False,True]
    assert not m.output and not m.reads


def test_keyboard_baud_recovery_and_link_reset():
    m=Machine('swap'); m.run(lambda:m.rx_calls>=3)
    m.keys.add('9'); tick=m.rx_calls
    m.run(lambda:m.rx_calls>=tick+2); m.keys.clear()
    assert m.rx_rates[-1]==9600 and '9600' in m.screen()[0]
    assert m.request(Frame('H')).type=='H' and m.tx_rates[-1]==9600
    assert m.request(Frame('h',42,payload=b'\0')).type=='A'
    assert m.request(Frame('B',42,payload=b'\0')).type=='A'
    assert m.tx_rates[-1]==9600  # ACK at previous rate
    assert m.request(Frame('s',42)).payload[2]==0 and m.tx_rates[-1]==76800
    m.keys.add('9'); tick=m.rx_calls
    m.run(lambda:m.rx_calls>=tick+2); m.keys.clear()
    assert m.rx_rates[-1]==9600
    m.rx_override=4; tick=m.rx_calls
    m.run(lambda:m.rx_calls>=tick+82,limit=1000000); m.rx_override=None
    assert m.rx_rates[-1]==76800 and not m.reads
    assert m.request(Frame('H')).payload[-2:]==b'\0\0'

@pytest.mark.parametrize('target', ['swap', 'cartdump'])
@pytest.mark.parametrize('state', ['wait', 'ready', 'dumping', 'verified', 'error'])
def test_off_in_every_state(target,state):
    m=Machine(target)
    m.run(lambda:m.rx_calls>=3)
    assert not m.poweroff_writes

    if state!='wait':
        assert m.request(Frame('h',42,payload=b'\0')).type=='A'
        assert m.request(Frame('k',42,payload=b'\1')).type=='A'

    if state in ('dumping','verified','error'):
        for p in (1,2):
            assert m.request(
                Frame('b',42,p,p,0x80,0,b'\x20\0')
            ).type=='d'

    if state in ('verified','error'):
        verdict=b'\1' if state=='verified' else b'\0'
        assert m.request(Frame('v',42,payload=verdict)).type=='A'

    if state=='error':
        title = "RAM SWAP TEST  76800" if target=='swap' else "CART DUMPER    76800"
        assert m.screen()==[s.ljust(20) for s in (
            title, "   NOT VERIFIED.", "CHECK PC REPORT.", ""
        )]

    count=len(m.reads)
    m.keys.add('OFF')
    m.run(lambda:m.cpu.halted)
    assert m.poweroff_writes==[1]
    assert len(m.reads)==count
    assert m.key_mask==0
    assert m.panel_reads and all(x==0x80 for x in m.panel_reads)


@pytest.mark.parametrize('target', ['swap', 'cartdump'])
def test_off_held_at_boot(target):
    m=Machine(target)
    m.keys.add('OFF')
    m.run(lambda:m.rx_calls>=10)
    assert not m.poweroff_writes
    assert not m.cpu.halted

    m.keys.clear()
    tick=m.rx_calls
    m.run(lambda:m.rx_calls>=tick+3)
    assert not m.poweroff_writes

    m.keys.add('OFF')
    m.run(lambda:m.cpu.halted)
    assert m.poweroff_writes==[1]


def test_led_swap_and_busy_states():
    m=Machine('cartdump')
    m.run(lambda:m.rx_calls>=25)
    assert True in m.led and False in m.led
    assert not m.poweroff_writes

    def samples(n):
        pos=len(m.led)
        m.run(lambda:len(m.led)>=pos+n)
        return m.led[pos:]

    assert m.request(Frame('h',42,payload=b'\0')).type=='A'
    assert m.request(Frame('k',42,payload=b'\1')).type=='A'
    assert m.led[-1]
    assert all(samples(25))

    for p in (1,2):
        assert m.request(
            Frame('b',42,p,p,0x80,0,b'\x20\0')
        ).type=='d'

    assert all(samples(25))
    assert m.request(Frame('v',42,payload=b'\1')).type=='A'
    assert all(samples(25))

    # A new session restores the slow swap heartbeat.
    assert m.request(Frame('h',43,payload=b'\0')).type=='A'
    led=samples(40)
    assert True in led and False in led

    assert not m.poweroff_writes
