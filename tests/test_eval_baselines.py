"""Checks for the agent-evaluation baselines (agents/eval): human baseline import and scoring.
Small fake cases; no n8n, Node or model needed."""
import csv
import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest

pytest.importorskip("yaml")
EVAL = Path(__file__).resolve().parents[1] / "agents" / "eval"
sys.path.insert(0, str(EVAL))

import human_baseline as hb  # noqa: E402
import score  # noqa: E402

CASES = ["c1", "c2", "c3"]


def fake_case(cid):
    return {"id": cid, "event": {"session": {"session_id": 1}},
            "meta": {"id": cid, "kind": "normal", "source": "generated",
                     "expected": {"rule_flags": [], "rule_flag_codes": [], "metrics": {"fault_counts": {}},
                                  "quality_band": "good", "trend": "stable"}}}


class FakeReference:
    def __init__(self, cfg):
        pass

    def gate(self, inputs):
        return [{"ok": True, "json": {"coaching": {"patient_message": i["coaching_output"]}}} for i in inputs]


@pytest.fixture
def human_env(tmp_path, monkeypatch):
    human, results = tmp_path / "human", tmp_path / "results"
    (human / "filled").mkdir(parents=True)
    (human / "cases.json").write_text(json.dumps({"cases": CASES, "writers": ["HW1"]}))
    monkeypatch.setattr(hb, "HUMAN_DIR", human)
    monkeypatch.setattr(hb, "RESULTS_DIR", results)
    monkeypatch.setattr(hb, "ratable_cases", lambda: {c: fake_case(c) for c in CASES})
    monkeypatch.setattr(hb, "load_config", lambda path=None: {})
    monkeypatch.setattr(hb, "Reference", FakeReference)
    monkeypatch.setattr(hb, "case_numbers", lambda ev: [])
    return human, results


def write_sheet(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=hb.COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in hb.COLUMNS})


def row(cid, msg="Well done today.", minutes=6):
    return {"case_id": cid, "assessment_summary": "As recorded.", "progress_summary": "Stable.",
            "patient_message": msg, "minutes_taken": minutes}


def test_duplicate_row_is_used_once_and_empty_case_counts_as_not_done(human_env):
    human, results = human_env
    write_sheet(human / "filled" / "writing_sheet_HW1.csv",
                [row("c1", "First version.", 6), row("c1", "Pasted again.", 6),   # duplicate
                 row("c2", minutes=4),
                 {"case_id": "c3"}])                                              # left empty
    hb.cmd_import(Namespace(config=None, force=False, hourly_rate=60.0, currency="LKR"))
    runs = results / "runs" / "human"
    c1 = json.loads((runs / "c1__r1.json").read_text())
    assert c1["status"] == "ok" and c1["raw_texts"]["patient_message"] == "First version."
    c3 = json.loads((runs / "c3__r1.json").read_text())
    assert c3["status"] == "not_written" and c3["payload"] is None
    report = (results / "human_time.md").read_text()
    assert "| HW1 | 2 |" in report                     # two texts, not three
    assert "| 0.17 |" in report                        # 6 + 4 minutes = 0.17 h, not 16 minutes
    assert "duplicate rows ignored" in report and "c1" in report
    assert "cases not written" in report and "c3" in report


def test_not_written_lowers_completion_but_is_not_an_error():
    case = fake_case("c3")
    row_ = score.score_run({"system": "human", "case": "c3", "rep": 1, "status": "not_written",
                            "latency_s": None, "payload": None}, case, None)
    summary = score.summarise([row_])["human"]
    assert summary["completed"] == (0, 1) and summary["errors"] == 0


def test_consistency_leaves_out_different_writers():
    rows = [{"system": sysname, "case": "c1", "kind": "normal", "status": "ok", "fallback": False,
             "det_trend": "stable", "det_band": "good", "det_flags": "", "patient_message": "Hello."}
            for sysname in ("human", "human", "multi_agent", "multi_agent")]
    cons = score.consistency(rows)
    assert "human" not in cons and cons["multi_agent"]["cases"] == 1


@pytest.mark.parametrize("trace, expected", [
    ([{"to": "B4 coaching"}, {"to": "B5 safety"}], True),     # multi-agent: has the loop
    ([{"to": "lookup_cues"}, {"to": "single agent"}], None),  # single agent: no loop, no row
    ([], True),                                               # no trace: keep the old behaviour
])
def test_rounds_counted_only_with_a_safety_loop(trace, expected):
    payload = {"agent_trace": trace, "coaching": {"rounds_used": 1, "patient_message": "Well done."},
               "assessment": {"quality_band": "good"}, "progress": {"trend": "stable"}, "meta": {}}
    r = score.score_run({"system": "x", "case": "c1", "rep": 1, "status": "ok", "latency_s": 1.0,
                         "payload": payload}, fake_case("c1"), None)
    assert r.get("rounds_ok") is expected
