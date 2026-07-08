from flask import Flask, jsonify, request
from flask_cors import CORS

from lib.db import DbService
from lib import tickets as T

app = Flask(__name__)
CORS(app)

db = DbService()

def _load_df():
    """citirea tuturor tichetelor"""
    return T.to_dataframe(db.fetch_all_tickets())


@app.route("/")
def health():
    return jsonify({"status": "ok", "service": "ticketing-api"})


@app.route("/tickets")
def get_tickets():
    """ query params:
      status, priority, team, assigned_person, date_from, date_to, q (search),
      sort_by, sort_dir (asc|desc), page, page_size (10|25|50)
    """
    df = _load_df()

    df = T.apply_filters(
        df,
        status=request.args.get("status"),
        priority=request.args.get("priority"),
        team=request.args.get("team"),
        assigned_person=request.args.get("assigned_person"),
        date_from=request.args.get("date_from"),
        date_to=request.args.get("date_to"),
        search=request.args.get("q"),
    )
    df = T.apply_sort(
        df,
        sort_by=request.args.get("sort_by"),
        sort_dir=request.args.get("sort_dir", "asc"),
    )
    page_df, meta = T.paginate(
        df,
        page=request.args.get("page", 1),
        page_size=request.args.get("page_size", 10, type=int),
    )

    return jsonify({"data": T.to_records(page_df), **meta})


@app.route("/kpi")
def get_kpi():
    """accepta aceleasi filtre ca /tickets"""
    df = _load_df()
    df = T.apply_filters(
        df,
        status=request.args.get("status"),
        priority=request.args.get("priority"),
        team=request.args.get("team"),
        assigned_person=request.args.get("assigned_person"),
        date_from=request.args.get("date_from"),
        date_to=request.args.get("date_to"),
        search=request.args.get("q"),
    )
    return jsonify(T.compute_kpis(df))


@app.route("/filters")
def get_filters():
    """valori distincte pentru dropdown-urile de filtrare din UI."""
    return jsonify(T.distinct_values(_load_df()))


@app.route("/common-cause")
def get_common_cause():
    """clustere de tickete deschise pe COMPANY+SERVICE+CATEGORY_TIER_1
    intr-o fereastra rulanta; query params: window_minutes, min_count."""
    window_minutes = request.args.get(
        "window_minutes", T.COMMON_CAUSE_WINDOW_MINUTES, type=int)
    min_count = request.args.get(
        "min_count", T.COMMON_CAUSE_MIN_COUNT, type=int)

    clusters = T.detect_common_cause(
        _load_df(), window_minutes=window_minutes, min_count=min_count)
    return jsonify({
        "clusters": clusters,
        "window_minutes": window_minutes,
        "min_count": min_count,
    })


@app.route("/abandoned")
def get_abandoned():
    """tickete active (Open/In Progress) fara modificari de peste pragul
    asociat prioritatii lor, sortate desc dupa durata de inactivitate."""
    tickets = T.detect_abandoned(_load_df())
    return jsonify({
        "tickets": tickets,
        "thresholds_minutes": T.ABANDONED_THRESHOLDS_MINUTES,
    })


@app.route("/sla-risk")
def get_sla_risk():
    """tickete nerezolvate cu termenul de SLA deja depasit sau pe cale sa
    fie depasit; query param: warning_minutes."""
    warning_minutes = request.args.get(
        "warning_minutes", T.SLA_RISK_WARNING_MINUTES, type=int)

    tickets = T.detect_sla_risk(_load_df(), warning_minutes=warning_minutes)
    return jsonify({
        "tickets": tickets,
        "warning_minutes": warning_minutes,
    })


if __name__ == "__main__":
    app.run(debug=True)
