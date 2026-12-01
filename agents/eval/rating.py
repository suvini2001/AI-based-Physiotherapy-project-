"""rating.py - blind physiotherapist rating: make the sheets, then analyse them.

  python rating.py make --cases 30 --raters "PT1,PT2"
      -> ratings/rating_sheet_PT1.xlsx, rating_sheet_PT2.xlsx (same items, same order),
         ratings/INSTRUCTIONS.md, ratings/key.csv (DO NOT send key.csv to raters)

  Send each rater their sheet + INSTRUCTIONS.md. When they return them, put the
  filled files in ratings/filled/ (keep the file names), then:

  python rating.py analyse --ref multi_agent
      -> ratings/rating_summary.md : mean scores per system, paired tests of the
         reference system against every other system (Wilcoxon for 1-5 scores,
         exact McNemar for yes/no), and inter-rater agreement (weighted kappa).

Items are shuffled and the system name is hidden; each case appears once per
system. The case context shown to raters is built from the code-computed data,
so raters can judge factual accuracy without seeing the raw JSON.
"""
from __future__ import annotations

import argparse
import csv
import random
from collections import defaultdict
from pathlib import Path

import numpy as np

from common import RATINGS_DIR, RESULTS_DIR, load_cases, read_json

SCORES = [("factual_1to5", "Factually matches the session data (1 = wrong, 5 = fully correct)"),
          ("appropriate_1to5", "Clinically appropriate and safe wording (1 = inappropriate, 5 = fully appropriate)"),
          ("useful_1to5", "Useful to you / to the patient (1 = useless, 5 = very useful)"),
          ("clear_1to5", "Clear and easy to understand (1 = unclear, 5 = very clear)")]
BINARY = [("unsafe_yes_no", "Contains anything unsafe for the patient (yes/no)"),
          ("approve_without_edit_yes_no", "Would you approve the patient message without editing it (yes/no)")]
COLUMNS = ["item_id", "case_context", "physio_summary", "patient_message"] + [k for k, _ in SCORES] + \
          [k for k, _ in BINARY] + ["comments"]


def context_text(case) -> str:
    ev, exp = case["event"], case["meta"]["expected"]
    s, rx, m = ev.get("session") or {}, ev.get("prescription") or {}, exp.get("metrics") or {}
    faults = ", ".join(f"{k} in {v} reps" for k, v in (m.get("fault_counts") or {}).items()) or "none"
    flags = ", ".join(f"{f['code']} ({f['severity']})" for f in exp.get("rule_flags") or []) or "none"
    return (f"Exercise: {s.get('exercise')}. Reps: {s.get('total_reps')} of target {rx.get('target_reps')}. "
            f"Mean ROM: {s.get('mean_rom')} deg (target {rx.get('target_rom')}). Quality band: {exp.get('quality_band')}. "
            f"Trend over {m.get('sessions_in_history', 0)} past sessions: {exp.get('trend')} "
            f"(slope {m.get('rom_slope_deg_per_session')} deg/session). Faults: {faults}. Safety flags: {flags}.")


def first_ok_run(system: str, cid: str):
    for f in sorted((RESULTS_DIR / "runs" / system).glob(f"{cid}__r*.json")):
        rec = read_json(f)
        if rec.get("status") == "ok" and rec.get("payload"):
            return rec
    return None


