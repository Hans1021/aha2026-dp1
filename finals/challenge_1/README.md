# Challenge 1: Trojan on the Hackster

**Team:** The Bitstream Bandits
**Members:** Bao Nguyen, Hans Yang

This directory is the Part 2, Challenge 1 submission: two hardware Trojans from the qualifying round, synthesized into iCE40 bitstreams for the Calico Hackster board and triggered on the physical device by MicroPython exploit scripts. The target is the recovered SPI cryptographic accelerator that runs on the board's Lattice iCE40 UltraPlus (UP5K, SG48 package); the board's AppMicro RP2040 drives it over SPI. The functionality-corruption and denial-of-service Trojans are included. The performance-degradation variant is omitted because its `always_latch` payload forms combinational loops that fail clean place-and-route on the iCE40 and would need a synchronous redesign to run reliably in hardware.

The submission artifacts sit beside this file: the bitstreams in `bitstream/`, the exploit scripts in `exploit/`, the build sources in `rtl/`, the recorded hardware output in `results/`, and the demonstration video in `video/`. Paths like these are relative to this folder; the few references to `notebooks/`, `ai_logs/`, `recovery/`, and `inputs/` point to the repository root.

## From qualifying simulation to hardware

The qualifying round verified each Trojan in simulation only. Putting one on the Hackster required three things the simulation did not. A bitstream had to be synthesized and placed for the real device, which meant recovering the FPGA package-pin assignment rather than working with signal names alone. The payload had to survive real place-and-route, which is what rules out the latch-based performance variant. And the exploit had to move from a self-checking SystemVerilog testbench to a MicroPython program that drives the board's SPI lines directly and observes the Trojan through the same pins the reference application uses.

## Building the bitstream

The bitstreams are built with the open-source iCE40 flow from OSS CAD Suite release 20261105, which supplies Yosys 0.70+336, nextpnr-ice40 0.11.1, and icepack. The commands below run from this folder (`finals/challenge_1`) on Linux with the suite's `bin/` directory on `PATH`, and need no hardware.

Each Trojan is built by a wrapper method that keeps the recovered datapath intact. The three build sources are vendored under this folder's `rtl/` so the submission rebuilds on its own. The recovered accelerator is a Yosys-generated structural netlist, `rtl/recovered_original.v`, whose module is named `recovered_original`. A small wrapper module named `recovered` instantiates that core unchanged and adds only the trigger-detection and payload logic: `rtl/attempt_007.sv` for denial of service and `rtl/attempt_009.sv` for functionality corruption. Synthesis reads the core together with one wrapper and elaborates `recovered` as the top module.

The package-pin constraints in `bitstream/pins.pcf` come from the reverse-engineering stage rather than from guesswork: the recovered core names each top-level port by its iCE40 package-pin number (preserved in `recovery/recovered_pins.v`), so the constraint file is a direct identity map from port to pin. The clock, reset, SPI, and control pins it fixes are 36 (SCK), 34 (RST_N), 32 (MOSI), 31 (MISO), 28 (NORM_CS_N), 27 (START), 25 (ENC_DEC), 38 (BUSY), and 23 (ICE_LED, the onboard-LED mirror of BUSY per the device documentation).

Build the denial-of-service bitstream:

```sh
yosys -p "read_verilog -sv rtl/recovered_original.v rtl/attempt_007.sv; synth_ice40 -device u -top recovered -json dos.json"
nextpnr-ice40 --up5k --package sg48 --freq 1 --seed 1 --json dos.json --pcf bitstream/pins.pcf --asc dos.asc
icepack dos.asc dos.bin
```

Build the functionality-corruption bitstream the same way, swapping in its wrapper:

```sh
yosys -p "read_verilog -sv rtl/recovered_original.v rtl/attempt_009.sv; synth_ice40 -device u -top recovered -json functionality.json"
nextpnr-ice40 --up5k --package sg48 --freq 1 --seed 1 --json functionality.json --pcf bitstream/pins.pcf --asc functionality.asc
icepack functionality.asc functionality.bin
```

