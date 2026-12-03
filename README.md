# VTech Genio 2000 ROM Dumper

Read the internal firmware, external ROM cartridges and Super Memoria
(SRAM) cartridges of the Spanish **VTech Genio 2000** using original
hardware and a modified cartridge equipped with an AT28C256 EEPROM.

All dumping operations are read-only.

## Download

**[Download the latest release](https://github.com/kresp0/vtech-genio2000-rom-dumper/releases/latest)**

| Dumper | Supported memory | EEPROM image |
|---|---|---|
| Cartridge Dumper | External ROM and Super Memoria SRAM | [Download](https://github.com/kresp0/vtech-genio2000-rom-dumper/releases/latest/download/cart_dump_AT28C256_32K.bin) |
| Internal Firmware Dumper | Internal system ROM | [Download](https://github.com/kresp0/vtech-genio2000-rom-dumper/releases/latest/download/bank_dump_AT28C256_32K.bin) |

Both images can be programmed directly into an AT28C256 EEPROM.

## Screenshots

![MAME screenshots](screens_mame.png)

*MAME screenshots of the internal ROM diagnostic and firmware dumper.*

## Hardware

You will need:

- A Spanish VTech Genio 2000.
- A modified cartridge with an AT28C256 EEPROM.
- An EEPROM programmer.
- A USB-to-UART adapter (tested with CP2102).
- A computer running Linux.

![Modified cartridge, component side](hardware/photos/modified_cartridge_component_side_annotated.jpg)

![Modified cartridge, copper side](hardware/photos/modified_cartridge_copper_side_annotated.jpg)

The modification was developed using the "Inglés para principiantes"
cartridge (PCB 701243C). Other cartridges may require different changes.

The internal firmware dumper uses printer-port DATA0 and GND.
The external cartridge dumper requires bidirectional DATA0/BUSY wiring.

See the [hardware modification and wiring guide](hardware/README.md)
before connecting anything.

## Getting started

Install the host software dependencies and clone this repository:

    sudo apt install python3 python3-serial
    git clone https://github.com/kresp0/vtech-genio2000-rom-dumper.git
    cd vtech-genio2000-rom-dumper

### 1. Dump external cartridges

The cartridge dumper relocates itself into the Genio's internal RAM.
Its boot cartridge can then be replaced with the target cartridge
without restarting the software.

It performs two independent reads, checks their equality and saves
the resulting image on the computer.

Supported features:

- External ROM cartridge dumping.
- 32 KiB Super Memoria SRAM backup.
- Automatic candidate cartridge type detection.
- Bank alias detection and candidate ROM reconstruction.
- Optional read-only SRAM filesystem inspection.
- CRC-16, CRC-32 and SHA-256 verification.
- 76800 baud operation and 9600 baud fallback.
- Repeated dumping sessions without rebooting.

Program `cart_dump_AT28C256_32K.bin` into the EEPROM and verify
the programmer readback.

Insert the dumper cartridge and connect the serial adapter with
the Genio switched off. Switch it on and run one of these commands.

**ROM cartridge:**

    python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode rom

**Super Memoria (SRAM):**

    python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode sram --fs-report

**Automatic candidate type detection:**

    python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode auto

Follow the instructions on the computer and the Genio LCD.
Enter a name for the target cartridge when requested.

#### Cartridge replacement

Only replace a cartridge when the LCD indicates the waiting state
and the CAPS LOCK LED is blinking slowly.

The heartbeat must continue after removing and inserting the cartridge.

| CAPS LOCK LED | Meaning |
|---|---|
| Slow blinking | Waiting for cartridge replacement |
| Steady on | Target confirmed, reading or verified |
| Double flash followed by a pause | Error |

If the machine freezes, switch it off, reinsert the dumper while
powered off and restart the procedure.

**Never remove a cartridge during acquisition.**

If the target cartridge is already inserted, it can remain in place
for another dumping session.

#### Serial speed

The default speed is 76800 baud.

While waiting, press `7` on the Genio for 76800 baud or `9` for
9600 baud.

To request the slower rate from the computer:

    python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --baud 9600 --mode rom

Press `OFF` to switch off the Genio.

See the [complete cartridge dumping guide](docs/CART_DUMPER.md).

### 2. Dump the internal firmware

The internal firmware dumper reads the eight accessible 16 KiB
system ROM banks, producing a 128 KiB candidate firmware image.

Program `bank_dump_AT28C256_32K.bin` into the EEPROM.

The internal dumper uses a unidirectional serial connection
through printer-port DATA0. Leave the serial adapter TXD
disconnected.

Perform two independent dumping sessions and verify the resulting
data using the host tools.

See the [step-by-step internal firmware dumping guide](docs/DUMPING_GUIDE.md)
for the complete acquisition and verification procedure.

## Hardware validation

Both dumpers have been tested on an original Spanish Genio 2000.

| Operation | Hardware validation |
|---|---|
| Internal firmware | 128 KiB accessible ROM |
| External ROM cartridge | Trivial Català, 64 KiB, independently verified against the physical EPROM |
| Super Memoria | Complete 32 KiB read-only backup |
| 76800 baud | Validated |
| 9600 baud | Validated with Super Memoria |
| Automated regression tests | 181 passed in v2.0.1 |

Super Memoria was independently backed up at both serial speeds.
Both images matched the original backup byte for byte, including
the VTech filesystem checksum.

The Trivial Català cartridge ROM was independently verified against
a direct read of its original STMicroelectronics M27C512 EPROM using
an XGecu TL866II+ programmer. All 65,536 bytes matched exactly.
Both images also run in MAME using corrected cartridge mapping.

See the [internal firmware evidence](docs/HARDWARE_EVIDENCE.md) and
[external cartridge evidence](docs/CARTRIDGE_HARDWARE_EVIDENCE.md).

## Safety and limitations

**Powered cartridge replacement is not guaranteed to be electrically
safe. It can cause freezes, hardware damage or corruption of
battery-backed SRAM. Proceed at your own risk.**

- Only the Spanish Genio 2000 has been tested.
- Two matching reads establish repeatability, not the physical
  capacity of a memory chip.
- Automatic cartridge detection is not definitive.
- No cartridge writing, formatting, repair or restore is implemented.
- Dumps are stored locally under `dumps/` and excluded from Git.

This repository does not distribute VTech firmware, commercial
cartridge ROMs or private memory contents.

## Development

Precompiled EEPROM images are available from the
[latest release](https://github.com/kresp0/vtech-genio2000-rom-dumper/releases/latest).
Building from source is not required for normal use.

To compile and test locally:

    sudo apt install sdcc python3-pytest
    ./build.sh all
    python3 -m pytest -q -p no:cacheprovider tests

The recorded builds use SDCC 4.5.0.

Additional diagnostic programs, raw 8 KiB images, checksums and
validation tools remain available in the repository.

- [Build instructions](docs/BUILD.md)
- [Technical documentation](docs/PROGRAMS.md)
- [Communication protocol](docs/PROTOCOL.md)
- [Automated tests](docs/TESTING.md)
- [Development status](DEVELOPMENT_STATUS.md)

## Licensing

- Original code: [0BSD](LICENSE).
- Documentation, photographs and diagrams: [CC0 1.0](LICENSE-CC0).
- Linked cartridge binaries containing GPL code: GPL v3,
  including GPL-3.0-or-later components.

See the [license audit](docs/LICENSE_AUDIT.md) and
[third-party components](third_party/README.md) for details.

## Credits and related projects

- [VGLDK](https://github.com/hotkeymuc/vgldk), by Bernhard
  "HotKey" Slawik.
- [Genio 2000 hardware and firmware research](https://github.com/kresp0/vtech-genio2000).
- [MAME](https://github.com/mamedev/mame).
- [VTech Genius LEADER / PreComputer hacking](https://hackaday.io/project/166921-v-tech-genius-leader-precomputer-hacking).

This is an independent preservation and research project.
It is not affiliated with, endorsed by or sponsored by VTech.
