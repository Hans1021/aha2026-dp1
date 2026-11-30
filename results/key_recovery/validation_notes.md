# Key recovery verification status

## Reported by the unpersonalized ChatGPT session

- Four identical ROM images identified, with 256 decoded values matching the AES S-box.
- Fixed key derived as `0x8E043CB1` using ROM-address masks `D8 1E 02 47` and an address-bit rotation.
- Nine encryption/decryption round trips using a Python structural evaluator of `recovered_pins.v` reported passing.
- Five additional comparisons with `recovered_sim.v` reported passing; these are not included in the released `recover_key.py` script.

The above results are claims recorded in the full assistant response, not fresh hardware simulation results from this bundle.

## Independently checked during DP1 transcript preparation

- `scripts/recover_key.py` successfully passed `python -m py_compile` (syntax validation).
- The recovered cipher's software `encrypt()` function, using the mathematically generated AES S-box and recovered key `0x8E043CB1`, matched the earlier, independently generated recovery script on the reference plaintext and multiple additional inputs.
- This bundle has **not** independently executed the complete new script on `recovery/recovered_pins.v`, because that file was not supplied in this current conversation's local runtime. The source exists in the team's GitHub repository.

## To validate on a project checkout

```bash
python3 scripts/recover_key.py recovery/recovered_pins.v
```

Preserve the actual terminal output separately after running it. Do not replace reported values with claimed execution results.
