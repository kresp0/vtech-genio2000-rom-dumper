// SPDX-License-Identifier: 0BSD
// Protocol v3. Header: VD, version, type, session16, pass8, seq16,
// selector16, offset16, length16. CCITT-FALSE CRC, little-endian. SLIP.
#ifndef CART_PROTO_H
#define CART_PROTO_H
#define W_HDR 15
#define W_MAX 120
#define W_END 0xC0
#define W_ESC 0xDB

static word rd16(const byte *p) { return (word)p[0] | ((word)p[1] << 8); }
static void wr16(byte *p, word v) { p[0]=(byte)v; p[1]=(byte)(v>>8); }
static void slip_put(byte b) {
    // Bound established by W_MAX: 2*(15+120+2)+2 = 276 < 280.
    if(b==W_END || b==W_ESC) { txbuf[wire_n++]=W_ESC; b=b==W_END?0xdc:0xdd; }
    txbuf[wire_n++]=b;
}
// Encode response from unescaped request header. Request identity is preserved.
// Header is in rxbuf; payload is in pbuf. CRC is accumulated over raw bytes.
static word crc_byte(word c, byte b) {
    byte i;
    c ^= (word)b << 8;
    for(i=0;i<8;i++) c=(word)((c<<1)^((c&0x8000)?0x1021:0));
    return c;
}
static word wire_crc(const byte *p, word n) {
    word c=0xffff; while(n--) c=crc_byte(c,*p++); return c;
}
static void wire_reply(byte type, byte n) {
    byte i,b; word crc=0xffff;
    rxbuf[0]='V'; rxbuf[1]='D'; rxbuf[2]=3; rxbuf[3]=type;
    wr16(rxbuf+13,n);
    wire_n=0; txbuf[wire_n++]=W_END;
    for(i=0;i<W_HDR;i++) { b=rxbuf[i]; crc=crc_byte(crc,b); slip_put(b); }
    for(i=0;i<n;i++) { b=pbuf[i]; crc=crc_byte(crc,b); slip_put(b); }
    slip_put((byte)crc); slip_put((byte)(crc>>8)); txbuf[wire_n++]=W_END;
}
// One PC request per burst. Reject malformed or concatenated frames; PC retries.
// Decode in place: the write cursor never overtakes the read cursor.
static byte wire_decode(byte count) {
    word i,n=0,want; byte active=0,esc=0,b,ended=0;
    for(i=0;i<count;i++) {
        b=rxbuf[i];
        if(b==W_END) {
            if(esc) return 0;
            if(active && n) { ended=1; }
            active=1; continue;
        }
        // As in pc-link, a short FF preamble lets the polling receiver
        // wake up without seeing a falling edge inside an FF data byte.
        if(!active && b==0xff) continue;
        if(!active || ended) return 0;
        if(esc) {
            if(b==0xdc) b=W_END;
            else if(b==0xdd) b=W_ESC;
            else return 0;
            esc=0;
        } else if(b==W_ESC) { esc=1; continue; }
        if(n>=W_HDR+W_MAX+2) return 0;
        rxbuf[n++]=b;
    }
    if(!ended || esc || n<W_HDR+2 || rxbuf[0]!='V' || rxbuf[1]!='D' || rxbuf[2]!=3) return 0;
    want=rd16(rxbuf+13);
    if(want>W_MAX || n!=W_HDR+want+2) return 0;
    return wire_crc(rxbuf,n-2)==rd16(rxbuf+n-2);
}
#endif
