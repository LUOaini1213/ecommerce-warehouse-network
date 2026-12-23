"""Rebuild every result, the web data and the documents. Needs data/raw (scripts/fetch_data.py)."""
import os
import subprocess
import sys
import time
from pathlib import Path

import _path  # noqa: F401
from ecomnet.settings import RAW, save_json

STEPS = ["step1_data", "step2_formulas", "step3_demand", "step4_network", "step5_replay", "step6_stress",
         "step7_diagnose", "step8_web", "build_docs"]


def run_step(script):
    """Run one script and return its exit code and the end of what it printed, errors included.

    The steps print Chinese. Without PYTHONUTF8 a Chinese-language Windows would send that text in
    another encoding, and reading it here would fail.
    """
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
    return done.returncode, (done.stdout or "")[-3000:] + (done.stderr or "")[-3000:]


def main():
    sys.stdout.reconfigure(errors="replace")            # a console that lacks a character shows ? instead of stopping
    if len(list(RAW.glob("olist_*_dataset.csv"))) < 6:
        sys.exit("The six data files are missing. Run scripts/fetch_data.py first (about 105 MB).")
    folder, seconds = Path(__file__).resolve().parent, {}
    for step in STEPS:
        began = time.time()
        code, printed = run_step(folder / f"{step}.py")
        seconds[step] = round(time.time() - began, 1)
        print(f"{step:16s} {seconds[step]:6.1f} s", flush=True)
        if code:
            print(printed)
            sys.exit(f"{step} failed")
    seconds["total"] = round(sum(seconds.values()), 1)
    save_json("run_time.json", {"seconds": seconds})
    print("total", seconds["total"], "s")


if __name__ == "__main__":
    main()
