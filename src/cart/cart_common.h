// SPDX-License-Identifier: 0BSD
// Hardware adapter: the generated, cycle-counted UART is the only substantial
// assembly. Protocol, LCD, LED and state transitions use ordinary C ABI.
#ifndef CART_COMMON_H
#define CART_COMMON_H
#include "cart_ram.h"
#include "serial.h"
__sfr __at 0x03 cart_port;
__sfr __at 0x0A lcd_control;
__sfr __at 0x0B lcd_data;
__sfr __at 0x10 keyboard_port;
__sfr __at 0x11 panel_port;
__sfr __at 0x12 led_port;
static void wait_ms(word ms) { ms_n=ms; delay_ms(); }
static void platform_read(byte sel,word off,byte n) {
    const volatile byte *p=(const volatile byte *)(0x8000+off);
    byte i;
    cart_port=sel;
    __asm
        nop
        nop
        nop
    __endasm;
    for(i=0;i<n;i++) pbuf[i]=p[i];
}
#include "cart_app.h"
static const byte lcd_map[80]={
0,1,2,3,8,9,10,11,12,13,14,15,24,25,26,27,28,29,30,31,
64,65,66,67,72,73,74,75,76,77,78,79,88,89,90,91,92,93,94,95,
4,5,6,7,16,17,18,19,20,21,22,23,32,33,34,35,36,37,38,39,
68,69,70,71,80,81,82,83,84,85,86,87,96,97,98,99,100,101,102,103};
static void lcd_cmd(byte b) { lcd_control=b; wait_ms(2); }

// Explicitly initialise the LCD instead of relying on the
// original firmware (YE cartridges start before LCD setup).
static void lcd_init(void) {
    byte i;
    wait_ms(20);
    for(i=0;i<4;i++) {
        lcd_cmd(0x38);
        wait_ms(5);
    }
    lcd_cmd(0x01);
    lcd_cmd(0x02);
    lcd_cmd(0x0c);
    lcd_cmd(0x06);
}

// Set every DDRAM address explicitly: do not depend on the
// controller's address counter surviving a cartridge swap.
static void lcd_line(byte row,const char *s) {
    byte i,base=(byte)(row*20),b;
    for(i=0;i<20;i++) {
        lcd_cmd((byte)(0x80|lcd_map[base+i]));
        b=' '; if(*s) b=(byte)*s++;
        lcd_data=b;
        wait_ms(1);
    }
}
static void screen(void) {
    // A confirmed target must never display the swap heartbeat.
    if(st_state==ST_READY || st_state==ST_DUMPING ||
       st_state==ST_VERIFIED)
        led_port=(byte)((led_port&0xde)|0x20);
    // Restore LCD state after possible electrical disturbances.
    // Redraw only on state changes, never during a UART frame.
    lcd_cmd(0x38);
    lcd_cmd(0x01);
    lcd_cmd(0x02);
    lcd_cmd(0x06);
    lcd_cmd(0x0c);
    if(CART_MODEL==1) lcd_line(0,st_pending_baud?"RAM SWAP TEST  9600 ":"RAM SWAP TEST  76800");
    else lcd_line(0,st_pending_baud?"CART DUMPER    9600 ":"CART DUMPER    76800");
    if(st_state==ST_WAIT) {
        lcd_line(1,"SWAP IF LED BLINKS."); lcd_line(2,"IF FROZEN, RETRY."); lcd_line(3,"*REMOVE DUMPER NOW*");
    } else if(st_state==ST_READY) {
        lcd_line(1,"TARGET CONFIRMED."); lcd_line(2,"WAITING FOR PC."); lcd_line(3,"DO NOT REMOVE.");
    } else if(st_state==ST_DUMPING) {
        lcd_line(1,"READING, PLEASE WAIT"); lcd_line(2,""); lcd_line(3,"   DO NOT REMOVE.");
    } else if(st_state==ST_VERIFIED) {
        lcd_line(1,"   DUMP VERIFIED."); lcd_line(2,"START NEW DUMP ON PC"); lcd_line(3,"OR OFF.");
    } else {
        lcd_line(1,"   NOT VERIFIED."); lcd_line(2,"CHECK PC REPORT."); lcd_line(3,"");
    }
    st_dirty=0;
}
static void heartbeat(void) {
    byte on,i;
    for(i=0;i<sizeof(guard);i++) if(guard[i]!=0xa5) { app_state(ST_ERROR); st_error=2; }
    st_tick++;
    if(st_state==ST_ERROR) {
        if(++st_led_phase>=20) st_led_phase=0;
        on=st_led_phase<2 || (st_led_phase>=4 && st_led_phase<6);
    } else if(st_state==ST_WAIT) {
        if(++st_led_phase>=20) st_led_phase=0;
        on=st_led_phase<10;
    } else {
        // READY, DUMPING and VERIFIED: solid LED, no swapping.
        on=1;
    }
    // Always force power-off bit 0 low; preserve all other unrelated bits.
    led_port=(byte)((led_port&0xde)|(on?0x20:0));
}
static byte scan_key(byte col,byte row) {
    byte pressed;
    // As in the hardware-tested pc-link matrix scan, allow the column to
    // settle. Never select bit 0 (the shared DATA0 output).
    keyboard_port=col;
    __asm
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
    __endasm;
    pressed=(keyboard_port&row)==0;
    keyboard_port=0;
    return pressed;
}
// Hardware-validated Genio power-off sequence.
// This is the only intentional power-off write to port 12h.
static void poweroff(void) __naked {
    __asm
        di
        ld a, #0x01
        out (0x12), a
    1$:
        halt
        jr 1$
    __endasm;
}

