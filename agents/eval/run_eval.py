"""run_eval.py - send every case to every system N times and collect the outputs.

How it works
  * It starts its own callback receiver on port 8000 (the port the n8n
    "POST insights to API" node calls), so stop mock_backend.py / FastAPI first.
  * For each (system, case, repeat) it gives the event a fresh request_id,
    POSTs it to the system's webhook, and waits for n8n to post the insights
    back with that request_id. Latency = callback time - post time.
  * "template" systems need no n8n: they write fixed sentences from the
    code-computed metrics and pass them through the real B7 gate. This is the
    "no LLM" baseline.
  * Results go to results/runs/<system>/<case>__r<k>.json. Re-running skips
    finished runs, so you can stop and resume (use --force to redo).

Usage
  python run_eval.py                         # all systems in config.yaml
  python run_eval.py --systems multi_agent   # one system
  python run_eval.py --cases "g_*" --repeats 1   # quick smoke test
"""
from __future__ import annotations

import argparse
import copy
import fnmatch
import json
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

from common import RESULTS_DIR, STUB_COACHING, Reference, load_cases, load_config, write_json


# ── callback receiver ─────────────────────────────────────────────────────────
class Inbox:
    def __init__(self, agent_key: str = ""):
        self.agent_key = agent_key
        self.lock = threading.Lock()
        self.items: dict[str, tuple[float, dict]] = {}
        self.events: dict[str, threading.Event] = {}
        self.unmatched = 0
        self.unauthorised = 0

    def expect(self, request_id: str) -> threading.Event:
        with self.lock:
            ev = self.events.setdefault(request_id, threading.Event())
            if request_id in self.items:
                ev.set()
            return ev

    def put(self, payload: dict):
        rid = str(payload.get("request_id"))
        with self.lock:
            self.items[rid] = (time.time(), payload)
            ev = self.events.get(rid)
            if ev:
                ev.set()
            else:
                self.unmatched += 1

    def take(self, request_id: str):
        with self.lock:
            self.events.pop(request_id, None)
            return self.items.pop(request_id, None)


def make_handler(inbox: Inbox):
    path_re = re.compile(r"^/api/sessions/[^/]+/insights/?$")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # keep the console readable
            pass

        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self._send(200, {"status": "ok", "receiver": "agents/eval/run_eval.py"})

        def do_POST(self):
            if not path_re.match(self.path.split("?")[0]):
                return self._send(404, {"detail": "not found"})
            if inbox.agent_key and self.headers.get("X-Agent-Key", "") != inbox.agent_key:
                inbox.unauthorised += 1
                return self._send(401, {"detail": "Unauthorized"})
            n = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(422, {"detail": "invalid JSON"})
            inbox.put(payload)
            self._send(200, {"status": "saved", "request_id": payload.get("request_id")})

    return Handler


def start_receiver(cfg) -> tuple[ThreadingHTTPServer, Inbox]:
    cb = cfg["callback"]
    inbox = Inbox(cb.get("agent_key") or "")
    try:
        srv = ThreadingHTTPServer((cb["host"], int(cb["port"])), make_handler(inbox))
    except OSError as e:
        raise SystemExit(f"Cannot listen on {cb['host']}:{cb['port']} ({e}). "
                         "Stop mock_backend.py / FastAPI or change callback.port.")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Callback receiver listening on http://{cb['host']}:{cb['port']}/api/sessions/<id>/insights")
    return srv, inbox


# ── template baseline ─────────────────────────────────────────────────────────
def template_texts(ev: dict, exp: dict, cues: dict) -> dict:
    m = exp["metrics"]
    s = ev.get("session") or {}
    rx = ev.get("prescription") or {}
    flags = exp["rule_flags"]
    fc = m.get("fault_counts") or {}
    band = exp["quality_band"]
    parts = [f"Session quality was {band}."]
    if fc:
        parts.append("Faults recorded: " + ", ".join(f"{c} in {k} reps" for c, k in fc.items()) + ".")
    else:
        parts.append("No movement faults were recorded.")
    if isinstance(s.get("total_reps"), (int, float)) and isinstance(rx.get("target_reps"), (int, float)):
        parts.append(f"{s['total_reps']} of {rx['target_reps']} target repetitions were completed.")
    assessment = " ".join(parts)

    trend = exp["trend"]
    if trend == "insufficient_data":
        progress = "This is an early session, so there is not enough history to judge a trend."
    else:
        progress = (f"The range-of-motion trend is {trend} ({m.get('rom_slope_deg_per_session')} degrees per session "
                    f"over {m.get('sessions_in_history', 0) + 1} sessions).")
    new = [f.get("evidence", "").split(" not seen")[0] for f in flags if f.get("code") == "NEW_COMPENSATION"]
    if new:
        progress += " New this session: " + ", ".join(new) + "."

    msg = ["Well done for completing your session today."]
    added = 0
    for code in fc:
        for cue in cues.get(code, [])[:1]:
            if added < 2:
                msg.append(cue["text"])
                added += 1
    if not added:
        msg.append("Keep moving slowly and smoothly through your full range.")
    if any(f.get("severity") == "high" for f in flags):
        msg.append("Please check in with your physiotherapist at your next visit.")
    return {"assessment": assessment, "progress": progress, "coaching": " ".join(msg)}


