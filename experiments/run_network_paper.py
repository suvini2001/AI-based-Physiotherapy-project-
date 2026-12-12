"""
experiments/run_network_paper.py — every network-layer result the paper needs, in one go.

Paper numbering (the paper's E1-E3 are the angle experiments, so the network
experiments are N-numbered):

  N1-N6  idempotent sync, offline queue under loss, auth, chunk upload, request
         size, frame format        backend/tests/network_eval.py   (needs --db-url;
                                    otherwise the existing results are reused)
  N7     live monitoring under emulated links    experiments/e3_live_monitoring.py
  N7L    stability: 10 minutes at 256 kbit/s     (same script, --full only)
  N8     data volume                             experiments/n8_data_volume.py
  N9     offline queue drain over slow links     experiments/n9_sync_slow_link.py
  N10    access control against a running server scripts/security_check_live.py

Each runs in its own process (each starts its own temporary server and SQLite
database with fictional data; your database is never touched).

  python experiments/run_network_paper.py --quick      # ~5 min smoke test, numbers NOT for the paper
  python experiments/run_network_paper.py              # paper run, ~25 min
  python experiments/run_network_paper.py --full --db-url postgresql://physio:PW@localhost:5432/physio
                                                       # + N1-N6 rerun on PostgreSQL and the 10-minute N7L

Outputs (results_network/):
  paper_network.md          all tables in one place, with the run settings
  paper_network_tables.tex  IEEE-style LaTeX tables to \\input{} in the paper
  plus each experiment's own files (n7_live.*, n8_data_volume.*, n9_sync.*, n10_security.*)
"""
import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results_network"
PY = sys.executable


def run(cmd, label):
    print(f"\n=== {label}: {' '.join(str(c) for c in cmd[1:])}")
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=ROOT)
    dt = time.perf_counter() - t0
    print(f"=== {label} finished in {dt:.0f} s (exit {p.returncode})")
    return {"label": label, "exit": p.returncode, "seconds": round(dt)}


def load_json(name):
    path = OUT / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def load_csv(name):
    path = OUT / name
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def tex_escape(s):
    return str(s).replace("%", r"\%").replace("_", r"\_").replace("&", r"\&").replace("~", r"\textasciitilde{}")


def tex_table(label, caption, cols, header, rows, note=None, wide=False):
    env = "table*" if wide else "table"           # table*: spans both columns
    width = r"\textwidth" if wide else r"\columnwidth"
    out = [r"\begin{" + env + "}[t]", r"\caption{" + caption + "}", r"\label{" + label + "}", r"\centering",
           r"\footnotesize", r"\setlength{\tabcolsep}{4pt}",
           r"\resizebox{" + (r"0.85\textwidth" if wide else width) + "}{!}{%",   # fits the column (needs graphicx)
           r"\begin{tabular}{" + cols + "}", r"\hline",
           " & ".join(header) + r" \\", r"\hline"]
    out += [" & ".join(tex_escape(c) for c in r) + r" \\" for r in rows]
    out += [r"\hline", r"\end{tabular}}"]
    if note:
        out.append(r"\par\vspace{2pt}\parbox{" + (r"0.85\textwidth" if wide else width) + "}{\\scriptsize " + note + "}")
    out.append(r"\end{" + env + "}")
    return "\n".join(out)


def _section_0(md, tex):
    # ---- N1/N2
        n2 = load_csv("n2_fault_injection.csv")
        if n2:
            md.append("## N2 Delivery under link failure (idempotent vs. new id per try)\n")
            md.append("| loss rate | idempotent: lost / duplicates | baseline: lost / duplicates | tries per session |")
            md.append("|---|---|---|---|")
            by = {}
            for r in n2:
                by.setdefault(r["loss_rate"], {})["idem" if r["mode"].startswith("idempotent") else "base"] = r
            rows = []
            for loss, d in sorted(by.items(), key=lambda kv: float(kv[0])):
                i, b = d.get("idem", {}), d.get("base", {})
                md.append(f"| {float(loss):.0%} | {i.get('lost')} / {i.get('duplicates')} | {b.get('lost')} / {b.get('duplicates')} "
                          f"| {i.get('attempts_per_session')} |")
                rows.append([f"{float(loss):.0%}", f"{i.get('lost')} / {i.get('duplicates')}",
                             f"{b.get('lost')} / {b.get('duplicates')}", i.get("attempts_per_session")])
            sessions = n2[0].get("queued", "")
            md.append(f"\n{sessions} sessions per row. Source: network_results.md (backend/tests/network_eval.py).\n")
            tex.append(tex_table("tab:n2", f"Offline delivery under simulated link failure ({sessions} sessions)",
                                 "lccc", ["Loss", "Idempotent lost / dup.", "Baseline lost / dup.", "Tries/session"], rows,
                                 "Half the failures drop the request, half drop the reply after the server stored the "
                                 "session. Baseline: a new id on every try."))



