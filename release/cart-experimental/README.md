# RAM-resident cartridge dumper images

The historical directory name is retained for build compatibility.

## Validation status (2026-12-03, v2.0.1)

| Target | EEPROM image | Validation |
|---|---|---|
| probe | `cart_swap_probe_AT28C256_32K.bin` | Z80 relocation, LCD and heartbeat simulation |
| swap | `cart_swap_test_AT28C256_32K.bin` | Simulation; earlier revision physically tested at 76800 baud |
| cartdump | `cart_dump_AT28C256_32K.bin` | Simulation and physical SRAM acquisition at both rates; v2.0.0 commercial ROM validation |

Each AT28C256 image is exactly 32768 bytes, consisting of four
identical 8192-byte logical images.

Program the 32 KiB file and verify programmer readback.
The 8 KiB logical images were not tested directly on hardware.

The RAM runtime is 4140 bytes for swap and 4080 bytes for cartdump,
plus a 100-byte relocation bootstrap.

Each build verifies its map, fixed symbol addresses and pairwise
RAM ranges.

## Hardware evidence

The full dumper successfully read an original Trivial Catala
cartridge twice, producing a verified 64 KiB candidate ROM.

The reconstructed ROM subsequently ran in corrected MAME using
the original system firmware.

See [hardware evidence](../../docs/CARTRIDGE_HARDWARE_EVIDENCE.md)
and the [cartridge dumper guide](../../docs/CART_DUMPER.md).

## Limitations

Powered cartridge replacement can cause hangs or electrical damage.
Successful hardware tests do not establish electrical safety.

Super Memoria backup at both rates and repeated sessions with the same target passed physical tests. Successive different target cartridges remain unvalidated.

No cartridge write, format, repair or restore is implemented.

## Checksums

From this directory:

    sha256sum -c SHA256SUMS

The original six release images and their manifest in the parent
directory remain unchanged.

## Licensing

The linked UART images contain GPL-3.0-or-later code from the
pc-link UART generator. Corresponding source and build tools
are included in this repository.

No proprietary firmware or commercial cartridge ROM is included.
