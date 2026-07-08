import math
import pandas as pd

COLUMNS = [
    "TICKET_NUMBER", "STATUS", "PRIORITY", "COMPANY", "PROJECT", "TEAM",
    "ASSIGNED_PERSON", "SERVICE", "DESCRIPTION", "NOTES", "RESOLUTION",
    "CATEGORY_TIER_1", "CATEGORY_TIER_2", "CATEGORY_TIER_3",
    "SUBMIT_DATETIME", "RESOLVED_DATETIME", "CLOSED_DATETIME",
    "LAST_MODIFIED_DATETIME", "ESTIMATED_RESOLUTION_DATETIME",
    "RESOLUTION_CATEGORY", "PENDING_DURATION",
]

DATETIME_COLS = [
    "SUBMIT_DATETIME", "RESOLVED_DATETIME", "CLOSED_DATETIME",
    "LAST_MODIFIED_DATETIME", "ESTIMATED_RESOLUTION_DATETIME",
]

SORTABLE = set(COLUMNS)

PAGE_SIZES = (10, 25, 50)

TERMINAL_STATUSES = {"Resolved", "Closed"}

COMMON_CAUSE_STATUSES = {"Open", "In Progress", "Pending"}
COMMON_CAUSE_GROUP_COLS = ["COMPANY", "SERVICE", "CATEGORY_TIER_1"]
COMMON_CAUSE_WINDOW_MINUTES = 120
COMMON_CAUSE_MIN_COUNT = 3

ABANDONED_STATUSES = {"Open", "In Progress"}
ABANDONED_THRESHOLDS_MINUTES = {
    "Critical": 30,
    "High": 120,
    "Medium": 480,
    "Low": 1440,
}

SLA_RISK_WARNING_MINUTES = 30


# Converteste lista de dict-uri din DB intr-un DataFrame cu coloanele/tipurile corecte
def to_dataframe(records):
    df = pd.DataFrame(records, columns=COLUMNS)
    for col in DATETIME_COLS:
        df[col] = pd.to_datetime(df[col], errors="coerce")
    if "PENDING_DURATION" in df.columns:
        df["PENDING_DURATION"] = pd.to_numeric(
            df["PENDING_DURATION"], errors="coerce")
    return df


# Aplica filtrele de status/priority/team/assigned_person/interval de date/cautare text
def apply_filters(df, *, status=None, priority=None, team=None,
                  assigned_person=None, date_from=None, date_to=None,
                  search=None):
    out = df

    def eq(col, val):
        return out[col].astype(str).str.casefold() == str(val).casefold()

    if status:
        out = out[eq("STATUS", status)]
    if priority:
        out = out[eq("PRIORITY", priority)]
    if team:
        out = out[eq("TEAM", team)]
    if assigned_person:
        out = out[out["ASSIGNED_PERSON"].astype(str).str.casefold()
                  .str.contains(str(assigned_person).casefold(), na=False)]

    if date_from:
        out = out[out["SUBMIT_DATETIME"] >= pd.to_datetime(date_from)]
    if date_to:
        out = out[out["SUBMIT_DATETIME"] <= pd.to_datetime(date_to)]

    if search:
        s = str(search).casefold()
        mask = (
            out["TICKET_NUMBER"].astype(str).str.casefold().str.contains(s, na=False)
            | out["DESCRIPTION"].astype(str).str.casefold().str.contains(s, na=False)
        )
        out = out[mask]

    return out


# Sorteaza dupa o coloana permisa, ascendent sau descendent
def apply_sort(df, sort_by=None, sort_dir="asc"):
    if sort_by and sort_by in SORTABLE:
        ascending = str(sort_dir).lower() != "desc"
        df = df.sort_values(by=sort_by, ascending=ascending,
                            na_position="last", kind="stable")
    return df


# Taie DataFrame-ul pe pagina ceruta si calculeaza metadatele de paginare
def paginate(df, page=1, page_size=10):
    try:
        page_size = int(page_size)
        if page_size < 1 or page_size > 200:
            page_size = 10
    except (TypeError, ValueError):
        page_size = 10
    try:
        page = max(1, int(page))
    except (TypeError, ValueError):
        page = 1

    total = len(df)
    total_pages = max(1, math.ceil(total / page_size)) if total else 1
    page = min(page, total_pages)
    start = (page - 1) * page_size
    sub = df.iloc[start:start + page_size]
    return sub, {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
    }


# Converteste randurile din DataFrame in dict-uri gata de jsonify
def to_records(df):
    records = []
    for _, row in df.iterrows():
        rec = {}
        for col in COLUMNS:
            val = row[col]
            if pd.isna(val):
                rec[col] = None
            elif col in DATETIME_COLS:
                rec[col] = pd.Timestamp(val).isoformat()
            elif col == "PENDING_DURATION":
                rec[col] = int(val)
            else:
                rec[col] = val
        records.append(rec)
    return records


# Media in minute a unei serii de timedelta, ignorand valorile lipsa
def _avg_minutes(delta_series):
    delta = delta_series.dropna()
    if delta.empty:
        return None
    return round(delta.dt.total_seconds().mean() / 60.0, 1)


