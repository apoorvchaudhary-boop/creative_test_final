"""
Builds .streamlit/secrets.toml from your service-account JSON key.

Usage (on your own computer, inside this folder):
    python make_secrets.py path/to/your-key.json

Then copy everything in .streamlit/secrets.toml into
Streamlit Cloud -> your app -> Settings -> Secrets. The file is gitignored.
"""

import json
import sys
from pathlib import Path

SETTINGS = {
    "REPORT_TITLE": "Meta Creative Report",
    "DRIVE_FOLDER_ID": "1CL4sgTxrMtnjCnHTcekPl4t05jsHoJK6",
    "DRIVE_FILE_MODE": "latest",          # "latest" or "all"
    "SHEET_ID": "1llsgGn4ZIQnoK6bLWTWfchqzREG6nmplp7fSkq_BptA",
    "SHEET_TAB": "Meta Data New",
    "DEDUPE_KEYS": ["ad_id", "extract_date"],  # [] = full-row duplicates only
    "KEEP_ON_DUPLICATE": "sheet",         # "sheet" or "drive"
    "DROP_COLUMNS": ["af_window", "af_window_D7"],
    "DATE_COLUMN": "extract_date",
    "CACHE_TTL_SECONDS": 600,
}

if len(sys.argv) != 2:
    sys.exit("Usage: python make_secrets.py path/to/your-key.json")

key = json.loads(Path(sys.argv[1]).read_text())
if key.get("type") != "service_account":
    sys.exit("That file doesn't look like a service-account key.")

lines = [f"{k} = {json.dumps(v)}" for k, v in SETTINGS.items()]
lines += ["", "[gcp_service_account]"] + [f"{k} = {json.dumps(v)}" for k, v in key.items()]

out = Path(".streamlit/secrets.toml")
out.parent.mkdir(exist_ok=True)
out.write_text("\n".join(lines) + "\n")
print(f"Wrote {out.resolve()}")
print(f"Share the Drive folder AND the Google Sheet (Viewer) with: {key.get('client_email')}")