def case_numbers(ev: dict) -> dict:
    """What the patched 'Prepare B7 input' node sends so B7 can check numbers in the physio summaries."""
    return {"session": ev.get("session") or {}, "prescription": ev.get("prescription") or {},
            "history": ev.get("history") or []}


def run_template_system(name, cases, ref: Reference, repeats, out_dir: Path, force: bool):
    todo, gate_inputs = [], []
    for c in cases:
        for k in range(1, repeats + 1):
            path = out_dir / f"{c['id']}__r{k}.json"
            if path.exists() and not force:
                continue
            exp = c["meta"]["expected"]
            rid = str(uuid.uuid4())
            if c["meta"]["kind"] == "malformed":   # the template has no input validation; not meaningful
                write_json(path, {"system": name, "case": c["id"], "rep": k, "request_id": rid,
                                  "status": "skipped", "latency_s": 0.0, "payload": None})
                continue
            if "error" in exp:
                write_json(path, {"system": name, "case": c["id"], "rep": k, "request_id": rid,
                                  "status": "rejected", "error": exp["error"], "latency_s": 0.0, "payload": None})
                continue
            t = template_texts(c["event"], exp, ref.cues)
            gate_inputs.append({
                "coaching_output": t["coaching"], "coaching_status": "approved", "rule_flags": exp["rule_flags"],
                "metrics": exp["metrics"], "case_numbers": case_numbers(c["event"]),
                "session_id": (c["event"].get("session") or {}).get("session_id", 0), "request_id": rid,
                "assessment_summary": t["assessment"], "progress_summary": t["progress"],
                "quality_band": exp["quality_band"], "trend": exp["trend"],
                "agent_trace": [],
                "start_time": int(time.time() * 1000), "model": "template (no LLM)", "workflow_version": "template"})
            todo.append((c, k, rid, path))
    results = ref.gate(gate_inputs)
    for (c, k, rid, path), res in zip(todo, results):
        rec = {"system": name, "case": c["id"], "rep": k, "request_id": rid, "latency_s": 0.0}
        if res["ok"]:
            rec.update(status="ok", payload=res["json"])
        else:
            rec.update(status="error", error=res["error"], payload=None)
        write_json(path, rec)
    print(f"[{name}] template baseline: {len(todo)} runs written")


# ── webhook systems ───────────────────────────────────────────────────────────
def one_webhook_run(name, sys_cfg, case, k, inbox: Inbox, cfg, path: Path):
    ev = copy.deepcopy(case["event"])
    rid = str(uuid.uuid4())
    ev["request_id"] = rid
    rec = {"system": name, "case": case["id"], "rep": k, "request_id": rid, "payload": None}
    waiter = inbox.expect(rid)
    t0 = time.time()
    headers = {"X-Agent-Key": cfg["callback"].get("agent_key") or ""}
    try:
        r = requests.post(sys_cfg["url"], json=ev, headers=headers, timeout=30)
        rec["http_status"] = r.status_code
        if r.status_code >= 400:
            inbox.take(rid)
            rec.update(status="rejected", latency_s=time.time() - t0, error=r.text[:500])
            write_json(path, rec)
            return rec
        # a webhook in "respond when last node finishes" mode may return the insights directly
        try:
            body = r.json()
            if isinstance(body, dict) and body.get("request_id") == rid and "assessment" in body:
                inbox.put(body)
        except ValueError:
            pass
    except requests.RequestException as e:
        inbox.take(rid)
        rec.update(status="error", latency_s=time.time() - t0, error=str(e)[:500])
        write_json(path, rec)
        return rec
    got = waiter.wait(float(sys_cfg.get("timeout_s", cfg["run"]["timeout_s"])))
    item = inbox.take(rid)
    if got and item:
        t1, payload = item
        rec.update(status="ok", latency_s=t1 - t0, payload=payload)
    else:
        rec.update(status="timeout", latency_s=time.time() - t0)
    write_json(path, rec)
    return rec


