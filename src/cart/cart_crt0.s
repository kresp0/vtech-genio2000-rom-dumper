;; cart_crt0.s - relocation stub for cart_swap_test / cart_dump (VTech Genio 2000)
;;
;; The firmware, on power-on with a cartridge in the slot: writes port 0x03 = 0x80,
;; checks 0x8000-0x8003 for 55 AA 59 45 and jumps to 0x8004 with interrupts
;; disabled.  This stub is the only code that ever executes from the cartridge ROM.
;;
;; The runtime block (C code, constants and tables) is LINKED AT ITS EXECUTION
;; ADDRESS 0xC000 (build.sh: --code-loc 0xC000): every call/jp/constant reference
;; in it is an absolute address in 0xC000-0xDFFF, so the block is positionally
;; correct the moment it lands in RAM and needs no fixups.  The linker places the
;; block at 0xC000 in the .ihx; tools/mkramcart.py re-embeds it at 0x8100 in the
;; cartridge image and patches the two copy-length slots below with its length.
;;
;; The stub copies 0x8100 .. 0x8100+CODELEN-1 to 0xC000, verifies the copy by
;; re-reading the source in the cartridge, and jumps to the runtime entry.
;; The jump is assembled as `jp 0xC000` (the LINK address of the block) and
;; tools/mkramcart.py rewrites its target bytes to the absolute _main address
;; (0xC000 is where the block is linked, not where it starts: the first symbol
;; in _CODE is a helper, so a literal jump to 0xC000 would run a helper, not
;; the program).  After the jump the cartridge window is never fetched from
;; (the runtime never references the ROM window; tests/test_cart_machine.py instruments
;; this and fails the suite on any fetch/read from 0x8000-0xBFFF after
;; relocation, except explicit target data requests after confirmation).
;;
;; Fixed layout (the single definition lives in tools/cart_layout.py, checked by
;; tools/mkramcart.py and tools/check_ram_map.py; do not reorder, and the stub
;; MUST end before 0x8100, where the runtime is embedded):
;;   0x8000  db  55 AA 59 45            firmware autostart signature
;;   0x8004  jp  0x8010
;;   0x8007  nop x 9
;;   0x8010  stub (currently 100 bytes, ends at 0x8073)
;;   0x8100  runtime block (CODELEN bytes; linked at 0xC000, re-embedded here)
;;
;; Registers on entry from the firmware: A, B, C, D, E, H, L undefined (A = last
;; port 0x03 byte written, 0x80); IFF2 = 0; interrupts disabled.
;;
;; SDCC sdas syntax.

	.module crt0

	.area _HEADER (ABS)
	.org 0x8000

	.db	#0x55
	.db	#0xAA
	.db	#0x59
	.db	#0x45
	jp	0x8010
	nop
	nop
	nop
	nop
	nop
	nop
	nop
	nop
	nop

	.area _STUB (ABS)
	.org 0x8010

	di				; 1   explicit: the whole run is interrupt-free
	ld	sp, #0xDFF0		; 4
	ld	bc, #0x0000		; 3   PATCH: mkramcart.py writes CODELEN here (little endian)
	ld	a, c
	or	a, b
	jr	nz, copy		; 2   0 => image not built by mkramcart.py
	jp	rel_fail
copy:
	ld	de, #0x8100		; 4   source: runtime block re-embedded in the cartridge ROM
	ld	hl, #0xC000		; 4   destination: internal RAM (the link address of the block)
c1:
	ld	a, (de)		; 7
	ld	(hl), a		; 7
	inc	de			; 6
	inc	hl			; 6
	dec	bc			; 6
	ld	a, c
	or	a, b
	jr	nz, c1		; 2
	ld	bc, #0x0000		; 3   PATCH again (same value)
	ld	de, #0x8100		; 4   re-read the source from the cartridge (the RAM copy is
	ld	hl, #0xC000		;     checked against what the slot still holds)
v1:
	ld	a, (de)		; 7
	inc	de			; 6
	cp	(hl)		; 7
	jr	nz, rel_fail	; 2
	inc	hl			; 6
	dec	bc			; 6
	ld	a, c
	or	a, b
	jr	nz, v1		; 2
	jp	0xC000			; 3   run the relocated runtime; the target bytes are
					;     patched by mkramcart.py to _main (0xC000 is the
					;     link address, not the entry); never return here

;; Failure: clear the marker, flash twice, then pause. Never assert bit 0.
rel_fail:
	xor a, a
	ld (0xC000), a
err_loop:
	ld b, #2
flash:
	in a, (0x12)
	and a, #0xDE
	or a, #0x20
	out (0x12), a
	ld de, #0x7000
err_on:
	dec de
	ld a, d
	or a, e
	jr nz, err_on
	in a, (0x12)
	and a, #0xDE
	out (0x12), a
	ld de, #0x7000
err_off:
	dec de
	ld a, d
	or a, e
	jr nz, err_off
	djnz flash
	ld de, #0xFFFF
err_pause:
	dec de
	ld a, d
	or a, e
	jr nz, err_pause
	jr err_loop
