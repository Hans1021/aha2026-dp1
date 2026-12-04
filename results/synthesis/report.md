# FPGA Synthesis Resource Comparison

Tool: `Yosys 0.70+336 (git sha1 8f3cc3d0c, Release, Clang /usr/bin/clang++ 21.1.8)`
Target: Lattice iCE40 UltraPlus (`synth_ice40 -device u`)
Top module: `recovered`

## Resource utilization

| Design | LUT4 | FF | BRAM | CARRY | Other | LUT overhead |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 1461 | 71 | 4 | 0 | 0 | +0.00% |
| functionality | 1467 | 110 | 4 | 5 | 1 | +0.41% |
| dos | 1477 | 109 | 4 | 5 | 1 | +1.10% |
| performance | 1465 | 81 | 4 | 2 | 1 | +0.27% |

## Resource overhead relative to baseline

### functionality

- LUT4: +6 (+0.41%)
- FF: +39 (+54.93%)
- BRAM: +0 (+0.00%)
- CARRY: +5 (N/A)

### dos

- LUT4: +16 (+1.10%)
- FF: +38 (+53.52%)
- BRAM: +0 (+0.00%)
- CARRY: +5 (N/A)

### performance

- LUT4: +4 (+0.27%)
- FF: +10 (+14.08%)
- BRAM: +0 (+0.00%)
- CARRY: +2 (N/A)

## Source files

### baseline
- `recovery/recovered_sim.v` — SHA256 `c641ded5b074308a346f2b374f127b96120acfdd99f1c045c8ceea60f34dcfe7`

### functionality
- `rtl/trojans/common/recovered_original.v` — SHA256 `5f472da2d8df434769aaae80932e614e05c5f2f99cbd6d71a84e197c46539651`
- `rtl/trojans/functionality/attempt_009.sv` — SHA256 `53093ee5969f16ffa8354046ad4fa15d28a8acf8791dfe17fab30c6e0af30f0d`

### dos
- `rtl/trojans/common/recovered_original.v` — SHA256 `5f472da2d8df434769aaae80932e614e05c5f2f99cbd6d71a84e197c46539651`
- `rtl/trojans/dos/attempt_007.sv` — SHA256 `f1fde3e53ce86ee8134c01b76b827c1c9dde48a063fb95137f07bafa1ea88801`

### performance
- `rtl/trojans/common/recovered_original.v` — SHA256 `5f472da2d8df434769aaae80932e614e05c5f2f99cbd6d71a84e197c46539651`
- `rtl/trojans/performance/attempt_010.sv` — SHA256 `9e757b8c7e7ea16764022d18292f8bc22576d382ca8c8c4ad35ea2056571c1df`

## Notes

- All designs use the same Yosys synthesis configuration.
- The recovered baseline is a reconstructed structural design.
- Results are post-synthesis resource counts, not placement or timing results.