def run_webhook_system(name, sys_cfg, cases, inbox, cfg, repeats, out_dir: Path, force: bool):
    jobs = [(c, k, out_dir / f"{c['id']}__r{k}.json") for k in range(1, repeats + 1) for c in cases]
    jobs = [j for j in jobs if force or not j[2].exists()]
    print(f"[{name}] {len(jobs)} runs to do -> {sys_cfg['url']}")
    pause = float(sys_cfg.get("pause_s", cfg["run"]["pause_s"]))
    workers = int(sys_cfg.get("workers", cfg["run"]["workers"]))
    warned = {"stub": False}
    done = {"n": 0, "ok": 0}
    lock = threading.Lock()

    def work(job):
        c, k, path = job
        rec = one_webhook_run(name, sys_cfg, c, k, inbox, cfg, path)
        with lock:
            done["n"] += 1
            done["ok"] += rec["status"] == "ok"
            p = rec.get("payload") or {}
            msg = ((p.get("coaching") or {}).get("patient_message") or "")
            if msg.startswith(STUB_COACHING[:40]) and not warned["stub"]:
                warned["stub"] = True
                print(f"\n  !! [{name}] the coaching text is the STUB message. The webhook pipeline is still using\n"
                      f"  !! 'Coaching (stub)' / 'Safety (stub)'. Wire in the real B4 + B7 before collecting results.\n")
            print(f"  [{name}] {done['n']}/{len(jobs)} {c['id']} r{k}: {rec['status']} "
                  f"({rec.get('latency_s', 0):.1f}s)")
        time.sleep(pause)

    if workers <= 1:
        for j in jobs:
            work(j)
    else:
        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(work, jobs))
    print(f"[{name}] finished: {done['ok']}/{done['n']} ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--systems", help="comma-separated names from config.yaml")
    ap.add_argument("--cases", default="*", help="glob on case id, e.g. 'g_*' or 's_*,h_*'")
    ap.add_argument("--repeats", type=int)
    ap.add_argument("--force", action="store_true", help="redo runs that already have a result file")
    args = ap.parse_args()

    cfg = load_config(args.config)
    cases = load_cases()
    pats = [p.strip() for p in args.cases.split(",")]
    cases = [c for c in cases if any(fnmatch.fnmatch(c["id"], p) for p in pats)]
    systems = cfg["systems"]
    if args.systems:
        names = [s.strip() for s in args.systems.split(",")]
        missing = [s for s in names if s not in systems]
        if missing:
            raise SystemExit(f"unknown system(s): {missing}. Defined: {list(systems)}")
        systems = {k: systems[k] for k in names}
    repeats = args.repeats or int(cfg["run"]["repeats"])
    print(f"{len(cases)} cases x {len(systems)} systems x {repeats} repeats")

    ref = Reference(cfg)
    srv = inbox = None
    if any(s.get("type", "webhook") == "webhook" for s in systems.values()):
        srv, inbox = start_receiver(cfg)
    try:
        for name, s in systems.items():
            out_dir = RESULTS_DIR / "runs" / name
            out_dir.mkdir(parents=True, exist_ok=True)
            write_json(out_dir / "_system.json", {"name": name, **s, "notes": cfg.get("notes", {}).get(name)})
            if s.get("type", "webhook") == "template":
                run_template_system(name, cases, ref, repeats, out_dir, args.force)
            else:
                run_webhook_system(name, s, cases, inbox, cfg, repeats, out_dir, args.force)
    finally:
        if srv:
            if inbox.unauthorised:
                print(f"WARNING: {inbox.unauthorised} callbacks rejected - X-Agent-Key did not match callback.agent_key")
            if inbox.unmatched:
                print(f"NOTE: {inbox.unmatched} callbacks arrived for unknown/late request_ids (after timeout?)")
            srv.shutdown()
    print("Next: python score.py")


if __name__ == "__main__":
    main()
