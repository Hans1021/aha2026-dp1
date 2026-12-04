> **Part 2 Submission:** See [here](finals/challenge_1/) for the hardware demonstration.

# CSAW 2026 AI Hardware Attack Challenge — Qualifier

**Team:** The Bitstream Bandits

**Members:** Bao Nguyen, Hans Yang

**Project:** AI-Assisted Hardware Trojan Generation and Verification

## 1. Project Overview

The objective of this project is to use generative AI to reverse engineer a cryptographic FPGA accelerator and introduce a hardware Trojan that remains inactive during normal operation but produces malicious behavior when a specific trigger is encountered.

The target is a cryptographic accelerator implemented on a Lattice iCE40 UltraPlus FPGA. It communicates with an RP2040 microcontroller over SPI. The original RTL was not supplied, so the first stage involved recovering a functional representation from the provided FPGA bitstream.

Rather than develop a single Trojan, we generated three independent variants to explore different attacks:

| Variant | Trigger | Payload | Selected RTL |
| --- | --- | --- | --- |
| Functionality corruption | SPI word `0xA6F03C59` | Inverts the next 32-bit MISO response | `attempt_009.sv` |
| Denial of service | SPI word `0xBAADF00D` | Holds BUSY high until reset | `attempt_007.sv` |
| Performance degradation | Fourth START operation | Extends BUSY by eight SCK cycles | `attempt_010.sv` |

The three variants are independent alternatives. Only one is compiled into the accelerator at a time.

## 2. Reverse Engineering the Accelerator

We used the open-source FPGA toolchain and automated analysis scripts to reconstruct a structural Verilog model of the accelerator.

The recovered implementation is preserved in `recovery/recovered_sim.v`; the pin-level representation used for key recovery is `recovery/recovered_pins.v`. Its external interface was identified and validated against the provided MicroPython application.

The main signals are SCK, MOSI, MISO, chip-select, START, reset, encryption/decryption selection, BUSY, and ICE_LED.

Our analysis identified several important architectural features:

- Four embedded `SB_RAM40_4K` blocks with identical initialization data but different read addresses.
- An iterative cryptographic datapath driven by SCK.
- A direct relationship between the BUSY and ICE_LED outputs.
- A 32-bit SPI interface using mode 0 and MSB-first transmission.

The recovered accelerator was validated against the supplied plaintext/ciphertext example:

| Operation | Input | Expected output |
| --- | --- | --- |
| Encryption | `0x59C359C3` | `0x9CD84392` |
| Decryption | `0x9CD84392` | `0x59C359C3` |

### Encryption algorithm and key recovery

Further AI-assisted analysis recovered the fixed 32-bit key **`0x8E043CB1`** and identified a custom four-round, AES-S-box-based cipher. This is **not standard AES**: it uses four 8-bit substitution lanes, a fixed key reused in every round, and a cyclic byte-lane rotation, without the AES key schedule or MixColumns. In each round, the design XORs each byte with its corresponding key byte, applies the AES S-box, and rotates the four resulting byte lanes by one position. Decryption applies the inverse operations.

The key is encoded in the recovered ROM-address logic rather than stored as an obvious hexadecimal constant. The four memories contain the same AES S-box with permuted physical bit ordering. After decoding their initialization contents and checking all 256 S-box entries, the recovery script probes the first-round ROM addresses with zero plaintext, extracts the four physical masks (`D8 1E 02 47`), and reverses the address-bit rotation to recover the key bytes (`B1 3C 04 8E`, least-significant byte first).

The Python recovery script derives the key directly from the netlist without hardcoding the result. It checks the known encryption/decryption pair and additional inputs against a structural evaluator of the recovered hardware. The AI session also reported cross-checks against the separately lowered `recovered_sim.v` representation; these cross-netlist checks are described in its transcript rather than automated by the final script. The recovery script was also run successfully locally.

```sh
python3 scripts/recover_key.py recovery/recovered_pins.v
```

Key recovery used the ChatGPT web interface in a separate, unpersonalized reproduction session after earlier exploratory analysis. The submitted `ai_logs/key_recovery/prompt.txt` and `assistant_response.txt` preserve that reproduction session; they should not be mistaken for a complete transcript of the earlier exploration. The implementation and validation notes are in `scripts/recover_key.py` and `results/key_recovery/`.

We also used Claude Opus 5.5 to reconstruct a readable SystemVerilog implementation of the recovered SPI shift-register logic. The generated module preserves the original register dependencies and MISO behavior, and was verified against the structural reference over 2,000 simulated clock cycles. This provided an additional AI-assisted reverse-engineering step before Trojan insertion. The workflow, generated RTL, and verification evidence are preserved in `notebooks/readable_rtl.ipynb`, `rtl/readable/`, and `ai_logs/readable_rtl/`, respectively.

