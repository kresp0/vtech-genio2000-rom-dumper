# SPDX-License-Identifier: 0BSD
"""Bounded SLIP/CRC framing for the unreleased bidirectional cartridge protocol."""
from dataclasses import dataclass
import struct
from gframe import crc16_fast, stuff
MAX_PAYLOAD = 120
HDR = struct.Struct('<2sBBHBHHHH')

@dataclass(frozen=True)
class Frame:
    type: str
    session: int = 0
    passno: int = 0
    seq: int = 0
    src: int = 0
    off: int = 0
    payload: bytes = b''

    def encode(self):
        if len(self.payload) > MAX_PAYLOAD:
            raise ValueError('payload too large')
        body = HDR.pack(b'VD',3,ord(self.type),self.session,self.passno,self.seq,self.src,self.off,len(self.payload)) + self.payload
        return b'\xc0' + stuff(body + struct.pack('<H',crc16_fast(body))) + b'\xc0'

    @classmethod
    def parse(cls, body):
        if len(body) < HDR.size + 2:
            raise ValueError('short frame')
        magic,v,t,s,p,q,src,off,n = HDR.unpack_from(body)
        if magic != b'VD' or v != 3 or n > MAX_PAYLOAD or len(body) != HDR.size+n+2:
            raise ValueError('invalid header/length')
        if crc16_fast(body[:-2]) != int.from_bytes(body[-2:],'little'):
            raise ValueError('bad CRC')
        return cls(chr(t),s,p,q,src,off,bytes(body[HDR.size:-2]))

    @property
    def identity(self):
        return self.session,self.passno,self.seq,self.src,self.off

class Decoder:
    def __init__(self):
        self.buf=bytearray(); self.active=False; self.esc=False; self.bad=False
        self.errors=0

    def feed(self,data):
        frames=[]
        for b in data:
            if b==0xc0:
                if self.active and (self.buf or self.bad or self.esc):
                    try:
                        if self.bad or self.esc: raise ValueError('bad escape')
                        frames.append(Frame.parse(self.buf))
                    except ValueError:
                        self.errors+=1
                self.buf.clear(); self.active=True; self.esc=False; self.bad=False
                continue
            if not self.active or self.bad: continue
            if self.esc:
                self.esc=False
                if b==0xdc: b=0xc0
                elif b==0xdd: b=0xdb
                else: self.bad=True; continue
            elif b==0xdb:
                self.esc=True; continue
            if len(self.buf)>=HDR.size+MAX_PAYLOAD+2:
                self.bad=True; continue
            self.buf.append(b)
        return frames
