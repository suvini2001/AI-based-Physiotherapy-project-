"""run_all.py - the whole automatic evaluation in one command.

  python run_all.py                    # cases -> runs -> scores -> gate test -> rating sheets
  python run_all.py --skip-runs        # only re-score / re-test what is already collected
  python run_all.py --config config.fake.yaml   # dry run against fake_n8n.py

Each step can also be run on its own (see README.md). Runs are resumable: if it
stops (rate limit, laptop sleeps), run the same command again.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def step(title, args):
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}", flush=True)
    r = subprocess.run([sys.executable, *args], cwd=HERE)
    if r.returncode != 0:
        raise SystemExit(f"step failed: {title}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--skip-runs", action="store_true")
    ap.add_argument("--rating-cases", type=int, default=30)
    ap.add_argument("--raters", default="PT1,PT2")
    a = ap.parse_args()
    cfg = ["--config", a.config] if a.config else []
    if not a.skip_runs:
        step("1/5 Build evaluation cases", ["make_cases.py", *cfg])
        step("2/5 Run every case on every system", ["run_eval.py", *cfg])
    step("3/5 Score the runs", ["score.py", *cfg])
    step("4/5 Planted-error test of the B7 gate", ["gate_test.py", *cfg])
    step("5/5 Blind rating sheets for physiotherapists",
         ["rating.py", "make", "--cases", str(a.rating_cases), "--raters", a.raters])
    print("\nDone. Read results/summary.md and results/gate_test.md; check results/flagged_texts.csv."
          "\nHuman baseline (README, Step 6): python human_baseline.py make -> writers -> python human_baseline.py import"
          "\n  -> python score.py -> python rating.py make (the sheets above leave the human texts out until then)."
          "\nThen send ratings/rating_sheet_*.xlsx + ratings/INSTRUCTIONS.md to the raters;"
          "\nwhen they come back: python rating.py check, then python rating.py analyse")


if __name__ == "__main__":
    main()
