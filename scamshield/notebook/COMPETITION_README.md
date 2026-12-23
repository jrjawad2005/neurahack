# NeuraHack 2026 Preliminary — ScamShield BD

**Team:** Beyonders
**Final submission:** `submission.csv` (public leaderboard 0.96401), produced by `notebook.ipynb`.

## Approach
1. **Normalisation.** NFKC, zero-width/format characters removed, Cyrillic look-alikes mapped to Latin, leetspeak undone,
   de-fanged links restored and typed (suspicious TLD / official / Telegram / shortener), phone numbers, amounts, codes and
   USSD strings replaced by tokens, conversation turns and speaker markers normalised. Bangla script is romanised and
   Banglish is phonetically normalised, so Bangla, Banglish and English share features.
2. **Training data (no test text used).** Seeded synthetic records composed from scenario × request × pressure ×
   sender-claim parts, with class, techniques and action derived from the organisers' priority rules; hard legitimate
   look-alikes and promotions; plain SMS, chats, call transcripts, group chats and e-mails; about 35% adversarially
   corrupted. Plus 425 labelled messages written by Gemini from the labelling guide alone, and the 86 `sample.csv` rows.
3. **Local model.** Multi-task TF-IDF models (char 2–5, word 1–2, phonetic char n-grams and cross-scenario intent
   features → logistic regression for the label, six technique detectors and the action), bagged over 3 generator seeds,
   blended 50/50 with a fine-tuned `xlm-roberta-large` (three heads, 2 epochs). It predicts every test record and gives a
   calibrated confidence (isotonic on held-out scenario families).
