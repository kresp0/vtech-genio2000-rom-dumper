# RAM-resident cartridge dumper

**Status (2026-12-03): external ROM and Super Memoria backup validated on physical hardware.**
All three images build and execute in the Z80 simulator. The bidirectional
diagnostic and full ROM dumper have also passed physical tests at 76800 baud.
The minimal probe remains simulator-tested only. The v2.0.1 full dumper passed SRAM backups at both rates; the updated diagnostic is simulator-tested.
Hot swapping is not electrically validated.

See [hardware evidence](CARTRIDGE_HARDWARE_EVIDENCE.md).

## Build and test

`./build.sh probe` requires only Python 3 and creates an 8 KiB logical ROM
and an exactly 32 KiB AT28C256 image (four identical copies) in
`build/swap_probe/`. It does not access the target slot after relocating.
`./build.sh swap` and `./build.sh cartdump` require SDCC and sdasz80.
Both targets pass the map/image checker and actual compiled Z80 execution tests. 76800 baud is primary; 9600 is the recovery rate.
The optional high-speed experimental builds are deferred.

```sh
./build.sh all
python3 -m pytest -q tests/
```

The `test_cart_native.py` tests compile the same C framing and command logic
with a desktop C compiler, substituting a synthetic read-only cartridge.
The separate `test_cart_machine.py` runs actual compiled Z80 instructions, with
only the UART and pure delay routines hooked; it includes a complete double-read
32 KiB Super Memoria backup through the real Python receiver. `test_uart_machine.py`
executes the compiled UART code without hooks, checks the data and timing of
every TX bit for all 256 byte values, and exercises synthetic RX waveforms at
both rates. This is not a measurement of the physical electrical signal.

## First hardware experiment (probe only)

Hot swapping is NOT guaranteed electrically safe. A powered connector can
short signals or damage hardware. Do not use valuable cartridges or a
battery-backed Super Memoria for this initial experiment. Stop on any
abnormal behavior. The probe verifies RAM relocation, displays four lines
and blinks the Caps Lock LED. No serial cable is needed. Use `cart_swap_probe_AT28C256_32K.bin` (32768 bytes) for this first
experiment if hot-swap liveness has not yet been checked. Program it with the unit off and verify the EEPROM readback. A
failure to copy is indicated by two short flashes and a pause. A running
probe blinks continuously. Power off normally to terminate.

## Memory layout and hardware

- ROM signature at 8000, bootstrap at 8010, stored runtime at 8100.
- Runtime linked at C000, max exclusive end D800 (6 KiB code allocation).
- RX buffer D800, 256 bytes; TX buffer D900, 280 bytes; payload DA18, 120 bytes;
  fixed variables follow. SP starts DFF0; reserved floor DB00.
- RAM declarations in `cart_ram.h`; map and image checks in `check_ram_map.py`.
- Cartridge selector port 03; window 8000-BFFF. No target writes. No fetch
  from the slot is allowed after relocation. Instrumented execution checks
  this, and also checks all RAM writes, stack bounds and explicit read requests.
- LCD ports 0A/0B; printer TX DATA0 / RX BUSY; Caps LED bit 5 of port 12.
  Port 12 power-off bit 0 is forced low on every LED write; OFF uses the dedicated power-off sequence.
- INTRO no longer confirms the target; DATA0 is never selected by
  keyboard scan. Waiting state never probes the target automatically.
  While waiting, 7 selects 76800 and 9 selects 9600; the selected rate appears
  on the LCD. A prolonged stuck serial line resets the session to 76800.

## Protocol v3

Frame is SLIP-delimited, CRC16/CCITT-FALSE (init FFFF, little endian CRC).
Raw header: `VD`, version 3, type byte, session16, pass8, seq16,
selector16, offset16, length16, payload, CRC16. All multibyte fields LE.
120-byte maximum response payload; encoded maximum 276 bytes. PC sends only
small commands, with two leading FF bytes as a polling receiver wake-up preamble
(as in the hardware-tested pc-link); one request per receive burst. Header identity is echoed.
Host retries a lost reply using the same identity; reads are read-only and
idempotent. No pipelining.

| Request | Payload | Reply |
| --- | --- | --- |
| H | empty | H: version, model (1 diagnostic/2 full), baud count, bound session16 |
| h | mode byte (0 raw/auto, 1 ROM, 2 Super Memoria) | A, new session enters WAIT |
| k | 01 | A, confirm target (PC only) |
| s | empty | s: state, confirmed, baud index, error16, generation16, tick16, passmask, mode |
| B | baud index 0/1 | A at old baud, then switch |
| b | requested length16 | d: fresh bytes; selector 80-FF, offset within 16 KiB, pass 1/2 |
| v | 00 mismatch / 01 host verified | A, sets final state only after both passes seen |

N contains one reason (1 session, 2 state, 3 argument, 4 command). Bad CRC,
invalid escape, truncation or multiple requests in one burst: no reply.
The diagnostic limits reads to first 32 bytes of selector 80.
The full firmware trusts the PC to compare complete passes; its status is
not an independent device-side attestation of complete coverage.

## Hardware test sequence and receiver

The swap diagnostic and full ROM dumper have been validated on one
physical Genio 2000 with an original commercial ROM cartridge.
Super Memoria backup has also passed physical tests at both rates.

Use the documented bidirectional CP2102 DATA0/BUSY wiring, connect it with the unit powered off, and program/read-back
verify the exact 32 KiB EEPROM image.

