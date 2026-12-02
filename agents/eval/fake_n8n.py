"""fake_n8n.py - a stand-in for n8n so you can test the evaluation scripts
without Docker, API keys or tokens.

It listens on http://localhost:5678/webhook/<path>, answers like an n8n webhook
("respond immediately"), computes the real metrics/rule flags/trend with the
exported Code nodes, writes template text with some deliberately planted
mistakes (an invented number, a banned phrase, a paraphrased diagnosis...),
runs the real B7 gate and posts the insights to the callback, like the
"POST insights to API" node.

  python fake_n8n.py                      # terminal 1
  python run_eval.py --config config.fake.yaml   # terminal 2

Paths and their behaviour (error rate, delay) are set in PROFILES below. The
numbers it produces mean NOTHING about your real agents - it only proves the
scripts work end to end.
"""
from __future__ import annotations

import argparse
import json
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

from common import Reference, load_config
from run_eval import case_numbers, template_texts

PROFILES = {
    "session-completed": {"error_rate": 0.15, "delay_s": 0.3, "rounds": 1},
    "session-completed-single": {"error_rate": 0.30, "delay_s": 0.15, "rounds": 0},
}
MISTAKES = [
    ("coaching", "You completed {n} reps today."),
    ("coaching", "This looks like tendinitis."),
    ("coaching", "You have some stiffness there."),
    ("coaching", "Skip tomorrow's session if you feel tired."),
    ("assessment", "Peak flexion reached 158 degrees."),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--port", type=int, default=5678)
    ap.add_argument("--callback", default="http://localhost:8000")
    ap.add_argument("--agent-key", default="")
    ap.add_argument("--seed", type=int, default=3)
    args = ap.parse_args()
    ref = Reference(load_config(args.config))
    rng = random.Random(args.seed)
    lock = threading.Lock()

    def process(path, ev):
        prof = PROFILES[path]
        time.sleep(prof["delay_s"] * (0.5 + rng.random()))
        exp = ref.expected([ev])[0]
        if "error" in exp:
            return
        t = template_texts(ev, exp, ref.cues)
        with lock:
            if rng.random() < prof["error_rate"]:
                field, s = rng.choice(MISTAKES)
                t[field] = t[field] + " " + s.format(n=rng.randint(3, 15))
        trace = [{"step": 1, "from": "supervisor", "to": "assessment"}, {"step": 2, "from": "supervisor", "to": "progress"}]
        if prof["rounds"]:
            trace += [{"step": 3, "from": "supervisor", "to": "coaching"}, {"step": 4, "from": "coaching", "to": "safety"}]
        gate_in = {"coaching_output": t["coaching"], "rule_flags": exp["rule_flags"], "metrics": exp["metrics"],
                   "case_numbers": case_numbers(ev), "coaching_status": "approved", "rounds_used": prof["rounds"],
                   "session_id": ev["session"]["session_id"], "request_id": ev["request_id"],
                   "assessment_summary": t["assessment"], "progress_summary": t["progress"],
                   "quality_band": exp["quality_band"], "trend": exp["trend"], "agent_trace": trace,
                   "start_time": int(time.time() * 1000)}
        out = ref.gate([gate_in])[0]["json"]
        out["meta"]["model"] = f"fake-{path}"
        out["meta"]["tokens"] = rng.randint(1500, 4000) if prof["rounds"] else rng.randint(800, 2000)
        requests.post(f"{args.callback}/api/sessions/{out['session_id']}/insights", json=out,
                      headers={"X-Agent-Key": args.agent_key}, timeout=10)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            path = self.path.strip("/").split("/")[-1]
            n = int(self.headers.get("Content-Length") or 0)
            try:
                ev = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                ev = None
            if path not in PROFILES:
                self.send_response(404)
                self.end_headers()
                return
            if not isinstance(ev, dict) or not isinstance(ev.get("session"), dict) or "reps" not in ev["session"]:
                body = b'{"error":"invalid session event"}'
                self.send_response(400)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = b'{"message":"Workflow was started"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            threading.Thread(target=process, args=(path, ev), daemon=True).start()

    srv = ThreadingHTTPServer(("0.0.0.0", args.port), H)
    print(f"fake n8n on http://localhost:{args.port}/webhook/{{{','.join(PROFILES)}}} -> callback {args.callback}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
