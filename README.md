# vtech-genio2000-rom-dumper

Tools to read the internal firmware and external ROM cartridges of the **Spanish VTech Genio 2000** from original hardware with a cartridge modification that lets you load the dumper from an AT28C256 EEPROM, and host software that receives the data over the printer port, checks it with CRC-16 and CRC-32, and rebuilds and validates the dump.

![Modified Genio 2000 cartridge, component side](hardware/photos/modified_cartridge_component_side_annotated.jpg)

![Modified Genio 2000 cartridge, copper side](hardware/photos/modified_cartridge_copper_side_annotated.jpg)

*The modified cartridge (PCB 701243C, from the "Inglés para principiantes" cartridge), component side with the DIP socket and AT28C256, and copper side: jumper J2 removed, one trace cut, pins 27 and 28 bridged, one added wire. See the [hardware guide](hardware/README.md).*

> The modification was made on the **"Inglés para principiantes"** cartridge. Other cartridges with a different jumper configuration (J1 to J7) or ROM may need different changes.

![MAME snapshots](screens_mame.png)

*MAME snapshots, 4x enlarged: `bank_diag` (start, stage A at work, the end) and `bank_dump` (start, a bank being read and sent, the end). The programs have no help screen: the start screen shows the keys. `tests/sheet.sh` makes this picture (`tests/shots.lua`, `tests/shots_*.txt`); the screens contain no firmware data.*

> **Status.** Internal firmware dumping was validated on the author's Genio 2000 on 2026-11-08.
> External ROM cartridge dumping was validated on 2026-12-02 with an original Trivial Catala cartridge.
> Super Memoria backup was validated on 2026-12-03 at 76800 and 9600 baud with v2.0.1.
> This repository does not distribute VTech firmware, commercial cartridge ROMs or private memory contents.

## The machine

The VTech Genio 2000 is a Spanish educational laptop-style computer with a Z80 CPU, a character LCD, a keyboard,
a printer connector and a 36-contact cartridge slot. It belongs to the same family as the German *Genius Leader*
and the English *PreComputer* machines, whose homebrew scene is documented by the VGLDK project (see below). Related models are
mentioned only as history: **no compatibility with any other model is claimed or tested.**

## What it does

* **`bank_diag`, `bank_diag16`**: diagnostics that identify which content the CPU window `0x4000-0x7FFF` shows for each
  value written to the bank-select port `0x01`, with CRC-32 fingerprints. ([details](docs/PROGRAMS.md))
* **`bank_dump`**: sends the eight reachable 16 KiB banks (128 KiB) in 128-byte frames, each with a CRC-16, plus a CRC-32 of a
  second complete read of each bank, at 9600 baud over the printer-port data line.
* **Host tools** in `tools/`: live receivers, frame decoder, per-block cross-verification of independent sessions, and
  reconstruction of the candidate image. Damaged, missing or conflicting data is reported, never silently repaired.
* **`cart_swap_test`**: RAM-resident diagnostic for cartridge replacement and bidirectional serial communication.
* **`cart_dump`**: RAM-resident external ROM dumper, with two independent reads, bank alias detection and candidate ROM reconstruction.
* **Super Memoria backup**: read-only 32 KiB backup and optional filesystem inspection (physically validated at both rates).
* **Reproducible builds**: the six original release images retain their original SHA-256 sums; the six new cartridge images have a separate manifest.
* **181 automated tests** in the recorded SDCC 4.5.0 validation run, including actual Z80 instruction execution, protocol tests and digital UART waveform tests. No MAME installation is needed.

## Supported hardware

Only the **Spanish Genio 2000** used by the author, with the modified "Inglés para principiantes" cartridge. Anything else is untested.

### Potentially related models (NOT tested)

These machines belong to the same VTech family. They are listed as candidates for future testing only. **Compatibility of the cartridge programs, the bank-select port, the cartridge connector or the cartridge modification is not claimed for any of them.** The model and VTech reference numbers were supplied by the project owner and have not been independently verified here.

| Country / market | Commercial model | VTech reference |
|---|---|---|
| Spain | Genio 2000 (**the only model tested**) | 80-2258 |
| Germany | Genius Leader 4000 Quadro | 80-2044 |
| Germany | Genius Leader 4004 Quadro L | 80-2484 |
| France | Genius 4000 | 80-2003 |
| USA / UK | PreComputer Power Pad | 80-1913 (USA) |

## Requirements

*Hardware:* a Genio 2000; a cartridge modified for an AT28C256 (see [hardware guide](hardware/README.md)); an EEPROM programmer (XGecu TL866II Plus used, with an Atmel AT28C256-15PI);
a USB-serial adapter (CP2102 was used).

