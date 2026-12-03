// SPDX-License-Identifier: 0BSD
// Fixed RAM only: no startup data-copy or zeroing dependency.
#ifndef CART_RAM_H
#define CART_RAM_H
#include "basictypes.h"
#ifdef CART_NATIVE_TEST
#define CART_AT(a)
#else
#define CART_AT(a) __at a
#endif
#define RXBUF 0xD800
#define RXBUF_SIZE 256
#define TXBUF_SIZE 280
#define PBUF_SIZE 120
#define SP_FLOOR 0xDB00
static byte CART_AT(0xD800) rxbuf[256];
static byte CART_AT(0xD900) txbuf[280];
static byte CART_AT(0xDA18) pbuf[120];
static word CART_AT(0xDA90) ms_n;
static word CART_AT(0xDA92) rx_idle;
static word CART_AT(0xDA94) tx_ptr;
static word CART_AT(0xDA96) tx_len;
static byte CART_AT(0xDA98) rx_ferr;
static byte CART_AT(0xDA99) rx_stat;
static byte CART_AT(0xDA9A) rx_cnt;
static word CART_AT(0xDA9B) st_session;
static word CART_AT(0xDA9D) st_tick;
static word CART_AT(0xDA9F) st_generation;
static byte CART_AT(0xDAA1) st_state;
static byte CART_AT(0xDAA2) st_baud;
static byte CART_AT(0xDAA3) st_pending_baud;
static byte CART_AT(0xDAA4) st_mode;
static byte CART_AT(0xDAA5) st_passmask;
static byte CART_AT(0xDAA6) st_error;
static byte CART_AT(0xDAA7) st_dirty;
static byte CART_AT(0xDAA9) st_led_phase;
static word CART_AT(0xDAAA) wire_n;
static byte CART_AT(0xDAAC) guard[8];
static byte CART_AT(0xDAB4) st_stuck;
static byte CART_AT(0xDAB5) st_off_armed;
#endif
