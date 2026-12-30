"""human_baseline.py - the human baseline: people do the agents' job on the same cases.

The proposal (section 5.1, competition Rule 04) compares the multi-agent system with
a single agent AND with two human reviewers who "work through the same frozen
scenarios with the same inputs and permitted actions", recording time taken and
labour cost. This script runs that comparison:

  python human_baseline.py make --cases 30 --writers "HW1,HW2"
      -> human/writing_sheet_HW1.xlsx, writing_sheet_HW2.xlsx, human/WRITER_INSTRUCTIONS.md,
         human/cases.json. Each writer gets the same cases (in their own random order)
         with the same data the agents get and the approved phrases (what lookup_cues returns).

  Send each writer their sheet + WRITER_INSTRUCTIONS.md. Put the returned files in
  human/filled/ (keep the file names), then:

  python human_baseline.py import --hourly-rate 1500 --currency LKR
      -> results/runs/human/<case>__r<k>.json (k = writer number), each text passed
         through the real B7 gate exactly like the template baseline, and
         results/human_time.md (minutes per case, labour cost, writer background).

After the import, score.py includes "human" in results/summary.md, and
"rating.py make" puts the human texts into the blind rating sheets next to the
agents (make the rating sheets AFTER the import).

Writers and raters should be different people: a rater who wrote texts for the
study may recognise them.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import time
import uuid
from pathlib import Path

from common import RESULTS_DIR, Reference, load_config, read_json, write_json
from rating import (HUMAN_DIR, add_about_you, choose_cases, context_text, first_ok_run,
                    ratable_cases, read_about_you, run_systems)
from run_eval import case_numbers

SYSTEM = "human"
TEXT_COLS = ["assessment_summary", "progress_summary", "patient_message"]
COLUMNS = ["case_id", "case_data", "approved_phrases"] + TEXT_COLS + ["minutes_taken", "comments"]

RULES = [
    "Use only numbers that are in the case data; never calculate new ones.",
    "Quality band and trend are decided by the system: copy them, do not change them.",
    "Name faults exactly as they are written in the case data.",
    "Do not diagnose and do not change the prescription.",
    "assessment_summary: 2-3 sentences for the physiotherapist about this session's movement quality and faults.",
    "progress_summary: 2-3 sentences for the physiotherapist about the trend and faults that are new or worse. "
    "If the trend is insufficient_data, write one sentence saying this is an early session.",
    "patient_message: at most 3 short sentences. One positive point about their effort, plus one or two of the "
    "approved phrases (copy them). No numbers, no diagnosis, no medical advice. "
    "Do not say 'great progress' if a safety flag is high.",
    "If any safety flag is high, end the patient message with: "
    "\"Please check in with your physiotherapist at your next appointment.\"",
    "minutes_taken: whole minutes you spent on this row (reading and writing).",
]


def writer_context(case) -> str:
    """What the agents see in the case file, written out for a person."""
    ev, exp = case["event"], case["meta"]["expected"]
    lines = [context_text(case)]
    for f in exp.get("rule_flags") or []:
        lines.append(f"Safety flag {f.get('code')} ({f.get('severity')}): {f.get('evidence', '')}".rstrip(": "))
    s = ev.get("session") or {}
    if s.get("incomplete_attempts"):
        lines.append(f"Incomplete attempts: {s['incomplete_attempts']}.")
    hist = ev.get("history") or []
    if hist:
        lines.append("Earlier sessions (newest first):")
        for h in hist:
            faults = ", ".join(f"{k} in {v} reps" for k, v in (h.get("fault_counts") or {}).items()) or "no faults"
            lines.append(f"  {str(h.get('date', ''))[:10]}: {h.get('total_reps')} reps, mean ROM {h.get('mean_rom')} deg, "
                         f"{faults}")
    else:
        lines.append("No earlier sessions.")
    return "\n".join(lines)


def approved_phrases(case, cues: dict) -> str:
    """Exactly what the agents' lookup_cues tool returns for this session's faults."""
    codes = list(((case["meta"]["expected"].get("metrics") or {}).get("fault_counts") or {}))
    out = [f"{code}: {cue['text']}" for code in codes for cue in cues.get(code, [])]
    return "\n".join(out) or "(no faults, so no approved phrases)"


# ── make ──────────────────────────────────────────────────────────────────────
def cmd_make(args):
    cfg = load_config(args.config)
    ref = Reference(cfg)
    cases = ratable_cases()
    ai = run_systems(exclude=(SYSTEM,))
    if args.systems:
        ai = [s.strip() for s in args.systems.split(",")]
    usable = [cid for cid in cases if all(first_ok_run(s, cid) for s in ai)] if ai else list(cases)
    if not usable:
        raise SystemExit("No case has a completed run for every system. Run run_eval.py first.")
    if not ai:
        print("NOTE: no agent results yet, so cases are chosen from all cases. The rating sheets will only "
              "use cases that every system also completed.")
    chosen = choose_cases(cases, usable, args.cases, random.Random(args.seed))
    writers = [w.strip() for w in args.writers.split(",") if w.strip()]
    if len(writers) < 1:
        raise SystemExit("Give at least one writer, e.g. --writers HW1,HW2")

    HUMAN_DIR.mkdir(exist_ok=True)
    (HUMAN_DIR / "filled").mkdir(exist_ok=True)
    write_json(HUMAN_DIR / "cases.json", {"cases": chosen, "writers": writers, "seed": args.seed,
                                          "aligned_with": ai, "made_at": time.strftime("%Y-%m-%d %H:%M")})
    for i, w in enumerate(writers):
        order = list(chosen)
        random.Random(args.seed * 100 + i).shuffle(order)   # own order per writer: fatigue is spread
        rows = [[cid, writer_context(cases[cid]), approved_phrases(cases[cid], ref.cues)] for cid in order]
        write_sheet(HUMAN_DIR / f"writing_sheet_{w}.xlsx", rows)
    write_instructions(len(chosen))
    print(f"{len(chosen)} cases -> " + ", ".join(f"human/writing_sheet_{w}.xlsx" for w in writers))
    print("Send each writer their sheet + human/WRITER_INSTRUCTIONS.md. Put the returned sheets in human/filled/,"
          "\nthen run: python human_baseline.py import")


def write_sheet(path: Path, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "cases"
    ws.append(COLUMNS)
    for r in rows:
        ws.append(r + [None] * (len(COLUMNS) - len(r)))
    for col, wdt in {"A": 26, "B": 70, "C": 45, "D": 45, "E": 45, "F": 45, "G": 12, "H": 30}.items():
        ws.column_dimensions[col].width = wdt
    head = PatternFill("solid", fgColor="DDE7F0")
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = head
    for row in ws.iter_rows():
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="whole", operator="between", formula1="1", formula2="120", allow_blank=True,
                        showErrorMessage=True, error="Whole minutes from 1 to 120")
    ws.add_data_validation(dv)
    dv.add(f"G2:G{len(rows) + 1}")
    ws.freeze_panes = "D2"
    g = wb.create_sheet("rules")
    g.append(["rule"])
    for r in RULES:
        g.append([r])
    g.column_dimensions["A"].width = 120
    add_about_you(wb)
    wb.save(path)


def write_instructions(n):
    text = f"""# Writing instructions (human baseline)