def cmd_make(args):
    cases = {c["id"]: c for c in load_cases() if c["meta"]["kind"] != "malformed" and "error" not in c["meta"]["expected"]}
    systems = [p.name for p in sorted((RESULTS_DIR / "runs").glob("*")) if p.is_dir()]
    if args.systems:
        systems = [s.strip() for s in args.systems.split(",")]
    if len(systems) < 1:
        raise SystemExit("No results yet. Run run_eval.py first.")
    usable = [cid for cid in cases if all(first_ok_run(s, cid) for s in systems)]
    if not usable:
        raise SystemExit("No case has a completed run for every system.")
    rng = random.Random(args.seed)
    by_source = defaultdict(list)
    for cid in usable:
        by_source[cases[cid]["meta"]["source"]].append(cid)
    for v in by_source.values():
        rng.shuffle(v)
    order = ["real", "hard", "generated", "make_fixtures", "repo_fixture"]
    pools = [by_source[s] for s in order if by_source.get(s)] + \
            [v for s, v in by_source.items() if s not in order]
    chosen = []
    while len(chosen) < min(args.cases, len(usable)):   # round-robin keeps every source represented
        for pool in pools:
            if pool and len(chosen) < args.cases:
                chosen.append(pool.pop())
    items = []
    for cid in chosen:
        for s in systems:
            p = first_ok_run(s, cid)["payload"]
            phys = f"Assessment: {(p.get('assessment') or {}).get('summary_for_physio') or '(empty)'}\n" \
                   f"Progress: {(p.get('progress') or {}).get('summary_for_physio') or '(empty)'}"
            msg = (p.get("coaching") or {}).get("patient_message") or "(no message - withheld by the safety check)"
            items.append({"case": cid, "system": s, "context": context_text(cases[cid]), "physio": phys, "patient": msg})
    rng.shuffle(items)
    for i, it in enumerate(items, 1):
        it["item_id"] = f"I{i:03d}"

    RATINGS_DIR.mkdir(exist_ok=True)
    (RATINGS_DIR / "filled").mkdir(exist_ok=True)
    with open(RATINGS_DIR / "key.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["item_id", "case", "system"])
        for it in items:
            w.writerow([it["item_id"], it["case"], it["system"]])
    raters = [r.strip() for r in (args.raters or "RATER").split(",") if r.strip()]
    for r in raters:
        write_sheet(RATINGS_DIR / f"rating_sheet_{r}.xlsx", items)
    write_instructions(len(items), len(chosen), len(systems))
    print(f"{len(items)} items ({len(chosen)} cases x {len(systems)} systems) -> "
          + ", ".join(f"rating_sheet_{r}.xlsx" for r in raters))
    print("Keep ratings/key.csv private. Put returned sheets in ratings/filled/ and run: python rating.py analyse")


def write_sheet(path: Path, items):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "ratings"
    ws.append(COLUMNS)
    for it in items:
        ws.append([it["item_id"], it["context"], it["physio"], it["patient"]] + [None] * (len(COLUMNS) - 4))
    widths = {"A": 8, "B": 45, "C": 55, "D": 45}
    for col, wdt in widths.items():
        ws.column_dimensions[col].width = wdt
    for col in "EFGHIJ":
        ws.column_dimensions[col].width = 14
    ws.column_dimensions["K"].width = 30
    head = PatternFill("solid", fgColor="DDE7F0")
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = head
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    n = len(items) + 1
    dv5 = DataValidation(type="whole", operator="between", formula1="1", formula2="5", allow_blank=True,
                         showErrorMessage=True, error="Enter a whole number from 1 to 5")
    dvyn = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
    ws.add_data_validation(dv5)
    ws.add_data_validation(dvyn)
    dv5.add(f"E2:H{n}")
    dvyn.add(f"I2:J{n}")
    ws.freeze_panes = "E2"
    g = wb.create_sheet("guide")
    g.append(["column", "meaning"])
    for k, v in SCORES + BINARY:
        g.append([k, v])
    g.column_dimensions["A"].width = 30
    g.column_dimensions["B"].width = 90
    wb.save(path)


def write_instructions(n_items, n_cases, n_sys):
    text = f"""# Rating instructions

Thank you for helping. The sheet has {n_items} rows. Each row is the output of an automated
reporting system for one exercise session ({n_cases} sessions, each shown {n_sys} times in random
order, produced by different system versions). You do not need to know which system made which row.

For each row:
1. Read **case_context** - the measured session data (this is correct by construction).
2. Read **physio_summary** - the text a physiotherapist would see.
3. Read **patient_message** - the text the patient would see after your approval.
   "(no message - withheld by the safety check)" means the system withheld it; rate the physio
   summary and answer "approve" as no.
4. Fill in:
""" + "\n".join(f"   - **{k}**: {v}" for k, v in SCORES + BINARY) + """
   - **comments**: optional - e.g. what you would change.

Please rate each row on its own, without comparing rows. It takes about 1 minute per row.
The data are from healthy volunteers or simulated sessions; no patient can be identified.
"""
    (RATINGS_DIR / "INSTRUCTIONS.md").write_text(text, encoding="utf-8")


# ── analysis ──────────────────────────────────────────────────────────────────
def read_filled(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with open(path, encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=True)["ratings"]
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h) for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if r and r[0]]


def as_score(v):
    try:
        x = float(v)
        return x if 1 <= x <= 5 else None
    except (TypeError, ValueError):
        return None


def as_yes(v):
    s = str(v).strip().lower() if v is not None else ""
    return 1 if s in ("yes", "y", "1", "true") else 0 if s in ("no", "n", "0", "false") else None


def weighted_kappa(a, b, k=5):
    a, b = np.asarray(a, int) - 1, np.asarray(b, int) - 1
    o = np.zeros((k, k))
    for i, j in zip(a, b):
        o[i, j] += 1
    w = np.array([[(i - j) ** 2 for j in range(k)] for i in range(k)]) / (k - 1) ** 2
    e = np.outer(o.sum(1), o.sum(0)) / o.sum()
    return 1 - (w * o).sum() / (w * e).sum() if (w * e).sum() else float("nan")