// OFF is on matrix 2: column 7, bit 1, active low.
// Keep DATA0 (column bit 0) untouched at its idle value.
static byte off_pressed(void) {
    byte pressed;
    keyboard_port=0x80;
    __asm
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
    __endasm;
    pressed=(panel_port&0x02)==0;
    keyboard_port=0;
    return pressed;
}

// Ignore OFF held at boot until it has been released.
// Confirm a new press with a second sample after 20 ms.
static void off_poll(void) {
    if(!off_pressed()) {
        st_off_armed=1;
        return;
    }
    if(!st_off_armed) return;
    wait_ms(20);
    if(off_pressed()) poweroff();
}

static void scan_keys(void) {
    off_poll();
    if(st_state==ST_WAIT) {
        // Manual recovery even when the host cannot establish a link at
        // 76800. These keys do not access the cartridge window.
        if(scan_key(0x20,0x02)) { // 9: column 5, bit 1
            if(st_baud!=1) { st_baud=1; st_pending_baud=1; st_dirty=1; }
        } else if(scan_key(0x10,0x02)) { // 7: column 4, bit 1
            if(st_baud!=0) { st_baud=0; st_pending_baud=0; st_dirty=1; }
        }
    }
}
static void send_frame(void) {
    if(!wire_n) return;
    tx_ptr=(word)txbuf; tx_len=wire_n;
    if(st_baud==0) tx_76800(); else tx_9600();
    wire_n=0;
}
static void receive_frame(void) {
    rx_idle=RX_IDLE_SLOW; rx_cnt=0; rx_ferr=0;
    if(st_baud==0) rx_76800_a(); else rx_9600_a();
    if(rx_stat!=RS_STUCK) st_stuck=0;
    if(rx_stat==RS_END && !rx_ferr) {
        app_request(rx_cnt);
        // Complete the LCD update before the reply, not during the next
        // host request. The PC is the master and waits for the response.
        if(st_dirty) screen();
        send_frame(); st_baud=st_pending_baud;
    } else if(rx_stat==RS_BREAK) {
        app_init();
    } else if(rx_stat==RS_STUCK) {
        // ~2 s at the measured clock, matching the pc-link recovery policy.
        if(++st_stuck>=80) app_init();
    }
}
void main(void) {
    byte i;
    __asm di __endasm;
    st_off_armed=0;
    app_init(); keyboard_port=0;
    lcd_init();
    screen();
    // Unsolicited discovery is advisory; the host can always request HELLO.
    for(i=0;i<W_HDR;i++) rxbuf[i]=0;
    app_hello(); send_frame();
    for(;;) {
        if(st_dirty) screen();
        scan_keys();
        if(st_dirty) screen();
        heartbeat(); receive_frame();
    }
}
#endif
