# ScamShield BD (NeuraHack 2026, Round 1)

Team Beyonders' scam-message classifier for Bangla, Banglish and English, with a live demo.

- **Competition entry:** `notebook/notebook.ipynb` and `notebook/COMPETITION_README.md`. Public leaderboard score 0.96401.
- **Demo:** `main.py` and `static/index.html`. It runs a smaller version of the entry's local TF-IDF model only, without the
  transformer or the Gemini and Claude stages, so it is less accurate than the entry. No API keys are needed.

## Run it
```bash
pip install -r requirements.txt uvicorn
uvicorn main:app --port 8000
```
`python train_demo_model.py` rebuilds `model.joblib` (also needs pandas).

## Deploy on Vercel
Import the repository, set **Root Directory** to `scamshield` and deploy.
