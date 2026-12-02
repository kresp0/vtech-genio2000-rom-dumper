#!/bin/bash
# SPDX-License-Identifier: 0BSD
# Copyright (C) 2026 Santiago Crespo
# build.sh <diag|diag16|dump|probe|swap|cartdump|all>
#   diag         -> bank_diag       (stages A-D, selectors 0x00-0x0F, internal ROM)
#   diag16       -> bank_diag16     (stages A-D, selectors 0x10-0x1F, internal ROM)
#   dump         -> bank_dump       (full-data dump of selectors 0-7, internal ROM)
#   swap         -> cart_swap_test  (RAM relocation + hot-swap heartbeat, 76800 + 9600)
#   cartdump     -> cart_dump       (cartridge dumper, 76800 + 9600)
# Builds only inside build/<target>/ and reads third_party/vgldk (VGLDK headers, unmodified) and src/.
# Needs SDCC (sdcc, sdasz80, sdldz80, makebin) and Python 3. Never programs any chip.
#
# The cart_* targets are the RAM-resident programs (docs/CART_DUMPER.md): the runtime
# is linked AT its execution address 0xC000 (one flat block, no _DATA/_BSS) and
# embedded at 0x8100 in the ROM image (tools/cart_layout.py is the single
# definition of every layout constant); the stub (src/cart/cart_crt0.s) copies
# and verifies it to 0xC000.  tools/mkramcart.py re-embeds the 0xC000 block of
# the .ihx at 0x8100, patches the copy length and the relocation jump (to the
# _main address from the map) into the stub and emits the 8 KiB and 32 KiB
# images; tools/check_ram_map.py enforces the map, the RAM map and the image
# shape.
set -euo pipefail
T=${1:?usage: build.sh diag|diag16|dump|probe|swap|cartdump|all}
cd "$(dirname "$0")"
if [ "$T" = all ]; then for t in diag diag16 dump probe swap cartdump; do "$0" "$t"; done; exit 0; fi
if [ "$T" = probe ]; then python3 tools/build_swap_probe.py; exit 0; fi
V=third_party/vgldk
O=build/$T
XD=""
CART=""
RATES=""
case $T in
  diag)      SRC=src/diag/bank_diag.c; NAME=bank_diag;;
  diag16)    SRC=src/diag/bank_diag.c; NAME=bank_diag16; XD="-DDIAG16=1";;
  dump)      SRC=src/dump/bank_dump.c; NAME=bank_dump;;
  swap)      SRC=src/cart/cart_swap_test.c; NAME=cart_swap_test; CART=1; RATES="76800 9600"; XD="-DCART_SWAP_TEST=1";;
  cartdump)  SRC=src/cart/cart_dump.c; NAME=cart_dump; CART=1; RATES="76800 9600";;
  *) echo "unknown target $T" >&2; exit 2;;
esac
mkdir -p "$O"
if [ -n "$CART" ]; then
  python3 tools/gen_cart_serial.py "$O/serial.h" $RATES
  sdasz80 -o "$O/crt0.rel" src/cart/cart_crt0.s
  # capture the log: a failed sdcc/sdasz80 must stop the build (never continue
  # with a stale .ihx); the known SDCC noise warnings are filtered from the output
  if ! sdcc -mz80 --opt-code-size --no-std-crt0 -D VGLDK_SERIES=2000 $XD --code-loc 0xC000 --data-loc 0xC000 \
    --lib-path $V/include -I $V/include -I $V/include/arch/gl2000 -I src/common -I src/cart -I "$O" \
    -o "$O/$NAME.ihx" "$O/crt0.rel" $SRC > "$O/build.log" 2>&1; then
    grep -v "warning 283\|warning 84\|warning 110" "$O/build.log" || true
    echo "build.sh: sdcc FAILED for $NAME (see $O/build.log)" >&2
    exit 1
  fi
  grep -v "warning 283\|warning 84\|warning 110" "$O/build.log" || true
  test -s "$O/$NAME.ihx"
  python3 tools/mkramcart.py "$O/$NAME.ihx" "$O/crt0.rel" "$O/$NAME.map" "$O/$NAME.cart.8kb.bin" "$O/${NAME}_AT28C256_32K.bin"
  python3 tools/check_ram_map.py "$O/$NAME.map" "$O/crt0.rel" "$O/$NAME.cart.8kb.bin" src/cart/cart_ram.h
  # the 32 KiB image is the 8 KiB image repeated 4 times (checked by the size of the 8 KiB one above)
  python3 - "$O/$NAME.cart.8kb.bin" "$O/${NAME}_AT28C256_32K.bin" <<'EOF'
import sys
a = open(sys.argv[1], 'rb').read()
b = open(sys.argv[2], 'rb').read()
assert len(a) == 0x2000 and b == a * 4, 'AT28C256 image is not 4x the 8 KiB image'
print('  AT28C256: 32 KiB = 4 x 8 KiB, OK')
EOF
  sha256sum "$O/${NAME}_AT28C256_32K.bin" "$O/$NAME.cart.8kb.bin"
else
  python3 tools/gen_crc32tab.py "$O/crc32tab.s"
  sdasz80 -o "$O/crt0.rel" $V/include/arch/gl2000/cart_crt0.s
  sdasz80 -o "$O/crc32tab.rel" "$O/crc32tab.s"
  if ! sdcc -mz80 --no-std-crt0 -D VGLDK_SERIES=2000 $XD --code-loc 0x8020 --data-loc 0xc000 \
    --lib-path $V/include -I $V/include -I $V/include/arch/gl2000 -I src/common \
    -o "$O/$NAME.ihx" "$O/crt0.rel" "$O/crc32tab.rel" $SRC > "$O/build.log" 2>&1; then
    cat "$O/build.log" >&2
    exit 1
  fi
  grep -v "warning 283\|warning 84\|warning 110" "$O/build.log" || true
  test -s "$O/$NAME.ihx"
  makebin -p -s 65536 "$O/$NAME.ihx" "$O/$NAME.ihx.bin" 2>/dev/null
  dd iflag=skip_bytes skip=32768 bs=1024 count=8 if="$O/$NAME.ihx.bin" of="$O/$NAME.cart.8kb.bin" status=none
  # AT28C256 image: the 8 KiB cartridge image repeated 4 times (32 KiB), the layout used on the author's hardware
  for i in 1 2 3 4; do cat "$O/$NAME.cart.8kb.bin"; done > "$O/${NAME}_mirrored_AT28C256_32K.bin"
  python3 tools/check_map.py "$O/$NAME.map" "$O/$NAME.cart.8kb.bin"
  sha256sum "$O/${NAME}_mirrored_AT28C256_32K.bin" "$O/$NAME.cart.8kb.bin"
fi