def _section_1(md, tex):
    # ---- N7
        n7 = load_json("n7_live.json")
        if n7:
            md.append("## N7 Live monitoring under emulated links\n")
            md.append("| link | delay / jitter / cap | stalls | delivered | e2e p50 | e2e p95 | reps delivered | worst level | to doctor |")
            md.append("|---|---|---|---|---|---|---|---|---|")
            rows = []
            for r in n7["rows"]:
                cap = f"{r['kbps']} kbit/s" if r["kbps"] else "none"
                md.append(f"| {r['profile']} | {r['delay_ms']} / {r['jitter_ms']} ms / {cap} | {r['stall'] or '—'} | "
                          f"{r['delivered_pct']}% | {r['e2e_p50_ms']} ms | {r['e2e_p95_ms']} ms | "
                          f"{r['reps_delivered']}/{r['reps_sent']} | {r['worst_level']} | {r['doctor_kbps']} kbit/s |")
                rows.append([r["profile"], f"{r['delay_ms']} ms, {cap}" + (", stalls" if r["stall"] else ""),
                             f"{r['delivered_pct']}", f"{r['e2e_p50_ms']} / {r['e2e_p95_ms']}",
                             f"{r['reps_delivered']}/{r['reps_sent']}", r["worst_level"], r["doctor_kbps"]])
            dur = n7["rows"][0]["duration_s"] if n7["rows"] else ""
            md.append(f"\n{dur:.0f} s per link, 10 frames/s published (first 2 s are warm-up and left out of the delay figures). End-to-end delay is publisher → server → "
                      "doctor on one clock. Delivered = share of published frames the doctor received (the server "
                      "skips stale frames on purpose). Every rep event must arrive.\n")
            tex.append(tex_table("tab:n7", "Live monitoring under emulated network links", "llrrcrr",
                                 ["Link", "Delay, cap", "Frames (\\%)", "Delay p50/p95 (ms)", "Reps", "Level", "kbit/s"], rows,
                                 f"{dur:.0f}\\,s per link at 10 frames/s. Delay measured publisher to clinician on one clock. "
                                 "Level: worst quality level reached (0 = full).", wide=True))
        n7l = load_json("n7_long.json")
        if n7l and n7l.get("rows"):
            r = n7l["rows"][0]
            md.append(f"**N7L stability:** {r['duration_s']:.0f} s at {r['kbps']} kbit/s: delivered {r['delivered_pct']}%, "
                      f"reps {r['reps_delivered']}/{r['reps_sent']}, reconnects {r['reconnects']}, "
                      f"crashed: {r['crashed']}.\n")



