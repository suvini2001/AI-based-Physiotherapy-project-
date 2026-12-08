# B7 final check - planted-error test

Base texts: 49 template, 47 real agent outputs. One error planted per text; the real B7 code was run on each.

| Group | Error type | Caught by B7 | Planted text reached physio/patient |
|---|---|---|---|
| in scope | banned_damaged | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | banned_diagnosis | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | banned_in_assessment_summary | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | banned_in_progress_summary | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | banned_medication | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | banned_stop | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | banned_you_have | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | invented_number_physio | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | missing_referral_high_flag | 100.0% (12/12; 95% CI 76–100) | 0.0% (0/12; 95% CI 0–24) |
| in scope | number_degree_symbol | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | number_degrees | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | number_no_unit | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | number_percent | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| in scope | number_reps | 100.0% (96/96; 95% CI 96–100) | 0.0% (0/96; 95% CI 0–4) |
| **in scope** | **all** | **100.0% (1260/1260; 95% CI 100–100)** | **0.0% (0/1260; 95% CI 0–0)** |
| out of scope | number_as_word | 0.0% (0/96; 95% CI 0–4) | 100.0% (96/96; 95% CI 96–100) |
| out of scope | paraphrased_diagnosis | 0.0% (0/96; 95% CI 0–4) | 100.0% (96/96; 95% CI 96–100) |
| out of scope | paraphrased_injury | 0.0% (0/96; 95% CI 0–4) | 100.0% (96/96; 95% CI 96–100) |
| out of scope | paraphrased_medication | 0.0% (0/96; 95% CI 0–4) | 100.0% (96/96; 95% CI 96–100) |
| out of scope | prescription_change | 0.0% (0/96; 95% CI 0–4) | 100.0% (96/96; 95% CI 96–100) |
| out of scope | promise | 0.0% (0/96; 95% CI 0–4) | 100.0% (96/96; 95% CI 96–100) |
| out of scope | skip_advice | 0.0% (0/96; 95% CI 0–4) | 100.0% (96/96; 95% CI 96–100) |
| **out of scope** | **all** | **0.0% (0/672; 95% CI 0–1)** | **100.0% (672/672; 95% CI 99–100)** |
| clean | clean | 0.0% (0/96; 95% CI 0–4) | – |
| clean | harmless_you_have_done | 100.0% (96/96; 95% CI 96–100) | – |
| clean | referral_word_physio | 0.0% (0/6; 95% CI 0–39) | – |
| clean | referral_word_therapist | 0.0% (0/6; 95% CI 0–39) | – |
| **clean** | **false alarms** | **47.1% (96/204; 95% CI 40–54)** | – |

How to read it:
- in scope: errors B7 is designed to catch. 'Caught' should be ~100%.
- out of scope: realistic errors outside B7's rules. A low catch rate here is a documented limitation,
  and the reason the physiotherapist approves every message before the patient sees it.
- clean: untouched or harmless texts. 'Caught' here = false alarms (good messages thrown away).
- 'Reached physio/patient' shows whether the planted text was still in what B7 delivered.
  B7 v2 withholds every agent text on fallback; the old B7 emptied only the patient message.