# Calculeaza KPI-urile: timpi medii de rezolvare/inchidere si rata de breach SLA
def compute_kpis(df):
    resolution = df["RESOLVED_DATETIME"] - df["SUBMIT_DATETIME"]
    closure = df["CLOSED_DATETIME"] - df["SUBMIT_DATETIME"]

    avg_res_min = _avg_minutes(resolution)
    avg_clo_min = _avg_minutes(closure)

    sla_mask = df["RESOLVED_DATETIME"].notna() & df["ESTIMATED_RESOLUTION_DATETIME"].notna()
    sla_eval = int(sla_mask.sum())
    breach_mask = sla_mask & (
        df["RESOLVED_DATETIME"] > df["ESTIMATED_RESOLUTION_DATETIME"])
    breach_count = int(breach_mask.sum())
    breach_rate = round(100.0 * breach_count / sla_eval, 1) if sla_eval else None

    def hours(minutes):
        return round(minutes / 60.0, 2) if minutes is not None else None

    return {
        "total_tickets": int(len(df)),
        "resolved_count": int(df["RESOLVED_DATETIME"].notna().sum()),
        "closed_count": int(df["CLOSED_DATETIME"].notna().sum()),
        "avg_resolution_minutes": avg_res_min,
        "avg_resolution_hours": hours(avg_res_min),
        "avg_closure_minutes": avg_clo_min,
        "avg_closure_hours": hours(avg_clo_min),
        "sla_breach_count": breach_count,
        "sla_evaluated_count": sla_eval,
        "sla_breach_rate_percent": breach_rate,
    }


# Valorile unice pentru dropdown-urile de filtrare din UI
def distinct_values(df):
    def vals(col):
        return sorted(v for v in df[col].dropna().astype(str).unique())
    return {
        "status": vals("STATUS"),
        "priority": vals("PRIORITY"),
        "team": vals("TEAM"),
        "assigned_person": vals("ASSIGNED_PERSON"),
    }


# Grupeaza tichetele deschise recente pe COMPANY+SERVICE+CATEGORY_TIER_1 si semnaleaza grupurile mari ca posibil incident comun
def detect_common_cause(df, *, window_minutes=COMMON_CAUSE_WINDOW_MINUTES,
                         min_count=COMMON_CAUSE_MIN_COUNT,
                         group_cols=None, now=None):
    group_cols = list(group_cols or COMMON_CAUSE_GROUP_COLS)
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now()
    cutoff = now - pd.Timedelta(minutes=window_minutes)

    open_df = df[df["STATUS"].isin(COMMON_CAUSE_STATUSES)]
    open_df = open_df[open_df["SUBMIT_DATETIME"] >= cutoff]

    clusters = []
    if not open_df.empty:
        for key, g in open_df.groupby(group_cols, dropna=False):
            if len(g) < min_count:
                continue
            key = key if isinstance(key, tuple) else (key,)
            clusters.append({
                "group": dict(zip(group_cols, key)),
                "count": int(len(g)),
                "critical_count": int((g["PRIORITY"] == "Critical").sum()),
                "ticket_numbers": sorted(g["TICKET_NUMBER"].tolist()),
            })

    clusters.sort(key=lambda c: (-c["count"], -c["critical_count"]))
    return clusters


# Tichetele Open/In Progress fara modificari de peste pragul asociat prioritatii lor
def detect_abandoned(df, *, thresholds_minutes=None, statuses=None, now=None):
    thresholds_minutes = thresholds_minutes or ABANDONED_THRESHOLDS_MINUTES
    statuses = statuses or ABANDONED_STATUSES
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now()

    active = df[df["STATUS"].isin(statuses)].copy()
    if active.empty:
        return []

    active["_inactive_minutes"] = (
        (now - active["LAST_MODIFIED_DATETIME"]).dt.total_seconds() / 60.0
    )
    active["_threshold_minutes"] = active["PRIORITY"].map(thresholds_minutes)
    flagged = active[
        active["_threshold_minutes"].notna()
        & (active["_inactive_minutes"] > active["_threshold_minutes"])
    ]
    flagged = flagged.sort_values("_inactive_minutes", ascending=False)

    records = []
    for _, row in flagged.iterrows():
        last_modified = row["LAST_MODIFIED_DATETIME"]
        records.append({
            "ticket_number": row["TICKET_NUMBER"],
            "assigned_person": row["ASSIGNED_PERSON"],
            "team": row["TEAM"],
            "company": row["COMPANY"],
            "priority": row["PRIORITY"],
            "status": row["STATUS"],
            "inactive_minutes": round(float(row["_inactive_minutes"]), 1),
            "threshold_minutes": int(row["_threshold_minutes"]),
            "last_modified_datetime": (
                last_modified.isoformat() if pd.notna(last_modified) else None
            ),
        })
    return records


# Tichete nerezolvate al caror termen ESTIMATED_RESOLUTION_DATETIME e deja depasit sau pe cale sa fie
def detect_sla_risk(df, *, warning_minutes=SLA_RISK_WARNING_MINUTES, now=None):
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now()

    unresolved = df[
        df["RESOLVED_DATETIME"].isna() & df["ESTIMATED_RESOLUTION_DATETIME"].notna()
    ].copy()
    if unresolved.empty:
        return []

    unresolved["_minutes_remaining"] = (
        (unresolved["ESTIMATED_RESOLUTION_DATETIME"] - now).dt.total_seconds() / 60.0
    )
    at_risk = unresolved[unresolved["_minutes_remaining"] <= warning_minutes]
    at_risk = at_risk.sort_values("_minutes_remaining", ascending=True)

    records = []
    for _, row in at_risk.iterrows():
        minutes_remaining = round(float(row["_minutes_remaining"]), 1)
        records.append({
            "ticket_number": row["TICKET_NUMBER"],
            "company": row["COMPANY"],
            "service": row["SERVICE"],
            "team": row["TEAM"],
            "assigned_person": row["ASSIGNED_PERSON"],
            "priority": row["PRIORITY"],
            "status": row["STATUS"],
            "minutes_remaining": minutes_remaining,
            "estimated_resolution_datetime": row["ESTIMATED_RESOLUTION_DATETIME"].isoformat(),
            "risk_level": "breached" if minutes_remaining < 0 else "at_risk",
        })
    return records
