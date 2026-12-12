"""
experiments/parity_test.py — Parity test v0 (Week 7, merge risk).

Question: if the angle is ever measured in the browser (MediaPipe JS) instead
of the Python pipeline, how far apart are the two on the same clip?

Inputs: pairs of angle CSVs in the Formats.md "Angle file" layout
(frame,time_s,elbow_angle,valid), one made by dashboard/public/parity.html
(browser) and one by make_angles_csv.py (Python), for the same clip.

  python experiments/parity_test.py \\
      --pair elbow_A_laptop_browser.csv elbow_A_laptop_python.csv \\
      --pair elbow_B_phone_browser.csv  elbow_B_phone_python.csv \\
      --pair elbow_C_laptop_browser.csv elbow_C_laptop_python.csv

Prints and saves (results_network/parity_v0.md / .json), per clip and overall:
frames where both measured, frames only one side measured, mean absolute gap,
median, p95, max, bias (browser minus Python), correlation, % of frames within
5 and 10 degrees.
"""
import argparse
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "results_network"


def load(path):
    rows = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            v = r.get("elbow_angle", "")
            ok = r.get("valid", "1") == "1" and v not in ("", "nan", "NaN")
            rows[int(r["frame"])] = float(v) if ok else None
    return rows


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else None


def compare(browser, python):
    frames = sorted(set(browser) & set(python))
    both = [(browser[f], python[f]) for f in frames if browser[f] is not None and python[f] is not None]
    only_b = sum(1 for f in frames if browser[f] is not None and python[f] is None)
    only_p = sum(1 for f in frames if browser[f] is None and python[f] is not None)
    gaps = [b - p for b, p in both]
    abs_gaps = [abs(g) for g in gaps]
    r = None
    if len(both) > 2:
        mb = sum(b for b, _ in both) / len(both)
        mp = sum(p for _, p in both) / len(both)
        cov = sum((b - mb) * (p - mp) for b, p in both)
        sb = math.sqrt(sum((b - mb) ** 2 for b, _ in both))
        sp = math.sqrt(sum((p - mp) ** 2 for _, p in both))
        r = cov / (sb * sp) if sb and sp else None
    rnd = lambda v, d=1: None if v is None else round(v, d)  # noqa: E731
    return {
        "frames_compared": len(frames), "both_measured": len(both),
        "only_browser": only_b, "only_python": only_p,
        "frame_count_browser": len(browser), "frame_count_python": len(python),
        "mean_abs_gap": rnd(sum(abs_gaps) / len(abs_gaps)) if abs_gaps else None,
        "median_abs_gap": rnd(pct(abs_gaps, 0.5)), "p95_abs_gap": rnd(pct(abs_gaps, 0.95)),
        "max_abs_gap": rnd(max(abs_gaps)) if abs_gaps else None,
        "bias_browser_minus_python": rnd(sum(gaps) / len(gaps)) if gaps else None,
        "correlation": rnd(r, 3),
        "within_5_deg_pct": rnd(100 * sum(g <= 5 for g in abs_gaps) / len(abs_gaps)) if abs_gaps else None,
        "within_10_deg_pct": rnd(100 * sum(g <= 10 for g in abs_gaps) / len(abs_gaps)) if abs_gaps else None,
        "_gaps": abs_gaps,
    }


def main():
    ap = argparse.ArgumentParser(description="Compare browser and Python angle CSVs")
    ap.add_argument("--pair", nargs=2, action="append", required=True, metavar=("BROWSER_CSV", "PYTHON_CSV"))
    ap.add_argument("--no-save", action="store_true")
    args = ap.parse_args()

    results, all_gaps = [], []
    for b_path, p_path in args.pair:
        res = compare(load(b_path), load(p_path))
        all_gaps += res.pop("_gaps")
        res["clip"] = Path(p_path).stem.replace("_python", "").replace("_angles", "")
        results.append(res)
        print(f"{res['clip']}: {res['both_measured']} frames, mean gap {res['mean_abs_gap']}°, "
              f"p95 {res['p95_abs_gap']}°, bias {res['bias_browser_minus_python']}°, r={res['correlation']}, "
              f"within 5° {res['within_5_deg_pct']}%")
    overall = {"clips": len(results), "frames": len(all_gaps),
               "mean_abs_gap": round(sum(all_gaps) / len(all_gaps), 1) if all_gaps else None,
               "p95_abs_gap": round(pct(all_gaps, 0.95), 1) if all_gaps else None}
    print(f"OVERALL: {overall}")
    if args.no_save:
        return
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (OUT / "parity_v0.json").write_text(json.dumps({"run_at": stamp, "overall": overall, "clips": results}, indent=2), encoding="utf-8")
    lines = ["# Parity test v0: browser vs Python angles\n", f"Run {stamp}. Gap = |browser − Python| per frame, degrees.\n",
             "| clip | frames both | only browser | only Python | mean gap | p95 gap | max | bias | r | ≤5° | ≤10° |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['clip']} | {r['both_measured']} | {r['only_browser']} | {r['only_python']} | {r['mean_abs_gap']} | "
                     f"{r['p95_abs_gap']} | {r['max_abs_gap']} | {r['bias_browser_minus_python']} | {r['correlation']} | "
                     f"{r['within_5_deg_pct']}% | {r['within_10_deg_pct']}% |")
    lines.append(f"\n**Overall:** {overall['frames']} frames from {overall['clips']} clips, mean gap {overall['mean_abs_gap']}°, p95 {overall['p95_abs_gap']}°.\n")
    (OUT / "parity_v0.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
