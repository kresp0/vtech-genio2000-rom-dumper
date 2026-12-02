// SPDX-License-Identifier: 0BSD
// Native execution of the same portable C protocol and command engine.
#define CART_NATIVE_TEST
#include "cart_ram.h"
static byte memory[128][16384];
static unsigned long read_count;
static void platform_read(byte sel,word off,byte n) {
    byte i;
    for(i=0;i<n;i++) { pbuf[i]=memory[sel-128][off+i]; read_count++; }
}
#include "cart_app.h"
void test_init(void) { unsigned i,j; app_init(); read_count=0; for(i=0;i<128;i++) for(j=0;j<16384;j++) memory[i][j]=(byte)(i*17+j); }
unsigned long test_reads(void) { return read_count; }
void test_poke(unsigned sel,unsigned off,byte v) { memory[sel-128][off]=v; }
unsigned test_step(const byte *input,unsigned n,byte *output) {
    unsigned i;
    if(n>255) return 0;
    for(i=0;i<n;i++) rxbuf[i]=input[i];
    app_request((byte)n);
    for(i=0;i<wire_n;i++) output[i]=txbuf[i];
    st_baud=st_pending_baud;
    return wire_n;
}
unsigned test_escape(byte b,byte *out) { unsigned i; wire_n=0; slip_put(b); for(i=0;i<wire_n;i++)out[i]=txbuf[i];return wire_n; }
