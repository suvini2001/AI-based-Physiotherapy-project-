"""fix_agents_ada.py - make the agent workflows robust for a local model (Ollama).

Run on ADA with n8n STOPPED (see README_ADA.md, "Fix for local models"):
    python ada/fix_agents_ada.py export     # export current workflows from n8n
    python ada/fix_agents_ada.py patch      # edit the exported copies
    python ada/fix_agents_ada.py import     # write them back into n8n

What "patch" changes (it sets a final state, so running it again changes nothing):
  1. Removes the Structured Output Parsers from the Assessment, Progress, Coaching
     and Safety (B5) agents. Assessment, Progress and Safety are told to reply with
     a JSON object; Collect Assessment / Progress / Coaching read it in code.
  2. B4 Coaching Agent: the configuration tested in ada/ollama_agent_test.py. Tools
     named lookup_cues and safety_check, prompt and tool descriptions matching what
     the tools accept, plain-text final reply, max 8 steps. Leftovers of earlier
     patches (Empty reply?, Return Coaching, Retry On Fail on the B4 call) are removed.
  3. Replaces any Gemini / OpenRouter chat-model node with a copy of B4's Ollama
     node, and sets temperature 0.3, repeat penalty 1.15, max 1024 tokens on all
     Ollama nodes. The single-agent baseline workflow, if imported, gets the same
     model settings (step 3 only), so the comparison stays fair.
Your credentials and workflow IDs are kept. After "import", start n8n and
Publish B5, then B4, then the integration workflow in the editor.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE / "wf_export"
INTEGRATION = "PhysioTrack Integration"
B4 = "B4-Coaching Agent"
B5 = "B5-Safety Agent"
SINGLE = "PhysioTrack Single Agent"      # single-agent baseline (optional): same model settings as the rest
JSON_RULE = {
    "Assessment Agent": '\n\nReply with ONLY a JSON object, no other text: '
                        '{"quality_band": "...", "key_findings": ["..."], "summary_for_physio": "..."}',
    "Progress Agent": '\n\nReply with ONLY a JSON object, no other text: '
                      '{"trend": "...", "findings": ["..."], "summary_for_physio": "..."}',
    "Safety Agent": '\n\nReply with ONLY a JSON object, no other text: '
                    '{"verdict": "approve", "issues": []}',
}

PARSE_FN = r'''function parseReply(x) {
  if (x && typeof x === 'object') return x;
  const s = String(x ?? '').replace(/```(?:json)?/gi, '');
  const a = s.indexOf('{'), b = s.lastIndexOf('}');
  if (a >= 0 && b > a) { try { return JSON.parse(s.slice(a, b + 1)); } catch (e) {} }
  return { _text: s.trim() };
}
'''

COLLECT_ASSESSMENT = PARSE_FN + r'''// Assessment reply -> object. Quality band always from code (case_file.metrics).
const base = $('Set Trend').first().json;
const r = parseReply($input.first().json.output ?? $input.first().json.text);
const m = (base.case_file && base.case_file.metrics) || {};
const assessment = {
  quality_band: m.quality_band || r.quality_band || 'unknown',
  key_findings: Array.isArray(r.key_findings) ? r.key_findings.map(String).slice(0, 3) : [],
  summary_for_physio: String(r.summary_for_physio ?? r._text ?? '').trim(),
};
return [{ json: { case_file: base.case_file, trend: base.trend, assessment } }];'''

COLLECT_PROGRESS = PARSE_FN + r'''// Progress reply -> object. Trend always from code (Set Trend).
const prev = $('Collect Assessment').first().json;
const r = parseReply($input.first().json.output ?? $input.first().json.text);
const progress = {
  trend: prev.trend,
  findings: Array.isArray(r.findings) ? r.findings.map(String).slice(0, 3) : [],
  summary_for_physio: String(r.summary_for_physio ?? r._text ?? '').trim(),
};
return [{ json: { ...prev, progress } }];'''

COLLECT_COACHING = PARSE_FN + r'''// Merge B4's result (Coaching agent + Safety reviews) back onto the case.
// Tool calls come from the agent's intermediate steps, so the trace and
// rounds_used record what really happened.
const prev = $('Collect Progress').first().json;
const out = $input.first().json || {};
const c = parseReply(out.output ?? out.text ?? out);
const steps = Array.isArray(out.intermediateSteps) ? out.intermediateSteps : [];
const calls = steps.map(s => ({
  tool: String((s.action && (s.action.tool || s.action.name)) || 'tool'),
  input: JSON.stringify((s.action && (s.action.toolInput ?? s.action.input)) ?? {}).slice(0, 200),
  reply: (typeof s.observation === 'string' ? s.observation : JSON.stringify(s.observation ?? '')).slice(0, 200),
}));
const safetyCalls = calls.filter(x => /safety/i.test(x.tool)).length;
let msg = String(c.patient_message ?? c._text ?? '').trim();
let recovered = false;
if (!msg) {
  // Empty final reply: use the last draft the Safety agent approved, if any (B7 still checks it).
  for (const s of [...steps].reverse()) {
    const tool = String((s.action && (s.action.tool || s.action.name)) || '');
    const inp = (s.action && (s.action.toolInput ?? s.action.input)) || {};
    const obs = typeof s.observation === 'string' ? s.observation : JSON.stringify(s.observation ?? '');
    if (/safety/i.test(tool) && inp.draft_message && /approve/i.test(obs)) {
      msg = String(inp.draft_message).trim(); recovered = true; break;
    }
  }
}
return [{ json: { ...prev, coaching: {
  patient_message: msg,
  recovered_from_trace: recovered,
  status: (() => {
    const last = [...calls].reverse().find(x => /safety/i.test(x.tool));
    return last && /revise/i.test(last.reply) ? 'needs_physio_rewrite' : 'pending_review';
  })(),
  rounds_used: steps.length ? safetyCalls : (c.rounds_used ?? null),
  tool_calls: calls,
  error: out.error ? String(out.error.message ?? out.error).slice(0, 300) : undefined,
} } }];'''

COLLECT_CODE = {"Collect Assessment": COLLECT_ASSESSMENT, "Collect Progress": COLLECT_PROGRESS,
                "Collect Coaching": COLLECT_COACHING}


def n8n(*args):
    cmd = ["n8n", *args]
    print("$", " ".join(cmd))
    r = subprocess.run(cmd, text=True, capture_output=True)
    if r.returncode != 0:
        print(r.stdout[-2000:], r.stderr[-2000:])
        raise SystemExit(f"n8n {' '.join(args)} failed")
    return r.stdout


def healthy() -> bool:
    port = os.environ.get("N8N_PORT", "15678")
    return subprocess.run(["curl", "-sf", f"http://127.0.0.1:{port}/healthz"], capture_output=True).returncode == 0


def load_all():
    files = sorted(f for f in WORK.glob("*.json") if not f.name.startswith("PATCHED_"))
    if not files:
        raise SystemExit("Nothing exported yet. Run: python ada/fix_agents_ada.py export")
    out = []
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        for wf in (d if isinstance(d, list) else [d]):
            out.append((f, wf))
    return out


def find(wfs, prefix):
    hits = [wf for _, wf in wfs if str(wf.get("name", "")).startswith(prefix)]
    if len(hits) != 1:
        raise SystemExit(f"Expected exactly one workflow starting with '{prefix}', found {len(hits)}")
    return hits[0]


def remove_node(wf, name):
    wf["nodes"] = [n for n in wf["nodes"] if n["name"] != name]
    wf["connections"].pop(name, None)
    for src in wf["connections"].values():
        for typ, groups in src.items():
            src[typ] = [[t for t in g if t.get("node") != name] for g in groups]


def patch_agents(wf, log):
    by_name = {n["name"]: n for n in wf["nodes"]}
    for agent, rule in JSON_RULE.items():
        a = by_name.get(agent)
        if not a:
            continue
        p = a["parameters"]
        if p.get("hasOutputParser"):
            p["hasOutputParser"] = False
            log.append(f"{wf['name']}: {agent}: output parser turned off")
        opts = p.setdefault("options", {})
        sm = opts.get("systemMessage", "")
        if "Reply with ONLY a JSON object" not in sm and "reply with ONLY a JSON object" not in sm:
            opts["systemMessage"] = sm + rule
            log.append(f"{wf['name']}: {agent}: JSON-only instruction added")
    for n in list(wf["nodes"]):
        if "outputParserStructured" in n["type"]:
            remove_node(wf, n["name"])
            log.append(f"{wf['name']}: removed {n['name']}")
    for name, code in COLLECT_CODE.items():
        node = by_name.get(name)
        if node and node["type"].endswith(".code"):
            node["parameters"]["jsCode"] = code
            log.append(f"{wf['name']}: {name}: code replaced")


# ---------------------------------------------------------------------------
# B4 final configuration. Exactly the setup that passed ada/ollama_agent_test.py
# ("fixed": 10/10 runs ended with a message; the original setup failed 10/10 on the
# lookup_cues call). The prompt, tool names and tool descriptions all say what the
# tools really accept. Applied from ANY earlier state, so older patches are undone.
# ---------------------------------------------------------------------------
COACHING_SYSTEM = """You are the Coaching agent in a physiotherapy team. You write short, encouraging messages for patients after their exercise session.

