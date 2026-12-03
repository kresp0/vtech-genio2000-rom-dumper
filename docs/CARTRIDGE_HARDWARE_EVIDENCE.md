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

This is evidence of a repeating 64 KiB addressable ROM image.
It does not independently establish the physical chip capacity.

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

No Super Memoria cartridge was tested with this dumper.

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
