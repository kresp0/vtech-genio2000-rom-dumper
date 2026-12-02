#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 Santiago Crespo.
# Based on gen_serial.py from the genio2000 repository (examples/pc-link),
# which is GPL-3.0-or-later; the receiver/transmitter generator engine, the
# T-state accounting and the sampling assertions are carried over unchanged
# apart from the buffer addresses and the rate set.
#
# Generates build/<target>/serial.h for the RAM-resident cart_swap_test /
# cart_dump runtime (VTech Genio 2000): the bit-banged UART receiver
# (printer BUSY, port 0x11 bit 5) and transmitter (printer DATA0, port 0x10)
# for the configured rates (production candidates: 76800 and 9600), and a millisecond delay.
# Every routine is a list of (asm, T-states); the sampling and bit-edge
# instants are asserted against the ideal ones, so a generated routine is
# only emitted when its timing fits the line rate.
#
# Only polarity A receivers are generated (pol 0: BUSY bit 5 = 1 while the
# wire is low), the polarity validated on the Genio 2000 hardware with the
# pc-link program.  The reference generator also emits polarity-B receivers
# so the user can toggle the cable polarity from the terminal; the cart
# runtime has no such toggle and the second set of receivers (~2 KiB) would
# increase the RAM footprint, so it is removed here. The receiver/transmitter
# and timing assertions retain the hardware-tested per-bit latch sequence
# (LATCH_PER_BIT=True). The received count is stored through A.
#
# Usage: gen_cart_serial.py OUTFILE [baud ...]
#   defaults to the 76800 default build: 76800 57600 38400 19200 9600 4800 2400

CLOCK = 6131790          # Hz, measured on the CPU CLK pin of the unit (docs/hardware/CLOCK_AND_SOUND.md)
RXBUF = 0xD800           # 256-byte aligned receive buffer in the RAM runtime (cart_ram.h)
OUT = "serial.h"

ST_IDLE, ST_END, ST_FULL, ST_BREAK, ST_STUCK = 0, 1, 2, 3, 4
LATCH_PER_BIT = True

# Start-bit polling loop: three checks of 25 T, then the timeout counter (24 T). The gaps between the sampling
# instants of consecutive checks are 25, 25 and 49 T, so the mean detection latency for a random edge is:
POLL_GAPS = [25, 25, 49]
LAT = sum(g * g / 2 for g in POLL_GAPS) / sum(POLL_GAPS)
WAIT_ITER_T = sum(POLL_GAPS)
MAX_ERR_T = 3            # largest allowed distance of a sampling instant or bit edge from the ideal one


