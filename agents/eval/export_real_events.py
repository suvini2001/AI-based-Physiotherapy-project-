"""export_real_events.py - turn sessions saved in the PhysioTrack database into
evaluation cases (agents/eval/cases_real/*.json).

It uses the backend's own event builder (backend/agents_integration._build_event),
so each file is exactly what FastAPI would send to n8n for that session.

Run it from the repository root with the backend's environment and database
settings (the same .env you use for `uvicorn main:app`):

    python agents/eval/export_real_events.py                 # every session
    python agents/eval/export_real_events.py --patient 3     # one patient
    python agents/eval/export_real_events.py --min-history 1 # skip first sessions

Then run make_cases.py again; real sessions appear as r_<session_id>.

Ethics: only export sessions from people who consented to this use, and get your
supervisor's approval before these events are sent to any cloud model (rule 7 of
the agent safety rules). Patient ids are kept as internal numbers only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--patient", type=int)
    ap.add_argument("--min-history", type=int, default=0)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "cases_real"))
    args = ap.parse_args()

    try:
        from database import SessionLocal               # noqa: E402
        from models import Session as SessionModel      # noqa: E402
        from agents_integration import _build_event     # noqa: E402
    except Exception as e:  # pragma: no cover - depends on the user's backend env
        raise SystemExit(f"Could not import the backend ({e}). Run from the repo root with the backend env active.")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    db = SessionLocal()
    n = 0
    try:
        q = db.query(SessionModel)
        if args.patient is not None:
            q = q.filter(SessionModel.patient_id == args.patient)
        for s in q.order_by(SessionModel.id).all():
            ev = _build_event(s.id, db)
            if ev is None or len(ev.get("history") or []) < args.min_history:
                continue
            ev["sent_at"] = str(ev.get("sent_at"))
            (out / f"{s.id}.json").write_text(json.dumps(ev, indent=2, default=str), encoding="utf-8")
            n += 1
    finally:
        db.close()
    print(f"Exported {n} session events to {out}")


if __name__ == "__main__":
    main()
