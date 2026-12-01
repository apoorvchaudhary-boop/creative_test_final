"""
Meta Creative Report: merges a file from a Google Drive folder with a Google Sheet tab,
removes duplicates, and shows the result as-is on Streamlit.

Sources (override any of these in Streamlit Secrets):
  - Drive folder : "Meta Creative Report"  1CL4sgTxrMtnjCnHTcekPl4t05jsHoJK6
  - Google Sheet : "Creative Side report"  1llsgGn4ZIQnoK6bLWTWfchqzREG6nmplp7fSkq_BptA, tab "Meta Data New"

Auth: a Google service account in Secrets under [gcp_service_account].
Share BOTH the folder and the sheet with its client_email as Viewer.
"""

import io

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------- config
FOLDER_ID = st.secrets.get("DRIVE_FOLDER_ID", "1CL4sgTxrMtnjCnHTcekPl4t05jsHoJK6")
FOLDER_MODE = st.secrets.get("DRIVE_FILE_MODE", "latest")  # "latest" = newest file, "all" = every file
SHEET_ID = st.secrets.get("SHEET_ID", "1llsgGn4ZIQnoK6bLWTWfchqzREG6nmplp7fSkq_BptA")
SHEET_TAB = st.secrets.get("SHEET_TAB", "Meta Data New")
# Rows with the same values in these columns are duplicates. Empty list = whole row must match.
DEDUPE_KEYS = list(st.secrets.get("DEDUPE_KEYS", ["ad_id", "extract_date"]))
KEEP = st.secrets.get("KEEP_ON_DUPLICATE", "sheet")  # "sheet" or "drive": whose row wins
DROP_COLUMNS = list(st.secrets.get("DROP_COLUMNS", ["af_window", "af_window_D7"]))
DATE_COLUMN = st.secrets.get("DATE_COLUMN", "extract_date")
CACHE_TTL = int(st.secrets.get("CACHE_TTL_SECONDS", 600))

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
READABLE = (".csv", ".xlsx", ".xls")

st.set_page_config(page_title=st.secrets.get("REPORT_TITLE", "Meta Creative Report"), layout="wide")
APP_VERSION = "v3 (password required)"
st.sidebar.caption(f"App version: {APP_VERSION}")


# ---------------------------------------------------------------- google clients
@st.cache_resource
def _creds():
    import json

    from google.oauth2.service_account import Credentials

    if "GCP_SERVICE_ACCOUNT_JSON" in st.secrets:  # raw JSON pasted as-is
        info = json.loads(st.secrets["GCP_SERVICE_ACCOUNT_JSON"])
    else:  # TOML table form
        info = dict(st.secrets["gcp_service_account"])
    return Credentials.from_service_account_info(info, scopes=SCOPES)


@st.cache_resource
def _drive():
    from googleapiclient.discovery import build

    return build("drive", "v3", credentials=_creds(), cache_discovery=False)


@st.cache_resource
def _gspread():
    import gspread

    return gspread.authorize(_creds())


# ---------------------------------------------------------------- readers (everything kept as text = "as it is")
def _rows_to_df(rows) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    header = [str(h).strip() for h in rows[0]]
    width = len(header)
    body = [list(r) + [""] * (width - len(r)) if len(r) < width else list(r)[:width] for r in rows[1:]]
    df = pd.DataFrame(body, columns=header)
    return df[~(df == "").all(axis=1)]  # drop fully blank rows only


def _read_google_sheet(file_id: str, tab: str | None = None) -> pd.DataFrame:
    sh = _gspread().open_by_key(file_id)
    ws = sh.worksheet(tab) if tab else sh.sheet1
    return _rows_to_df(ws.get_all_values())


def _download(file_id: str) -> io.BytesIO:
    from googleapiclient.http import MediaIoBaseDownload

    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, _drive().files().get_media(fileId=file_id, supportsAllDrives=True))
    done = False
    while not done:
        _, done = dl.next_chunk()
    buf.seek(0)
    return buf


def _read_drive_file(f: dict) -> pd.DataFrame:
    if f["mimeType"] == SHEET_MIME:
        return _read_google_sheet(f["id"])
    buf = _download(f["id"])
    if f["name"].lower().endswith((".xlsx", ".xls")):
        df = pd.read_excel(buf, dtype=str).fillna("")
    else:
        df = pd.read_csv(buf, dtype=str, keep_default_na=False)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def list_folder_files() -> list[dict]:
    files, token = [], None
    while True:
        resp = (
            _drive()
            .files()
            .list(
                q=f"'{FOLDER_ID}' in parents and trashed = false",
                fields="nextPageToken, files(id, name, mimeType, modifiedTime)",
                orderBy="modifiedTime desc",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
                pageToken=token,
            )
            .execute()
        )
        files += resp.get("files", [])
        token = resp.get("nextPageToken")
        if not token:
            break
    return [f for f in files if f["mimeType"] == SHEET_MIME or f["name"].lower().endswith(READABLE)]


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_drive() -> tuple[pd.DataFrame, list[str]]:
    files = list_folder_files()
    if not files:
        raise FileNotFoundError("No CSV / Excel / Google Sheet found in the Drive folder.")
    picked = files[:1] if FOLDER_MODE == "latest" else files
    df = pd.concat([_read_drive_file(f) for f in picked], ignore_index=True, sort=False)
    return df.fillna(""), [f"{f['name']} (modified {f['modifiedTime'][:10]})" for f in picked]


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_sheet() -> pd.DataFrame:
    return _read_google_sheet(SHEET_ID, SHEET_TAB)