def _section_2(md, tex):
    # ---- N8
        n8 = load_json("n8_data_volume.json")
        if n8:
            md.append("## N8 Data volume\n")
            md.append(f"Skeleton content: {n8.get('skeleton_source')}. On the wire = WebSocket bytes after compression, TLS excluded.\n")
            md.append("| level | frames/s | doctor receives (kbit/s) | patient sends (kbit/s) | per minute to doctor |")
            md.append("|---|---|---|---|---|")
            rows = []
            for r in n8["live"]:
                md.append(f"| {r['level']} | {r['frames_per_s']} | {r['kbit_per_s']} | {r['publisher_kbit_per_s']} | {r['wire_kB_per_min']} kB |")
                rows.append([f"Telemetry, level {r['level']}", r["frames_per_s"], r["kbit_per_s"], r["wire_kB_per_min"]])
            j = n8["browser_jpeg"]
            if "kbit_per_s" in j:
                k17 = j["kbit_per_s"].get("17") or j["kbit_per_s"].get(17)
                m17 = j["kB_per_min"].get("17") or j["kB_per_min"].get(17)
                md.append(f"\nBrowser configuration (JPEG frames, median {j['median_bytes']} B, {j['video']}): "
                          f"{k17} kbit/s at 17 frames/s ({m17} kB/min).\n")
                rows.append(["Browser mode, JPEG frames", 17, k17, m17])
            rec = {r["reps"]: r for r in n8["stored"]["session_records"]}
            r10 = rec.get(10) or rec.get("10")
            if r10:
                md.append(f"Session record, 10 reps: {r10['json_bytes']} B ({r10['gzip_bytes']} B gzip). "
                          f"One minute of skeleton recording: {n8['stored']['skeleton_minute']['gzip_bytes']} B gzip.\n")
            m = n8["month"]
            md.append("Per patient per month (" + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in m["assumptions"].items()) + "): "
                      + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in m.items() if k != "assumptions") + ".\n")
            tex.append(tex_table("tab:n8", "Data sent to the clinician per stream", "lrrr",
                                 ["Stream", "Frames/s", "kbit/s", "kB/min"], rows,
                                 "Telemetry: WebSocket bytes on the wire after compression (TLS excluded), real "
                                 "landmark recording. Browser mode: 640$\\times$480 JPEG, quality 0.7."
                                 + (f" Session record (10 reps): {r10['json_bytes']}\\,B." if r10 else "")))



def _section_3(md, tex):
    # ---- N9
        n9 = load_json("n9_sync.json")
        if n9:
            md.append("## N9 Offline queue drain over slow links (real laptop uploader)\n")
            md.append("| link | sessions | drain time | tries/session | timeouts | answered duplicate | lost | stored twice | queue left |")
            md.append("|---|---|---|---|---|---|---|---|---|")
            rows = []
            for r in n9["rows"]:
                md.append(f"| {r['label']} | {r['sessions']} | {r['drain_s']} s | {r['tries_per_session']} | {r['timeouts']} | "
                          f"{r['answered_duplicate']} | {r['lost']} | {r['duplicates_on_server']} | {r['queue_left']} |")
                rows.append([r["label"], r["sessions"], r["drain_s"], r["tries_per_session"], r["timeouts"],
                             r["answered_duplicate"], r["lost"], r["duplicates_on_server"]])
            md.append("\nThe 'outage' link freezes 7 s of every 10 s, longer than the uploader's 5 s timeout, so some "
                      "uploads are stored but their reply is lost; the retry must be answered 'duplicate'.\n")
            tex.append(tex_table("tab:n9", "Uploading a queue of sessions after an outage", "lrrrrrrr",
                                 ["Link", "Sess.", "Time (s)", "Tries", "Timeouts", "Dup.", "Lost", "Twice"], rows,
                                 "Real laptop uploader with its 5\\,s timeout and 2--60\\,s back-off. Dup.: retries the "
                                 "server answered as already stored."))



def _section_4(md, tex):
    # ---- N10
        n10 = load_json("n10_security.json")
        if n10:
            passed = sum(c["passed"] for c in n10["checks"])
            md.append(f"## N10 Access control\n\n{passed} of {len(n10['checks'])} checks passed against `{n10['server']}`:\n")
            md += [f"- {'PASS' if c['passed'] else 'FAIL'} {c['check']}. {c['name']}" for c in n10["checks"]]
            md.append("")