Steps:
1. Call lookup_cues with {"input": "lookup"}. It returns the approved phrases for this session's faults (the fault codes are filled in automatically). It may return no phrases if there were no faults.
2. Write a draft of at most 3 short sentences: one positive point about their effort, plus one or two of the approved phrases. Never mention numbers, diagnoses or medical advice. Never say "great progress" if a rule flag has severity "high".
3. If any rule flag has severity "high", end the draft with: "Please check in with your physiotherapist at your next appointment."
4. Call safety_check with {"draft_message": "<your full draft>"}. Rule flags are added automatically.
5. If it returns verdict "revise", fix every issue and call safety_check again. Stop after 2 calls.
6. Then reply with the final patient message only, as plain text. No JSON, no other text."""

LOOKUP_DESC = ("Returns the approved coaching phrases for this session's faults. The fault codes are filled "
               'in automatically, so call it with exactly one text argument: {"input": "lookup"}.')
SAFETY_DESC = ("Checks your draft patient message. Call it with exactly one argument, draft_message: the "
               'full text of your draft, e.g. {"draft_message": "Well done today. Keep your back straight."}. '
               "Rule flags are added automatically. Returns verdict (approve or revise) and issues.")
TRIGGER = "$('When Executed by Another Workflow')"


def rename_node(wf, old, new):
    for n in wf["nodes"]:
        if n["name"] == old:
            n["name"] = new
    if old in wf["connections"]:
        wf["connections"][new] = wf["connections"].pop(old)
    for src in wf["connections"].values():
        for groups in src.values():
            for g in groups:
                for t in g:
                    if t.get("node") == old:
                        t["node"] = new


def set_b4_final(wf, log):
    for leftover in ("Empty reply?", "Return Coaching"):
        if any(n["name"] == leftover for n in wf["nodes"]):
            remove_node(wf, leftover)
            log.append(f"{wf['name']}: removed '{leftover}' (earlier patch undone)")
    for n in list(wf["nodes"]):
        if not n["type"].endswith("toolWorkflow"):
            continue
        target = str((n["parameters"].get("workflowId") or {}).get("cachedResultName", "")) + " " + n["name"]
        p = n["parameters"]
        vals = p.setdefault("workflowInputs", {}).setdefault("value", {})
        if "lookup" in target.lower():
            if n["name"] != "lookup_cues":
                rename_node(wf, n["name"], "lookup_cues")
            p["description"] = "=" + LOOKUP_DESC
            vals["fault_codes"] = "={{ " + TRIGGER + ".first().json.fault_codes }}"
            log.append(f"{wf['name']}: tool 'lookup_cues': name and description match what it accepts")
        elif "safety" in target.lower():
            if n["name"] != "safety_check":
                rename_node(wf, n["name"], "safety_check")
            p["description"] = "=" + SAFETY_DESC
            vals["draft_message"] = ("={{ $fromAI('draft_message', 'The full text of your draft patient message', "
                                     "'string') }}")
            vals["rule_flags"] = "={{ " + TRIGGER + ".first().json.rule_flags }}"
            log.append(f"{wf['name']}: tool 'safety_check': name and description match what it accepts")
    agent = next(n for n in wf["nodes"] if n["name"] == "Coaching Agent")
    p = agent["parameters"]
    p["text"] = str(p.get("text", "")).replace(TRIGGER + ".item.json", TRIGGER + ".first().json")
    p["hasOutputParser"] = False
    p["options"] = {"systemMessage": COACHING_SYSTEM, "maxIterations": 8, "returnIntermediateSteps": True}
    agent["onError"] = "continueRegularOutput"
    wf["connections"].pop("Coaching Agent", None)          # Coaching Agent is B4's last node
    log.append(f"{wf['name']}: Coaching Agent: tested prompt, plain-text reply, max 8 steps")


def reset_integration_b4_node(wf, log):
    """No retries on the B4 call; if B4 fails, continue so B7 withholds the text and the run is still recorded."""
    for n in wf["nodes"]:
        if n["type"].endswith("executeWorkflow") and "B4" in n["name"]:
            dropped = [k for k in ("retryOnFail", "maxTries", "waitBetweenTries") if k in n]
            for k in dropped:
                n.pop(k)
            if dropped:
                log.append(f"{wf['name']}: {n['name']}: retry settings removed (earlier patch undone)")
            if n.get("onError") != "continueRegularOutput":
                n["onError"] = "continueRegularOutput"     # if B4 ever fails, B7 withholds the text
                log.append(f"{wf['name']}: {n['name']}: on error -> continue (B7 withholds the text)")


def swap_models(wf, template, log):
    """Replace non-Ollama chat-model nodes with a copy of B4's Ollama node."""
    for n in list(wf["nodes"]):
        t = n["type"]
        if "lmChat" not in t or "Ollama" in t:
            continue
        targets = [(typ, g) for typ, groups in wf["connections"].get(n["name"], {}).items() for g in groups]
        new = copy.deepcopy(template)
        new["id"] = str(uuid.uuid4())
        new["name"] = n["name"].replace("Gemini", "Ollama").replace("OpenRouter", "Ollama")
        if new["name"] == n["name"]:
            new["name"] = "Ollama " + n["name"]
        new["position"] = n["position"]
        conns = copy.deepcopy(wf["connections"].get(n["name"], {}))
        remove_node(wf, n["name"])
        wf["nodes"].append(new)
        wf["connections"][new["name"]] = conns
        log.append(f"{wf['name']}: {n['name']} ({t.split('.')[-1]}) -> {new['name']} (Ollama)")


