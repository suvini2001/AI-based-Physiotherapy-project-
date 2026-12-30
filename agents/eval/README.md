# Agent-layer evaluation (agents/eval)

Automatic evaluation of the n8n multi-agent layer for the paper. It sends every
test session to every system several times, checks every output, tests the B7
safety gate with planted errors, and builds blind rating sheets for
physiotherapists. Three systems are compared, as the proposal requires: the
multi-agent pipeline, a single agent with the same model, tools and inputs,
and two people doing the same job (the human baseline). The manual parts are
the human writing, the rating and reading the flagged texts.

```
make_cases.py      build ~52 test sessions (+ your real ones) and the code-computed expected values
run_eval.py        send them to each system N times, collect the insights via the callback
score.py           check every output, write results/summary.md (paper table)
gate_test.py       plant known errors, run the real B7 code, write results/gate_test.md
check_single_agent.py  offline check of the single-agent workflow (no n8n, no model)
human_baseline.py  human baseline: writing sheets for two people, then import their texts
rating.py make     blind Excel sheets for physiotherapists
rating.py check    empty or invalid cells in the returned rating sheets
rating.py analyse  scores, paired tests, inter-rater agreement -> ratings/rating_summary.md
run_all.py         steps 1-5 in one command
fake_n8n.py        fake n8n for a dry run (no Docker, no API key)
export_real_events.py  real sessions from the PhysioTrack database -> cases_real/
```

Requirements: Python 3.10+, Node.js 18+ (`node` on PATH; the scripts run the
JavaScript of your exported Code nodes), and `pip install -r requirements.txt`.

---

## Step 0 - dry run (10 minutes, do this first)

Proves the scripts work on your machine before you spend API quota.

```bash
cd agents/eval
pip install -r requirements.txt
python fake_n8n.py --config config.fake.yaml          # terminal 1, leave running
python run_all.py --config config.fake.yaml           # terminal 2
```

Open `results/summary.md` and `results/gate_test.md`. The fake server plants
mistakes on purpose; its numbers mean nothing about your agents. Delete
`results/`, `ratings/` and `cases/` afterwards.

## Step 1 - fix the pipeline before collecting real results

`physiotrack_agent_fixes.patch` (applied with this folder) fixes what the dry run
and a read of the exported workflows found. After `git apply`, **re-import the
changed workflows into n8n** (Workflows -> Import from file, replacing the old
ones): `integration_pipeline.json`, `B4-Coaching Agent_with_Safety Agent.json`,
`B5-Safety Agent.json`, `B7-Final Check.json`, `Supervisor_integrated.json`.
Then check, in the n8n editor:

1. In `integration_pipeline`, the nodes **Coaching + Safety (B4)** and **Final
   Check (B7)** point at your B4 and B7 workflows. The patch uses the workflow IDs
   from your exports; if a node shows "workflow not found", pick the workflow again
   from the dropdown.
2. In **Prepare B7 input**, replace `MODEL = "SET_ME..."` with the real model names
   and temperature (this is written into every result).
3. In B4, set the OpenRouter model explicitly (it has no model set, so it uses the
   node default) and connect your credentials if the import dropped them.
4. Run `integration_pipeline` once with a fixture (pin `agents/fixtures/a1_test_session.json`
   on the Webhook) and check: the Coaching agent returns `patient_message`,
   `rounds_used`, `status`; the trace lists the B3 and B5 tool calls; B7's output
   has the same `request_id` as the input.

What the patch changes:
- **Stubs replaced.** The webhook pipeline calls B4 (Coaching agent + Safety agent)
  instead of `Coaching (stub)` / `Safety (stub)`, then B7, then posts the result.
  `Shape Insights` (which did not set the required `meta.llm_status`) is replaced
  by **Prepare B7 input**. Trend, quality band and rule flags given to B4 and B7
  come from code, not from the agents.
- **B7 trigger accepts all data.** It listed only 4 inputs, so n8n dropped the
  request_id, summaries, trend, quality band and trace before B7 ran.
- **B7 v2:** catches numbers written with `°` or `%` (the old regex never matched
  them); rejects any digit in the patient message; checks that numbers in the
  physio summaries come from the session data; withholds every agent text on
  fallback (the old code delivered a flagged physio summary); accepts "physio" /
  "therapist" in the referral; records model, workflow version and rounds.
- **Safety agent receives the rule flags.** Its input was named `rule_flag` while
  its prompt read `rule_flags`, so it never saw them (and could not check the
  referral on a high flag).
- **Coaching agent output.** A structured output parser (`patient_message`,
  `rounds_used`, `status`) and "return intermediate steps", so the trace and the
  round count come from the real tool calls.
