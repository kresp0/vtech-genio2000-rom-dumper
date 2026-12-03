# Development status — v2.0.1, 2026-12-03

## Current status (supersedes the historical record below)

- Final cartdump image: physical SRAM double reads at 76800 and 9600 baud, identical to the earlier backup, zero retries.
- 181 automated tests passed on the final firmware; LCD text, PC-only confirmation, LED states and OFF handling updated.
- Runtime sizes: swap 4140 bytes, cartdump 4080 bytes. The new swap image has automated validation; the earlier diagnostic was physically tested.
- The original Trivial Català ROM acquisition has been independently
  validated against its physical M27C512 EPROM using an XGecu TL866II+:
  all 65536 bytes match and both images run in MAME.
- Electrical safety, successive different target cartridges and independent replication remain open. No write or restore feature.
- Original six binaries and the probe remain unchanged. See the cartridge hardware evidence for the latest results.

## Historical v2.0.0 record


The primary project retains the original bank_diag, bank_diag16 and bank_dump
release binaries and the original Z80 interpreter. The earlier unvalidated
Qwen images are superseded; no invalid opcode emulation is needed.

## Completed

- Extracted the owner-provided Debian SDCC 4.5.0 and sdcc-libraries packages
  into a private toolchain. Both cartridge targets compile and link.
- `cart_swap_probe`: actual Z80 bootstrap/runtime, 8 KiB logical / 32 KiB
  EEPROM, no slot reads after relocation, LED heartbeat and LCD.
- `cart_swap_test`: 4080-byte runtime at C000, 100-byte bootstrap, 32-byte
  diagnostic, explicit PC/INTRO confirmation and verified response.
- `cart_dump`: 4016-byte runtime at C000, identical bootstrap, streamed
  read-only target bank access and repeated sessions without reboot.
- Firmware C and PC protocol tests, actual Z80 machine-code tests, failure
  injection in the relocation stub, RAM/stack/port checks, exact EEPROM
  layout, and independent byte-identical rebuilds of the two new images.
- Actual compiled UART TX tests exercise all 256 byte values at 76800 and
  9600; RX tests exercise digital waveforms at both rates. No analog or
  physical measurement is implied. Keyboard 7/9 selects the rate in WAIT;
  stuck-line recovery resets the session to the default rate.
- A real Python receiver connected to the simulated compiled Z80 firmware
  completes two independent reads of both 16 KiB Super Memoria banks and
  produces a byte-identical 32 KiB image. Host preserves both passes, raw
  scan, checksums and partial data; possible alias patterns can yield an
  explicitly non-definitive candidate ROM layout. Optional read-only VTech
  and SMFS report, no format, repair or write support.
- Found a real SDCC 4.5.0 compare-then-store optimization defect in app_state:
  the emitted SUB result was incorrectly stored as the new state. Replaced
  that idiom with a volatile local, audited the generated assembly, and
  reran the actual machine-code state transition tests. No additional
  naked assembly was required.

## Physical validation (2026-12-02)

- The exact 32 KiB swap diagnostic and full dumper images were tested
  successfully on physical hardware.
- Bidirectional communication at 76800 baud worked.
- The diagnostic read 32 bytes twice and reported VERIFIED.
- The full dumper read selectors 80-8F twice: 524288 payload bytes.
- Four distinct 16 KiB banks were found, yielding a 64 KiB candidate ROM.
- Reported effective throughput: 1378 bytes/s.
- The reconstructed Trivial Catala ROM runs with the original system
  firmware in the corrected MAME driver (af6cb5ea).
- Hot swapping sometimes hangs the machine.
- A transient LCD startup issue did not recur.

See docs/CARTRIDGE_HARDWARE_EVIDENCE.md.

## Remaining / hardware-dependent

- Electrical safety of powered cartridge replacement.
- Independent validation with more cartridge types and units.
- Physical validation of Super Memoria read-only backup.
- Multiple external cartridge sessions without restarting.
- Physical validation of the 9600-baud fallback.
- Additional MAME tests of the dumper itself.
- Optional file extraction from backed-up SRAM images.

No cartridge write or restore feature is planned.

## Current release decision

Keep the hardware-tested firmware unchanged. The original six release
images retain their existing hashes. The six new images remain in
release/cart-experimental/ for build compatibility; their individual
validation levels are documented separately.

## Final recorded results

- Full test suite with SDCC 4.5.0 on PATH: **168 passed**, 174.56 s, no
  failures or skips. This includes the original regression tests, actual Z80
  relocation/protocol/full synthetic backup, UART waveform tests, and
  filesystem fixtures.
- Both independent clean rebuilds produced identical EEPROM binaries.
- Original `release/SHA256SUMS`: all six published images match.
- New `release/cart-experimental/SHA256SUMS`: all six candidates match.
- Compiled absolute RAM symbol addresses were additionally checked against
  all 25 sized RAM declarations for both targets.

## Independent local rebuild and regression (2026-12-02)

- SDCC 4.5.0 (#15242), Python 3.13.5, Linux.
- All six firmware targets compiled successfully.
- All 25 fixed RAM symbols checked for each RAM-resident C target.
- Full regression suite: 168 passed in 99.56 seconds.
- All twelve distributed binary checksums verified before and after the build.
- Two SDCC warning 126 diagnostics (unreachable code) in cart_common.h.
  The hardware-tested firmware source was intentionally left unchanged.
- Proprietary dumps and capture archives remain excluded from Git.
