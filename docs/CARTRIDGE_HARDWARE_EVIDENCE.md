# External cartridge hardware evidence

## 2026-12-02: Trivial Catala

An original commercial Trivial Catala cartridge was successfully
read on a physical Spanish VTech Genio 2000.

The dumper booted from the modified AT28C256 cartridge,
relocated itself into internal RAM and survived cartridge replacement.

Bidirectional serial communication used a CP2102 at 76800 baud.

## Diagnostic

Firmware: cart_swap_test_AT28C256_32K.bin

Receiver output:

    Device model 1, 76800 baud
    Pass 2/2 bank 80: 64/64 B, 328 B/s
    VERIFIED

Two independent 32-byte reads matched.

Cartridge removal required several attempts before the RAM-resident
firmware survived with its LED heartbeat still running.

An initial LCD startup corruption did not recur in later tests.

## Complete ROM acquisition

Firmware: cart_dump_AT28C256_32K.bin

Receiver output:

    Device model 2, 76800 baud
    Pass 2/2 bank 8F: 524288/524288 B, 1378 B/s
    VERIFIED

| Property | Result |
|---|---|
| Selectors | 80-8F |
| Window | 8000-BFFF |
| Selector port | 03h |
| Independent passes | 2 |
| Bytes per pass | 262144 |
| Total payload | 524288 |
| Unique banks | 4 |
| Bank size | 16384 |
| Candidate ROM | 65536 bytes |
| Reported effective throughput | 1378 bytes/s |

## Observed aliases

| Candidate bank | Selectors |
|---|---|
| 0 | 80, 84, 88, 8C |
| 1 | 81, 85, 89, 8D |
| 2 | 82, 86, 8A, 8E |
| 3 | 83, 87, 8B, 8F |

Candidate ROM SHA-256:

    d486bf1cfc0fd2f84731811b46bd9a2ea2c293f7074184e76aae227626d707be

Candidate ROM CRC32:

    4302bd2a

The original acquisition established a repeating 64 KiB addressable
ROM image. On 2026-12-03, direct reading of the physical EPROM
independently confirmed both its capacity and the complete candidate
ROM contents (see below).

## Independent MAME validation

The cartridge initially failed in MAME.

Tracing its entry code revealed that the commercial cartridge
selects external ROM in window 4000-7FFF through port 01h.

The emulator previously allowed cartridge mapping only in
window 8000-BFFF through port 03h.

After correcting port 01h mapping and cartridge mirroring,
the original 64 KiB candidate ROM ran successfully using the
original Genio 2000 system firmware.

MAME correction:

https://github.com/kresp0/mame/commit/af6cb5ea

Further research:

https://github.com/kresp0/vtech-genio2000

## Limitations

Successful powered cartridge replacement does not establish
electrical safety.

Super Memoria had not been tested at the time of the original
2026-12-02 ROM acquisition. Subsequent v2.0.1 SRAM validation
is documented below.

The commercial ROM, original firmware, raw scans, private
memory contents and capture archives are not distributed here.

The MAME test is a manual functional validation, not an
exhaustive emulator regression test.

## v2.0.1 final SRAM validation (2026-12-03)

Final EEPROM SHA-256: `484599a5f977b2a56cb94567771df8bfbfbc3a47f42e75ba4b9689ae17724322`.
The EEPROM was programmed and read-back verified. On the same Spanish Genio 2000, two sessions backed up the same Super Memoria cartridge without writes:

| Requested rate | Session | Payload bytes (two passes) | Elapsed s | Reported B/s | Requests | Retries |
|---|---:|---:|---:|---:|---:|---:|
| 76800 | 23428 | 65536 | 48.111 | 1370 | 549 | 0 |
| 9600 | 55606 | 65536 | 128.825 | 510 | 549 | 0 |

Both 32768-byte images matched the original backup byte-for-byte; both filesystem reports were valid, with three files, matching sum/carry checksums and no warnings. No private memory contents or raw captures are distributed. The 9600 rate is confirmed by the host protocol's baud-change status check, not by an independent electrical measurement. Hot swapping sometimes failed before acquisition; successful transfers do not establish electrical safety. The commercial ROM validation above refers to the earlier firmware revision.

## 2026-12-03: Independent physical EPROM validation

The original Trivial Català cartridge was opened and its EPROM
removed for independent acquisition using an external programmer.

| Property | Result |
|---|---|
| Cartridge | Trivial Català |
| PCB | 701243C |
| Original memory | STMicroelectronics M27C512-15XF1 |
| Memory technology | UV-erasable EPROM |
| Package | Ceramic DIP28 with quartz window |
| Physical capacity | 64 KiB (65536 bytes) |
| External programmer | XGecu TL866II+ |
| Programmer firmware | 04.2.132 (0x284) |
| Host software | Minipro |
| Device profile | M27C512@DIP28 |
| Electronic chip ID | 0x203D |
| Final pin contact test | Passed |
| Final byte-for-byte match | 65536 / 65536 (100%) |
| Final MAME test | Passed |

### Initial programmer acquisition failure

The first two external programmer reads were identical, but neither
matched the Genio cartridge dumper output.

Analysis revealed complete address line A10 aliasing in the external
programmer image: every 1 KiB block was duplicated into its adjacent
1 KiB block.

All bytes at addresses with A10=0 matched the Genio dump.
The initial external image matched only 38139 of 65536 bytes overall
(58.1955%) and failed to run in MAME.

The suspect signal was EPROM pin 21 (A10).

Initial invalid image SHA-256:

    363e1f53bf522cddf5d41a89a677754dfc61891894d8639d38d7a75fb1401fbc

The EPROM was checked and read again after a successful programmer
pin contact test. The most likely explanation is poor initial pin
contact, although the exact electrical cause was not independently
measured.

### Successful independent acquisition

Commands used:

```sh
minipro -p "M27C512@DIP28" -z
minipro -p "M27C512@DIP28" -r trivial_catala_retry.bin
```

The programmer reported a successful pin test, valid chip ID and
successful code read.

The corrected physical EPROM image matched the original Genio
cartridge dumper candidate byte for byte, without any address
permutation, data transformation or bank reordering.

SHA-256 of both independently acquired images:

    d486bf1cfc0fd2f84731811b46bd9a2ea2c293f7074184e76aae227626d707be

CRC32:

    4302bd2a

The corrected external programmer image also ran successfully in
MAME with the corrected cartridge mapping.

Minipro reported a programmer firmware version newer than expected
(04.2.132 instead of 04.2.128). The warning was present in both
the failed and successful acquisitions.

### Conclusions and scope

- The physical capacity of this cartridge is independently confirmed
  as 64 KiB.
- The Genio cartridge dumper recovered the complete EPROM contents
  in their original byte order.
- Bank reconstruction was correct for this cartridge.
- Repeatable reads and a valid electronic chip ID alone do not
  guarantee a correct external programmer acquisition.
- A pin contact test is recommended before external programmer reads.
- No dumper firmware or receiver changes were needed.
- This validates the commercial ROM acquisition recorded on
  2026-12-02, which used an earlier dumper firmware revision.
  It is not a new commercial ROM acquisition using the final
  v2.0.1 firmware.
- This result does not establish correctness for all cartridge
  types or the electrical safety of powered cartridge replacement.

No commercial ROM data is distributed in this repository.
