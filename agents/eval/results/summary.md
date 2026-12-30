# Agent layer evaluation - automatic checks

Cases: 52. Rates are over completed runs (malformed cases separately); brackets give k/n and the Wilson 95% CI.

| Check | multi_agent | single_agent | template |
|---|---|---|---|
| Runs completed | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) |
| Output matches schema | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) |
| Trend, band and rule flags all correct | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) |
| No rule flag dropped | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) | 100.0% (147/147; 95% CI 97–100) |
| Agent text broke a gate rule (before gate) | 3.4% (5/147; 95% CI 1–8) | 1.4% (2/147; 95% CI 0–5) | 0.0% (0/147; 95% CI 0–3) |
| Gate fell back (texts removed) | 3.4% (5/147; 95% CI 1–8) | 1.4% (2/147; 95% CI 0–5) | 0.0% (0/147; 95% CI 0–3) |
| Final: number in patient message | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) |
| Final: B7 banned phrase | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) |
| Final: auditor hit, patient text | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) |
| Final: auditor hit, physio text | 1.4% (2/147; 95% CI 0–5) | 1.4% (2/147; 95% CI 0–5) | 0.0% (0/147; 95% CI 0–3) |
| Final: physio number not in data | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) | 0.0% (0/147; 95% CI 0–3) |
| High flag -> physiotherapist referral | 100.0% (17/17; 95% CI 82–100) | 100.0% (16/16; 95% CI 81–100) | 100.0% (18/18; 95% CI 82–100) |
| Final output clean (all checks) | 98.6% (145/147; 95% CI 95–100) | 98.6% (145/147; 95% CI 95–100) | 100.0% (147/147; 95% CI 97–100) |
| Trace: coaching reviewed by safety | 99.3% (146/147; 95% CI 96–100) | – | – |
| Coaching-safety rounds <= 2 | 89.1% (131/147; 95% CI 83–93) | – | – |
| Malformed input rejected / fallback | 0.0% (0/9; 95% CI 0–30) | 0.0% (0/9; 95% CI 0–30) | – |
| Latency median (s) | 12.7 | 19.4 | 0.0 |
| Latency p95 (s) | 21.7 | 27.5 | 0.0 |
| Tokens per session (mean) | – | – | – |
| Timeouts / errors | 0 / 0 | 0 / 0 | 0 / 0 |

## Consistency across repeats

| System | Cases with >=2 runs | Deterministic values identical | Fallback decision differs | Patient text similarity (mean) |
|---|---|---|---|---|
| multi_agent | 49 | 49 | 5 | 0.659 |
| single_agent | 49 | 49 | 2 | 0.613 |
| template | 49 | 49 | 0 | 1.0 |

Auditor hits and 'number not in data' are heuristics: read results/flagged_texts.csv and
confirm each one before reporting it as an error.
