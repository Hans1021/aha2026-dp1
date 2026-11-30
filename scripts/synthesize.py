
#!/usr/bin/env python3
"""Compare iCE40 resource utilization of the recovered core and three Trojans."""

import hashlib
import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/synthesis"
RESULTS = ROOT / "results/synthesis"

DESIGNS = {
    "baseline": [
        "recovery/recovered_sim.v",
    ],
    "functionality": [
        "rtl/trojans/common/recovered_original.v",
        "rtl/trojans/functionality/attempt_009.sv",
    ],
    "dos": [
        "rtl/trojans/common/recovered_original.v",
        "rtl/trojans/dos/attempt_007.sv",
    ],
    "performance": [
        "rtl/trojans/common/recovered_original.v",
        "rtl/trojans/performance/attempt_010.sv",
    ],
}


def synthesize(name, sources):
    output = BUILD / f"{name}.json"
    logfile = BUILD / f"{name}.log"

    for source in sources:
        if not (ROOT / source).is_file():
            raise FileNotFoundError(source)

    commands = (
        f"read_verilog -sv {' '.join(sources)}; "
        f"synth_ice40 -device u -top recovered -json {output}; "
        "stat"
    )

    print(f"Synthesizing {name}...", flush=True)

    result = subprocess.run(
        ["yosys", "-Q", "-T", "-l", str(logfile), "-p", commands],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        print(f"\nFAILED: {name}")
        print("\n".join(logfile.read_text().splitlines()[-35:]))
        if result.stderr:
            print(result.stderr[-2000:])
        raise RuntimeError(f"Synthesis failed: {name}")

    data = json.loads(output.read_text())
    cells = Counter(
        cell["type"]
        for cell in data["modules"]["recovered"]["cells"].values()
    )

    stats = {
        "LUT4": cells["SB_LUT4"],
        "FF": sum(v for k, v in cells.items() if k.startswith("SB_DFF")),
        "BRAM": sum(v for k, v in cells.items() if k.startswith("SB_RAM40")),
        "CARRY": cells["SB_CARRY"],
        "Other": sum(
            v for k, v in cells.items()
            if k != "SB_LUT4"
            and not k.startswith("SB_DFF")
            and not k.startswith("SB_RAM40")
            and k != "SB_CARRY"
        ),
    }

    print(f"PASS: {name}")
    return stats, cells


def main():
    if not shutil.which("yosys"):
        raise RuntimeError("Yosys not found in PATH")

    BUILD.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)

    version = subprocess.check_output(
        ["yosys", "-V"], text=True
    ).strip()

    results = {}
    all_cells = {}

    for name, sources in DESIGNS.items():
        results[name], all_cells[name] = synthesize(name, sources)

    baseline = results["baseline"]

    def delta(value, reference):
        if reference == 0:
            return "N/A" if value else "0.00%"
        return f"{100 * (value - reference) / reference:+.2f}%"

    header = (
        "| Design | LUT4 | FF | BRAM | CARRY | Other | LUT overhead |\n"
        "|---|---:|---:|---:|---:|---:|---:|"
    )

    rows = []
    for name, stats in results.items():
        rows.append(
            f"| {name} | {stats['LUT4']} | {stats['FF']} | "
            f"{stats['BRAM']} | {stats['CARRY']} | "
            f"{stats['Other']} | "
            f"{delta(stats['LUT4'], baseline['LUT4'])} |"
        )

    table = "\n".join([header, *rows])

    report = [
        "# FPGA Synthesis Resource Comparison",
        "",
        f"Tool: `{version}`",
        "Target: Lattice iCE40 UltraPlus (`synth_ice40 -device u`)",
        "Top module: `recovered`",
        "",
        "## Resource utilization",
        "",
        table,
        "",
        "## Resource overhead relative to baseline",
        "",
    ]

    for name in list(DESIGNS)[1:]:
        stats = results[name]
        report += [
            f"### {name}",
            "",
        ]
        for metric in ("LUT4", "FF", "BRAM", "CARRY"):
            difference = stats[metric] - baseline[metric]
            report.append(
                f"- {metric}: {difference:+d} "
                f"({delta(stats[metric], baseline[metric])})"
            )
        report.append("")

    report += [
        "## Source files",
        "",
    ]

    for name, sources in DESIGNS.items():
        report.append(f"### {name}")
        for source in sources:
            digest = hashlib.sha256((ROOT / source).read_bytes()).hexdigest()
            report.append(f"- `{source}` — SHA256 `{digest}`")
        report.append("")

    report += [
        "## Notes",
        "",
        "- All designs use the same Yosys synthesis configuration.",
        "- The recovered baseline is a reconstructed structural design.",
        "- Results are post-synthesis resource counts, not placement or timing results.",
        "- Detailed Yosys logs and JSON netlists are in `build/synthesis/`.",
        "",
    ]

    path = RESULTS / "report.md"
    path.write_text("\n".join(report))

    print("\n" + table)
    print(f"\nReport saved to: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