Thank you for helping. The sheet has {n} exercise sessions. For each one, please do the job the
automated system does: write two short summaries for the physiotherapist and one message for the
patient. Another group of people will later rate these texts together with texts from other
methods, without being told which method wrote which text.

For each row:
1. Read **case_data**: the measured session data, the safety flags and the earlier sessions.
   These values are correct; use them as they are.
2. Read **approved_phrases**: the coaching phrases a physiotherapist approved for this session's
   faults. Use these for the patient message.
3. Write **assessment_summary**, **progress_summary** and **patient_message**.
4. Write **minutes_taken**: the whole minutes you spent on this row.

Rules (also in the "rules" sheet):
""" + "\n".join(f"- {r}" for r in RULES) + """

Please work on your own and use only the sheet: no web search and no AI tools, since the study
compares people with automated systems. Fill in the short **about_you** sheet too.
The data are from healthy volunteers or simulated sessions; no patient can be identified.
"""
    (HUMAN_DIR / "WRITER_INSTRUCTIONS.md").write_text(text, encoding="utf-8")


# ── import ────────────────────────────────────────────────────────────────────
def read_rows(path: Path) -> list[dict]:
    if path.suffix.lower() == ".csv":
        with open(path, encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=True)["cases"]
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h) for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if r and r[0]]


def as_minutes(v):
    try:
        x = float(v)
        return x if 0 < x <= 240 else None
    except (TypeError, ValueError):
        return None


def clean(v) -> str:
    return " ".join(str(v).split()) if v not in (None, "") else ""


def cmd_import(args):
    cfg = load_config(args.config)
    ref = Reference(cfg)
    plan = read_json(HUMAN_DIR / "cases.json") if (HUMAN_DIR / "cases.json").exists() else None
    if plan is None:
        raise SystemExit("No human/cases.json. Run: python human_baseline.py make")
    cases = ratable_cases()
    files = {f.stem.replace("writing_sheet_", ""): f for f in
             sorted(list((HUMAN_DIR / "filled").glob("*.xlsx")) + list((HUMAN_DIR / "filled").glob("*.csv")))}
    if not files:
        raise SystemExit("Put the returned sheets in human/filled/ first.")
    writers = plan["writers"] + sorted(w for w in files if w not in plan["writers"])
    out_dir = RESULTS_DIR / "runs" / SYSTEM
    if out_dir.exists() and any(out_dir.glob("*__r*.json")) and not args.force:
        raise SystemExit(f"{out_dir} already has imported texts. Use --force to import again.")
    if out_dir.exists():
        for f in out_dir.glob("*__r*.json"):
            f.unlink()
    out_dir.mkdir(parents=True, exist_ok=True)

    todo, gate_inputs, report, about = [], [], {}, {}
    for w, f in files.items():
        k = writers.index(w) + 1
        about[w] = read_about_you(f)
        report[w] = {"written": 0, "skipped": [], "minutes": [], "no_minutes": [], "duplicates": [],
                     "not_written": []}
        seen = set()
        for r in read_rows(f):
            cid = str(r.get("case_id") or "").strip()
            if cid not in cases or cid not in plan["cases"]:
                report[w]["skipped"].append(cid or "(blank case_id)")
                continue
            texts = {c: clean(r.get(c)) for c in TEXT_COLS}
            if not any(texts.values()):
                continue                       # counted below as not written, unless another row has it
            if cid in seen:
                # The same case twice (e.g. a row pasted again). Only the first is used, so its
                # minutes are not counted twice and no text is silently replaced.
                report[w]["duplicates"].append(cid)
                continue
            seen.add(cid)
            exp, ev = cases[cid]["meta"]["expected"], cases[cid]["event"]
            minutes = as_minutes(r.get("minutes_taken"))
            if minutes is None:
                report[w]["no_minutes"].append(cid)
            else:
                report[w]["minutes"].append(minutes)
            rid = str(uuid.uuid4())
            gate_inputs.append({
                "coaching_output": texts["patient_message"], "coaching_status": "pending_review",
                "rule_flags": exp["rule_flags"], "metrics": exp["metrics"], "case_numbers": case_numbers(ev),
                "session_id": (ev.get("session") or {}).get("session_id", 0), "request_id": rid,
                "assessment_summary": texts["assessment_summary"], "progress_summary": texts["progress_summary"],
                "quality_band": exp["quality_band"], "trend": exp["trend"], "agent_trace": [],
                "start_time": int(time.time() * 1000), "model": f"human writer {w}", "workflow_version": "human"})
            todo.append((cid, k, w, rid, minutes, texts))
            report[w]["written"] += 1
        # Every planned case this writer did not write counts as a run that was not done, the same
        # way an agent's failed run counts. Otherwise the human baseline would show 100% completed.
        report[w]["not_written"] = [cid for cid in plan["cases"] if cid in cases and cid not in seen]

    for (cid, k, w, rid, minutes, texts), res in zip(todo, ref.gate(gate_inputs)):
        rec = {"system": SYSTEM, "case": cid, "rep": k, "writer": w, "request_id": rid,
               # latency = the writer's own time for the case, so score.py reports it next to the agents' latency
               "latency_s": minutes * 60 if minutes is not None else None, "raw_texts": texts}
        if res["ok"]:
            rec.update(status="ok", payload=res["json"])
        else:
            rec.update(status="error", error=res["error"], payload=None)
        write_json(out_dir / f"{cid}__r{k}.json", rec)
    for w, r in report.items():
        k = writers.index(w) + 1
        for cid in r["not_written"]:
            write_json(out_dir / f"{cid}__r{k}.json",
                       {"system": SYSTEM, "case": cid, "rep": k, "writer": w, "status": "not_written",
                        "error": "the writer left this case empty", "latency_s": None, "payload": None})
    write_json(out_dir / "_system.json", {"name": SYSTEM, "type": "human", "writers": writers, "about": about,
                                          "notes": "people wrote the texts; each text passed through the real B7 gate"})
    write_time_report(report, about, args)
    print((RESULTS_DIR / "human_time.md").read_text(encoding="utf-8"))
    print(f"Imported {len(todo)} texts into {out_dir}. Next: python score.py, then python rating.py make")
    if any(r["duplicates"] for r in report.values()):
        print("WARNING: some sheets had the same case twice; see results/human_time.md.")


def write_time_report(report, about, args):
    lines = ["# Human baseline: time and labour cost", "",
             "Minutes are the writers' own record per case (reading the case data and writing all three texts).", "",
             "| Writer | Texts | Median min/case | Mean min/case | Total hours | Cost per case | Background |",
             "|---|---|---|---|---|---|---|"]
    all_min = []
    for w, r in report.items():
        mins = r["minutes"]
        all_min += mins
        med = f"{statistics.median(mins):.1f}" if mins else "–"
        mean = f"{statistics.mean(mins):.1f}" if mins else "–"
        hours = f"{sum(mins) / 60:.2f}" if mins else "–"
        cost = f"{statistics.mean(mins) / 60 * args.hourly_rate:.0f} {args.currency}" if mins and args.hourly_rate else "–"
        bg = ", ".join(f"{k}={v}" for k, v in about.get(w, {}).items()) or "about_you not filled in"
        lines.append(f"| {w} | {r['written']} | {med} | {mean} | {hours} | {cost} | {bg} |")
    if all_min:
        lines += ["", f"All writers: median {statistics.median(all_min):.1f} min per case over {len(all_min)} texts."]
    if args.hourly_rate:
        lines.append(f"Labour cost uses {args.hourly_rate:g} {args.currency} per hour (state where this rate comes from).")
    else:
        lines.append("No --hourly-rate given, so no labour cost. Re-run the import with --hourly-rate and --currency.")
    for w, r in report.items():
        if r["not_written"]:
            lines.append(f"- {w}: {len(r['not_written'])} cases not written (counted as not completed in "
                         f"results/summary.md): {', '.join(r['not_written'][:15])}")
        if r["duplicates"]:
            lines.append(f"- {w}: {len(r['duplicates'])} duplicate rows ignored (only the first row of each case "
                         f"is used; check which version the writer meant): {', '.join(r['duplicates'][:15])}")
        if r["skipped"]:
            lines.append(f"- {w}: {len(r['skipped'])} rows with an unknown or blank case_id: {', '.join(r['skipped'][:15])}")
        if r["no_minutes"]:
            lines.append(f"- {w}: {len(r['no_minutes'])} rows without minutes_taken: {', '.join(r['no_minutes'][:15])}")
    lines += ["", "Compare with the agents' latency and tokens in results/summary.md (the human row there shows the "
              "same minutes, in seconds)."]
    (RESULTS_DIR / "human_time.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--config")
    m.add_argument("--cases", type=int, default=30)
    m.add_argument("--writers", default="HW1,HW2")
    m.add_argument("--systems", help="AI systems whose completed cases to use; default = every system in results/runs")
    m.add_argument("--seed", type=int, default=5)
    i = sub.add_parser("import")
    i.add_argument("--config")
    i.add_argument("--hourly-rate", type=float, default=0.0, help="labour cost per hour, e.g. 1500")
    i.add_argument("--currency", default="LKR")
    i.add_argument("--force", action="store_true", help="replace texts imported earlier")
    args = ap.parse_args()
    cmd_make(args) if args.cmd == "make" else cmd_import(args)


if __name__ == "__main__":
    main()
