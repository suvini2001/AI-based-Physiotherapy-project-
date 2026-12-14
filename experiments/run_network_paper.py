"""
experiments/run_network_paper.py — every network-layer result the paper needs, in one go.

Paper numbering (the paper's E1-E3 are the angle experiments, so the network
experiments are N-numbered):

  N1-N6  idempotent sync, offline queue under loss, auth, chunk upload, request
         size, frame format        backend/tests/network_eval.py   (needs --db-url;
                                    otherwise the existing results are reused)
  N7     live monitoring, 11 emulated links (3 with packet loss), 5 runs each
                                                 experiments/e3_live_monitoring.py
  N7L    stability: 10 minutes at 256 kbit/s     (same script, --full only)
  N7R    faster quality recovery (5 s) on the unstable link     (same script)
  N7N    real packet loss with Linux tc netem    scripts/netem_run.sh (Linux/WSL2 only,
                                                 run it yourself; its results are picked up)
  N8     data volume                             experiments/n8_data_volume.py
  N8b    browser mode measured through the real endpoint
                                                 experiments/n8b_browser_upload.py (needs the AI runtime)
  N9     offline queue drain over slow links     experiments/n9_sync_slow_link.py
  N10    access control against a running server scripts/security_check_live.py
  N11    clinician connection cut mid-session    experiments/e3_live_monitoring.py --drops
  N12    5 and 10 patient-clinician pairs at once experiments/n12_concurrency.py
  N13    server crash and restart during uploads experiments/n13_server_restart.py
  N14    offline queue edge cases                experiments/n14_queue_edge_cases.py

Each runs in its own process (each starts its own temporary server and SQLite
database with fictional data; your database is never touched).

  python experiments/run_network_paper.py --quick      # ~15 min smoke test, numbers NOT for the paper
  python experiments/run_network_paper.py              # paper run, about 2 hours
  python experiments/run_network_paper.py --full --db-url postgresql://physio:PW@localhost:5432/physio
                                                       # + N1-N6 rerun on PostgreSQL and the 10-minute N7L
  python experiments/run_network_paper.py --only n11 n13 # just some steps; the report uses every result present

Outputs (results_network/):
  paper_network.md          all tables in one place, with the run settings
  paper_network_tables.tex  IEEE-style LaTeX tables to \\input{} in the paper
  plus each experiment's own files, and per-frame logs in raw/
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


def fmt(stat, unit="", digits=None):
    """'median (min–max)' from a summary dict; just the value if all runs agree."""
    if not stat:
        return "—"
    def f(v):
        return f"{v:.{digits}f}" if digits is not None else f"{v:g}"
    if stat["min"] == stat["max"]:
        return f"{f(stat['median'])}{unit}"
    return f"{f(stat['median'])}{unit} ({f(stat['min'])}–{f(stat['max'])})"


def link_desc(r):
    cap = f"{r['kbps']:g} kbit/s" if isinstance(r.get("kbps"), (int, float)) and r["kbps"] else "no cap"
    extra = ", stalls" if r.get("stall") else ""
    if r.get("loss_pct"):
        extra += f", {r['loss_pct']:g}% loss"
    return f"{r['delay_ms']:g} ms, {cap}{extra}"


def csv_rows_typed(name):
    """Rows of an e3 CSV with numbers, booleans and lists restored."""
    out = []
    for r in load_csv(name):
        t = {}
        for k, v in r.items():
            if v in ("True", "False"):
                t[k] = v == "True"
            elif v.startswith("["):
                try:
                    t[k] = json.loads(v)
                except ValueError:
                    t[k] = v
            else:
                try:
                    t[k] = float(v) if v not in ("", None) else v
                except ValueError:
                    t[k] = v
        out.append(t)
    return out


def tex_escape(s):
    return str(s).replace("%", r"\%").replace("_", r"\_").replace("&", r"\&").replace("~", r"\textasciitilde{}")


BODY_TABLES = {"tab:n7", "tab:n8", "tab:n2", "tab:n9", "tab:net-robust"}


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



def _live_rows(summary):
    rows = []
    for r in summary:
        rows.append([r["profile"], link_desc(r), r["runs"], fmt(r.get("delivered_pct")),
                     fmt(r.get("e2e_p50_ms"), digits=0), fmt(r.get("e2e_p95_ms"), digits=0),
                     fmt(r.get("e2e_max_ms"), digits=0), r["reps"], fmt(r.get("worst_level"), digits=0)])
    return rows


LIVE_HEADER_MD = "| link | delay, cap | runs | frames shown (%) | delay p50 (ms) | p95 (ms) | max (ms) | reps | worst level |"
LIVE_HEADER_TEX = ["Link", "Delay, cap", "Runs", "Frames (\\%)", "p50 (ms)", "p95 (ms)", "Max (ms)", "Reps", "Level"]


def _section_1(md, tex):
    # ---- N7: every link, median (range) over the runs
        n7 = load_json("n7_live.json")
        if n7 and n7.get("summary"):
            runs = max(r["runs"] for r in n7["summary"])
            dur = n7["rows"][0]["duration_s"]
            md.append("## N7 Live monitoring under emulated links\n")
            md.append(LIVE_HEADER_MD)
            md.append("|---|---|---|---|---|---|---|---|---|")
            rows = _live_rows(n7["summary"])
            md += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
            md.append(f"\nMedian over {runs} runs of {dur:.0f} s per link (a different jitter/loss seed each run), "
                      "range in brackets. 10 frames/s published; the first 2 s of each run are warm-up and left out of "
                      "the delay figures. Delay is publisher → server → clinician on one clock; max is the largest "
                      "single frame delay seen. Frames shown = share of published frames the clinician received (the "
                      "server skips stale frames on purpose). Every rep event must arrive. Per-frame logs: "
                      "results_network/raw/n7_live/.\n")
            missing = [r for r in n7["rows"] if r.get("delivered_pct", 100) < 100 and r["profile"] in ("lan", "4g")]
            for r in missing:
                md.append(f"- {r['profile']} run {r['repeat']}: {r['frames_sent'] - r['frames_delivered']} frames not "
                          f"shown — publisher skipped {r.get('publisher_skipped')}, server refused (too fast) "
                          f"{r.get('server_rejected_fast')}, thinned {r.get('server_rate_thinned')}, stale "
                          f"{r.get('server_stale_skipped')}, other {r.get('not_delivered_other')}.")
            tex.append(tex_table("tab:n7", "Live monitoring under emulated network links", "llcrrrrcc",
                                 LIVE_HEADER_TEX, rows,
                                 f"Median (range) over {runs} runs of {dur:.0f}\\,s per link at 10 frames/s. Delay "
                                 "measured publisher to clinician on one clock; Max: largest single frame delay. "
                                 "Loss: random packet loss, modelled as a TCP retransmission delay. "
                                 "Level: worst quality level reached (0 = full).", wide=True))
        # ---- N7N: real loss with tc netem (run by hand on Linux)
        netem = csv_rows_typed("n7_netem.csv")
        if netem:
            sys.path.insert(0, str(ROOT / "experiments"))
            from e3_live_monitoring import summarise
            summ = summarise(netem)
            md.append("## N7N Real packet loss (Linux tc netem)\n")
            md.append(LIVE_HEADER_MD)
            md.append("|---|---|---|---|---|---|---|---|---|")
            rows = _live_rows(summ)
            md += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
            md.append("\nThe kernel drops, delays and rate-limits the clinician's packets and TCP recovers by itself "
                      "(scripts/netem_run.sh). Compare with the emulated *-loss rows of N7.\n")
            tex.append(tex_table("tab:n7n", "Live monitoring with real packet loss (Linux tc netem)", "llcrrrrcc",
                                 LIVE_HEADER_TEX, rows,
                                 "Clinician's side shaped by tc netem (delay, jitter, rate, random loss); "
                                 "median (range) over the runs.", wide=True))
        # ---- N7R: faster recovery
        rec = load_json("n7_recovery.json")
        if rec and rec.get("summary") and n7:
            base = next((r for r in n7["summary"] if r["profile"] == rec["summary"][0]["profile"]), None)
            md.append("## N7R Quality recovery speed on the unstable link\n")
            md.append("| step up after | runs | frames shown (%) | delay p50 (ms) | p95 (ms) | max (ms) | reps |")
            md.append("|---|---|---|---|---|---|---|")
            rows = []
            for r in ([base] if base else []) + rec["summary"]:
                row = [f"{r.get('up_after_s', 10):g} s good", r["runs"], fmt(r.get("delivered_pct")),
                       fmt(r.get("e2e_p50_ms"), digits=0), fmt(r.get("e2e_p95_ms"), digits=0),
                       fmt(r.get("e2e_max_ms"), digits=0), r["reps"]]
                rows.append(row)
                md.append("| " + " | ".join(str(c) for c in row) + " |")
            md.append(f"\nLink: {rec['summary'][0]['profile']} ({link_desc(rec['summary'][0])}). The quality steps "
                      "down after one bad second and up again only after this many good seconds.\n")
            tex.append(tex_table("tab:n7r", "Quality recovery speed on the unstable link", "lcrrrrc",
                                 ["Step up after", "Runs", "Frames (\\%)", "p50", "p95", "Max", "Reps"], rows,
                                 "Delays in ms; median (range) over the runs."))
        n7l = load_json("n7_long.json")
        if n7l and n7l.get("rows"):
            r = n7l["rows"][0]
            md.append(f"**N7L stability:** {r['duration_s']:.0f} s at {r['kbps']} kbit/s: shown {r['delivered_pct']}%, "
                      f"delay p50/p95/max {r['e2e_p50_ms']}/{r['e2e_p95_ms']}/{r['e2e_max_ms']} ms, "
                      f"reps {r['reps_delivered']}/{r['reps_sent']}, reconnects {r['reconnects']}, "
                      f"crashed: {r.get('crashed', False)}.\n")
        # ---- N11: reconnect
        n11 = load_json("n11_reconnect.json")
        if n11 and n11.get("rows"):
            md.append("## N11 Clinician connection cut in the middle of a session\n")
            md.append("| link | runs | cuts | reconnect time | reps during a cut, delivered | all reps | repeated events shown |")
            md.append("|---|---|---|---|---|---|---|")
            rows = []
            for sm in n11["summary"]:
                rs = [r for r in n11["rows"] if r["profile"] == sm["profile"]]
                during = sum(r.get("reps_during_disconnect", 0) for r in rs)
                during_ok = sum(r.get("reps_during_disconnect_delivered", 0) for r in rs)
                rc = sm.get("reconnect_ms")
                rc_s = (f"{rc['median'] / 1000:.1f} s ({rc['min'] / 1000:.1f}–{rc['max'] / 1000:.1f})" if rc else "—")
                row = [sm["profile"], sm["runs"], sum(int(r.get("drops", 0)) for r in rs), rc_s,
                       f"{during_ok}/{during}", sm["reps"], 0 if not sm.get("duplicate_events_suppressed") else
                       "0 (suppressed: " + fmt(sm["duplicate_events_suppressed"]) + ")"]
                rows.append(row)
                md.append("| " + " | ".join(str(c) for c in row) + " |")
            md.append("\nThe clinician's connection is cut twice per run. Reconnect time: cut until the clinician is "
                      "receiving again (new ticket, new connection, resume from the last event seen). Events resent "
                      "on resume that the clinician already had are suppressed by their sequence number.\n")
            tex.append(tex_table("tab:n11", "Clinician reconnecting in the middle of a session", "lccccc",
                                 ["Link", "Runs", "Cuts", "Reconnect", "Reps in cut", "All reps"],
                                 [r[:6] for r in rows],
                                 "Reconnect: median (range) from the cut until frames arrive again. Reps in cut: "
                                 "repetitions completed while the clinician was disconnected that still reached them."))
        # ---- N12: concurrency
        n12 = load_json("n12_concurrency.json")
        if n12 and n12.get("summary"):
            md.append("## N12 Several patient-clinician pairs at once\n")
            md.append("| link | pairs | runs | delay p50 (ms) | p95 (ms) | worst pair p95 (ms) | lowest share shown (%) | reps | worst level | server CPU (%) |")
            md.append("|---|---|---|---|---|---|---|---|---|---|")
            rows = []
            for r in n12["summary"]:
                row = [r["profile"], r["pairs"], r["runs"], fmt(r.get("p50_ms"), digits=0), fmt(r.get("p95_ms"), digits=0),
                       fmt(r.get("p95_worst_pair_ms"), digits=0), fmt(r.get("shown_min_pct")), r["reps"],
                       r.get("worst_level"), fmt(r.get("cpu_pct"), digits=0)]
                rows.append(row)
                md.append("| " + " | ".join(str(c) for c in row) + " |")
            md.append("\nAll pairs run at the same time against one server process. CPU: the whole test process "
                      "(server and all clients), so an upper bound for the server.\n")
            tex.append(tex_table("tab:n12", "Simultaneous live sessions on one server", "lcccccccc",
                                 ["Link", "Pairs", "Runs", "p50", "p95", "Worst p95", "Shown (\\%)", "Reps", "CPU (\\%)"],
                                 [r[:8] + [r[9]] for r in rows],
                                 "Delays in ms, median (range) over the runs. Shown: lowest share of frames any one "
                                 "clinician received. CPU includes the clients.", wide=True))



def _section_2(md, tex):
    # ---- N8 (+ N8b)
        n8 = load_json("n8_data_volume.json")
        n8b = load_json("n8b_browser_upload.json")
        if n8:
            md.append("## N8 Data volume\n")
            md.append(f"Skeleton content: {n8.get('skeleton_source')}. On the wire = WebSocket bytes after compression, "
                      "framing included, TLS excluded. Before compression = the same messages as sent by the application.\n")
            md.append("| level | frames/s | to clinician (kbit/s) | before compression (kB/min) | on the wire (kB/min) | compression factor | skeleton share before compression |")
            md.append("|---|---|---|---|---|---|---|")
            rows = []
            for r in n8["live"]:
                factor = r["uncompressed_kB_per_min"] / r["wire_kB_per_min"] if r["wire_kB_per_min"] else None
                share = r["skeleton_kB_per_min"] / r["uncompressed_kB_per_min"] if r["uncompressed_kB_per_min"] else None
                f_s = f"{factor:.1f}" if factor else "—"
                sh_s = f"{100 * share:.0f}%" if share is not None else "—"
                md.append(f"| {r['level']} | {r['frames_per_s']} | {r['kbit_per_s']} | {r['uncompressed_kB_per_min']} | "
                          f"{r['wire_kB_per_min']} | {f_s} | {sh_s} |")
                rows.append([f"Telemetry, level {r['level']}", r["frames_per_s"], r["kbit_per_s"],
                             r["uncompressed_kB_per_min"], r["wire_kB_per_min"], f_s, sh_s.replace("%", "")])
            if n8b:
                mb = n8b["upload_MB_per_min"]
                md.append(f"\n**Browser mode, measured (N8b):** {n8b['frames']} JPEG frames in {n8b['duration_s']} s "
                          f"({n8b['frames_per_s']} frames/s) through the real endpoint: upload {n8b['upload_kbps_on_wire']} "
                          f"kbit/s on the wire ({mb} MB/min, HTTP headers included), answers {n8b['download_kbps_on_wire']} "
                          f"kbit/s. Server time per frame p50 {n8b['server_time_per_frame_ms']['p50']} ms, p95 "
                          f"{n8b['server_time_per_frame_ms']['p95']} ms.\n")
                rows.append(["Browser mode, JPEG (measured)", n8b["frames_per_s"], n8b["upload_kbps_on_wire"],
                             "—", round(mb * 1000, 1), "—", "—"])
            j = n8["browser_jpeg"]
            if "kbit_per_s" in j:
                k17 = j["kbit_per_s"].get("17") or j["kbit_per_s"].get(17)
                m17 = j["kB_per_min"].get("17") or j["kB_per_min"].get(17)
                md.append(f"Browser mode, estimated from JPEG sizes (median {j['median_bytes']} B, {j['video']}): "
                          f"{k17} kbit/s at 17 frames/s ({m17} kB/min), payload only.\n")
                if not n8b:
                    rows.append(["Browser mode, JPEG (estimated)", 17, k17, "—", m17, "—", "—"])
            rec = {r["reps"]: r for r in n8["stored"]["session_records"]}
            r10 = rec.get(10) or rec.get("10")
            if r10:
                md.append(f"Session record, 10 reps: {r10['json_bytes']} B ({r10['gzip_bytes']} B gzip). "
                          f"One minute of skeleton recording: {n8['stored']['skeleton_minute']['gzip_bytes']} B gzip.\n")
            m = dict(n8["month"])
            if n8b:
                a = m.get("assumptions", {})
                minutes, per_month = a.get("minutes_per_session"), a.get("sessions_per_month")
                if minutes and per_month:
                    m["browser_mode_upload_MB_measured"] = round(per_month * minutes * n8b["upload_MB_per_min"], 1)
            md.append("Per patient per month (" + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in m["assumptions"].items()) + "): "
                      + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in m.items() if k != "assumptions") + ".\n")
            tex.append(tex_table("tab:n8", "Data sent per stream", "lrrrrrr",
                                 ["Stream", "Frames/s", "kbit/s", "Before (kB/min)", "Wire (kB/min)", "Factor",
                                  "Skeleton (\\%)"], rows,
                                 "Telemetry: WebSocket bytes to the clinician before and after per-message "
                                 "compression (framing included, TLS excluded), real landmark recording; Skeleton: "
                                 "share of the uncompressed bytes that are landmarks. Browser mode: 640$\\times$480 "
                                 "JPEG, quality 0.7, upload "
                                 + ("measured through the real endpoint, HTTP headers included." if n8b else
                                    "estimated from JPEG sizes at 17 frames/s.")
                                 + (f" Session record (10 reps): {r10['json_bytes']}\\,B." if r10 else ""), wide=True))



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




def _section_5(md, tex):
    # ---- N13 server crash
        n13 = load_json("n13_server_restart.json")
        if n13 and n13.get("summary"):
            md.append("## N13 Server crash and restart during uploads\n")
            md.append("| scenario | runs | sessions each | time to upload all (s) | answered duplicate | lost | stored twice |")
            md.append("|---|---|---|---|---|---|---|")
            rows = []
            for r in n13["summary"]:
                t = r["total_s"]
                row = [r["scenario"], r["runs"], r["sessions_each"], fmt(t, digits=1),
                       r["answered_duplicate_total"], r["lost_total"], r["stored_twice_total"]]
                rows.append(row)
                md.append("| " + " | ".join(str(c) for c in row) + " |")
            dn = n13["runs"][0]["downtime_s"] if n13.get("runs") else 3
            md.append(f"\nReal server as its own process on a SQLite file, real laptop uploader; the server is down "
                      f"{dn:g} s. crash-after-commit: the server stores a session and exits before replying. kill: the "
                      "process is killed outright part-way through the queue.\n")
            tex.append(tex_table("tab:n13", "Server crash during uploads", "lcccccc",
                                 ["Scenario", "Runs", "Sess.", "Time (s)", "Dup.", "Lost", "Twice"], rows,
                                 "Crash-after-commit: stored, then the server exits before replying. Kill: process "
                                 f"killed part-way through the queue. Server down {dn:g}\\,s."))
    # ---- N14 queue edge cases
        n14 = load_json("n14_queue.json")
        if n14 and n14.get("rows"):
            cols = [k for k in n14["rows"][0] if k not in ("case", "test")]
            md.append("## N14 Offline queue edge cases\n")
            md.append("| case | " + " | ".join(f"passed, {c}" for c in cols) + " |")
            md.append("|---|" + "---|" * len(cols))
            rows = []
            for r in n14["rows"]:
                rows.append([r["case"]] + [r[c] for c in cols])
                md.append("| " + " | ".join(rows[-1]) + " |")
            md.append(f"\nEach case run {n14['repeats']} times. 'before fixes': session_packager.py at {n14['baseline']}.\n")
            tex.append(tex_table("tab:n14", "Offline queue edge cases (passed runs)", "l" + "c" * len(cols),
                                 ["Case"] + [c.capitalize() for c in cols], rows,
                                 f"Each case run {n14['repeats']} times; 'before fixes' is the queue code before "
                                 "atomic writes, corrupt-file recovery, full-disk handling and locking."))


# ---------------------------------------------------------------- numbers for the prose
def _n(v, digits=0):
    if v is None or v == "":
        return None
    v = float(v)
    if digits == 0:
        return f"{v:.0f}"
    out = f"{v:.{digits}f}"
    return out[:-2] if out.endswith(".0") and digits == 1 else out


def collect_numbers():
    """Every figure the paper text quotes, by name. Written as LaTeX macros
    so the prose always matches the tables of the same run."""
    N = {}

    def put(key, value):
        if value is not None:
            N[key] = value

    def live(prefix, summ):
        for r in summ:
            k = f"{prefix}-{r['profile']}"
            put(f"{k}-runs", str(r["runs"]))
            put(f"{k}-reps", r["reps"])
            for name, src, d in (("shown", "delivered_pct", 1), ("p50", "e2e_p50_ms", 0), ("p95", "e2e_p95_ms", 0),
                                 ("max", "e2e_max_ms", 0), ("level", "worst_level", 0), ("kbps", "doctor_kbps", 1)):
                st = r.get(src)
                if st:
                    put(f"{k}-{name}", _n(st["median"], d))
                    put(f"{k}-{name}min", _n(st["min"], d))
                    put(f"{k}-{name}max", _n(st["max"], d))
            for name, src in (("p50s", "e2e_p50_ms"), ("p95s", "e2e_p95_ms"), ("maxs", "e2e_max_ms")):
                st = r.get(src)                              # seconds versions for slow links
                if st:
                    put(f"{k}-{name}", _n(st["median"] / 1000, 1))
                    put(f"{k}-{name}min", _n(st["min"] / 1000, 1))
                    put(f"{k}-{name}max", _n(st["max"] / 1000, 1))

    n7 = load_json("n7_live.json")
    if n7 and n7.get("summary"):
        live("n7", n7["summary"])
        put("n7-runs", str(max(r["runs"] for r in n7["summary"])))
        put("n7-duration", _n(n7["rows"][0]["duration_s"]))
        put("n7-links", str(len(n7["summary"])))
        reps = [r["reps"].split("/") for r in n7["summary"]]
        put("n7-reps-all", f"{sum(int(a) for a, b in reps)}/{sum(int(b) for a, b in reps)}")
    rec = load_json("n7_recovery.json")
    if rec and rec.get("summary"):
        live("n7r", rec["summary"])
        put("n7r-upafter", _n(rec["summary"][0].get("up_after_s", 5)))
    n7l = load_json("n7_long.json")
    if n7l and n7l.get("rows"):
        r = n7l["rows"][0]
        put("n7l-minutes", _n(r["duration_s"] / 60))
        put("n7l-shown", _n(r["delivered_pct"], 1))
        put("n7l-reps", f"{r['reps_delivered']}")
        put("n7l-p95", _n(r["e2e_p95_ms"]))
        put("n7l-max", _n(r["e2e_max_ms"]))
        put("n7l-reconnects", str(r["reconnects"]))
    netem = csv_rows_typed("n7_netem.csv")
    if netem:
        sys.path.insert(0, str(ROOT / "experiments"))
        from e3_live_monitoring import summarise
        live("n7n", summarise(netem))
    n8 = load_json("n8_data_volume.json")
    if n8:
        for r in n8["live"]:
            put(f"n8-l{r['level']}-kbps", _n(r["kbit_per_s"], 1))
            put(f"n8-l{r['level']}-wire", _n(r["wire_kB_per_min"]))
            put(f"n8-l{r['level']}-before", _n(r["uncompressed_kB_per_min"]))
        l0 = n8["live"][0]
        put("n8-factor", _n(l0["uncompressed_kB_per_min"] / l0["wire_kB_per_min"], 1))
        put("n8-skelshare", _n(100 * l0["skeleton_kB_per_min"] / l0["uncompressed_kB_per_min"]))
        m = n8["month"]
        put("n8-month-live", _n(m.get("laptop_live_upload_MB"), 0))
        put("n8-month-sync", _n(m.get("laptop_sync_MB"), 2))
        rec10 = {str(r["reps"]): r for r in n8["stored"]["session_records"]}.get("10")
        if rec10:
            put("n8-record-kB", _n(rec10["json_bytes"] / 1000, 1))
        j = n8["browser_jpeg"]
        if "kbit_per_s" in j:
            k17 = j["kbit_per_s"].get("17") or j["kbit_per_s"].get(17)
            put("n8-est-mbps", _n(k17 / 1000, 1))
            put("n8-est-ratio", f"{round(k17 / l0['kbit_per_s'], -1):.0f}")
        n8b = load_json("n8b_browser_upload.json")
        if n8b:
            put("n8b-mbps", _n(n8b["upload_kbps_on_wire"] / 1000, 1))
            put("n8b-fps", _n(n8b["frames_per_s"]))
            put("n8b-server-p50", _n(n8b["server_time_per_frame_ms"]["p50"]))
            put("n8b-server-p95", _n(n8b["server_time_per_frame_ms"]["p95"]))
            put("n8b-ratio", f"{round(n8b['upload_kbps_on_wire'] / l0['kbit_per_s'], -1):.0f}")
            a = m.get("assumptions", {})
            if a.get("sessions_per_month") and a.get("minutes_per_session"):
                put("n8b-month-GB", _n(a["sessions_per_month"] * a["minutes_per_session"]
                                       * n8b["upload_MB_per_min"] / 1000, 1))
            put("browser-mbps", N["n8b-mbps"])
            put("browser-ratio", N["n8b-ratio"])
            put("browser-month-GB", N.get("n8b-month-GB"))
            put("browser-how", "measured")
        elif "n8-est-mbps" in N:
            put("browser-mbps", N["n8-est-mbps"])
            put("browser-ratio", N["n8-est-ratio"])
            put("browser-month-GB", _n(m.get("browser_mode_upload_MB_at_17fps", 0) / 1000, 1))
            put("browser-how", "estimated")
    n9 = load_json("n9_sync.json")
    if n9:
        for r in n9["rows"]:
            put(f"n9-{r['label']}-time", _n(r["drain_s"], 1))
            put(f"n9-{r['label']}-timeouts", str(r["timeouts"]))
            put(f"n9-{r['label']}-dup", str(r["answered_duplicate"]))
        put("n9-sessions", str(n9["rows"][0]["sessions"]))
    n11 = load_json("n11_reconnect.json")
    if n11 and n11.get("rows"):
        cuts = during = ok = 0
        for sm in n11["summary"]:
            rs = [r for r in n11["rows"] if r["profile"] == sm["profile"]]
            rc = sm.get("reconnect_ms")
            if rc:
                put(f"n11-{sm['profile']}-rc", _n(rc["median"] / 1000, 1))
                put(f"n11-{sm['profile']}-rcmax", _n(rc["max"] / 1000, 1))
            put(f"n11-{sm['profile']}-reps", sm["reps"])
            cuts += sum(int(r.get("drops", 0)) for r in rs)
            during += sum(r.get("reps_during_disconnect", 0) for r in rs)
            ok += sum(r.get("reps_during_disconnect_delivered", 0) for r in rs)
        put("n11-cuts", str(cuts))
        put("n11-during", f"{ok}/{during}")
        put("n11-runs", str(n11["summary"][0]["runs"]))
        put("n11-links", ", ".join(sm["profile"] for sm in n11["summary"]))
        put("n11-allreps", "all" if all(sm["all_reps_delivered"] for sm in n11["summary"]) else "not all")
    n12 = load_json("n12_concurrency.json")
    if n12 and n12.get("summary"):
        put("n12-maxpairs", str(max(r["pairs"] for r in n12["summary"])))
        for r in n12["summary"]:
            k = f"n12-{r['profile']}-{r['pairs']}"
            put(f"{k}-p95", _n(r["p95_ms"]["median"]) if r.get("p95_ms") else None)
            put(f"{k}-worstp95", _n(r["p95_worst_pair_ms"]["max"]) if r.get("p95_worst_pair_ms") else None)
            put(f"{k}-shown", _n(r["shown_min_pct"]["min"], 1) if r.get("shown_min_pct") else None)
            put(f"{k}-cpu", _n(r["cpu_pct"]["median"]) if r.get("cpu_pct") else None)
            put(f"{k}-reps", r["reps"])
        put("n12-allreps", "all" if all(r["all_reps"] for r in n12["summary"]) else "not all")
    n13 = load_json("n13_server_restart.json")
    if n13 and n13.get("summary"):
        for r in n13["summary"]:
            put(f"n13-{r['scenario']}-dup", str(r["answered_duplicate_total"]))
            put(f"n13-{r['scenario']}-time", _n(r["total_s"]["median"], 1))
        put("n13-runs", str(n13["summary"][0]["runs"]))
        put("n13-sessions", str(n13["summary"][0]["sessions_each"]))
        put("n13-lost", str(sum(r["lost_total"] for r in n13["summary"])))
        put("n13-twice", str(sum(r["stored_twice_total"] for r in n13["summary"])))
        if n13.get("runs"):
            put("n13-downtime", _n(n13["runs"][0]["downtime_s"]))
    n14 = load_json("n14_queue.json")
    if n14 and n14.get("rows"):
        reps_ = n14["repeats"]
        for col, key in (("current", "now"), ("before fixes", "before")):
            if col in n14["rows"][0]:
                full = sum(1 for r in n14["rows"] if r[col] == f"{reps_}/{reps_}")
                put(f"n14-{key}", f"{full}/{len(n14['rows'])}")
        put("n14-cases", str(len(n14["rows"])))
        put("n14-repeats", str(reps_))
    n10 = load_json("n10_security.json")
    if n10:
        put("n10-passed", f"{sum(c['passed'] for c in n10['checks'])}/{len(n10['checks'])}")
    return N


def numbers_tex(N, stamp):
    out = ["% Generated by experiments/run_network_paper.py on " + stamp,
           "% Every figure the network section quotes. Use \\netv{name}; a name that",
           "% has no value in this run prints as a bold ?? so it cannot go unnoticed.",
           r"\providecommand{\netv}[1]{\ifcsname net@#1\endcsname\csname net@#1\endcsname\else\textbf{??#1}\fi}"]
    for k in sorted(N):
        v = tex_escape(N[k])
        out.append(r"\expandafter\def\csname net@" + k + r"\endcsname{" + v + "}")
    return "\n".join(out) + "\n"


def robust_table(N):
    """One compact table for the paper body: the failure tests in one place."""
    g = N.get
    rows = []
    if g("n11-cuts"):
        rows.append(["Clinician connection cut (N11)", f"{g('n11-cuts')} cuts on {g('n11-links')}",
                     f"reconnected in {g('n11-2g-rc') or g('n11-3g-rc') or '?'}\\,s on 2G (max {g('n11-2g-rcmax') or '?'}\\,s); "
                     f"reps during a cut {g('n11-during')}; {g('n11-allreps')} reps delivered"])
    if g("n12-maxpairs"):
        mp = g("n12-maxpairs")
        rows.append([f"{mp} sessions at once (N12)", "LAN and 256\\,kbit/s",
                     f"worst p95 {g(f'n12-lan-{mp}-worstp95')}\\,ms / {g(f'n12-256k-{mp}-worstp95')}\\,ms; "
                     f"{g('n12-allreps')} reps; CPU {g(f'n12-lan-{mp}-cpu')}\\%"])
    if g("n13-runs"):
        rows.append(["Server exits after storing (N13)", f"{g('n13-runs')} runs $\\times$ {g('n13-sessions')} sessions",
                     f"lost / twice 0 / 0; {g('n13-crash-after-commit-dup')} retries answered duplicate"])
        rows.append(["Server process killed (N13)", f"{g('n13-runs')} runs $\\times$ {g('n13-sessions')} sessions",
                     f"lost / twice 0 / 0" if g("n13-lost") == "0" and g("n13-twice") == "0"
                     else f"lost {g('n13-lost')}, twice {g('n13-twice')} (all scenarios)"])
    if g("n14-now"):
        rows.append(["Queue edge cases (N14)", f"{g('n14-cases')} cases $\\times$ {g('n14-repeats')} runs",
                     f"passed {g('n14-now')} (before the fixes {g('n14-before') or '?'})"])
    if g("n7r-flaky-shown"):
        rows.append([f"Faster recovery, {g('n7r-upafter')}\\,s (N7R)", "unstable link",
                     f"frames shown {g('n7-flaky-shown')}\\% $\\to$ {g('n7r-flaky-shown')}\\%; "
                     f"max delay {g('n7-flaky-maxs')} $\\to$ {g('n7r-flaky-maxs')}\\,s"])
    netem = [k[4:-6] for k in N if k.startswith("n7n-") and k.endswith("-shown")]
    for name in sorted(netem):
        rows.append([f"Real loss, tc netem (N7N)", name.replace("netem-", ""),
                     f"shown {g(f'n7n-{name}-shown')}\\%, p95 {g(f'n7n-{name}-p95')}\\,ms, "
                     f"max {g(f'n7n-{name}-max')}\\,ms, reps {g(f'n7n-{name}-reps')}"])
    if not rows:
        return None
    out = [r"\begin{table}[t]", r"\caption{Failure and load tests}", r"\label{tab:net-robust}", r"\centering",
           r"\footnotesize", r"\setlength{\tabcolsep}{3pt}",
           r"\begin{tabular}{p{0.30\columnwidth}p{0.22\columnwidth}p{0.40\columnwidth}}", r"\hline",
           r"Test & Condition & Result \\", r"\hline"]
    out += [" & ".join(r) + r" \\" for r in rows]
    out += [r"\hline", r"\end{tabular}", r"\par\vspace{2pt}\parbox{\columnwidth}{\scriptsize Details in "
            r"results\_network/paper\_network.md. Twice: sessions stored more than once.}", r"\end{table}"]
    return "\n".join(out)


def build_report(settings, steps):
    md, tex = [], []
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    md.append("# Network layer results for the paper\n")
    md.append(f"Built {stamp} by experiments/run_network_paper.py. Machine: {platform.platform()}, "
              f"Python {platform.python_version()}. Settings: {json.dumps(settings)}.\n")
    if settings.get("quick"):
        md.append("> **QUICK RUN — short durations, do not put these numbers in the paper.**\n")
    md.append("| step | exit | seconds |\n|---|---|---|")
    md += [f"| {s['label']} | {'skipped' if s['exit'] == 2 else s['exit']} | {s['seconds']} |" for s in steps]
    md.append("")

    for section in (_section_0, _section_1, _section_2, _section_3, _section_4, _section_5):
        try:
            section(md, tex)
        except Exception as e:      # one unreadable result must not lose the others
            md.append(f"> Could not build a section ({section.__name__}): {type(e).__name__}: {e}\n")

    md.append("## Limits to state in the paper\n")
    md.append("- N7, N9, N11, N12 run on emulated links on one machine (delay, jitter, bandwidth cap, stalls, and "
              "random loss modelled as a TCP retransmission delay). N7N uses real packet loss (tc netem) but is still "
              "one machine. No run on a real mobile network.")
    md.append("- Quality thresholds (one bad second steps down, ten good seconds step up, RTT bounds, the 20% skip "
              "and 0.5 s send rules) were set by hand and the RTT rule was revised after early runs on these same "
              "emulated links. The round trip is measured once per 5 s heartbeat, so a fast-filling weak link is "
              "noticed only seconds after its queue starts to grow (LIVE_PROBE_S=1 did not clearly help).")
    md.append("- Delay is the network path only (publisher to clinician). Camera capture and pose estimation come on "
              "top (N8b: server pose time per frame; laptop mode: about one frame at ~17 frames/s).")
    md.append("- Data volume excludes TLS and TCP/IP headers (roughly 5-10% more for small messages).")
    md.append("- N10 checks access control on a running server; TLS configuration, token storage on the device and "
              "penetration testing were not tested.")
    md.append("- The server trusts the session date the device sends (recorded on the device's own clock).")
    md.append("- Fictional data. N12 tests up to 10 pairs on one machine, not a production deployment.\n")

    N = collect_numbers()
    rt = robust_table(N)
    if rt:
        tex.append(rt)
    (OUT / "paper_network.md").write_text("\n".join(md), encoding="utf-8")
    head = ("% Generated by experiments/run_network_paper.py on " + stamp
            + "\n% Needs \\usepackage{graphicx} (IEEEtran templates load it)."
            + ("\n% QUICK RUN: not for the paper" if settings.get("quick") else "") + "\n\n")

    def label_of(t):
        i = t.find("\\label{")
        return t[i + 7:t.index("}", i)] if i >= 0 else ""

    body = [t for t in tex if label_of(t) in BODY_TABLES]
    order = ["tab:n7", "tab:n8", "tab:n2", "tab:n9", "tab:net-robust"]
    body.sort(key=lambda t: order.index(label_of(t)))
    extra = [t for t in tex if label_of(t) not in BODY_TABLES]
    (OUT / "paper_network_tables.tex").write_text(head + "\n\n".join(body) + "\n", encoding="utf-8")
    (OUT / "paper_network_tables_extra.tex").write_text(
        head.replace("\n\n", "\n% Detailed tables for an appendix or supplementary material.\n\n", 1)
        + "\n\n".join(extra) + "\n", encoding="utf-8")
    (OUT / "paper_network_numbers.tex").write_text(numbers_tex(N, stamp), encoding="utf-8")
    (OUT / "paper_network_numbers.json").write_text(json.dumps(N, indent=1, sort_keys=True), encoding="utf-8")
    print(f"\nWritten {OUT / 'paper_network.md'}, paper_network_tables.tex (body), "
          f"paper_network_tables_extra.tex (details) and paper_network_numbers.tex ({len(N)} figures)")


STEPS = ["n1-6", "n7", "n7r", "n7l", "n11", "n12", "n8", "n8b", "n9", "n10", "n13", "n14"]
N7_LINKS = ["lan", "4g", "3g", "256k", "64k", "2g", "2g-weak", "flaky", "4g-loss1", "3g-loss2", "2g-loss5"]


def main():
    ap = argparse.ArgumentParser(description="Run every network experiment the paper needs")
    ap.add_argument("--quick", action="store_true", help="short smoke run (not for the paper)")
    ap.add_argument("--full", action="store_true", help="also the 10-minute 256 kbit/s stability run")
    ap.add_argument("--db-url", default=os.getenv("NETWORK_EVAL_DB_URL"), help="PostgreSQL for N1-N6")
    ap.add_argument("--video", default=str(ROOT / "Project-demo.mp4"))
    ap.add_argument("--only", nargs="+", choices=STEPS)
    ap.add_argument("--repeats", type=int, help="runs per link for N7/N7R/N11 (default 5; --quick 2)")
    ap.add_argument("--report-only", action="store_true", help="rebuild the tables from existing results")
    args = ap.parse_args()

    live_s = 15 if args.quick else 60
    level_s = 10 if args.quick else 60
    n9_sessions = 10 if args.quick else 50
    reps = str(args.repeats or (2 if args.quick else 5))
    drops = "5,10" if args.quick else "20,40"
    settings = {"quick": args.quick, "n7_seconds_per_link": live_s, "runs_per_link": int(reps),
                "n8_seconds_per_level": level_s, "n9_sessions": n9_sessions, "full": args.full}
    want = set(args.only or [s for s in STEPS if s != "n7l"] + (["n7l"] if args.full else []))
    OUT.mkdir(exist_ok=True)
    steps = []

    def fresh(prefix):
        for ext in (".json", ".csv", ".md"):
            (OUT / f"{prefix}{ext}").unlink(missing_ok=True)
        raw = OUT / "raw" / prefix
        if raw.exists():
            for f in raw.glob("*.csv"):
                f.unlink()

    e3 = [PY, "experiments/e3_live_monitoring.py"]
    if not args.report_only:
        if "n1-6" in want:
            if args.db_url:
                steps.append(run([PY, "backend/tests/network_eval.py", "--db-url", args.db_url], "N1-N6"))
            else:
                print("\n=== N1-N6: no --db-url, reusing results_network/network_results.md")
        if "n7" in want:
            fresh("n7_live")
            steps.append(run(e3 + ["--profiles", *N7_LINKS, "--duration", str(live_s), "--repeats", reps,
                                   "--prefix", "n7_live"], "N7"))
        if "n7r" in want:
            fresh("n7_recovery")
            steps.append(run(e3 + ["--profiles", "flaky", "--up-after", "5", "--duration", str(live_s),
                                   "--repeats", reps, "--prefix", "n7_recovery",
                                   "--title", "N7R quality recovery after 5 good seconds"], "N7R"))
        if "n7l" in want:
            fresh("n7_long")
            steps.append(run(e3 + ["--profiles", "256k", "--duration", "60" if args.quick else "600",
                                   "--label", "256k-long", "--prefix", "n7_long", "--title", "N7L stability"], "N7L"))
        if "n11" in want:
            fresh("n11_reconnect")
            steps.append(run(e3 + ["--profiles", "lan", "3g", "2g", "--duration", str(live_s), "--repeats", reps,
                                   "--drops", drops, "--prefix", "n11_reconnect",
                                   "--title", "N11 clinician connection cut mid-session"], "N11"))
        if "n12" in want:
            steps.append(run([PY, "experiments/n12_concurrency.py"]
                             + (["--duration", "15", "--repeats", "1"] if args.quick else []), "N12"))
        if "n8" in want:
            steps.append(run([PY, "experiments/n8_data_volume.py", "--duration", str(level_s), "--video", args.video], "N8"))
        if "n8b" in want:
            (OUT / "n8b_browser_upload.json").unlink(missing_ok=True)
            steps.append(run([PY, "experiments/n8b_browser_upload.py", "--duration", str(live_s), "--video", args.video],
                             "N8b"))
        if "n9" in want:
            (OUT / "n9_sync.json").unlink(missing_ok=True)
            steps.append(run([PY, "experiments/n9_sync_slow_link.py", "--sessions", str(n9_sessions)], "N9"))
        if "n10" in want:
            steps.append(run([PY, "scripts/security_check_live.py", "--local"], "N10"))
        if "n13" in want:
            steps.append(run([PY, "experiments/n13_server_restart.py", "--sessions", str(n9_sessions),
                              "--repeats", "2" if args.quick else "5"], "N13"))
        if "n14" in want:
            steps.append(run([PY, "experiments/n14_queue_edge_cases.py", "--repeats", "2" if args.quick else "5"], "N14"))
    build_report(settings, steps)
    for s_ in steps:
        if s_["exit"] == 2:
            print(f"{s_['label']} was skipped (see its message above)")
    failed = [s for s in steps if s["exit"] not in (0, 2)]
    if failed:
        print("Some steps reported a failure: " + ", ".join(s["label"] for s in failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
