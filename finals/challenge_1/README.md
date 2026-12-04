# Challenge 1: Trojan on the Hackster

Submission for AHA Part 2, Challenge 1.

**Team:** The Bitstream Bandits  
**Members:** Bao Nguyen, Hans Yang

## Overview

For Part 2, we took the Trojans developed in Part 1 and tested them on the physical Hackster board. We successfully implemented the functionality and denial-of-service (DoS) Trojans.

The performance degradation Trojan was not included because its latch-based design introduced combinational loops that caused issues during FPGA place and route. Although it passed simulation in Part 1, it would need to be redesigned for reliable hardware operation.

## Building the bitstreams

We used the recovered netlist and generated Trojan RTL from Part 1 to build the bitstreams. The pin mapping was recovered from the original bitstream and saved in `bitstream/pins.pcf`.

We used Yosys for synthesis, nextpnr-ice40 for place and route, and icepack to generate the final bitstreams. Both designs met timing requirements and were verified through simulation before being programmed onto the Hackster board.

## MicroPython scripts

We used Gemini through NYU's Portkey gateway to generate the MicroPython scripts for testing both Trojans. Similar to our testbench generation process in Part 1, the generated scripts were checked and tested before being accepted. Both scripts passed on their first attempts.

The generation process is documented in `notebooks/trojans/micropython_exploit_gen.ipynb`, with the AI interactions and original hardware test and programming logs saved under `ai_logs/micropython_exploit/` in the main repository.

## Hardware testing

### Baseline

We first programmed the board with the original bitstream and ran the provided MicroPython test. SPI communication, encryption, decryption, and the BUSY signal all behaved as expected.

### Functionality Trojan

This Trojan inverts the next 32-bit SPI output when its trigger condition is met. It only affects one readback, after which the circuit returns to normal operation.

We tested normal inputs, a near-miss input, the trigger condition, and recovery. All four checks passed on the physical board.

### Denial-of-service Trojan

This Trojan keeps the BUSY signal and its corresponding LED high when triggered. The MicroPython script eventually times out while waiting for BUSY to clear.

We verified that the signal remained high after five seconds and that resetting the circuit restored normal operation. All seven checks passed, including a successful encryption after reset.

The hardware test results for the baseline and both Trojans are saved in `results/`.

## Video demonstration

The video in `video/` shows the physical Hackster board, programming of the bitstreams, and live testing of the baseline and both Trojans. Both Trojans behaved as expected on the physical board, confirming the simulation results from Part 1.
