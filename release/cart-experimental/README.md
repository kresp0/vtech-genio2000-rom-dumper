# RAM-resident cartridge dumper images

The historical directory name is retained for build compatibility.

## Validation status (2026-12-02)

| Target | EEPROM image | Validation |
|---|---|---|
| probe | `cart_swap_probe_AT28C256_32K.bin` | Z80 relocation, LCD and heartbeat simulation |
| swap | `cart_swap_test_AT28C256_32K.bin` | Simulation and physical Genio 2000 at 76800 baud |
| cartdump | `cart_dump_AT28C256_32K.bin` | Simulation and physical commercial ROM acquisition at 76800 baud |

Each AT28C256 image is exactly 32768 bytes, consisting of four
identical 8192-byte logical images.

Program the 32 KiB file and verify programmer readback.
The 8 KiB logical images were not tested directly on hardware.

The RAM runtime is 4080 bytes for swap and 4016 bytes for cartdump,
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

Super Memoria backup, multiple cartridge sessions without restarting,
and the 9600-baud fallback remain simulator-tested only.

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