# ---------------------------------------------------------------- merge + dedupe
def merge_dedupe(sheet_df: pd.DataFrame, drive_df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    sheet_df = sheet_df.drop(columns=DROP_COLUMNS, errors="ignore")
    drive_df = drive_df.drop(columns=DROP_COLUMNS, errors="ignore")

    first, second = (sheet_df, drive_df) if KEEP == "sheet" else (drive_df, sheet_df)
    cols = list(first.columns) + [c for c in second.columns if c not in first.columns]
    df = pd.concat([first, second], ignore_index=True, sort=False)[cols].fillna("")

    keys = [k for k in DEDUPE_KEYS if k in df.columns] or list(df.columns)
    norm = df[keys].astype(str).apply(lambda s: s.str.strip())
    if DATE_COLUMN in keys:  # so 2026-07-01 and 01/07/2026 count as the same day
        norm[DATE_COLUMN] = pd.to_datetime(norm[DATE_COLUMN], errors="coerce", dayfirst=False).astype(str)
    dup = norm.duplicated(keep="first")
    df = df[~dup].reset_index(drop=True)

    if DATE_COLUMN in df.columns:
        df[DATE_COLUMN] = pd.to_datetime(df[DATE_COLUMN], errors="coerce").dt.date
    return df, int(dup.sum())


# ---------------------------------------------------------------- password gate
def check_password() -> bool:
    """Shows a password box until the right password (APP_PASSWORD in Secrets) is entered."""
    import hmac

    expected = st.secrets.get("APP_PASSWORD")
    if not expected:  # fail closed: never show data without a password configured
        st.error(
            "APP_PASSWORD is not set in Secrets, so the report is locked. Add it at the top of "
            "Settings → Secrets, save, and reboot the app."
        )
        st.caption(f"Secrets keys found: {', '.join(sorted(st.secrets.keys())) or 'none'}")
        return False
    if st.session_state.get("authed"):
        return True

    st.title(st.secrets.get("REPORT_TITLE", "Meta Creative Report"))
    with st.form("login"):
        pw = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in")
    if submitted:
        if hmac.compare_digest(pw.strip(), str(expected).strip()):
            st.session_state["authed"] = True
            st.rerun()
        st.error("Wrong password")
    return False


if not check_password():
    st.stop()

# ---------------------------------------------------------------- UI
st.title(st.secrets.get("REPORT_TITLE", "Meta Creative Report"))

with st.sidebar:
    if st.button("🔄 Refresh data"):
        st.cache_data.clear()
        st.rerun()
    st.caption(f"Auto-refreshes every {CACHE_TTL // 60} min")

try:
    with st.spinner("Loading Google Sheet..."):
        sheet_df = load_sheet()
    with st.spinner("Loading Drive file..."):
        drive_df, drive_files = load_drive()
except Exception as e:
    st.error(
        "Couldn't read a source. Check the folder and sheet are shared (Viewer) with the "
        "service-account email, and that the Drive + Sheets APIs are enabled."
    )
    st.exception(e)
    st.stop()

df, removed = merge_dedupe(sheet_df, drive_df)

with st.sidebar:
    st.subheader("Sources")
    st.write(f"**Sheet:** {SHEET_TAB} — {len(sheet_df):,} rows")
    for name in drive_files:
        st.write(f"**Drive:** {name}")
    st.write(f"Drive rows: {len(drive_df):,}")
    st.write(f"Duplicates removed: {removed:,}")
    st.caption(f"Duplicate = same {', '.join(DEDUPE_KEYS) or 'entire row'}; {KEEP} row kept")

st.caption(f"{len(df):,} rows after merge & dedupe")
st.dataframe(
    df,
    use_container_width=True,
    hide_index=True,
    height=650,
    column_config={DATE_COLUMN: st.column_config.DateColumn(DATE_COLUMN, format="YYYY-MM-DD")},
)
st.download_button(
    "⬇️ Download CSV",
    df.to_csv(index=False).encode("utf-8"),
    file_name="meta_creative_report_merged.csv",
    mime="text/csv",
)