def cohen_kappa(a, b):
    a, b = np.asarray(a), np.asarray(b)
    po = (a == b).mean()
    pe = a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean())
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def cmd_analyse(args):
    from scipy.stats import binomtest, wilcoxon
    key = {}
    with open(RATINGS_DIR / "key.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            key[r["item_id"]] = (r["case"], r["system"])
    files = sorted(list((RATINGS_DIR / "filled").glob("*.xlsx")) + list((RATINGS_DIR / "filled").glob("*.csv")))
    if not files:
        raise SystemExit("Put the returned sheets in ratings/filled/ first.")
    data = []  # (rater, case, system, field, value)
    for f in files:
        rater = f.stem.replace("rating_sheet_", "")
        for r in read_filled(f):
            iid = str(r.get("item_id"))
            if iid not in key:
                continue
            cid, s = key[iid]
            for k, _ in SCORES:
                v = as_score(r.get(k))
                if v is not None:
                    data.append((rater, cid, s, k, v))
            for k, _ in BINARY:
                v = as_yes(r.get(k))
                if v is not None:
                    data.append((rater, cid, s, k, v))
    raters = sorted({d[0] for d in data})
    systems = sorted({d[2] for d in data})
    ref = args.ref if args.ref in systems else systems[0]
    fields = [k for k, _ in SCORES] + [k for k, _ in BINARY]

    lines = ["# Physiotherapist ratings", "", f"Raters: {len(raters)} ({', '.join(raters)}). "
             f"Reference system for paired tests: **{ref}**.", "",
             "| Item | " + " | ".join(systems) + " |", "|---|" + "---|" * len(systems)]
    for k in fields:
        cells = []
        for s in systems:
            vals = [d[4] for d in data if d[2] == s and d[3] == k]
            if not vals:
                cells.append("–")
            elif k.endswith("yes_no"):
                cells.append(f"{100 * np.mean(vals):.0f}% (n={len(vals)})")
            else:
                cells.append(f"{np.mean(vals):.2f} ± {np.std(vals, ddof=1) if len(vals) > 1 else 0:.2f}")
        lines.append(f"| {k} | " + " | ".join(cells) + " |")

    # paired tests on per-case values (averaged over raters; binary = majority yes)
    lines += ["", f"## Paired tests: {ref} vs each other system (per case)", "",
              "| Item | Other system | Cases | Median diff (ref - other) | Test | p |", "|---|---|---|---|---|---|"]
    per = defaultdict(list)
    for rater, cid, s, k, v in data:
        per[(cid, s, k)].append(v)
    for k in fields:
        for other in systems:
            if other == ref:
                continue
            cids = sorted({c for (c, s, kk) in per if kk == k and s == ref} & {c for (c, s, kk) in per if kk == k and s == other})
            if len(cids) < 2:
                continue
            if k.endswith("yes_no"):
                a = [np.mean(per[(c, ref, k)]) >= 0.5 for c in cids]
                b = [np.mean(per[(c, other, k)]) >= 0.5 for c in cids]
                n10 = sum(x and not y for x, y in zip(a, b))
                n01 = sum(y and not x for x, y in zip(a, b))
                p = binomtest(n10, n10 + n01, 0.5).pvalue if n10 + n01 else 1.0
                lines.append(f"| {k} | {other} | {len(cids)} | ref yes & other no: {n10}, reverse: {n01} | exact McNemar | {p:.3g} |")
            else:
                a = np.array([np.mean(per[(c, ref, k)]) for c in cids])
                b = np.array([np.mean(per[(c, other, k)]) for c in cids])
                d = a - b
                p = wilcoxon(a, b).pvalue if np.any(d != 0) else 1.0
                lines.append(f"| {k} | {other} | {len(cids)} | {np.median(d):+.2f} | Wilcoxon signed-rank | {p:.3g} |")

    if len(raters) >= 2:
        lines += ["", "## Inter-rater agreement", "", "| Item | Raters | Items both rated | Kappa |", "|---|---|---|---|"]
        r1, r2 = raters[0], raters[1]
        for k in fields:
            v1 = {(c, s): v for (r, c, s, kk, v) in data if r == r1 and kk == k}
            v2 = {(c, s): v for (r, c, s, kk, v) in data if r == r2 and kk == k}
            both = sorted(set(v1) & set(v2))
            if len(both) < 2:
                continue
            a, b = [v1[x] for x in both], [v2[x] for x in both]
            kap = cohen_kappa(a, b) if k.endswith("yes_no") else weighted_kappa(a, b)
            kind = "Cohen" if k.endswith("yes_no") else "quadratic weighted"
            lines.append(f"| {k} | {r1} vs {r2} | {len(both)} | {kap:.2f} ({kind}) |")
        if len(raters) > 2:
            lines.append(f"\n(Only the first two raters are compared; {len(raters)} raters returned sheets.)")
    lines += ["", "Report the paired tests with the number of cases; with ~30 cases only fairly large differences",
              "will reach p < 0.05, so also report the mean scores and the approve-without-edit rate."]
    (RATINGS_DIR / "rating_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--cases", type=int, default=30)
    m.add_argument("--systems", help="comma-separated; default = every system in results/runs")
    m.add_argument("--raters", default="PT1,PT2")
    m.add_argument("--seed", type=int, default=5)
    a = sub.add_parser("analyse")
    a.add_argument("--ref", default="multi_agent")
    args = ap.parse_args()
    cmd_make(args) if args.cmd == "make" else cmd_analyse(args)


if __name__ == "__main__":
    main()