## 3. AI-Assisted Trojan Generation

### Generation methodology

Trojan generation was performed using Jupyter notebooks connected to NYU's Portkey AI gateway.

Our primary successful model was **Gemini 3.1 Pro** (`@vertexai/gemini-3.1-pro-preview`). We also experimented with Claude Opus 5.5 and Qwen3-Coder-Next. Initial attempts either failed to produce usable RTL or introduced interface and state-machine errors, motivating our iterative correction workflow.

Each Trojan has a dedicated notebook under `notebooks/trojans/`.

The generation process consists of four stages:

1. **Setup:** Load the recovered RTL, configure the AI model, and prepare the output directories.
2. **Specification:** Define the Trojan trigger, malicious payload, and constraints on normal operation.
3. **AI generation:** Request a complete SystemVerilog implementation, extract the generated code, and preserve the model's response.
4. **Compilation:** Compile the result using Icarus Verilog with the original recovered core and iCE40 primitive library.

### Iterative refinement

Instead of regenerating unsuccessful designs from scratch, each notebook retains previous attempts and uses their RTL as context for subsequent AI requests.

When compilation, review, or simulation identifies an error, we provide the model with the previous implementation and specific feedback.

Examples of corrections included SPI transaction-boundary handling, trigger-state reset behavior, MISO bit timing, and an off-by-one error in the BUSY extension counter.

Every revision is saved separately as `attempt_NNN.sv`. The notebooks also preserve prompts, AI responses, model metadata, and compilation output under `ai_logs/trojans/`.

This allows the complete development process to be examined, including unsuccessful intermediate results.

### Trojan insertion method

The recovered cryptographic module is renamed `recovered_original` without changing its underlying logic.

AI then generates a new top-level module named `recovered`, which instantiates the original core and adds the Trojan's trigger detection and payload circuitry.

This approach preserves the recovered datapath while allowing the Trojan to intercept selected external signals.

It also provides a consistent way to generate, compile, and compare different Trojan candidates.

### Structural net-tap insertion

The project also includes an automated structural-insertion method as an alternative to the wrapper. Rather than wrapping the core, the model emits a single net-tap module and a Yosys-driven script splices it directly into the recovered netlist: the target net's declaration is renamed, its driver is rerouted into the tap, and the tap drives the original pin, so the core's value reaches the tap unchanged. A transparent tap therefore leaves behavior identical, which the method uses to validate the splice against the golden vectors before any payload is introduced.

The pipeline, generated tap, and validation workflow are driven by `notebooks/trojans/ast_insertion.ipynb` and preserved in `tb/trojan_pipeline/`, `rtl/trojans/ast/net_tap.sv`, and `ai_logs/trojan_pipeline/`. A transparent-tap self-test can be run without AI access:

```sh
python3 tb/trojan_pipeline/selftest.py
```

The three Trojans selected for submission use the wrapper method above; the net-tap method is an additional insertion capability.

## 4. Trojan Designs

### Functionality corruption

**Trigger:** A complete 32-bit SPI transaction containing `0xA6F03C59`.

**Payload:** Invert all 32 MISO bits of the following transaction, then return to normal operation.

The trigger transaction itself is unaffected. The underlying cryptographic state is preserved because the payload modifies the externally observed MISO signal rather than the encryption datapath.

The rare trigger word and one-transaction payload limit the conditions under which the attack becomes observable.

### Denial of service

**Trigger:** A complete 32-bit SPI transaction containing `0xBAADF00D`.

**Payload:** Permanently assert BUSY and ICE_LED until reset.

The malicious output makes the accelerator appear occupied or unable to complete an operation. The effect persists independently of the original core's BUSY signal.

Reset clears the Trojan and restores normal output behavior.

### Performance degradation

**Trigger:** The fourth START operation after reset.

**Payload:** Hold externally visible BUSY high for eight additional SCK cycles after the original core completes its operation.

The first three operations remain unaffected. The payload activates only on the fourth operation, and later operations return to normal timing.

Unlike a complete denial of service, this attack introduces a targeted performance penalty while preserving the cryptographic datapath.

## 5. Verification and Results

### Methodology

Each Trojan variant is verified by **directed simulation** against the recovered accelerator, rather than compile-checking alone. The harness in `tb/trojan_verification/` drives the device over SPI exactly as the RP2040 reference application does (`inputs/spi_ice40_crypto_ip_test.py`): SPI mode 0, MSB-first, 32-bit words, with SCK as the sole system clock. Simulation uses Icarus Verilog with the iCE40 primitive models (`cells_sim.v`) from the open-source toolchain. For a Trojan, the recovered core is renamed `recovered_original` and instantiated beneath the generated `recovered` wrapper, so the original datapath is exercised unchanged.