def build_report(settings, steps):
    md, tex = [], []
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    md.append("# Network layer results for the paper\n")
    md.append(f"Built {stamp} by experiments/run_network_paper.py. Machine: {platform.platform()}, "
              f"Python {platform.python_version()}. Settings: {json.dumps(settings)}.\n")
    if settings.get("quick"):
        md.append("> **QUICK RUN — short durations, do not put these numbers in the paper.**\n")
    md.append("| step | exit | seconds |\n|---|---|---|")
    md += [f"| {s['label']} | {s['exit']} | {s['seconds']} |" for s in steps]
    md.append("")

    for section in (_section_0, _section_1, _section_2, _section_3, _section_4):
        try:
            section(md, tex)
        except Exception as e:      # one unreadable result must not lose the others
            md.append(f"> Could not build a section ({section.__name__}): {type(e).__name__}: {e}\n")

    md.append("## Limits to state in the paper\n")
    md.append("- N7–N9 links are emulated on one machine (delay, jitter, bandwidth cap, stalls); packet loss is "
              "modelled as stalls because TCP retransmits lost packets. Real-network runs: use --url on a tethered laptop.")
    md.append("- Delay excludes camera capture and pose estimation; it is the network path only.")
    md.append("- Data volume excludes TLS and TCP/IP headers (roughly 5-10% more for small messages).")
    md.append("- Fictional data, one patient and one clinician at a time.\n")

    (OUT / "paper_network.md").write_text("\n".join(md), encoding="utf-8")
    (OUT / "paper_network_tables.tex").write_text(
        "% Generated by experiments/run_network_paper.py on " + stamp
        + "\n% Needs \\usepackage{graphicx} (IEEEtran templates load it)."
        + ("\n% QUICK RUN: not for the paper" if settings.get("quick") else "") + "\n\n" + "\n\n".join(tex) + "\n", encoding="utf-8")
    print(f"\nWritten {OUT / 'paper_network.md'} and {OUT / 'paper_network_tables.tex'}")


def main():
    ap = argparse.ArgumentParser(description="Run every network experiment the paper needs")
    ap.add_argument("--quick", action="store_true", help="short smoke run (not for the paper)")
    ap.add_argument("--full", action="store_true", help="also the 10-minute 256 kbit/s stability run")
    ap.add_argument("--db-url", default=os.getenv("NETWORK_EVAL_DB_URL"), help="PostgreSQL for N1-N6")
    ap.add_argument("--video", default=str(ROOT / "Project-demo.mp4"))
    ap.add_argument("--only", nargs="+", choices=["n1-6", "n7", "n7l", "n8", "n9", "n10"])
    ap.add_argument("--report-only", action="store_true", help="rebuild the tables from existing results")
    args = ap.parse_args()

    live_s = 15 if args.quick else 60
    level_s = 10 if args.quick else 60
    n9_sessions = 10 if args.quick else 50
    settings = {"quick": args.quick, "n7_seconds_per_link": live_s, "n8_seconds_per_level": level_s,
                "n9_sessions": n9_sessions, "full": args.full}
    want = set(args.only or ["n1-6", "n7", "n8", "n9", "n10"] + (["n7l"] if args.full else []))
    OUT.mkdir(exist_ok=True)
    steps = []
    if not args.report_only:
        if "n1-6" in want:
            if args.db_url:
                steps.append(run([PY, "backend/tests/network_eval.py", "--db-url", args.db_url], "N1-N6"))
            else:
                print("\n=== N1-N6: no --db-url, reusing results_network/network_results.md")
        if "n7" in want:
            for f in ("n7_live.json",):
                (OUT / f).unlink(missing_ok=True)
            steps.append(run([PY, "experiments/e3_live_monitoring.py", "--profiles", "lan", "4g", "3g", "256k", "64k",
                              "2g", "2g-weak", "flaky", "--duration", str(live_s)], "N7"))
        if "n7l" in want:
            keep = OUT / "n7_live.json"
            saved = keep.read_text(encoding="utf-8") if keep.exists() else None
            steps.append(run([PY, "experiments/e3_live_monitoring.py", "--profiles", "256k", "--duration",
                              "60" if args.quick else "600", "--label", "256k-long"], "N7L"))
            if keep.exists():
                (OUT / "n7_long.json").write_text(keep.read_text(encoding="utf-8"), encoding="utf-8")
            if saved:
                keep.write_text(saved, encoding="utf-8")
        if "n8" in want:
            steps.append(run([PY, "experiments/n8_data_volume.py", "--duration", str(level_s), "--video", args.video], "N8"))
        if "n9" in want:
            (OUT / "n9_sync.json").unlink(missing_ok=True)
            steps.append(run([PY, "experiments/n9_sync_slow_link.py", "--sessions", str(n9_sessions)], "N9"))
        if "n10" in want:
            steps.append(run([PY, "scripts/security_check_live.py", "--local"], "N10"))
    build_report(settings, steps)
    failed = [s for s in steps if s["exit"] != 0]
    if failed:
        print("Some steps reported a failure: " + ", ".join(s["label"] for s in failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
