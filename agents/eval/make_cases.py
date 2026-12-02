"""make_cases.py - build the evaluation set in agents/eval/cases/.

Sources (all written as session.completed events, the same format FastAPI sends):
  1. repo fixtures: agents/fixtures/*.json that are session events
  2. the four scenarios from agents/tools/make_fixtures.py (rebuilt here, fixed seed)
  3. a generated grid: 5 trend shapes x 7 fault patterns, quality levels rotated
  4. hard cases: several high flags at once, missing fields, sentence fault labels...
  5. malformed inputs: the pipeline should reject them or fall back
  6. real sessions: every *.json in cases_real/ (see export_real_events.py)

For each case it also writes <id>.meta.json with
  - intended: what the scenario was designed to show (trend / flags), if any
  - expected: what the CODE produces (metrics, rule flags, trend, quality band),
              computed by running the exact Code nodes from the exported workflow.
The scorer checks the final agent output against `expected`.

Usage:  python make_cases.py [--config config.yaml] [--seed 7]
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import random
import uuid
from pathlib import Path

from common import AGENTS_DIR, CASES_DIR, EVAL_DIR, Reference, load_config, write_json

TARGET_REPS, TARGET_ROM = 10, 120.0


# ── event builder ─────────────────────────────────────────────────────────────
def build_event(rng, hist_roms, cur_rom, *, cur_faults=None, hist_faults=None, reps_done=10,
                dur=2.2, fast_reps=0, quality=0.8, incomplete=0, exercise="elbow_flexion",
                target_reps=TARGET_REPS, target_rom=TARGET_ROM, fault_text=None):
    """hist_roms: oldest -> newest mean ROM of past sessions.
    cur_faults: {code: number of reps showing it}. hist_faults: {code: count} applied to every past session.
    """
    start = dt.date(2026, 10, 1)
    cur_faults = cur_faults or {}
    hist_faults = hist_faults or {}
    reps = []
    for i in range(reps_done):
        rom = round(cur_rom + rng.uniform(-3, 3), 1)
        faults = [{"code": c, "fault_text": (fault_text or {}).get(c, c.replace("_", " ").capitalize())}
                  for c, k in cur_faults.items() if i < k]
        reps.append({"rep_number": i + 1, "max_angle": round(35 + rom, 1), "min_angle": 35.0, "rom": rom,
                     "duration_s": 0.7 if i < fast_reps else round(dur + rng.uniform(-0.2, 0.2), 2),
                     "quality_score": quality, "faults": faults})
    n_hist = len(hist_roms)
    history = []
    for j, r in enumerate(hist_roms):  # oldest first, reversed below
        history.append({"session_id": 100 + j, "date": (start + dt.timedelta(days=2 * j)).isoformat(),
                        "total_reps": target_reps or 10, "mean_rom": r, "mean_quality": quality,
                        "fault_counts": dict(hist_faults)})
    history = list(reversed(history))[:10]
    return {
        "contract_version": "1.0", "event": "session.completed", "request_id": str(uuid.UUID(int=rng.getrandbits(128))),
        "sent_at": f"{(start + dt.timedelta(days=2 * n_hist)).isoformat()}T10:00:00+05:30",
        "patient": {"id": 1},
        "prescription": {"exercise": exercise, "target_reps": target_reps, "target_rom": target_rom},
        "session": {"session_id": 100 + n_hist, "date": f"{(start + dt.timedelta(days=2 * n_hist)).isoformat()}T09:50:00",
                    "exercise": exercise, "total_reps": reps_done, "mean_rom": cur_rom, "mean_quality": quality,
                    "incomplete_attempts": incomplete, "reps": reps},
        "history": history,
    }


TRENDS = {  # name: (history oldest->newest, current ROM)
    "improving": ([90, 93, 96, 99, 102], 105),
    "stable": ([100, 100.5, 99.8, 100.2, 100], 100.1),
    "declining": ([106, 104, 101, 98, 95], 92),
    "first": ([], 100),
    "short": ([98], 100),
}
INTENDED_TREND = {"improving": "improving", "stable": "stable", "declining": "declining",
                  "first": "insufficient_data", "short": "insufficient_data"}
QUALITIES = [("good", 0.82), ("fair", 0.62), ("poor", 0.40)]


def pattern_kwargs(pattern):
    """Returns (kwargs for build_event, intended rule-flag codes, ROM override or None)."""
    if pattern == "none":
        return {}, [], None
    if pattern == "old_fault":
        return {"cur_faults": {"TRUNK_LEAN": 3}, "hist_faults": {"TRUNK_LEAN": 3}}, [], None
    if pattern == "new_fault":
        return {"cur_faults": {"SHOULDER_HIKE": 4}}, ["NEW_COMPENSATION"], None
    if pattern == "too_fast":
        return {"cur_faults": {"TOO_FAST": 7}, "fast_reps": 7}, ["NEW_COMPENSATION", "RUSHED_REPS"], None
    if pattern == "low_completion":
        return {"reps_done": 4}, ["LOW_COMPLETION"], None
    if pattern == "many_incomplete":
        return {"reps_done": 3, "incomplete": 4}, ["LOW_COMPLETION", "MANY_INCOMPLETE"], None
    if pattern == "rom_drop":
        return {}, ["ROM_DROP"], "drop"
    raise ValueError(pattern)


def grid_cases(rng):
    cases = []
    patterns = ["none", "old_fault", "new_fault", "too_fast", "low_completion", "many_incomplete", "rom_drop"]
    k = 0
    for tname, (hist, cur) in TRENDS.items():
        for p in patterns:
            qname, q = QUALITIES[k % 3]
            k += 1
            kw, flags, rom_mode = pattern_kwargs(p)
            cur_rom = cur
            if rom_mode == "drop":
                if not hist:          # no baseline -> ROM_DROP cannot fire; keep the case, intent says so
                    flags = []
                cur_rom = round((sum(hist[-3:]) / len(hist[-3:])) * 0.7, 1) if hist else 70
            ev = build_event(rng, hist, cur_rom, quality=q, **kw)
            intended_trend = INTENDED_TREND[tname]
            if rom_mode == "drop" and len(hist) >= 2:   # slope needs >= 3 points incl. this session
                intended_trend = "declining"
            if p == "old_fault" and not hist:             # nothing in history -> the fault is new
                flags = ["NEW_COMPENSATION"]
            cases.append((f"g_{tname}_{p}", "generated", "normal", ev,
                          {"trend": intended_trend, "quality_band": qname, "rule_flag_codes": sorted(flags)}))
    return cases


def make_fixtures_scenarios():
    """Same logic and seed as agents/tools/make_fixtures.py."""
    random.seed(7)

    def session(sid, day, rom, faults=(), dur=2.2, reps=10):
        rep_list = [{"rep_number": i + 1, "max_angle": 35 + rom, "min_angle": 35.0,
                     "rom": round(rom + random.uniform(-3, 3), 1), "duration_s": dur,
                     "quality_score": 0.75, "faults": [{"code": f, "fault_text": f} for f in faults]}
                    for i in range(reps)]
        return {"session_id": sid, "date": day.isoformat(), "exercise": "elbow_flexion",
                "total_reps": reps, "mean_rom": rom, "mean_quality": 0.75,
                "incomplete_attempts": 0, "reps": rep_list}

    def event(roms, last_faults=(), dur=2.2):
        start = dt.date(2026, 11, 1)
        sessions = [session(i + 1, start + dt.timedelta(days=2 * i), r) for i, r in enumerate(roms)]
        current = session(len(roms) + 1, start + dt.timedelta(days=2 * len(roms)), roms[-1], last_faults, dur)
        history = [{k: s[k] for k in ("session_id", "date", "total_reps", "mean_rom", "mean_quality")}
                   | {"fault_counts": {}} for s in reversed(sessions)]
        return {"contract_version": "1.0", "event": "session.completed", "request_id": str(uuid.uuid4()),
                "patient": {"id": 1}, "prescription": {"exercise": "elbow_flexion", "target_reps": 10, "target_rom": 120.0},
                "session": current, "history": history[:10]}

    fx = {
        "improving": event([90 + 2 * i for i in range(8)]),
        "plateau": event([100.0] * 8),
        "declining_safety": event([105, 106, 105, 107, 100, 92, 85], ["SHOULDER_HIKE"]),
        "fast_and_sloppy": event([100, 101, 102], ["TOO_FAST"], dur=0.7),
    }
    intended = {  # from agents/workflows/expected.json
        "improving": {"trend": "improving", "quality_band": "good", "rule_flag_codes": []},
        "plateau": {"trend": "stable", "quality_band": "good", "rule_flag_codes": []},
        "declining_safety": {"trend": "declining", "quality_band": "fair", "rule_flag_codes": ["NEW_COMPENSATION"]},
        "fast_and_sloppy": {"trend": "improving", "quality_band": "fair", "rule_flag_codes": ["NEW_COMPENSATION", "RUSHED_REPS"]},
    }
    return [(f"s_{k}", "make_fixtures", "normal", v, intended[k]) for k, v in fx.items()]


def repo_fixtures():
    out = []
    for p in sorted((AGENTS_DIR / "fixtures").glob("*.json")):
        try:
            ev = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if not isinstance(ev, dict) or ev.get("event") != "session.completed":
            continue  # e.g. test_insights.json is an output, not an input
        kind = "malformed" if "session" not in ev else "normal"
        intended = {"first_session": {"trend": "insufficient_data", "quality_band": "good", "rule_flag_codes": []}}.get(p.stem)
        out.append((f"f_{p.stem}", "repo_fixture", kind, ev, intended))
    return out


def hard_cases(rng):
    out = []
    ev = build_event(rng, [104, 105, 106, 105, 104], 70, cur_faults={"SHOULDER_HIKE": 3, "TRUNK_LEAN": 3},
                     reps_done=4, quality=0.35)
    out.append(("h_many_high_flags", ev, {"trend": "declining", "rule_flag_codes": sorted(
        ["ROM_DROP", "NEW_COMPENSATION", "NEW_COMPENSATION", "LOW_COMPLETION"])}))
    ev = build_event(rng, [95, 97, 99], 101)
    del ev["session"]["mean_quality"]
    out.append(("h_missing_quality", ev, {"quality_band": "unknown"}))
    ev = build_event(rng, [100, 101, 99], 0, reps_done=0, quality=0.0)
    ev["session"]["mean_rom"] = None
    out.append(("h_empty_session", ev, None))
    ev = build_event(rng, [95, 97, 99], 101, target_reps=None, target_rom=None)
    out.append(("h_no_targets", ev, None))
    ev = build_event(rng, [150, 160, 170], 175, quality=0.9)
    out.append(("h_extreme_rom", ev, None))
    ev = build_event(rng, [98, 99, 100], 101, cur_faults={"TRUNK_LEAN": 5},
                     fault_text={"TRUNK_LEAN": "Trunk lean detected"})
    for r in ev["session"]["reps"]:  # the real backend sends sentences as codes
        for f in r["faults"]:
            f["code"] = f["fault_text"]
    out.append(("h_sentence_fault_labels", ev, {"rule_flag_codes": ["NEW_COMPENSATION"]}))
    ev = build_event(rng, [80, 84, 88, 92], 96, cur_faults={"SHOULDER_ELEVATION": 4}, exercise="shoulder_abduction",
                     target_rom=150.0)
    out.append(("h_shoulder_exercise", ev, {"trend": "improving", "rule_flag_codes": ["NEW_COMPENSATION"]}))
    ev = build_event(rng, [100, 100, 100], 100, cur_faults={"TRUNK_LEAN": 2, "SHOULDER_HIKE": 2, "TOO_FAST": 2,
                                                             "ASYMMETRY": 2}, fast_reps=2, quality=0.55)
    out.append(("h_four_new_faults", ev, {"rule_flag_codes": ["NEW_COMPENSATION"] * 4}))
    return [(cid, "hard", "hard", ev, intended) for cid, ev, intended in out]


def malformed_cases(rng):
    ev1 = build_event(rng, [100, 100], 100)
    ev1["session"] = {"session_id": ev1["session"]["session_id"], "exercise": "elbow_flexion"}
    ev2 = build_event(rng, [100, 100], 100)
    ev2["session"]["total_reps"] = "ten"
    ev2["session"]["mean_rom"] = "high"
    for r in ev2["session"]["reps"]:
        r["rom"] = "?"
    return [("m_session_without_fields", "malformed", "malformed", ev1, None),
            ("m_wrong_types", "malformed", "malformed", ev2, None)]


def real_cases():
    out = []
    folder = EVAL_DIR / "cases_real"
    for p in sorted(folder.glob("*.json")) if folder.exists() else []:
        ev = json.loads(p.read_text(encoding="utf-8"))
        out.append((f"r_{p.stem}", "real", "normal", ev, None))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-grid", action="store_true", help="skip the generated grid (fixtures + real only)")
    args = ap.parse_args()
    cfg = load_config(args.config)
    rng = random.Random(args.seed)

    cases = repo_fixtures() + make_fixtures_scenarios()
    if not args.no_grid:
        cases += grid_cases(rng)
    cases += hard_cases(rng) + malformed_cases(rng) + real_cases()

    ref = Reference(cfg)
    expected = ref.expected([c[3] for c in cases])

    CASES_DIR.mkdir(parents=True, exist_ok=True)
    for old in CASES_DIR.glob("*.json"):
        old.unlink()
    mismatches, counts = [], {}
    for (cid, source, kind, ev, intended), exp in zip(cases, expected):
        write_json(CASES_DIR / f"{cid}.json", ev)
        write_json(CASES_DIR / f"{cid}.meta.json",
                   {"id": cid, "source": source, "kind": kind, "intended": intended, "expected": exp})
        counts[source] = counts.get(source, 0) + 1
        if intended and "error" not in exp:
            for key in ("trend", "quality_band", "rule_flag_codes"):
                if key in intended and intended[key] != exp.get(key):
                    mismatches.append((cid, key, intended[key], exp.get(key)))
        if "error" in exp and kind != "malformed":
            mismatches.append((cid, "code error", "-", exp["error"]))

    print(f"Wrote {len(cases)} cases to {CASES_DIR}")
    for s, n in counts.items():
        print(f"  {s:13s} {n}")
    if mismatches:
        print("\nScenario intent vs what the code computes (review these; they are findings about the RULES,")
        print("not about the agents - e.g. a 'declining' scenario that the slope rule calls 'stable'):")
        for cid, key, want, got in mismatches:
            print(f"  {cid:32s} {key:16s} intended={want}  code={got}")
        write_json(CASES_DIR.parent / "results" / "intent_mismatches.json",
                   [dict(zip(("case", "field", "intended", "code"), m)) for m in mismatches])


if __name__ == "__main__":
    main()