The original internal ROM dumper requires DATA0 (printer-port pin 2) and ground only, with adapter TXD disconnected.
The external cartridge dumper requires the bidirectional DATA0/BUSY connection.
See the [hardware guide](hardware/README.md) and the [printer-port documentation](https://github.com/kresp0/vtech-genio2000/blob/main/docs/hardware/PRINTER_PORT.md).

*Software:* Linux (tested on Debian 13.7), SDCC 4.5.0, Python 3.13.5, pyserial 3.5 (receivers), pytest 8.3.5 (tests).

```bash
sudo apt install sdcc python3 python3-serial python3-pytest
```

## Quick start

```bash
git clone https://github.com/kresp0/vtech-genio2000-rom-dumper vtech-genio2000-rom-dumper && cd vtech-genio2000-rom-dumper
./build.sh all                                  # builds internal and external ROM tools
(cd release && sha256sum -c SHA256SUMS)       # original release images
(cd release/cart-experimental && sha256sum -c SHA256SUMS)
python3 -m pytest -q -p no:cacheprovider tests  # approximately 100-175 s
```

Then program `release/bank_diag_AT28C256_32K.bin` into the EEPROM, insert the cartridge into the switched-off Genio, and:

```bash
python3 tools/bank_diag_rx.py --port /dev/ttyUSB0
```

Switch the Genio on and press ENTER at each stage prompt. The complete procedure, in the order the author followed it, is in the
[dumping guide](docs/DUMPING_GUIDE.md).

## Precompiled cartridge images

In `release/` (and on the GitHub Release page):

| File | Programs into |
|---|---|
| `bank_diag_AT28C256_32K.bin`, `bank_diag16_AT28C256_32K.bin`, `bank_dump_AT28C256_32K.bin` | **AT28C256 directly** (32 KiB: the 8 KiB image repeated four times) |
| `bank_diag.cart.8kb.bin`, `bank_diag16.cart.8kb.bin`, `bank_dump.cart.8kb.bin` | the raw 8 KiB cartridge image, for inspection or emulators; not the layout tested on hardware |

Each 32 KiB image was used in a recorded hardware session; the 8 KiB images were not tested on their own. See
[docs/BUILD.md](docs/BUILD.md) and `release/SHA256SUMS`.

## Dumping procedure in short

1. Build the modified cartridge and program `bank_diag` (hardware guide, dumping guide §4).
2. Run the diagnostic, read the result ([PROGRAMS.md](docs/PROGRAMS.md)).
3. Program `bank_dump`; run it **twice**, each in a separate session.
4. `python3 tools/bank_dump_verify.py dumps/dump/capture_A.bin dumps/dump/capture_B.bin`
5. Hash the result with `sha256sum`; compare with [the reference values](docs/HARDWARE_EVIDENCE.md).

## Verification and checksums

Every frame has a CRC-16; every bank also carries the CRC-32 of a second read; blocks are accepted only when two independent
sessions agree; banks only when their assembled CRC-32 matches. Release images have SHA-256 sums in `release/SHA256SUMS`.
The protocol is documented in [docs/PROTOCOL.md](docs/PROTOCOL.md), the tests in [docs/TESTING.md](docs/TESTING.md).

## Limitations

* Hardware validation by one author. External ROM dumping has been tested with one commercial cartridge; independent replication remains welcome.
* The cartridge modification is specific to the "Inglés para principiantes" cartridge (PCB 701243C, jumper configuration as photographed).
* The dump covers the **eight banks reachable through port-0x01 selectors 0 to 7** (131072 bytes). Selectors 8 to 15 and
  0x10 to 0x1F repeat them. **The physical capacity of the internal mask ROM is not determined**; the original internal-ROM extraction did not characterise selector bits 5 to 7 or ports
  0x02, 0x04 and 0x05.
* The cartridge modification is irreversible in practice and was documented from the author's photographs and
  design.
* The automated tests use simulation. Separate physical tests validated the external ROM dumper on 2026-12-02.
* Cartridge hot swapping can hang or damage the hardware. Successful tests do not establish electrical safety.
* Repeated backups of the same Super Memoria cartridge at both rates are validated; successive different target cartridges and electrical safety remain unvalidated.
* Linux only; Debian 13 only tested.

## Licensing

* **Original code** (`src/`, `tools/`, `tests/`, `build.sh`) by Santiago Crespo: **0BSD** ([LICENSE](LICENSE)): use, copy, modify and distribute it for any purpose, with or without fee, without conditions. Each file has its `SPDX-License-Identifier`.
* **Documentation, photographs, annotated images and diagrams** by the author: dedicated to the public domain under **CC0 1.0** ([LICENSE-CC0](LICENSE-CC0); photographs: see [hardware/photos/README.md](hardware/photos/README.md), the unannotated originals are kept as the preferred source for modification).
* **The cartridge images** (`release/`) contain code from VGLDK and are distributed under **GPL v3**. `third_party/vgldk/` holds seven unmodified VGLDK headers with their upstream license; see [third_party/README.md](third_party/README.md) and [docs/LICENSE_AUDIT.md](docs/LICENSE_AUDIT.md).
* Until 2026-11-13 the original code and the photographs were released under GPL-3.0-or-later; copies taken then may still be used under those terms.

This is an independent project. It is **not affiliated with, endorsed by or sponsored by VTech**; "VTech", "Genio" and
"Genius Leader" are trademarks of their owners.

## Credits

* **VGLDK** (VTech Genius LEADER Development Kit) by Bernhard "HotKey" Slawik: <https://github.com/hotkeymuc/vgldk>.
  The cartridge start-up code, the LCD and keyboard definitions come from it.
* HotKey's Hackaday project on the Genius Leader / PreComputer family, whose "Bus Ficker" cartridge schematic was used to cross-check the
  connector pinout: <https://hackaday.io/project/166921-v-tech-genius-leader-precomputer-hacking>
* Datasheets used: Sharp LH531000B <https://www.qdatasheet.com/pdf-view/LH531000BN-S-Sharp.pdf>, Atmel AT28C256 <https://www.rcscomponents.kiev.ua/datasheets/AT28C256.pdf>.
* Original research, hardware modification, firmware and host software: the repository authors.

## Related projects and preservation

* VGLDK: <https://github.com/hotkeymuc/vgldk>
* MAME, which has drivers for several machines of this family (`pc2000.cpp`): <https://github.com/mamedev/mame>
* Internet Archive: no link is given here yet; add the URL of any upload of the dump or the cartridge images once the owner has one.

The firmware dump itself is VTech's copyrighted software and is not distributed here. If you have your own dump, preservation
organisations such as MAME can use its hashes ([reference values](docs/HARDWARE_EVIDENCE.md)) to identify it.

## Repository layout

```
build.sh            builds and checks internal and external ROM dumper targets
src/                cartridge programs (C, Z80 inline asm) and shared header
tools/              host-side receivers, decoder, verifier, build helpers
tests/              automated tests and the Z80 simulator
hardware/           cartridge modification guide, pinouts, photographs
docs/               programs, protocol, dumping guide, build, tests, evidence, license audit
release/            original images and new RAM-resident cartridge images
third_party/vgldk/  seven unmodified VGLDK files and its license
```

## Dumping external cartridges

External ROM dumping was validated on physical Genio 2000 hardware on
2026-12-02, using an original **Trivial Catala** cartridge.

The dumper relocates itself into internal RAM, allowing its boot cartridge
to be replaced without restarting the software. The PC controls the
read-only acquisition through a bidirectional serial link (76800 or 9600 baud).

**Warning:** hot swapping is not electrically guaranteed safe.
The machine sometimes hangs during cartridge removal.

### Precompiled images

The directory [release/cart-experimental/](release/cart-experimental/)
retains its historical name for build compatibility.

| EEPROM image | Validation |
|---|---|
| `cart_swap_probe_AT28C256_32K.bin` | Simulator only |
| `cart_swap_test_AT28C256_32K.bin` | Earlier revision physically tested; v2.0.1 simulation |
| `cart_dump_AT28C256_32K.bin` | Physical hardware: commercial ROM (v2.0.0), SRAM at both rates (v2.0.1) |

Program the corresponding 32 KiB image into the modified AT28C256
cartridge with the Genio switched off. Verify the programmed EEPROM.

### Host receiver

Diagnostic:

```sh
python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode diagnostic --name test
```

Complete ROM dump:

```sh
python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode rom --name MY_CARTRIDGE
```

Follow the host instructions. The receiver will preserve both independent
passes, check their equality and identify possible bank aliases.

Output is stored locally under `dumps/` and is excluded from Git.

### First verified commercial ROM

Trivial Catala was read twice across selectors 80-8F, producing
four distinct 16 KiB banks and a 64 KiB candidate ROM.

The candidate subsequently ran in MAME using the original system firmware,
after correcting cartridge mapping through port 01h and ROM mirroring.

See:

- [Physical validation results](docs/CARTRIDGE_HARDWARE_EVIDENCE.md).
- [External cartridge dumping guide](docs/CART_DUMPER.md).
- [Development status](DEVELOPMENT_STATUS.md).
- [Genio 2000 firmware and hardware research](https://github.com/kresp0/vtech-genio2000).
- [MAME correction](https://github.com/kresp0/mame/commit/af6cb5ea).

Super Memoria backup is read-only and has been physically validated at both rates. Use `--mode sram --fs-report` (formerly `--mode supermemoria`). The operator must explicitly confirm the target on the PC; matching reads do not prove cartridge identity.

The UART generator (`tools/gen_cart_serial.py`) is GPL-3.0-or-later, and the
corresponding linked images are distributed under GPL-3.0-or-later.