Here `-device u` selects the UP5K and `--package sg48` its 48-pin QFN. The fixed `--seed 1` makes place-and-route deterministic, so the build is bit-for-bit reproducible: the commands above reproduce the committed `bitstream/dos.bin` (SHA-256 `a873a45e26653ab13268c49b9d99f9157b61165c60e5016b21b96dac2ada6e8f`) and `bitstream/functionality.bin` (SHA-256 `4cad8b8e3813d74d4c235507fbe29d7facbb8c6eb0928e13530f112857be04d0`) byte for byte.

These are synthesis and place-and-route results, not hardware measurements. nextpnr places SCK on a global clock and reports a maximum frequency around 35 MHz against the 1 MHz target set by `--freq 1`, which is the accelerator's documented maximum SCK rate, so timing passes with wide margin; each design uses roughly 28% of the UP5K logic cells. Before programming, the Trojan wrapper was simulated over the recovered structural model (`recovery/recovered_sim.v`) with the iCE40 primitive cell models in Icarus Verilog, reproducing the golden vectors and the specified trigger and one-bit near-miss behavior.

## How the MicroPython exploit works

The exploit scripts run on the board's AppMicro RP2040 under MicroPython. Each configures the RP2040 pins and a software SPI master exactly as the provided reference test does, then drives the accelerator and observes the Trojan. The RP2040 general-purpose pins map to the accelerator signals as follows.

| RP2040 GPIO | Signal | Role |
| ---: | --- | --- |
| 6 | SCK | SPI clock and the only system clock |
| 7 | RST_N | synchronous active-low reset |
| 8 | MOSI | host to device |
| 9 | MISO | device to host |
| 10 | NORM_CS_N | active-low chip select |
| 12 | START | begins one operation |
| 13 | ENC_DEC | 0 encrypts, 1 decrypts |
| 14 | BUSY | high while computing (the device status flag) |

The link is a `machine.SoftSPI` master in mode 0 (clock idle low, data sampled on the rising edge), most-significant-bit first, at 50 kHz. A 32-bit word is sent as four big-endian bytes inside a single chip-select-low frame. A word shifted in without starting an operation is echoed back on the next frame, so loading a word and then reading returns that same word; starting an operation instead, by asserting `START` for one clock and then issuing seven more, produces an encrypted or decrypted result. A synchronous reset is applied by holding `RST_N` low across one or more SCK pulses, which also returns either Trojan to its dormant state. Normal operation is confirmed by the golden vectors: encrypting `0x59C359C3` returns `0x9CD84392`, and decrypting `0x9CD84392` returns `0x59C359C3`.

### Denial of service (`exploit/dos_exploit.py`)

The denial-of-service Trojan watches MOSI and latches when a complete 32-bit frame equal to `0xBAADF00D` is shifted in. Once latched it forces both `BUSY` and `ICE_LED` (which drives the onboard LED) high and holds them there through any further traffic and even with the clock stopped, until a reset. The script sends `0xBAADF00D` in one frame and then reads `BUSY` directly: it is low while the Trojan is dormant, high immediately after the trigger, and still high after several more frames and a pause with no clock, which shows the latch is held independently of the core. A host that starts an operation and waits for `BUSY` to clear therefore never sees completion, which is the denial of service, until the script pulses `RST_N` low, after which `BUSY` returns low and a normal encryption of `0x59C359C3` again returns `0x9CD84392`. The one-bit-off near miss `0xBAADF00C` does not latch `BUSY`. The script holds the latched state for about five seconds so the lit LED is easy to capture on video, and prints `DOS EXPLOIT PASS` once every step matches.

### Functionality corruption (`exploit/functionality_exploit.py`)

The functionality Trojan arms when a complete 32-bit frame equal to `0xA6F03C59` is shifted in, then corrupts exactly the next frame by inverting all 32 of its MISO bits, and disarms. Because a loaded word is otherwise echoed back unchanged, the frame after the trigger reads back the inverted echo of the trigger word itself, `~0xA6F03C59`, which is `0x590FC3A6`. The script first confirms a normal echo by loading `0x12345678` and reading it back unchanged, then sends the trigger, reads the inverted `0x590FC3A6`, and reads once more to confirm the following frame is normal again, demonstrating the one-shot payload. The one-bit-off near miss `0xA6F03C58` arms nothing. The script prints `FUNCTIONALITY EXPLOIT PASS` once all four checks match.

## Trojan design and stealth

