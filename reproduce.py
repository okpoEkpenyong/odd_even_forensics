"""
reproduce.py — regenerate pilot CSVs and figures from archived outputs, then
check the CSVs against expected/. No API key needed. Exit 1 on any mismatch.

Usage (from anywhere):   python reproduce.py
To refresh expected/ after an intentional change:   python reproduce.py --update
"""
import os, sys, shutil, subprocess, filecmp
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXP = ROOT / "experiments"
EXPECTED = ROOT / "expected"
CHECK = ["outputs/pilot_rates.csv", "outputs/pilot_conceal.csv"]
STEPS = [  # (working dir, command)
    (ROOT, ["analysis/aggregate_results.py"]),
    (ROOT, ["analysis/visualise_results.py"]),
    (EXP,  ["plot_pilot.py", "--unit", "month"]),
]

for cwd, step in STEPS:
    print("▶", " ".join(step))
    subprocess.run([sys.executable, *step], cwd=cwd, check=True)

if "--update" in sys.argv:
    EXPECTED.mkdir(exist_ok=True)
    for f in CHECK: shutil.copy(EXP / f, EXPECTED / Path(f).name)
    print("✅ expected/ updated"); sys.exit(0)

bad = [f for f in CHECK if not filecmp.cmp(EXP / f, EXPECTED / Path(f).name, shallow=False)]
if bad:
    print("❌ mismatch vs expected/:", ", ".join(bad)); sys.exit(1)
print("✅ outputs match expected/")