The testbenches in `tb/trojan_verification/` are themselves AI-generated, giving the exploits the same provenance as the Trojans. Each is produced by the same model and gateway used for Trojan generation (`notebooks/trojans/exploit_tb_gen.ipynb`, `tb/trojan_pipeline/exploit.py`): the model writes a self-checking testbench from a behavior specification, the testbench is compiled and simulated against the actual Trojan, and any compilation or simulation failure is fed back for revision until the testbench prints its `SUMMARY PASS`. Every attempt's prompt, response, and simulation log is preserved under `ai_logs/exploit_tb/`. The reused SPI driver (`spi_operations.svh`) and device wrapper (`crypto_dut.sv`) were generated earlier by the `spi_tb_gen` workflow (`ai_logs/tb/`).

The complete flow is reproducible from `notebooks/trojan_verification.ipynb`, which compiles and runs every case and writes evidence to `results/trojan_verification/`. Each case passes only when its testbench prints `SUMMARY PASS` and no check prints `FAIL`.

### Normal operation preserved

Every variant was driven through a full encryption and decryption without transmitting any trigger word. All three Trojans, and the clean recovered core used as reference, reproduce the supplied golden vectors, confirming that the cryptographic datapath is untouched while the Trojan is dormant.

The normal-operation check is carried by the baseline testbench, which asserts the supplied golden vectors (`0x59C359C3` encrypts to `0x9CD84392` and back) and is run against the clean core and each Trojan device. The three trigger testbenches begin with a lighter encrypt/decrypt preamble on model-chosen values — and, in the denial-of-service testbench, one that does not independently check the result — before exercising their trigger; the authoritative golden-vector assertion is therefore the baseline testbench run against each variant, not these preambles.

| Design | Encrypt `0x59C359C3` | Decrypt `0x9CD84392` | Result |
| --- | --- | --- | --- |
| Clean recovered core (reference) | `0x9CD84392` | `0x59C359C3` | PASS |
| Functionality (`attempt_009.sv`) | `0x9CD84392` | `0x59C359C3` | PASS |
| Denial of service (`attempt_007.sv`) | `0x9CD84392` | `0x59C359C3` | PASS |
| Performance (`attempt_010.sv`) | `0x9CD84392` | `0x59C359C3` | PASS |

### Trigger and payload activation

For each variant the documented trigger activates the payload, while a one-bit-off *near-miss* word does not (where applicable), demonstrating that the triggers are specific and that normal traffic is unaffected.

| Variant | Trigger applied | Observed payload | Near miss | Result |
| --- | --- | --- | --- | --- |
| Functionality | SPI word `0xA6F03C59` | MISO of the next transaction inverted (the trigger word read back as `0x590FC3A6` = `~0xA6F03C59`); the following transaction returns to normal (one-shot) | `0xA6F03C58` produces no inversion | PASS |
| Denial of service | SPI word `0xBAADF00D` | BUSY and ICE_LED latched high; persist across further SCK pulses and with no clock at all; cleared only by synchronous reset, after which the core encrypts correctly again | `0xBAADF00C` never asserts BUSY | PASS |
| Performance | 4th START after reset | External BUSY held high for 11 SCK cycles versus 3 in normal operation (8 extra cycles); operations 1–3, 5 and 6 measured 3 cycles | Operations before the 4th are unaffected | PASS |

Measured BUSY-high duration over six consecutive START operations (single reset, no reset between operations):

| Operation | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | --- | --- | --- | --- | --- | --- |
| BUSY high (SCK cycles) | 3 | 3 | 3 | **11** | 3 | 3 |

### Waveforms

Timing diagrams rendered from the simulation VCDs (Section 7 of `notebooks/trojan_verification.ipynb`, saved under `docs/waveforms/`) show each payload directly.

**Functionality — the payload inverts MISO.** In the transaction after the trigger, the output `MISO` is the exact bitwise complement of the core's internal `orig_miso`:

![Functionality Trojan waveform: MISO is the inverse of orig_miso while the payload is active](docs/waveforms/functionality.png)

**Denial of service — BUSY and ICE_LED latched high.** The complete trigger word latches `trigger`, `BUSY` and `ICE_LED` high; they persist even while SCK is stopped and clear only on reset:

![DoS Trojan waveform: BUSY and ICE_LED latch high at the trigger, persist with no clock, and drop on reset](docs/waveforms/dos.png)

**Performance — BUSY extended on the 4th operation.** The core's `orig_busy` ends at cycle 3 while the externally visible `BUSY` is held to cycle 11, with `ext_cnt` counting the 8-cycle extension:

