// SPDX-License-Identifier: 0BSD
// Transport-independent command engine. Host owns the read plan and comparison.
#ifndef CART_APP_H
#define CART_APP_H
#include "cart_proto.h"
#define ST_WAIT 0
#define ST_READY 1
#define ST_DUMPING 2
#define ST_ERROR 3
#define ST_VERIFIED 4
#define ERR_SESSION 1
#define ERR_STATE 2
#define ERR_ARGUMENT 3
#define ERR_COMMAND 4
#ifndef CART_MODEL
#define CART_MODEL 2
#endif
static void app_state(byte s) {
    // SDCC 4.5.0 --opt-code-size incorrectly stores the subtraction result
    // for the original compare-then-store idiom. Keep the requested value
    // in a volatile local so the assignment cannot reuse the comparison.
    volatile byte next=s;
    if(st_state!=next) { st_state=next; st_dirty=1; st_led_phase=0; }
}
static void app_init(void) {
    byte i;
    st_session=0; st_generation=0; st_tick=0; st_baud=0; st_pending_baud=0;
    st_mode=0; st_passmask=0; st_error=0; st_state=ST_WAIT; st_dirty=1;
    st_key=0; st_led_phase=0; st_stuck=0; wire_n=0;
    for(i=0;i<sizeof(guard);i++) guard[i]=0xa5;
}
static void app_confirm(void) {
    if(st_state==ST_WAIT && st_session) {
        st_generation++; app_state(ST_READY);
    }
}
static void app_hello(void) {
    pbuf[0]=3; pbuf[1]=CART_MODEL; pbuf[2]=2;
    wr16(pbuf+3,st_session);
    wire_reply('H',5);
}
static void app_nak(byte reason) { pbuf[0]=reason; wire_reply('N',1); }
static void app_ack(void) { wire_reply('A',0); }
static void app_status(void) {
    pbuf[0]=st_state; pbuf[1]=(st_state!=ST_WAIT); pbuf[2]=st_baud;
    wr16(pbuf+3,st_error); wr16(pbuf+5,st_generation); wr16(pbuf+7,st_tick);
    pbuf[9]=st_passmask; pbuf[10]=st_mode; wire_reply('s',11);
}
static void app_request(byte count) {
    word session,sel,off,n,requested; byte type,pass;
    wire_n=0;
    if(!wire_decode(count)) return;
    type=rxbuf[3]; session=rd16(rxbuf+4); pass=rxbuf[6];
    sel=rd16(rxbuf+9); off=rd16(rxbuf+11); n=rd16(rxbuf+13);
    if(type=='H' && n==0) { app_hello(); return; }
    if(type=='h') {
        if(!session || n!=1 || rxbuf[15]>2) { app_nak(ERR_ARGUMENT); return; }
        if(session!=st_session) {
            st_session=session; st_mode=rxbuf[15]; st_passmask=0; st_error=0;
            st_key=0; st_dirty=1; app_state(ST_WAIT);
        }
        app_ack(); return;
    }
    if(!st_session || session!=st_session) { app_nak(ERR_SESSION); return; }
    switch(type) {
    case 's':
        if(n) { app_nak(ERR_ARGUMENT); return; }
        app_status(); return;
    case 'k':
        if(n!=1 || rxbuf[15]!=1) { app_nak(ERR_ARGUMENT); return; }
        if(st_state!=ST_WAIT && st_state!=ST_READY) { app_nak(ERR_STATE); return; }
        app_confirm(); app_ack(); return;
    case 'B':
        if(n!=1 || rxbuf[15]>1) { app_nak(ERR_ARGUMENT); return; }
        st_pending_baud=rxbuf[15]; st_dirty=1; app_ack(); return;
    case 'b':
        if(st_state!=ST_READY && st_state!=ST_DUMPING) { app_nak(ERR_STATE); return; }
        if(n!=2) { app_nak(ERR_ARGUMENT); return; }
        requested=rd16(rxbuf+15);
        if(sel<0x80 || sel>0xff || off>=0x4000 || !requested || requested>W_MAX ||
           requested>0x4000-off || (pass!=1 && pass!=2)) { app_nak(ERR_ARGUMENT); return; }
#if CART_MODEL == 1
        if(sel!=0x80 || off>=32 || requested>32-off) { app_nak(ERR_ARGUMENT); return; }
#endif
        // The only path that touches the cartridge window. No write operation.
        platform_read((byte)sel,off,(byte)requested);
        st_passmask |= pass==1?1:2; app_state(ST_DUMPING);
        wire_reply('d',(byte)requested); return;
    case 'v':
        if(n!=1 || rxbuf[15]>1 || st_passmask!=3 ||
           (st_state!=ST_DUMPING && st_state!=ST_VERIFIED && st_state!=ST_ERROR)) {
            app_nak(ERR_STATE); return;
        }
        // This is the host's verdict, not a claim that the device compared ROMs.
        if(rxbuf[15]) app_state(ST_VERIFIED);
        else { st_error=1; app_state(ST_ERROR); }
        app_ack(); return;
    default: app_nak(ERR_COMMAND); return;
    }
}
#endif