def pads(n, r="a"):
	"""nop (4 T) and ld r,#0 (7 T) adding up to n, fewest instructions; None if impossible."""
	for b in range(0, n // 7 + 1):
		if (n - 7 * b) % 4 == 0:
			return [("nop", 4)] * ((n - 7 * b) // 4) + [("ld %s, #0" % r, 7)] * b
	return None


class Gen:
	def __init__(self, loop_reg="a", pad_reg="a"):
		"""loop_reg / pad_reg: registers the delays may destroy (the flags are destroyed too)."""
		self.lab = 0
		self.lr, self.pr = loop_reg, pad_reg

	def label(self):
		self.lab += 1
		return "%d$" % self.lab

	def delay(self, n):
		"""Exactly n T-states (A and flags are destroyed), or None."""
		if n < 0:
			return None
		if n < 40:
			return pads(n, self.pr)
		for k in range((n - 7) // 14, 0, -1):
			p = pads(n - 7 - 14 * k, self.pr)
			if p is not None and k <= 255:
				l = self.label()
				return [("ld %s, #%d" % (self.lr, k), 7), (l[:-1] + "$: dec %s" % self.lr, 4),
						("jp nz, " + l, 10)] + p
		return None

	def delay_near(self, n):
		"""The achievable delay closest to n: (code, T)."""
		for d in range(0, 8):
			for m in (n + d, n - d):
				c = self.delay(m)
				if c is not None:
					return c, m
		raise AssertionError("no delay near %d" % n)


def cost(code, loops=True):
	"""T-states of straight-line code; a delay loop 'ld a,#k / dec a / jp nz' counts k passes."""
	t, i = 0, 0
	while i < len(code):
		a, n = code[i]
		if loops and a[:3] == "ld " and a[4:8] == ", #" and i + 2 < len(code) and code[i + 1][0].endswith("dec " + a[3]) \
				and code[i + 2][0].startswith("jp nz"):
			k = int(a.split("#")[1])
			t += 7 + 14 * k
			i += 3
			continue
		t += n
		i += 1
	return t


def emit(code):
	out = []
	for a, _ in code:
		if "$: " in a:
			l, ins = a.split(": ", 1)
			out.append("%s:\t%s" % (l, ins))
		else:
			out.append("\t\t" + a)
	return out


def rx_routine(baud, pol, gap):
	"""Receives a burst into RXBUF. pol 0: BUSY bit 5 = 1 while the wire is low (space), as on the Genio 2000."""
	g = Gen()
	bit = CLOCK / baud
	space, mark = ("nz", "z") if pol == 0 else ("z", "nz")
	# pol 0: after 'and a, b' (b = 0x20) a is 0x20 on space and 0x00 on mark,
	# so carry = (a < 1) = (a == 0) = mark; same carry as the legacy
	# 'cp a, #1', one byte shorter
	data_bit = ("cp #1", 7) if pol == 0 else ("add a, #0xE0", 7)
	name = "rx_%d_%s" % (baud, "ab"[pol])
	W, ST, FERR, FULL, EXIT, M, READY, BRK = ["%s_%s" % (name, s) for s in
											  ("w", "st", "ferr", "full", "exit", "m", "ready", "brk")]
	L = ["static void %s(void) __naked { __asm" % name,
		 "\t\tld hl, #0x%04X" % RXBUF, "\t\tld b, #0x20", "\t\txor a, a", "\t\tld (_rx_ferr), a",
		 "\t\tld de, (_rx_idle)",
		 # the line must be idle (mark) before a start bit counts
		 "%s:\tin a, (0x11)" % M, "\t\tand a, b", "\t\tjp %s, %s" % (mark, READY),
		 "\t\tdec de", "\t\tld a, d", "\t\tor a, e", "\t\tjp nz, %s" % M,
		 "\t\tld a, #%d" % ST_STUCK, "\t\tjp %s" % EXIT,
		 "%s:\tld de, (_rx_idle)" % READY]
	poll = [("in a, (0x11)", 11), ("and a, b", 4), ("jp %s, %s" % (space, ST), 10)]
	assert [cost(poll)] * 2 + [cost(poll) + 24] == POLL_GAPS
	L.append("%s:\tin a, (0x11)" % W)
	L += emit(poll[1:] + poll * 2)
	L += ["\t\tdec de", "\t\tld a, d", "\t\tor a, e", "\t\tjp nz, %s" % W,      # 6 + 4 + 4 + 10 = 24 T
			"\t\tld a, l", "\t\tor a, a", "\t\tld a, #%d" % ST_IDLE, "\t\tjp z, %s" % EXIT,
			"\t\tld a, #%d" % ST_END, "\t\tjp %s" % EXIT]

	# time 0 = start of the IN that saw the start bit; the instants below are the starts of the sampling INs
	ideal = [0.5 * bit - LAT] + [(1.5 + i) * bit - LAT for i in range(8)] + [9.5 * bit - LAT]
	t = cost(poll)
	body = []
	samples = []
	for i, target in enumerate(ideal):
		code, d = g.delay_near(round(target) - t)
		body += code
		t += d
		samples.append(t)
		assert abs(t - target) <= MAX_ERR_T, (name, i, t, target)
		if i == 0:
			s = [("in a, (0x11)", 11), ("and a, b", 4), ("jp %s, %s" % (mark, W), 10)]   # false start: back to waiting
		elif i < 9:
			s = [("in a, (0x11)", 11), ("and a, b", 4), data_bit, ("rr c", 8)]
		else:
			s = [("in a, (0x11)", 11), ("and a, b", 4), ("jp %s, %s" % (space, FERR), 10)]
		body += s
		t += cost(s)
	store = [("ld a, c", 4), ("ld (hl), a", 7), ("inc l", 4), ("jp z, " + FULL, 10), ("ld de, #%d" % gap, 10), ("jp " + W, 10)]
	body += store
	back = cost([("in a, (0x11)", 11), ("and a, b", 4), ("jp nz, x", 10)] + store)
	# the next start edge comes half a bit after the stop sample, less the latency of this byte's detection
	assert back < 0.5 * bit - (max(POLL_GAPS) - LAT), (name, back, bit)
	for a, n in zip(samples[1:], samples[2:]):
		assert abs((n - a) - bit) <= 2 * MAX_ERR_T
	L.append("%s:" % ST)
	L += emit(body)
	L += ["%s:\tld (hl), c" % FERR,
		  "\t\tld a, (_rx_ferr)", "\t\tinc a", "\t\tjr z, %s_sat" % FERR, "\t\tld (_rx_ferr), a",
		  "%s_sat:\tinc l" % FERR, "\t\tjp z, %s" % FULL,
		  "\t\tld de, #%d" % gap,
		  # a stop bit at space: wait for the line to return to mark, or report a break
		  "%s:\tin a, (0x11)" % BRK, "\t\tand a, b", "\t\tjp %s, %s" % (mark, W),
		  "\t\tdec de", "\t\tld a, d", "\t\tor a, e", "\t\tjp nz, %s" % BRK,
		  "\t\tld a, #%d" % ST_BREAK, "\t\tjp %s" % EXIT,
		  "%s:\tld a, #%d" % (FULL, ST_FULL),
		  "%s:\tld (_rx_stat), a" % EXIT, "\t\tld a, l", "\t\tld (_rx_cnt), a", "\t\tret",
		  "__endasm; }", ""]
	return name, L, samples


FAST_GAPS = [25] * 7 + [39]     # eight checks, then DEC E / JP NZ; every 256 passes DEC D / JP NZ adds 14 T
FAST_LAT = sum(g * g / 2 for g in FAST_GAPS) / sum(FAST_GAPS)


def de_count(n):
	"""DE for a DEC E / DEC D double loop of n passes (n <= 65280)."""
	d = (n - 1) // 256 + 1
	return (d << 8) | ((n - 256 * (d - 1)) & 0xFF)


def rx_fast(baud, pol, idle, gap):
	"""Receiver for rates above 19200: the stop bit is not sampled (the store and the return to the polling loop
	happen while it is on the line) and the polling loop checks the line every 25 T between counter updates."""
	g = Gen()
	bit = CLOCK / baud
	space, mark = ("nz", "z") if pol == 0 else ("z", "nz")
	data_bit = ("cp a, #1", 7) if pol == 0 else ("add a, #0xE0", 7)
	name = "rx_%d_%s" % (baud, "ab"[pol])
	W, ST, FULL, EXIT, M, READY = ["%s_%s" % (name, s) for s in ("w", "st", "full", "exit", "m", "ready")]
	L = ["static void %s(void) __naked { __asm" % name,
		 "\t\tld hl, #0x%04X" % RXBUF, "\t\tld b, #0x20", "\t\txor a, a", "\t\tld (_rx_ferr), a",
		 "\t\tld de, (_rx_idle)",
		 "%s:\tin a, (0x11)" % M, "\t\tand a, b", "\t\tjp %s, %s" % (mark, READY),
		 "\t\tdec de", "\t\tld a, d", "\t\tor a, e", "\t\tjp nz, %s" % M,
		 "\t\tld a, #%d" % ST_STUCK, "\t\tjp %s" % EXIT,
		 "%s:\tld de, #0x%04X" % (READY, de_count(idle))]
	poll = [("in a, (0x11)", 11), ("and a, b", 4), ("jp %s, %s" % (space, ST), 10)]
	assert [cost(poll)] * 7 + [cost(poll) + 14] == FAST_GAPS
	L.append("%s:\tin a, (0x11)" % W)
	L += emit(poll[1:] + poll * 7)
	L += ["\t\tdec e", "\t\tjp nz, %s" % W, "\t\tdec d", "\t\tjp nz, %s" % W,
		  "\t\tld a, l", "\t\tor a, a", "\t\tld a, #%d" % ST_IDLE, "\t\tjp z, %s" % EXIT,
		  "\t\tld a, #%d" % ST_END, "\t\tjp %s" % EXIT]
	ideal = [0.5 * bit - FAST_LAT] + [(1.5 + i) * bit - FAST_LAT for i in range(8)]
	t = cost(poll)
	body, samples = [], []
	for i, target in enumerate(ideal):
		code, d = g.delay_near(round(target) - t)
		body += code
		t += d
		samples.append(t)
		assert abs(t - target) <= MAX_ERR_T, (name, i, t, target)
		if i == 0:
			s = [("in a, (0x11)", 11), ("and a, b", 4), ("jp %s, %s" % (mark, W), 10)]
		else:
			s = [("in a, (0x11)", 11), ("and a, b", 4), data_bit, ("rr c", 8)]
		body += s
		t += cost(s)
	store = [("ld a, c", 4), ("ld (hl), a", 7), ("inc l", 4), ("jp z, " + FULL, 10), ("ld de, #0x%04X" % de_count(gap), 10),
			  ("jp " + W, 10)]
	body += store
	back = cost([("in a, (0x11)", 11), ("and a, b", 4), data_bit, ("rr c", 8)] + store)
	# the next start edge comes 1.5 bits after the last data sample
	assert back < 1.5 * bit - (max(FAST_GAPS) - FAST_LAT), (name, back, bit)
	L.append("%s:" % ST)
	L += emit(body)
	L += ["%s:\tld a, #%d" % (FULL, ST_FULL),
		  "%s:\tld (_rx_stat), a" % EXIT, "\t\tld a, l", "\t\tld (_rx_cnt), a", "\t\tret",
		  "__endasm; }", ""]
	return name, L, samples


def tx_routine(baud):
	"""Sends tx_len bytes from tx_ptr on DATA0: port value 0xFF = wire low (space), 0x00 = wire high (mark)."""
	g = Gen()
	bit = CLOCK / baud
	name = "tx_%d" % baud
	# the pc-link transmitter writes 0xFF to port 0x11 after every bit; the cart
	# runtime keeps that only when LATCH_PER_BIT is on (it costs 40 B per rate)
	pins = [("ld a, #0xFF", 7), ("out (0x11), a", 11)] if LATCH_PER_BIT else []
	edges = [round(k * bit) for k in range(11)]          # start, 8 data bits, stop, next start
	L = ["static void %s(void) __naked { __asm" % name,
		 "\t\tld hl, (_tx_ptr)", "\t\tld de, (_tx_len)", "\t\tld a, d", "\t\tor a, e", "\t\tret z"]
	if not LATCH_PER_BIT:
		# one latch write per transmission instead of per bit
		L += ["\t\tld a, #0xFF", "\t\tout (0x11), a"]
	lead = [("ld c, (hl)", 7), ("ld a, #0xFF", 7)]
	L.append("%s_b:\tld c, (hl)" % name)
	L.append("\t\tld a, #0xFF")
	# time 0 = start of the OUT of the start bit
	t = 0
	code = [("out (0x10), a", 11)] + pins
	t += cost(code)
	out_at = [0]
	for k in range(1, 10):
		c, d = g.delay_near(edges[k] - t - (16 if k < 9 else 4))
		code += c
		t += d
		if k < 9:
			s = [("rr c", 8), ("sbc a, a", 4), ("cpl", 4)]
		else:
			s = [("xor a, a", 4)]
		code += s
		t += cost(s)
		out_at.append(t)
		assert abs(t - k * bit) <= MAX_ERR_T, (name, k, t, k * bit)
		code += [("out (0x10), a", 11)] + pins
		t += 11 + cost(pins)
	loop = [("inc hl", 6), ("dec de", 6), ("ld a, d", 4), ("or a, e", 4), ("jp nz, %s_b" % name, 10)]
	c, d = g.delay_near(edges[10] - t - cost(loop) - cost(lead))
	code += c
	t += d + cost(loop) + cost(lead)
	assert abs(t - 10 * bit) <= MAX_ERR_T, (name, t, 10 * bit)
	out_at.append(t)
	code += loop
	# after the last byte, hold the stop level for one more bit before anything else may touch port 0x10
	tail, _ = g.delay_near(round(bit))
	code += tail + [("ret", 10)]
	L += emit(code)
	L += ["__endasm; }", ""]
	return name, L, out_at


def main():
	import sys
	args = sys.argv[1:]
	out = args[0] if args else OUT
	bauds = [int(a) for a in args[1:]] or [76800, 57600, 38400, 19200, 9600, 4800, 2400]
	FAST = [b for b in bauds if b > 19200]
	SLOW = [b for b in bauds if b <= 19200]

	o = ["// Generated by gen_cart_serial.py from the pc-link gen_serial.py engine: do not edit.",
		 "// SPDX-License-Identifier: GPL-3.0-or-later",
		 "// Copyright (c) 2026 Santiago Crespo.", ""]
	for i, b in enumerate(bauds):
		o.append("#define BAUD_%d %d" % (b, i))
	o.append("#define N_BAUDS %d" % len(bauds))
	# RS_*: the receive-line states (cart_proto.h owns ST_* for program states)
	# the RXBUF address comes from cart_ram.h (the generated header must not
	# redefine it: cart_proto.h includes cart_ram.h before serial.h)
	o += ["#define RS_IDLE %d" % ST_IDLE, "#define RS_END %d" % ST_END, "#define RS_FULL %d" % ST_FULL,
		  "#define RS_BREAK %d" % ST_BREAK, "#define RS_STUCK %d" % ST_STUCK, ""]

	# millisecond delay: ms_n passes of MS_T T-states
	ms_k = round((CLOCK / 1000 - 29) / 26)
	ms_t = 10 + (6 + 4 + 4 + 12) * ms_k - 5 + 6 + 4 + 4 + 10
	assert abs(ms_t / CLOCK * 1000 - 1) < 0.003, ms_t
	o += ["// Busy wait of ms_n milliseconds (%d T each)." % ms_t,
		  "static void delay_ms(void) __naked { __asm",
		  "\t\tld de, (_ms_n)", "1$:\tld bc, #%d" % ms_k, "2$:\tdec bc", "\t\tld a, b", "\t\tor a, c",
		  "\t\tjr nz, 2$", "\t\tdec de", "\t\tld a, d", "\t\tor a, e", "\t\tjp nz, 1$", "\t\tret", "__endasm; }", ""]

	# timeouts in passes of the polling loops
	idle = round(0.050 * CLOCK / WAIT_ITER_T)
	gaps = [min(65535, round(max(0.006, 3 * 10 / b) * CLOCK / WAIT_ITER_T)) for b in SLOW]
	o.append("#define RX_IDLE_SLOW %d   // about 50 ms of waiting for a start bit" % idle)

	rx_names, tx_names = [], []
	report = []
	for b in bauds:
		# pol 0 (polarity A) only: see the file header for why pol B is not generated
		pol = 0
		if b in FAST:
			fi = round(0.050 * CLOCK / sum(FAST_GAPS))
			fg = round(0.006 * CLOCK / sum(FAST_GAPS))
			n, l, s = rx_fast(b, pol, fi, fg)
		else:
			n, l, s = rx_routine(b, pol, gaps[SLOW.index(b)])
		rx_names.append(n)
		o += l
		report.append("rx %5d: bit %.1f T, samples %s" % (b, CLOCK / b, s))
		n, l, e = tx_routine(b)
		tx_names.append(n)
		o += l
		report.append("tx %5d: edges %s" % (b, e))
	o.append("static void (* const rx_tab[N_BAUDS])(void) = { %s };" % ", ".join(rx_names))
	o.append("static void (* const tx_tab[N_BAUDS])(void) = { %s };" % ", ".join(tx_names))
	o.append("static const word baud_div10[N_BAUDS] = { %s };" % ", ".join(str(b // 10) for b in bauds))
	open(out, "w").write("\n".join(o) + "\n")
	print("\n".join(report))


if __name__ == "__main__":
	main()
