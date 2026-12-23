"""Rebuild every result, the web data and the documents. Needs data/raw (scripts/fetch_data.py)."""
import subprocess
import sys
import time
from pathlib import Path

import _path  # noqa: F401
from ecomnet.settings import RAW, save_json

STEPS = ["step1_data", "step2_formulas", "step3_demand", "step4_network", "step5_replay", "step6_stress",
         "step7_diagnose", "step8_web", "build_docs"]


def main():
    if len(list(RAW.glob("olist_*_dataset.csv"))) < 6:
        sys.exit("The six data files are missing. Run scripts/fetch_data.py first (about 105 MB).")
    folder, seconds = Path(__file__).resolve().parent, {}
    for step in STEPS:
        if not (folder / f"{step}.py").exists():
            continue
        began = time.time()
        done = subprocess.run([sys.executable, str(folder / f"{step}.py")], capture_output=True, text=True, encoding="utf-8")
        seconds[step] = round(time.time() - began, 1)
        print(f"{step:16s} {seconds[step]:6.1f} s", flush=True)
        if done.returncode:
            print(done.stdout[-3000:], done.stderr[-3000:])
            sys.exit(f"{step} failed")
    seconds["total"] = round(sum(seconds.values()), 1)
    save_json("run_time.json", {"seconds": seconds})
    print("total", seconds["total"], "s")


if __name__ == "__main__":
    main()
