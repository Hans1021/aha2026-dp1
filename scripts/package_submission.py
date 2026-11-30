#!/usr/bin/env python3
"""Create the CSAW 2026 qualifier submission ZIP from the working repository.

The source tree is unchanged. Development files retain their original relative
paths under ai/development/; the root contains the required deliverables.
"""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "submission.zip"

# One clean reference and the three selected AI-generated Trojan candidates.
FINAL_RTL = [
    "recovery/recovered_sim.v",
    "rtl/trojans/common/recovered_original.v",
    "rtl/trojans/functionality/attempt_009.sv",
    "rtl/trojans/dos/attempt_007.sv",
    "rtl/trojans/performance/attempt_010.sv",
]

FINAL_TB = [
    "tb/trojan_verification/crypto_dut.sv",
    "tb/trojan_verification/spi_operations.svh",
    "tb/trojan_verification/baseline_tb.sv",
    "tb/trojan_verification/functionality_tb.sv",
    "tb/trojan_verification/dos_tb.sv",
    "tb/trojan_verification/performance_tb.sv",
]

# Preserves notebook-relative paths. New logs are automatically included.
DEVELOPMENT_DIRS = {
    "ai_logs", "notebooks", "rtl", "tb", "recovery",
    "inputs", "scripts", "results", "docs",
}
SKIP_DIRS = {
    ".git", ".venv", "venv", "__pycache__", ".ipynb_checkpoints",
    ".pytest_cache", ".mypy_cache", "build", "node_modules", ".idea", ".vscode",
}
SKIP_SUFFIXES = {".pyc", ".vcd", ".vvp", ".fst"}


def permitted(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if rel.as_posix() == "scripts/package_submission.py":
        return False
    if any(part in SKIP_DIRS for part in rel.parts):
        return False
    if any(part.startswith(".env") or part.endswith(".env") for part in rel.parts):
        return False
    if any("zone.identifier" in part.lower() for part in rel.parts):
        return False
    if path.suffix.lower() in SKIP_SUFFIXES:
        return False
    return path.is_file() and not path.is_symlink()


def eligible_git_paths() -> list[Path]:
    """All tracked files plus non-ignored untracked files (respect .gitignore)."""
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT, capture_output=True, check=True,
    )
    paths = [ROOT / os.fsdecode(raw) for raw in result.stdout.split(b"\0") if raw]
    return sorted(set(paths))


def main() -> int:
    if not (ROOT / "README.md").is_file():
        print("ERROR: README.md missing from repository root", file=sys.stderr)
        return 1
    try:
        candidate_paths = eligible_git_paths()
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: must run inside a Git repository: {exc}", file=sys.stderr)
        return 1

    missing = [rel for rel in ["README.md", *FINAL_RTL, *FINAL_TB]
               if not (ROOT / rel).is_file()]
    if missing:
        print("ERROR: required files missing:", *missing, sep="\n  ", file=sys.stderr)
        return 1

    expected_ai = [
        "ai_logs/trojans", "ai_logs/tb", "ai_logs/exploit_tb",
        "ai_logs/trojan_pipeline", "ai_logs/key_recovery/prompt.txt",
        "ai_logs/key_recovery/assistant_response.txt",
    ]
    for rel in expected_ai:
        if not (ROOT / rel).exists():
            print(f"WARNING: AI evidence missing: {rel}")

    entries: dict[str, Path] = {"README.md": ROOT / "README.md"}
    for rel in FINAL_RTL:
        dest = "rtl/baseline/recovered_sim.v" if rel == "recovery/recovered_sim.v" else rel
        entries[dest] = ROOT / rel
    for rel in FINAL_TB:
        entries[rel] = ROOT / rel

    # Preserve relative image links embedded in the root README.
    for image in ("dos.png", "functionality.png", "performance.png"):
        rel = f"docs/waveforms/{image}"
        if (ROOT / rel).is_file():
            entries[rel] = ROOT / rel

    for path in candidate_paths:
        if not permitted(path):
            continue
        rel = path.relative_to(ROOT)
        if rel.parts[0] in DEVELOPMENT_DIRS:
            entries[f"ai/development/{rel.as_posix()}"] = path

    with zipfile.ZipFile(OUTPUT, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=8) as zf:
        for destination, source in sorted(entries.items()):
            zf.write(source, destination)

    with zipfile.ZipFile(OUTPUT) as zf:
        corrupt = zf.testzip()
        names = zf.namelist()
        if corrupt:
            raise RuntimeError(f"ZIP CRC check failed: {corrupt}")
        forbidden = [name for name in names if "zone.identifier" in name.lower()
                     or name.endswith("package_submission.py")]
        if forbidden:
            raise RuntimeError(f"Unexpected package files: {forbidden}")
        required_roots = {"README.md", "rtl/", "tb/", "ai/"}
        for root in required_roots:
            if not any(name == root or name.startswith(root) for name in names):
                raise RuntimeError(f"Missing required ZIP root: {root}")

    print(f"Created {OUTPUT}")
    print(f"Files: {len(entries)}; size: {OUTPUT.stat().st_size / 1024 / 1024:.2f} MiB")
    print("Excluded: Git-ignored untracked files, Zone.Identifier, build artifacts, packaging script")
    print("IMPORTANT: inspect the included AI logs for private information or credentials.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
