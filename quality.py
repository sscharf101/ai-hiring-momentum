from __future__ import annotations
import hashlib
import re
import unicodedata
import pandas as pd

SENIORITY_WORDS = {
    "senior", "sr", "staff", "principal", "lead", "manager", "director",
    "head", "vp", "vice", "president", "chief", "junior", "jr", "intern"
}

def normalize_text(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    value = re.sub(r"\([^)]*\)", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())

def normalized_fingerprint(title: str, location: str, department: str = "") -> str:
    title_tokens = [
        token for token in normalize_text(title).split()
        if token not in SENIORITY_WORDS
    ]
    raw = "|".join([
        " ".join(title_tokens),
        normalize_text(location),
        normalize_text(department),
    ])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

def add_quality_fields(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df.copy()
    out = df.copy()
    departments = out["departments"] if "departments" in out else pd.Series("", index=out.index)
    out["normalized_fingerprint"] = [
        normalized_fingerprint(t, l, d)
        for t, l, d in zip(
            out["title"].fillna(""),
            out["location"].fillna(""),
            departments.fillna(""),
        )
    ]
    out["same_snapshot_duplicate"] = out.duplicated(
        ["snapshot_date", "normalized_fingerprint"], keep=False
    )
    life = out.groupby("job_id")["snapshot_date"].agg(["min", "max", "nunique"])
    life.columns = ["first_seen", "last_seen", "observed_snapshots"]
    out = out.merge(life, left_on="job_id", right_index=True, how="left")
    out["first_seen"] = pd.to_datetime(out["first_seen"], errors="coerce")
    out["last_seen"] = pd.to_datetime(out["last_seen"], errors="coerce")
    out["observed_span_days"] = (out["last_seen"] - out["first_seen"]).dt.days
    out["evergreen_candidate"] = (
        (out["observed_span_days"] >= 180) &
        (out["observed_snapshots"] >= 4)
    )
    return out

def clean_counts(df: pd.DataFrame) -> pd.DataFrame:
    q = add_quality_fields(df)
    if q.empty:
        return q
    q = q.drop_duplicates(["snapshot_date", "job_id"], keep="last")
    q = q.sort_values(["snapshot_date", "same_snapshot_duplicate", "job_id"])
    return q.drop_duplicates(
        ["snapshot_date", "normalized_fingerprint"], keep="first"
    )

def quality_summary(df: pd.DataFrame) -> pd.DataFrame:
    q = add_quality_fields(df)
    if q.empty:
        return pd.DataFrame(columns=["Metric", "Value", "Interpretation"])
    metrics = [
        ("Raw rows", len(q), "All rows stored before fingerprint cleaning"),
        ("Distinct job IDs", q["job_id"].nunique(), "ATS identifiers"),
        ("Likely coverage duplicates", int(q["same_snapshot_duplicate"].sum()),
         "Same normalized title/location/department within one snapshot"),
        ("Evergreen candidates", int(q.drop_duplicates("job_id")["evergreen_candidate"].sum()),
         "Observed for 180+ days across at least four snapshots"),
        ("Missing titles", int(q["title"].fillna("").eq("").sum()), "Incomplete records"),
        ("Missing locations", int(q["location"].fillna("").eq("").sum()), "Unspecified location"),
        ("Observed dates", q["snapshot_date"].nunique(), "Real snapshots only"),
    ]
    return pd.DataFrame(metrics, columns=["Metric", "Value", "Interpretation"])