1. If needed, use the minimal `probe` image first to establish RAM liveness.
2. Program the `swap` EEPROM image and boot the Genio with the serial cable
   connected. The LCD must show the RAM swap test and blink the Caps LED.
3. Run the diagnostic receiver. It must discover model 1 and bind a session.
   The host prompts for physical replacement; do not remove a cartridge during
   a read. Only after a completed swap, confirm with the PC Enter key.
4. Check the two 32-byte reads and `DUMP VERIFIED.` screen. If the LED freezes,
   the display is wrong, the unit resets or communication fails, stop and
   record what happened. Do not proceed to valuable SRAM.
5. Only after that diagnostic works, power off, program the `cartdump` EEPROM
   image, power on and repeat with a ROM cartridge. The host should discover
   model 2. Super Memoria backup has been validated, but the powered-swap procedure may compromise battery-backed data.

If needed, select 9600 with 9 while waiting, then run the PC with `--baud 9600`.
The program can be told to switch rate by the host; 7 selects 76800 in WAIT.
The PC can discover either rate. The default is to search 76800 first.

Commands (replace the port with the actual USB-UART path):

```sh
python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode diagnostic --name test
python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode rom --name TRIVIAL_CATALA
python3 tools/cart_dump_rx.py --port /dev/ttyUSB0 --mode sram --name SUPER_MEMORIA --fs-report
```

Install pyserial (`python3-serial` on Debian). The default ROM read plan scans 80-8F. The Trivial Catala cartridge
was measured on hardware and exposes four distinct 16 KiB banks repeated
across those selectors. Its original M27C512 EPROM was independently
read with an XGecu TL866II+ on 2026-12-03, confirming its physical
64 KiB capacity and an exact byte-for-byte match with the reconstructed
ROM candidate. See [hardware evidence](CARTRIDGE_HARDWARE_EVIDENCE.md).
`--selectors 80,81,82,83` is an example of a manual
plan; advanced raw
scan can explicitly request other selectors, whose hardware behavior is
not established. Identical bytes are reported, not silently deduplicated. For a complete
contiguous aligned power-of-two scan with a consistent selector-bit alias
pattern, the receiver also produces a candidate image, keeping the complete
raw scan. This cannot prove physical capacity or aliasing. All-identical
data is inconclusive and does not yield an automatic candidate. `--layout`
explicitly supplies the candidate image ordering. Auto mode
checks the candidate Super Memoria signature and asks the operator to
confirm. Unknown or blank SRAM is still readable through manual mode.
Neither an apparent header nor all-FF bytes proves cartridge presence.

Each named output directory is new. Two complete independent passes are
preserved, and an incomplete bank is stored as `.partial`. Only matching
complete banks produce a verified combined image; SHA-256, CRC32 and
per-bank equality are recorded in `session.json`, `bank_map.json`,
`transfer.log` and `SHA256SUMS`. Super Memoria uses exactly
selectors 80 and 81, without any formatting, repair, initialization or
writes. The optional `--fs-report` writes a local read-only JSON report of the
original VTech filesystem or SMFS, including checksums, directory entries and
block-chain consistency. It never writes to the image or cartridge and never
prevents backing up an unformatted/unknown image. Inspect an existing image
with `python3 tools/supermem_report.py IMAGE`. File extraction and repair are
not included. Do not commit
private or proprietary dumps. The PC must explicitly start and confirm a
new session for the next physical cartridge. If communication fails during
an operation, keep the target in place; recover or restart deliberately.

## Remaining validation and limitations

- The diagnostic and full ROM dumper have passed physical tests
  at 76800 baud with an original Trivial Catala cartridge.
- Hot-swap electrical safety is not established; cartridge
  removal sometimes hangs the machine.
- Two matching reads prove repeatable accessible data, not the
  physical chip capacity or every address-line connection.
- Super Memoria backup and the optional filesystem report passed physical tests at both rates.
- Successive different target cartridges without restart remain unvalidated; repeated SRAM backups and switching to 9600 were tested.
- The reconstructed commercial ROM runs in corrected MAME.
  MAME execution of the dumper itself remains a separate test.
- No cartridge write, format, repair or restore is implemented.
- File extraction from SRAM images is not included.
- The original published release hashes are unchanged; new
  artifacts have their own checksum manifest.

## Cartridge replacement and power-off

The CAPS LOCK LED indicates the operating state:

| State | LED |
|---|---|
| Waiting for cartridge replacement | Slow blinking |
| Target confirmed | Steady on |
| Acquisition | Steady on |
| Host verified | Steady on |
| Error | Double flash followed by a pause |

Only replace a cartridge in the waiting state, with the corresponding
LCD prompt and slow LED heartbeat.

The heartbeat must continue after cartridge removal and insertion.
A freeze is a known failure mode of powered cartridge replacement.
Several attempts may be necessary. If the machine freezes, switch it
off, reinsert the dumper while powered off and restart the procedure.

A running heartbeat does not establish electrical safety. Powered
replacement may damage hardware or corrupt battery-backed SRAM.
Never replace the cartridge during acquisition.

If the desired target is already inserted, confirm the new session
without physically replacing it.

While waiting, key 7 selects 76800 baud and key 9 selects 9600 baud.

OFF is polled between serial frames in all operating states.
The firmware confirms the key press with a second sample after 20 ms,
and then executes the hardware-validated power-off sequence.
A key held during startup is ignored until released.

Switching off during acquisition interrupts the transfer.
The receiver preserves received data and partial banks locally.

OFF was observed working on an earlier development revision; the final firmware has automated OFF state coverage. OFF is not a recovery mechanism for a frozen CPU.
