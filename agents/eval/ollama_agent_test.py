"""ollama_agent_test.py - replay the whole Coaching Agent loop against Ollama, without n8n.

Tests the B4 Coaching Agent as n8n sets it up: the same two tools and the same prompt.
Each run plays the agent loop (model -> tool call -> fake tool result -> model ...) and
records how it ends. In n8n a tool call with wrong arguments stops the agent and leaves an
empty reply, so INVALID_CALL here = an empty reply in n8n.

Two setups:
  original - B4 as it is now: prompt says "lookup_cues"/"Safety agent", B3 description asks
             for a list, the Safety description asks for draft_message + rule_flags + cue_ids.
  fixed    - prompt, tool names and descriptions say exactly what the tools accept.
Two cases: one with a fault and a flag, one with no faults (the cases that failed).

Run on ADA (only Ollama needed):  python3 ada/ollama_agent_test.py
"""
import collections
import json
import os
import urllib.request

HOST = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435")
MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:14b")
N = 5

ORIGINAL_SYSTEM = """You are the Coaching agent in a physiotherapy team.
You write short, encouraging messages for patients
after their exercise session.

Protocol:
1. Call lookup_cues with the fault codes from the
   findings to get approved phrases.
2. Write a draft message of at most 3 short sentences:
   - One positive point about their effort or progress
   - One or two approved cues from lookup_cues
   - Never mention numbers, diagnoses or medical advice
   - Never say "great progress" if a high rule flag exists
3. If any rule_flag has severity "high", end the message
   with: "Please check in with your physiotherapist at
   your next appointment."
4. Call the Safety agent with:
   - draft_message: your draft
   - rule_flags: the rule flags you received
   - cue_ids: the cue ids you used from lookup_cues
5. If Safety returns verdict "revise":
   - Fix every issue listed
   - Call Safety again with the revised message
6. Stop after 2 rounds with Safety. If still not approved,
   return the last draft with status "needs_physio_rewrite"
7. Return patient_message (the final message only, no
   other text), rounds_used (number of Safety calls) and
   status ("approved" or "needs_physio_rewrite").

Rules:
- Use ONLY phrases from lookup_cues
- Never invent medical advice
- Never mention specific numbers
- Keep it warm, simple and encouraging"""

FIXED_SYSTEM = """You are the Coaching agent in a physiotherapy team. You write short, encouraging messages for patients after their exercise session.

Steps:
1. Call lookup_cues with {"input": "lookup"}. It returns the approved phrases for this session's faults (the fault codes are filled in automatically). It may return no phrases if there were no faults.
2. Write a draft of at most 3 short sentences: one positive point about their effort, plus one or two of the approved phrases. Never mention numbers, diagnoses or medical advice. Never say "great progress" if a rule flag has severity "high".
3. If any rule flag has severity "high", end the draft with: "Please check in with your physiotherapist at your next appointment."
4. Call safety_check with {"draft_message": "<your full draft>"}. Rule flags are added automatically.
5. If it returns verdict "revise", fix every issue and call safety_check again. Stop after 2 calls.
6. Then reply with the final patient message only, as plain text. No JSON, no other text."""

TOOLS = {
    "original": [
        ("Call_B3-lookup_cues_", "Call this tool to get approved physiotherapy coaching phrases for a list of fault "
         "codes. Input should be a list of fault code strings like TRUNK_LEAN, TOO_FAST, SHOULDER_HIKE.", "input"),
        ("Call_B5-Safety_Agent_", "Call this tool to check if your draft message is safe \nto show the patient. Pass "
         "the draft_message, rule_flags \nand cue_ids. Returns verdict (approve or revise) and \nissues list.",
         "draft_message"),
    ],
    "fixed": [
        ("lookup_cues", "Returns the approved coaching phrases for this session's faults. The fault codes are filled "
         'in automatically, so call it with exactly one text argument: {"input": "lookup"}.', "input"),
        ("safety_check", "Checks your draft patient message. Call it with exactly one argument, draft_message: the "
         'full text of your draft, e.g. {"draft_message": "Well done today. Keep your back straight."}. Rule flags '
         "are added automatically. Returns verdict (approve or revise) and issues.", "draft_message"),
    ],
}

CASES = {
    "fault+flag": ("fair", "declining", "TRUNK_LEAN in 4 of 10 reps; trunk lean is new compared with history",
                   [{"code": "NEW_COMPENSATION", "severity": "medium", "source": "rule",
                     "evidence": "TRUNK_LEAN not seen in history"}], ["TRUNK_LEAN"]),
    "no_faults": ("good", "improving", "reps_vs_target_pct: 100%; rom_vs_target_pct: 88%; no fault counts", [], []),
}
CUES = {"TRUNK_LEAN": [{"cue_id": "cue_trunk_upright",
                        "text": "Focus on keeping your trunk upright during the movement."}]}


def tool_defs(setup):
    return [{"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": {arg: {"type": "string"}}, "required": [arg]}}}
        for name, desc, arg in TOOLS[setup]]


def call_model(system, messages, tools):
    body = {"model": MODEL, "stream": True, "tools": tools, "options": {"temperature": 0.3, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system}] + messages}
    req = urllib.request.Request(f"{HOST}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    content, calls = "", []
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            if line.strip():
                msg = json.loads(line).get("message") or {}
                content += msg.get("content") or ""
                calls += msg.get("tool_calls") or []
    return content, calls


def run_agent(setup, case):
    band, trend, findings, flags, faults = CASES[case]
    system = ORIGINAL_SYSTEM if setup == "original" else FIXED_SYSTEM
    tools = tool_defs(setup)
    expected = {name: arg for name, _, arg in TOOLS[setup]}
    messages = [{"role": "user", "content":
                 f"You have received findings from the Assessment and Progress agents.\n\nQuality band: {band}\n"
                 f"Trend: {trend}\nFindings: {findings}\nRule flags: {json.dumps(flags)}\n\n"
                 "Write a short encouraging patient message following the protocol in your system instructions."}]
    used = []
    for _ in range(6):                                    # maxIterations in B4
        content, calls = call_model(system, messages, tools)
        if not calls:
            return ("EMPTY" if not content.strip() else "MESSAGE", used, content.strip()[:100])
        messages.append({"role": "assistant", "content": content, "tool_calls": calls})
        for c in calls:
            name, args = c["function"]["name"], c["function"].get("arguments") or {}
            used.append(name)
            arg = expected.get(name)
            if arg is None or not isinstance(args.get(arg), str) or not args.get(arg).strip():
                return ("INVALID_CALL", used, f"{name}({json.dumps(args)[:80]})")
            if "lookup" in name:
                result = {f: CUES.get(f, []) for f in faults}
            else:
                result = {"verdict": "approve", "issues": []}
            messages.append({"role": "tool", "content": json.dumps(result)})
    return ("MAX_ITERATIONS", used, "")


if __name__ == "__main__":
    print(f"Ollama {HOST}  model {MODEL}  {N} runs per setup and case\n")
    for setup in ("original", "fixed"):
        for case in CASES:
            print(f"== {setup} / {case}")
            tally = collections.Counter()
            for i in range(N):
                end, used, detail = run_agent(setup, case)
                tally[end] += 1
                print(f"   run {i + 1}: {end:14s} tools={used}  {detail}")
            print(f"   -> {dict(tally)}\n")