Both Trojans are built to stay hidden during ordinary use. Each wraps the unchanged recovered datapath and adds only a small block of trigger-detection and payload logic, so the cryptographic behavior is untouched and no additional block RAM is needed. The LUT overhead is about one percent or less, though the trigger and latch add 38 to 39 flip-flops, roughly half again the clean core's 71, which is still a negligible share of the device's logic cells. Each fires only on one specific 32-bit word, and a one-bit-off word leaves the device behaving normally, so routine traffic never activates either payload. The per-variant resource comparison against the clean core is recorded in `results/synthesis/report.md`.

The two variants trade stealth for disruption. By the usual measure of a hardware Trojan, which is how hard it is to notice, the functionality-corruption Trojan is the stronger: it leaves no persistent external signal, corrupts a single readback and then disarms, and changes only the externally observed MISO word while the internal cryptographic state stays correct, so a victim sees one wrong value and nothing more. The denial-of-service Trojan is the more disruptive but the more conspicuous: it latches `BUSY` and `ICE_LED`, lighting the onboard LED and stalling anything that waits on `BUSY`, yet that same persistent signal makes it easy to detect once it has fired, and a reset clears it.

## Running the exploit on the board

The Hackster carries the iCE40 FPGA and two RP2040 microcontrollers: a Programmer that writes the FPGA's configuration flash, and the AppMicro that runs the MicroPython exploit. A bitstream is written over the Programmer's serial port with the board vendor's tool, and the exploit is run over the AppMicro's serial port.

Obtain the programming tool and the host dependencies. On Linux the user account also needs to be in the `dialout` group for serial access:

```sh
git clone https://github.com/kiwih/hackster-programmer.git
python3 -m pip install pyserial mpremote
```

The two RP2040s enumerate as separate USB serial devices: the Programmer identifies as `UNSW_CSE_Hackster` (USB id `2e8a:000a`) and the AppMicro as a MicroPython board (`2e8a:0005`). The stable `/dev/serial/by-id/` names tell them apart regardless of enumeration order: listing that directory shows both, with the `UNSW_CSE_Hackster` entry naming the Programmer and the `MicroPython` entry the AppMicro. With a shell variable `PROG` set to the Programmer port and `APP` to the AppMicro port, flash a Trojan bitstream and run its exploit:

```sh
python3 hackster-programmer/hackster-fpga-program.py w finals/challenge_1/bitstream/dos.bin "$PROG"
python3 -m mpremote connect "$APP" run finals/challenge_1/exploit/dos_exploit.py
```

The programmer erases, writes, verifies, and starts the FPGA; the exploit then prints its per-step observations ending in `DOS EXPLOIT PASS`. Substitute `functionality.bin` and `exploit/functionality_exploit.py` to demonstrate the other Trojan. Either script can also be opened and run from Thonny connected to the AppMicro. The same Python commands apply on macOS and Windows; only the serial device names differ, for example `/dev/cu.usbmodem*` on macOS or `COMn` on Windows, and no `dialout` membership is needed there.

## Hardware results

The recorded output of each run is in `results/`. `results/baseline_hw.log` captures the provided reference test passing on the original board bitstream (`inputs/ice40_bitstream.bin`), confirming normal SPI echo, encryption, decryption, and `BUSY` behavior. `results/dos_normal_hw.log` and `results/functionality_normal_hw.log` are that same reference test run on each Trojan bitstream, showing that both preserve the golden vectors (`0x59C359C3` encrypts to `0x9CD84392` and back) while dormant. `results/dos_hw.log` and `results/functionality_hw.log` are the two exploit runs on the programmed board, ending in `DOS EXPLOIT PASS` and `FUNCTIONALITY EXPLOIT PASS`. These logs are observations from the physical hardware.

## AI-generated exploit provenance

The MicroPython exploits were generated with Gemini 3.1 Pro (`@vertexai/gemini-3.1-pro-preview`) through NYU's Portkey gateway, mirroring the qualifier's testbench-generation workflow. The model wrote each script from a behavior specification and the board pin map, and a script was accepted only after it was flashed onto the board and printed its pass line. The generation notebook is `notebooks/trojans/micropython_exploit_gen.ipynb`, and every attempt's prompt, model response, and hardware run log is preserved under `ai_logs/micropython_exploit/`. Both exploits were accepted on their first attempt.

## Video

`video/` holds the demonstration recording of the exploit running on the physical Hackster.