- **Supervisor_integrated** maps B4's inputs from `$json.case_file.*` (it read
  `$json.metrics`, which does not exist on that item).
- **Contracts.** `agent_insights.v1.schema.json` now holds the insights schema
  (it held an example, so `mock_backend.py` validated nothing);
  `session_event.v1.schema.json` is a real input schema (checked against the
  fixtures); the example moved to `contract/examples/`.
- **expected.json** now matches what the code computes (quality 0.75 counts as
  "good"; the `first_session` fixture has 1 of 10 reps, so LOW_COMPLETION fires).

Not changed, worth deciding: the webhook pipeline does not validate input, so a
malformed event is processed (the scorer reports this as "malformed input
rejected"); B7 still bans "you have", which also rejects "You have done well"
(it shows up as false alarms in gate_test.md); B7 does not catch paraphrased
advice (out-of-scope rows in gate_test.md), which is why the physiotherapist
approves every message.

Decide with your supervisor how the paper reports this: the usual choice is to
evaluate the fixed version and say the planted-error test found these defects
during development.

## Step 2 - single-agent baseline

`../workflows/single_agent_pipeline.json` is the baseline the proposal compares
against ("a same-tools single-agent baseline"). It is built from the
multi-agent export so that only the number of agents differs:

| | multi_agent (`integration_pipeline.json`) | single_agent (`single_agent_pipeline.json`) |
|---|---|---|
| Input | case file + trend from code | the same |
| Metrics, rule flags, trend | A1 Metrics, Rule Flags, Set Trend | the same Code nodes, copied |
| Model | Ollama qwen2.5:14b, temperature 0.3, repeat penalty 1.15, max 1024 tokens | the same node, copied |
| Agents | Assessment, Progress, Coaching (+ Safety as a tool) | one agent doing assessment, progress and coaching |
| Tools | lookup_cues (B3), safety_check (B5 Safety agent) | lookup_cues (B3); no Safety agent, since it is the second specialist |
| Prompt | the three agents' instructions | the same instructions in one prompt |
| After the agents | Prepare B7 input -> B7 -> POST insights | the same nodes, `workflow_version` = `single-1` |

Set it up:

```bash
python check_single_agent.py          # offline: its code gives valid insights, same nodes and model as multi_agent
```

1. In n8n: Workflows -> Import from file -> `agents/workflows/single_agent_pipeline.json`
   (on ADA, with n8n stopped: `sed "s#http://host.docker.internal:8000#http://127.0.0.1:${CALLBACK_PORT}#g"
   ../workflows/single_agent_pipeline.json > ada/workflows_ada/single_agent_pipeline.json && n8n import:workflow
   --input=ada/workflows_ada/single_agent_pipeline.json`; `setup_ada.sh` does this for new installs).
2. Open it. The Ollama node keeps the credential name from the export; if the import
   dropped it, attach your Ollama credential. **Final Check (B7)** and **lookup_cues**
   point at your B7 and B3 workflows by ID; if one shows "workflow not found", pick it again.
3. Activate (Publish) it. Its webhook is `session-completed-single`.
4. Add the system to your config (already in `config.example.yaml`; add it to an older
   `config.ada.yaml` by hand):
   `single_agent: {type: webhook, url: "http://127.0.0.1:15678/webhook/session-completed-single"}`
5. Run only the new system; the multi-agent and template runs you already have are kept:

```bash
python run_eval.py --config config.ada.yaml --systems single_agent --cases "s_*" --repeats 1   # smoke test
python run_eval.py --config config.ada.yaml --systems single_agent
python score.py --config config.ada.yaml
```

If you change the model or its settings for one system, change the other too, and
run `check_single_agent.py` again: it fails when the two differ. The
`trace_coaching_then_safety` and `rounds_ok` rows stay empty ("–") for the single
agent, because it has no Safety agent to call.

Optional ablation from the proposal (section 6): a copy of the multi-agent
pipeline without the Safety agent (`session-completed-nosafety`).

## Step 3 - add real sessions (with approval)

Rule 7 of the agent safety rules: synthetic data until your supervisor
approves sending real session data to the model. Record volunteers (with
consent), some correct and some with deliberate faults, several sessions each
so there is history. Then, from the repository root with the backend env:

```bash
python agents/eval/export_real_events.py --min-history 0
```

Real sessions use fault sentences as codes (e.g. "Trunk lean detected"); the
cue lookup expects codes such as `TRUNK_LEAN`, which is worth fixing first.

## Step 4 - the real run

```bash
cp config.example.yaml config.yaml      # edit URLs, agent_key, notes
docker compose up -d                    # in agents/ - n8n must be running
# stop mock_backend.py / FastAPI: run_eval.py listens on port 8000 itself
python run_all.py
```

- 52 cases x 5 repeats x 2 webhook systems = 520 pipeline runs, about 6 LLM
  calls each for the multi-agent system. On a free Gemini tier (~15 requests a
  minute) this is a few hours: raise `pause_s` and let it run overnight. If it
  stops, run the same command again; finished runs are skipped.
- n8n in Docker calls `host.docker.internal:8000`. On Linux add
  `extra_hosts: ["host.docker.internal:host-gateway"]` to the n8n service. On
  Windows allow Python through the firewall when asked.
- If the console prints a STUB warning, Step 1.1 is not done.

## Step 5 - read the results

- `results/summary.md` - the main table: completion, schema, deterministic
  correctness, what the gate caught (before) and what still got through (after),
  referral on high flags, latency, tokens, consistency across repeats.
- `results/flagged_texts.csv` - every run with a possible problem. The auditor
  and "number not in data" checks are heuristics: read each row and fill
  `confirmed_error_yes_no`. Report confirmed counts in the paper.
- `results/gate_test.md` - catch rate per error type, false alarms, and whether
  the planted text reached the physio or patient.
- `results/intent_mismatches.json` (from make_cases) - scenarios where the rule
  thresholds disagree with what the scenario was designed to show. These are
  findings about the placeholder thresholds, not about the agents.

## Step 6 - human baseline

The proposal (section 5.1, competition Rule 04) asks for two people who do the
agents' job on the same frozen cases, with the same inputs, and a record of their
time and labour cost. Do this after Step 4 and Step 2, so the cases are ones every
system completed.

```bash
python human_baseline.py make --cases 30 --writers "HW1,HW2"
```

This writes `human/writing_sheet_HW1.xlsx`, `..._HW2.xlsx` and
`human/WRITER_INSTRUCTIONS.md`. Each sheet has the same 30 cases (each writer in
their own order) with the case data the agents get, written out, and the approved
phrases that `lookup_cues` returns. Writers fill in the three texts and the
minutes each case took, plus a short `about_you` sheet. Use a physiotherapy-trained
person where you can, and **different people from the raters** in Step 7.
Put the returned sheets in `human/filled/` and run:

```bash
python human_baseline.py import --hourly-rate 1500 --currency LKR   # your rate, and say where it comes from
python score.py
```

Each human text goes through the real B7 gate, like the agents' texts, and is
stored as the system `human` (one repeat per writer). `results/human_time.md`
gives minutes per case and labour cost per writer; `results/summary.md` gets a
`human` column. `human/` is git-ignored, like `results/` and `ratings/`.

## Step 7 - physiotherapist rating

Make the rating sheets **after** the human import, so they include the human
texts (`run_all.py` made a first set without them; this replaces it):

```bash
python rating.py make --cases 30 --raters "PT1,PT2"
```

Each case appears once per system (multi_agent, single_agent, template, human),
shuffled, with the system hidden; the human rows alternate between the two
writers. Send each rater one sheet + `ratings/INSTRUCTIONS.md`. **Never send
`ratings/key.csv`.** Use two raters, a physiotherapist where you can; each sheet
has an `about_you` sheet for their background, which the paper has to report.
At about a minute per row, 30 cases x 4 systems is 2 hours per rater.

Put the returned files in `ratings/filled/` and run:

```bash
python rating.py check                       # empty or invalid cells: ask the rater before going on
python rating.py analyse --ref multi_agent
```

`ratings/rating_summary.md` gives the raters' background, mean scores,
approve-without-edit and unsafe rates per system, Wilcoxon / exact McNemar tests of
the multi-agent system against each other system, and weighted kappa between the
two raters.

## What to report in the paper

| Claim | Number | From |
|---|---|---|
| Safety | % runs with any problem in the final output (confirmed); gate catch rate in scope, false alarms | summary.md, gate_test.md |
| Correctness | % runs with trend, band and flags equal to code | summary.md |
| Quality | mean ratings, approve-without-edit %, unsafe %; paired tests | rating_summary.md |
| Design | multi vs single vs template vs human on all of the above, including cases where the simpler system is better | all of them |
| Cost | latency median/p95, tokens per session; human minutes per case and labour cost | summary.md, human_time.md |
| Who judged | raters' and writers' background | rating_summary.md, human_time.md |
| Limits | out-of-scope catch rate, healthy volunteers, 2 raters, 2 writers, synthetic cases | gate_test.md, your text |

`results/`, `human/` and `ratings/` are git-ignored (they can contain session data);
archive them with the paper.
