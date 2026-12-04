# Responsible-design note

## What the platform does and does not do
| The platform does | The platform never does |
|---|---|
| Rank DMAs for investigation and explain why | Dispatch a crew: crew assignments are **proposals**; only a human assigns |
| Say how strong and how complete the evidence is | Present a score as a probability or a certainty (evidence strength is uncalibrated) |
| Recommend the safest next step (verify, acoustic survey, meter review) | Change billing, operate valves or shut off supply |
| Flag data artifacts and demand effects as alternatives | Claim theft or illegal use: `illegal_connection_review` is shown only as a review category |
| Keep working on partial data, with caveats | Show high confidence on stale, offline or missing data |

## Human review boundaries (automation levels)
Following the Parasuraman–Sheridan–Wickens model, automation is **high for information acquisition and analysis**
(ingest, validation, statistics, NLP, fusion) and **low for decisions and actions**: the system suggests, a human
decides and acts. `review_required` is set whenever:
* evidence is wide or contradictory (ignorance > 0.4 or conflict K > 0.3);
* any feed is stale or offline, or a role is unavailable;
* reports drive the suspicion but meters and pressure do not corroborate (verify first);
* a report location is ambiguous (e.g. bare "Mirpur"): it is never guessed;
* the fallback ranker is in use (intelligence unavailable).

Every case transition needs an actor and a note, and is stored as an immutable event. Undoing a change is a new event,
so the audit trail cannot be silently rewritten.

## Wording and explanations
* Only "suspected loss", "possible loss", "needs verification", "unusual pattern", "data artifact".
* Explanations (English and Bangla) are **templates filled only from stored evidence fields** of the ranking run, with
  the run id, `as_of`, policy and model version. No LLM is used, so no reading can be invented.

## Known false positives and limitations
* **Billing batches** raise metered consumption, not inflow. They are detected as artifacts (a negative apparent
  balance) and routed to meter/billing review, not to a leak crew.
* **Demand surges (heat)** raise consumption and inflow together. Recognised as demand, and kept separate from a leak
  when both happen (scenario D: multi-cause).
* **Report floods** can be one event copied many times. Clustering counts distinct incidents. It deliberately prefers
  over-splitting (precision 0.95, recall 0.70 on the synthetic set) so that real incidents are not hidden.
* **Ongoing pressure events with no end time** (PE-4401) keep supporting hydraulic stress until closed; operators should
  close or annotate them.
* **Baselines are mostly generated** (≈90% of metric rows). Every run says so (`baseline_version`, role limitations), and
  results should not be read as validated on real telemetry.
* **Synthetic validation only**: 17/17 leaks and 2 false-alarm days are on our generated set, not on a real network.
* The loss proxy range is an indicator, not a measured leakage volume (legitimate night use is not in the data).

## Privacy and security
* Synthetic identities only. Logs redact phone numbers and e-mail addresses.
* No secrets are needed or stored. Configuration comes from environment variables (`.env.example`); the containers run as
  a non-root user.
* All inputs are schema-validated; invalid rows are rejected and logged, never silently fixed.