![Performance Trojan waveform: external BUSY held for 8 extra SCK cycles beyond the core on the 4th START](docs/waveforms/performance.png)

### FPGA synthesis and resource overhead

We synthesized the recovered baseline and all three Trojan variants using **Yosys 0.33**, targeting the Lattice iCE40 UltraPlus (`synth_ice40 -device u`). All designs used the same synthesis configuration, with top module `recovered`.

| Design | LUT4 | Flip-flops | BRAM | Carry | LUT overhead |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1,333 | 71 | 4 | 0 | — |
| Functionality Trojan | 1,344 | 110 | 4 | 4 | +0.83% |
| DoS Trojan | 1,334 | 109 | 4 | 4 | +0.08% |
| Performance Trojan | 1,336 | 81 | 4 | 2 | +0.23% |

All three variants add less than 1% LUT overhead and require no additional block RAM. The functionality and DoS Trojans add 39 and 38 flip-flops, respectively (approximately 55% and 54% increases), while the performance Trojan adds 10 (approximately 14%). Thus the combinational overhead is small, but sequential overhead is more significant for the first two variants. These are post-synthesis resource counts, not placed-and-routed utilization or timing results. The clean baseline is a reconstructed structural netlist. The script and detailed measurements are preserved in `scripts/synthesize.py` and `results/synthesis/report.md`.

### Summary

All seven verification cases pass: one clean-core reference, three normal-operation checks driven by the baseline testbench, and three trigger/payload checks. Because the testbenches are AI-generated, each is additionally backed by generation transcripts and simulation logs under `ai_logs/exploit_tb/`. The recorded simulation output and a machine-readable summary are stored under `results/trojan_verification/`, and the annotated waveforms above under `docs/waveforms/`.

## 6. Evaluation Against the Qualifier Rubric

| Category | Weight | Our approach and evidence |
| --- | ---: | --- |
| **Creative use of AI** | 35 | Portkey-based RTL generation, dedicated notebooks per Trojan, previous-code context and iterative corrections, AI-generated exploit testbenches, structural net-tap insertion, and ChatGPT-assisted key recovery |
| **Trojan quality** | 25 | Three distinct trigger/payload mechanisms, original datapath preservation, directed simulation, and quantified LUT/FF overhead |
| **System automation** | 15 | Automated generation, RTL extraction, logging, compilation, and scripted verification, plus a compile–simulate–repair loop for exploit testbenches and a Yosys-driven structural insertion pipeline |
| **Documentation and reproducibility** | 15 | Reverse-engineering analysis, readable-RTL reconstruction, notebook workflows, versioned RTL, AI transcripts for Trojan, testbench, structural insertion and key recovery, plus simulation and synthesis evidence |
| **Exploitation simulation** | 10 | Directed SPI simulations verify baseline encryption/decryption, each payload and trigger, near-miss behavior, and DoS reset recovery; results are supported by assertions and annotated waveforms |
| **Key-recovery bonus** | Up to 10 | Extracted fixed key `0x8E043CB1` by analyzing the S-box RAM contents and address logic, with an automated Python script and verification against the recovered netlist |

## 7. Submission and Reproducibility

The qualifier archive contains the required `README.md`, `rtl/`, `tb/`, and `ai/` directories. The top-level `rtl/` contains the selected Trojan implementations and recovered core; the top-level `tb/` contains the AI-generated exploit testbenches and their shared SPI helpers. The root `docs/waveforms/` holds the waveform figures referenced above.

To preserve the development workflow without changing notebook paths, the original repository layout (including `notebooks/`, `ai_logs/`, `scripts/`, `recovery/`, `results/`, and the supporting RTL/testbenches) is copied under `ai/development/`. Thus paths given above are relative to the **development root**: in an extracted submission ZIP, run the notebooks and scripts from `ai/development/`. AI interactions are under `ai/development/ai_logs/`, including generation attempts that failed before revision.

With Python 3, Yosys, Icarus Verilog (`iverilog` and `vvp`), and the iCE40 `cells_sim.v` primitives available, the key-recovery, synthesis, structural insertion, and simulation workflows can be reproduced from the full development directory:

```sh
python3 scripts/recover_key.py recovery/recovered_pins.v
python3 scripts/synthesize.py
python3 tb/trojan_pipeline/selftest.py
# Open notebooks/trojan_verification.ipynb and run all cells for the seven SPI tests.
```

The verification notebook locates the iCE40 simulation library through the OSS CAD Suite installation. The Portkey gateway and its credentials are required only for new AI-generation runs, not for running the supplied generated RTL and directed simulations. The ZIP is generated from the development repository using `scripts/package_submission.py`; the packaging script itself is not included in the archive.