4. **LLM inference on the least certain texts only.** Unique test texts are ranked by (1 − confidence) × number of rows.
   - Stage A: Gemini (`gemini-3-flash-preview`, `gemini-3.1-flash-lite`) labels the 28k least certain texts.
   - Stage B: the strongest available Gemini Flash models re-check the same texts (team members' free-tier keys).
   - Stage C: Claude Sonnet 5.5 (Message Batches API) labels the stage-A texts first, then the next least certain
     texts (~89k in total).
   - Every Gemini model was first scored on held-out halves of `sample.csv` (examples of one half in the prompt, the
     other half scored) and used only if its label accuracy was at least 0.85 (all used models: 0.977–1.000; the notebook
     recomputes these scores from the cached validation answers). Claude Sonnet 5.5 was not gated this way; it was
     chosen on public-leaderboard results. The prompt holds the organisers' labelling guide and the 86 `sample.csv`
     examples; answers are cached by (model, text) hash.
5. **Final vote.** Inside the 28k least certain texts, Sonnet decides wherever it answered, otherwise Gemini. Outside
   them, the local prediction is kept unless Sonnet gives a different class. The labelling-guide rules are enforced
   afterwards (classes 0/5 → `NONE` and action 0; fraud rows get at least one technique and a non-zero action; prize → T4,
   job/investment → T6, credential request → T2, payment request → T3).

**Why only the least certain texts:** on the public leaderboard, LLM answers improved the least certain texts but
lowered the score elsewhere (Gemini Lite on ~190k texts: 0.910; Claude Haiku on ~275k texts: 0.902; Gemini's techniques
and actions on agreeing texts: 0.930), while Sonnet on the least certain texts raised it (0.944, then 0.964).

## Validation and analysis
- Whole scenario families held out (unseen stories) for the local model; robustness measured on the corrupted subset.
- `sample.csv` scored by a model trained on synthetic data only.
- Error analysis in the notebook: confusion matrix, accuracy by language (Bangla script / Banglish / English), by
  message format and noisy vs clean text, and the false-alarm rate on hard legitimate cases.
- Each Gemini model scored on held-out halves of `sample.csv` before use; Sonnet chosen on public-leaderboard results.
- Limitations and model-choice justification: last section of the notebook.
- No test text is used for training, tuning, clustering or pseudo-labelling; LLMs are used for direct inference only, as
  permitted by the organisers' clarification.

## Declaration
### External resources
| Resource | Provider / licence | Use |
|---|---|---|
| `xlm-roberta-large`, `xlm-roberta-base` | Hugging Face, MIT | fine-tuned local model |
| Gemini API: `gemini-3-flash-preview`, `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite` (generation: 3.8/3.7/3.6/3.5 Flash) | Google, free tier | 425 synthetic training examples; inference on the least certain test texts |
| Anthropic API: `claude-sonnet-5-5` | Anthropic, prepaid | inference on the least certain test texts (Message Batches API) |
| `claude-haiku-5-5` | Anthropic | evaluated, not used in the final submission |

No external datasets. API cost: Gemini $0 (free tier); Anthropic about $6.95 in total (Sonnet stage about $3–4).

### Libraries
Python 3.10+ with pandas, numpy, scipy, scikit-learn (≥ 1.3), torch, transformers, google-genai and anthropic. We ran on
Kaggle's default GPU image (November 2026); the notebook installs `google-genai` and `anthropic` with pip when they are
missing and prints the version of every library it uses. Elsewhere:
`pip install pandas numpy scipy scikit-learn torch transformers google-genai anthropic`.

### API-dependent steps
| Step | Model / version | Purpose | Cost |
|---|---|---|---|
| Training-data generation | Gemini 3.8/3.7/3.6/3.5 Flash | 425 labelled synthetic messages (no competition data sent) | free tier |
| Stage A, B | Gemini models listed above | label the 28k least certain test texts (inference only) | free tier |
| Stage C | `claude-sonnet-5-5`, Message Batches API | label the least certain test texts (~89k), decisive vote | ≈ $3–4 |

### Random seeds
`SEED = 42` for data generation, corruption, splits and model training. LLM calls use the same prompts and are cached by
(model, text) hash; the queue order is deterministic.

## Reproduction note (API credit)
- The Anthropic key in `.env` was prepaid and spend-limited; its credit (about $6.95) was fully used by our runs, so a
  fresh re-run cannot make new Claude calls. The notebook handles this: stage C stops without error and keeps every
  answer it already has.
- **Every LLM answer we used is saved** in cache files (hashed keys and predicted labels only; no test text, no keys):
  `gen_cache.jsonl`, `gemini_cache.jsonl`, `gemini_cache_*.jsonl` (11 files), `claude_sonnet_cache.jsonl`
  (89,069 Sonnet answers) and the validation answers `gemini_val_*.jsonl`.
- **Download:** https://drive.google.com/drive/folders/1D5NJMBtDOzu6JWv_AeHFYnYTJKO-mUs5 — four standalone zips
  (`Beyonders_cache_part1.zip` … `part4.zip`, split only because of upload size limits); unzip all four into one
  folder. The same link is in `.env` as `CACHE_URL` (not a key; the notebook does not read it).
- **Reproduction without any API calls:** attach that folder (e.g. as a Kaggle dataset) as an input of the notebook and
  run all cells; every Gemini and Sonnet answer is then read from the cache instead of the API. The LLM answers are
  identical to our run; the GPU-trained transformer can differ marginally between runs, so a small number of rows may
  differ from our `submission.csv`.
- Without the cache files and without Claude credit, stage C is skipped and the result is that of the Gemini stages
  only (our 0.939 submission level).

## Running
1. Kaggle notebook with the competition data attached, **GPU T4 x2**, **Internet on**.
2. Put the keys from `.env` into Kaggle secrets (or attach `.env` as an input / place it next to the notebook): `GEMINI_API_KEY`,
   `GEMINI_LABEL_API_KEY`, `GEMINI_KEY_3`, `GEMINI_KEY_4`, `ANTHROPIC_API_KEY`.
3. Run all cells (about 3 hours for the local model, plus API time). Output: `submission.csv`.
4. **Reproduction without API calls:** attach the cache files of our runs (see the reproduction note above); the
   notebook then reads every LLM answer from them. Free-tier Gemini quotas are per day, so a fresh run with new API calls covers fewer texts per day,
   and LLM answers can vary slightly between calls; the local model can also vary slightly between GPU runs.
5. Without any key or cache the notebook still produces the local-model submission.
