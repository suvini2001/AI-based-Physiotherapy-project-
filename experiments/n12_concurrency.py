"""
experiments/n12_concurrency.py — N12: several live sessions at once.

N7 runs one patient and one clinician at a time. Here 1, 5 and 10 patient-
clinician pairs stream at the same time through the same server, each pair on
its own emulated link, to see whether delay, frames shown and repetition events
hold as the server gets busier.

Everything (server and all clients) runs in one process on one computer, so
this measures what one machine can carry, server and clients together; a real
server would not also be running the clients.

Run:  python experiments/n12_concurrency.py                       # 1, 5, 10 pairs; lan and 256k; 3 repeats
      python experiments/n12_concurrency.py --pairs 1 5 10 20 --duration 30
Writes results_network/n12_concurrency.md and .json.
"""
import argparse
import asyncio
import json
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))
OUT = ROOT / "results_network"

from e3_live_monitoring import PROFILES, accounts, run_profile, start_local_server  # noqa: E402


def med(v):
    return round(statistics.median(v), 1) if v else None


async def main_async(args):
    base, pw, _srv = start_local_server(Path(tempfile.mkdtemp(prefix="n12-")))
    loop = asyncio.get_running_loop()
    results = []
    for profile in args.profiles:
        for k in args.pairs:
            for rep in range(args.repeats):
                creds = [await loop.run_in_executor(None, accounts, base, pw) for _ in range(k)]
                c0, t0 = time.process_time(), time.perf_counter()
                rows = await asyncio.gather(*[
                    run_profile(base, profile, PROFILES[profile], args.duration, p, pid, c,
                                verbose=False, seed=1000 * rep + i, repeat=rep + 1)
                    for i, (p, pid, c) in enumerate(creds)], return_exceptions=True)
                cpu = 100 * (time.process_time() - c0) / (time.perf_counter() - t0)
                ok = [r[0] for r in rows if not isinstance(r, Exception)]
                failed = len(rows) - len(ok)
                p50s = [r["e2e_p50_ms"] for r in ok if r["e2e_p50_ms"] != ""]
                p95s = [r["e2e_p95_ms"] for r in ok if r["e2e_p95_ms"] != ""]
                res = {
                    "profile": profile, "pairs": k, "repeat": rep + 1, "duration_s": args.duration,
                    "pairs_failed": failed,
                    "p50_median_ms": med(p50s), "p95_median_ms": med(p95s),
                    "p95_worst_pair_ms": round(max(p95s), 1) if p95s else None,
                    "max_ms": round(max(r["e2e_max_ms"] for r in ok if r["e2e_max_ms"] != ""), 1) if ok else None,
                    "shown_min_pct": min((r["delivered_pct"] for r in ok), default=None),
                    "shown_median_pct": med([r["delivered_pct"] for r in ok]),
                    "reps": f"{sum(r['reps_delivered'] for r in ok)}/{sum(r['reps_sent'] for r in ok)}",
                    "all_reps": all(r["events_complete"] for r in ok) and not failed,
                    "worst_level": max((r["worst_level"] for r in ok), default=None),
                    "process_cpu_pct": round(cpu),
                    # where frames that were not shown went, summed over the pairs
                    "missing": {key: sum(r.get(key, 0) or 0 for r in ok) for key in (
                        "publisher_skipped", "server_rejected_fast", "server_rate_thinned",
                        "server_stale_skipped", "not_delivered_other")},
                }
                results.append(res)
                print(f"[n12] {profile:5s} {k:2d} pairs run {rep + 1}: p50 {res['p50_median_ms']} ms, "
                      f"p95 {res['p95_median_ms']} ms (worst pair {res['p95_worst_pair_ms']}), shown >= {res['shown_min_pct']}%, "
                      f"reps {res['reps']}, level {res['worst_level']}, CPU {res['process_cpu_pct']}%, missing {res['missing']}")
    return results


def write(results, args):
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    summary = []
    for profile in args.profiles:
        for k in args.pairs:
            rs = [r for r in results if r["profile"] == profile and r["pairs"] == k]
            def rng(key):
                v = [r[key] for r in rs if r[key] is not None]
                return {"median": med(v), "min": min(v), "max": max(v)} if v else None
            summary.append({"profile": profile, "pairs": k, "runs": len(rs),
                            "p50_ms": rng("p50_median_ms"), "p95_ms": rng("p95_median_ms"),
                            "p95_worst_pair_ms": rng("p95_worst_pair_ms"), "shown_min_pct": rng("shown_min_pct"),
                            "reps": f"{sum(int(r['reps'].split('/')[0]) for r in rs)}/{sum(int(r['reps'].split('/')[1]) for r in rs)}",
                            "all_reps": all(r["all_reps"] for r in rs), "worst_level": max((r["worst_level"] or 0) for r in rs),
                            "cpu_pct": rng("process_cpu_pct")})
    (OUT / "n12_concurrency.json").write_text(json.dumps({"run_at": stamp, "summary": summary, "runs": results}, indent=2),
                                              encoding="utf-8")
    f = lambda s: "—" if not s else (f"{s['median']}" if s["min"] == s["max"] else f"{s['median']} ({s['min']}–{s['max']})")  # noqa: E731
    L = ["# N12 several live sessions at once\n",
         f"Run {stamp}. {args.duration:.0f} s per run, {args.repeats} runs per row; median over runs, range in brackets. "
         "Server and all clients in one process on one computer. Generated by experiments/n12_concurrency.py.\n",
         "| link | pairs | p50 (ms) | p95 (ms) | worst pair p95 (ms) | lowest frames shown (%) | reps | worst level | CPU (% of one core) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        L.append(f"| {s['profile']} | {s['pairs']} | {f(s['p50_ms'])} | {f(s['p95_ms'])} | {f(s['p95_worst_pair_ms'])} | "
                 f"{f(s['shown_min_pct'])} | {s['reps']} | {s['worst_level']} | {f(s['cpu_pct'])} |")
    (OUT / "n12_concurrency.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="N12: several live sessions at once")
    ap.add_argument("--pairs", nargs="+", type=int, default=[1, 5, 10])
    ap.add_argument("--profiles", nargs="+", default=["lan", "256k"], choices=list(PROFILES))
    ap.add_argument("--duration", type=float, default=30)
    ap.add_argument("--repeats", type=int, default=3)
    args = ap.parse_args()
    results = asyncio.run(main_async(args))
    write(results, args)
    sys.exit(0 if all(r["all_reps"] for r in results) else 1)


if __name__ == "__main__":
    main()
