"""check_single_agent.py - offline check of the single-agent workflow before you import it.

Runs every Code node of agents/workflows/single_agent_pipeline.json (and the real
B7 gate) on the agent fixtures, with a canned agent reply in place of the LLM, and
checks that the result is valid agent insights. No n8n, no model, no network.

  python check_single_agent.py

It also checks that the single-agent workflow and the multi-agent workflow share
the same deterministic nodes and the same chat-model settings, so the comparison
stays fair after either export is edited.
"""
from __future__ import annotations

import json
import sys

from common import AGENTS_DIR, load_code_node, run_js

WF = AGENTS_DIR / "workflows" / "single_agent_pipeline.json"
MULTI = AGENTS_DIR / "workflows" / "integration_pipeline.json"
GATE = AGENTS_DIR / "workflows" / "B7-Final Check.json"
SCHEMA = AGENTS_DIR / "contract" / "agent_insights.v1.schema.json"
FIXTURES = ["a1_test_session.json", "first_session.json"]
SHARED = ["A1 Metrics", "Rule Flags", "Build case_file", "Set Trend"]


def one(code, inp, nodes=None):
    res = run_js([{"code": code, "input": inp, "nodes": nodes or {}}])[0]
    if not res["ok"]:
        raise SystemExit(res["error"])
    return res["json"]


def main():
    wf, multi = json.loads(WF.read_text(encoding="utf-8")), json.loads(MULTI.read_text(encoding="utf-8"))
    by, mby = {n["name"]: n for n in wf["nodes"]}, {n["name"]: n for n in multi["nodes"]}
    problems = []

    for name in SHARED:
        if by[name]["parameters"]["jsCode"] != mby[name]["parameters"]["jsCode"]:
            problems.append(f"'{name}' differs from the multi-agent workflow")
    models = lambda w: {json.dumps([n["type"], n["parameters"]], sort_keys=True)
                        for n in w["nodes"] if "lmChat" in n["type"]}
    if models(wf) - models(multi):
        problems.append("the single agent's chat model or its settings differ from the multi-agent workflow")
    if by["Webhook"]["parameters"]["path"] != "session-completed-single":
        problems.append("webhook path is not session-completed-single")

    code = {n: load_code_node(WF, n) for n in ("A1 Metrics", "Rule Flags", "Build case_file", "Set Trend",
                                                "Collect Single Agent", "Build agent_trace", "Prepare B7 input")}
    gate = load_code_node(GATE)
    try:
        import jsonschema
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    except ImportError:
        jsonschema = schema = None

    for fx in FIXTURES:
        ev = json.loads((AGENTS_DIR / "fixtures" / fx).read_text(encoding="utf-8"))
        ev.setdefault("request_id", "check-" + fx)
        hook = {"body": ev}
        metrics = one(code["A1 Metrics"], ev)
        rules = one(code["Rule Flags"], metrics)
        cf = one(code["Build case_file"], rules)
        trend = one(code["Set Trend"], cf)
        m = trend["case_file"]["metrics"]
        reply = {"quality_band": m.get("quality_band"), "key_findings": list(m.get("fault_counts") or {})[:2],
                 "assessment_summary": "The session was completed with the faults listed in the case file.",
                 "trend": trend["trend"], "progress_findings": [],
                 "progress_summary": "This is an early session." if trend["trend"] == "insufficient_data"
                 else "The trend was decided by the system.",
                 "patient_message": "Well done for completing your session today. Keep moving slowly and smoothly."}
        agent_out = {"output": "```json\n" + json.dumps(reply) + "\n```",
                     "intermediateSteps": [{"action": {"tool": "lookup_cues", "toolInput": {"input": "lookup"}},
                                            "observation": '{"cues": {}}'}]}
        collected = one(code["Collect Single Agent"], agent_out, {"Set Trend": trend})
        traced = one(code["Build agent_trace"], collected)
        b7_in = one(code["Prepare B7 input"], traced, {"Webhook": hook})
        out = one(gate, b7_in)

        c, a, g = out.get("coaching") or {}, out.get("assessment") or {}, out.get("progress") or {}
        if a.get("quality_band") != m.get("quality_band"):
            problems.append(f"{fx}: quality band not taken from code")
        if g.get("trend") != trend["trend"]:
            problems.append(f"{fx}: trend not taken from code")
        if out.get("request_id") != ev["request_id"]:
            problems.append(f"{fx}: request_id lost before the callback")
        if not any(t.get("to") == "lookup_cues" for t in out.get("agent_trace") or []):
            problems.append(f"{fx}: lookup_cues call missing from the trace")
        if (out.get("meta") or {}).get("workflow_version") != "single-1":
            problems.append(f"{fx}: workflow_version is not single-1")
        if schema is not None:
            try:
                jsonschema.validate(out, schema)
            except jsonschema.ValidationError as e:
                problems.append(f"{fx}: insights do not match the schema: {e.message[:160]}")
        print(f"{fx}: band={a.get('quality_band')} trend={g.get('trend')} "
              f"llm_status={(out.get('meta') or {}).get('llm_status')} message={c.get('patient_message')!r}")

    if problems:
        print("\nPROBLEMS:\n  " + "\n  ".join(problems))
        sys.exit(1)
    print("\nOK: the single-agent workflow's code produces valid insights and matches the multi-agent set-up.")


if __name__ == "__main__":
    main()
