# Meta Creative Report – Streamlit

Merges the newest file in the Drive folder **Meta Creative Report** with the **Meta Data New** tab of
the **Creative Side report** Google Sheet, removes duplicates, and shows the result.

## How the merge works
- Both sources are read as plain text, so values appear exactly as they are in the files.
- `af_window` and `af_window_D7` are dropped if present. `extract_date` is shown as a date.
- A **duplicate** is a row with the same `ad_id` + `extract_date`. When a row is in both sources, the
  **Sheet** row is kept, since it's the fresher refresh. Change this with `DEDUPE_KEYS` / `KEEP_ON_DUPLICATE`
  in Secrets.
- Drive folder: the newest CSV / XLSX / Google Sheet is used (`DRIVE_FILE_MODE = "all"` merges every file).

## Setup
1. In Google Cloud, enable **Google Sheets API** and **Google Drive API** for the service account's project.
2. Share **the Drive folder and the Google Sheet** with the service account's `client_email` as **Viewer**.
3. Locally: `python make_secrets.py path/to/key.json`. This writes `.streamlit/secrets.toml`.
4. Push this folder to GitHub (the key and secrets.toml are gitignored).
5. share.streamlit.io → Create app → this repo → `app.py` → Advanced settings → Secrets → paste
   the contents of `.streamlit/secrets.toml` → Deploy.

## Run locally
```bash
pip install -r requirements.txt
streamlit run app.py
```