def tune_ollama(wf, log):
    """Stop runaway repetition ("token repeat limit reached") and cap reply length."""
    want = {"temperature": 0.3, "repeatPenalty": 1.15, "numPredict": 1024}
    for n in wf["nodes"]:
        if "lmChatOllama" in n["type"]:
            opts = n.setdefault("parameters", {}).setdefault("options", {})
            if any(opts.get(k) != v for k, v in want.items()):
                opts.update(want)
                log.append(f"{wf['name']}: {n['name']}: temperature 0.3, repeat penalty 1.15, max 1024 tokens")


def cmd_export():
    if healthy():
        raise SystemExit("n8n is running. Stop it first: tmux attach -t n8n, then Ctrl+C, then Ctrl+B D.")
    WORK.mkdir(exist_ok=True)
    for f in WORK.glob("*.json"):
        f.unlink()
    n8n("export:workflow", "--all", "--separate", f"--output={WORK}/")
    names = [wf.get("name") for _, wf in load_all()]
    print("Exported:", *names, sep="\n  ")


def cmd_patch():
    wfs = load_all()
    integ, b4, b5 = find(wfs, INTEGRATION), find(wfs, B4), find(wfs, B5)
    template = next((n for n in b4["nodes"] if "lmChatOllama" in n["type"]), None)
    if template is None:
        raise SystemExit("B4 has no Ollama Chat Model node to copy. Switch B4 to Ollama in the editor first.")
    log = []
    set_b4_final(b4, log)
    reset_integration_b4_node(integ, log)
    for wf in (integ, b4, b5):
        patch_agents(wf, log)
        swap_models(wf, template, log)
        tune_ollama(wf, log)
    single = [wf for _, wf in wfs if str(wf.get("name", "")).startswith(SINGLE)]
    for wf in single:                       # keep the baseline's model identical to the multi-agent one
        swap_models(wf, template, log)
        tune_ollama(wf, log)
    for f, wf in wfs:
        if wf is integ or wf is b4 or wf is b5 or any(wf is x for x in single):
            (WORK / f"PATCHED_{f.name}").write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n".join(log) if log else "Nothing to change (already patched).")
    print(f"\nPatched copies: {', '.join(p.name for p in WORK.glob('PATCHED_*.json'))}")
    print("Next: python ada/fix_agents_ada.py import")


def cmd_import():
    if healthy():
        raise SystemExit("n8n is running. Stop it first: tmux attach -t n8n, then Ctrl+C, then Ctrl+B D.")
    files = sorted(WORK.glob("PATCHED_*.json"))
    if not files:
        raise SystemExit("No patched files. Run: python ada/fix_agents_ada.py patch")
    for f in files:
        n8n("import:workflow", f"--input={f}")
    print("\nImported. Now:\n  1. start n8n:  tmux new -s n8n  ->  bash ada/start_n8n.sh  ->  Ctrl+B D"
          "\n  2. in the editor, Publish in this order: B5-Safety Agent, then B4, then the integration workflow"
          "\n  3. test 3 cases with run_eval.py")


if __name__ == "__main__":
    {"export": cmd_export, "patch": cmd_patch, "import": cmd_import}.get(
        sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
