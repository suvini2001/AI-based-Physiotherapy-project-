"""ollama_tool_test.py - test the Coaching Agent's final step directly against Ollama, without n8n.

Question: does qwen2.5:14b return an EMPTY reply when it has tools AND is told to answer in JSON?
It replays the end of a normal Coaching run (cues looked up, Safety approved the draft) and asks
for the final answer, 5 times with a JSON-only instruction and 5 times with a plain-text one,
using streaming as n8n does.

Run on ADA (Ollama must be running):  python3 ada/ollama_tool_test.py
"""
import json
import os
import urllib.request

HOST = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435")
MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:14b")
N = 5

BASE_SYSTEM = (
    "You are the Coaching agent in a physiotherapy team. You write short, encouraging messages for "
    "patients after their exercise session. First call lookup_cues, then write a draft of at most 3 short "
    "sentences using the cues, then call safety_check with your draft. Never mention numbers or diagnoses."
)
ENDINGS = {
    "json_final": '\n\nWhen you are finished, reply with ONLY a JSON object, no other text: '
                  '{"patient_message": "...", "rounds_used": 1, "status": "approved"}',
    "text_final": "\n\nWhen you are finished, reply with the final patient message only, as plain text.",
}
TOOLS = [
    {"type": "function", "function": {
        "name": "lookup_cues", "description": "Returns approved coaching phrases for this session.",
        "parameters": {"type": "object", "properties": {"input": {"type": "string"}}, "required": ["input"]}}},
    {"type": "function", "function": {
        "name": "safety_check", "description": "Checks a draft patient message. Returns verdict and issues.",
        "parameters": {"type": "object", "properties": {"draft_message": {"type": "string"}},
                       "required": ["draft_message"]}}},
]
DRAFT = "Good effort today. Focus on keeping your trunk upright during the movement."
HISTORY = [
    {"role": "user", "content": "Quality band: fair\nTrend: improving\nFindings: TRUNK_LEAN in 4 reps\n"
                                "Rule flags: []\n\nWrite a short encouraging patient message."},
    {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "lookup_cues", "arguments": {"input": "lookup"}}}]},
    {"role": "tool", "content": json.dumps({"TRUNK_LEAN": [
        {"cue_id": "cue_trunk_upright", "text": "Focus on keeping your trunk upright during the movement."}]})},
    {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "safety_check", "arguments": {"draft_message": DRAFT}}}]},
    {"role": "tool", "content": json.dumps({"verdict": "approve", "issues": []})},
]


def chat(system):
    body = {"model": MODEL, "stream": True, "tools": TOOLS,
            "options": {"temperature": 0.3, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system}] + HISTORY}
    req = urllib.request.Request(f"{HOST}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    content, calls, done = "", [], {}
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            if not line.strip():
                continue
            chunk = json.loads(line)
            msg = chunk.get("message") or {}
            content += msg.get("content") or ""
            calls += msg.get("tool_calls") or []
            if chunk.get("done"):
                done = chunk
    return content, calls, done.get("eval_count")


if __name__ == "__main__":
    print(f"Ollama {HOST}  model {MODEL}  {N} tries per variant\n")
    for name, ending in ENDINGS.items():
        empty = 0
        print(f"== {name}")
        for i in range(N):
            content, calls, tokens = chat(BASE_SYSTEM + ending)
            is_empty = not content.strip() and not calls
            empty += is_empty
            what = ("EMPTY" if is_empty else
                    f"tool_call {[c['function']['name'] for c in calls]}" if calls and not content.strip() else
                    repr(content.strip()[:90]))
            print(f"   try {i + 1}: tokens={tokens}  {what}")
        print(f"   -> empty replies: {empty}/{N}\n")
