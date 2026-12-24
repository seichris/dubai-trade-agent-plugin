"""Private, workspace-wide history of confirmed two-decimal service offers."""
import re
from datetime import date

from .errors import TradeError
from .store import dumps, read_json

MATCH = {"service", "scope", "currency"}
TERMS = MATCH | {"id", "revision", "provider", "source", "excerpt", "confirmed",
                 "valid_from", "valid_until", "min_qty", "max_qty",
                 "unit_cents", "setup_cents", "minimum_cents"}


def require(ok, message):
    if not ok:
        raise TradeError("invalid_rate", message)


def checked_date(value):
    try:
        require(isinstance(value, str) and len(value) == 10, "Use YYYY-MM-DD.")
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise TradeError("invalid_rate", "Use a real calendar date.")


def number(value, lower=1):
    return type(value) is int and lower <= value <= 10**12


def check_scope(row):
    require(row["service"] in ("boxes", "courier", "warehouse"), "Unsupported service.")
    require(row["currency"] in ("AED", "CNY", "USD", "EUR", "GBP"), "Use a supported currency.")
    for key in ("scope", "provider", "source", "excerpt"):
        if key in row:
            value = row[key]
            require(isinstance(value, str) and 0 < len(value) <= 1500 and
                    value.strip() == value and value.isprintable(), "Check " + key)


def validate(row):
    require(isinstance(row, dict) and set(row) == TERMS, "Supply every field exactly as in the rate template.")
    check_scope(row)
    require(isinstance(row["id"], str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", row["id"]), "Check the offer ID.")
    require(row["confirmed"] is True, "The owner must first confirm the complete terms and source.")
    require(checked_date(row["valid_from"]) <= checked_date(row["valid_until"]), "Invalid validity window.")
    for key in ("revision", "min_qty", "max_qty", "unit_cents", "setup_cents", "minimum_cents"):
        require(number(row[key], 0 if key.endswith("_cents") else 1), "Check " + key)
    require(row["min_qty"] <= row["max_qty"], "Check quantity range.")


def index(rows):
    latest = {}
    for row in rows:
        validate(row)
        prev = latest.get(row["id"], {})
        require(row["revision"] == prev.get("revision", 0) + 1, "Use the next revision or replay an identical record.")
        require(not prev or all(row[k] == prev[k] for k in MATCH | {"provider"}), "Use a new ID for a different offer.")
        latest[row["id"]] = row
    return latest


def run(store, request):
    operation = request.get("operation")
    folder = store.root / "ratebook"
    path = folder / "offers.json"
    for item in (store.root, folder, path, folder / ".lock", store.root / ".gitignore"):
        require(not item.is_symlink(), "Rate book paths cannot be links.")
    store.prepare()
    with store.lock("ratebook"):
        rows = read_json(path).get("offers") if path.exists() else []
        require(isinstance(rows, list), "Check rate book file.")
        latest = index(rows)
        if operation == "record":
            require(set(request) == {"operation", "offer"}, "Supply one offer.")
            row = request["offer"]
            validate(row)
            added = row not in rows
            if added:
                rows.append(row)
                index(rows)
                store.write(path, dumps({"offers": rows}, indent=2) + "\n")
            return {"added": added, "id": row["id"], "revision": row["revision"]}
        if operation == "history":
            require(set(request) == {"operation", "id"}, "Name one ID.")
            return {"history": [r for r in rows if r["id"] == request["id"]]}
        require(operation == "compare" and set(request) == MATCH | {"operation", "quantity", "as_of"},
                "Use the comparison template.")
        check_scope(request)
        qty, day = request["quantity"], checked_date(request["as_of"])
        require(number(qty), "Supply a positive integer quantity.")
        ranked, excluded = [], []
        for row in latest.values():
            reasons = [k for k in sorted(MATCH) if request[k] != row[k]]
            if not row["min_qty"] <= qty <= row["max_qty"]:
                reasons.append("quantity")
            if not row["valid_from"] <= day <= row["valid_until"]:
                reasons.append("validity")
            if reasons:
                excluded.append({"id": row["id"], "mismatch": reasons})
                continue
            cost = max(row["minimum_cents"], qty * row["unit_cents"] + row["setup_cents"])
            ranked.append(dict(row, total_cents=cost))
        ranked.sort(key=lambda r: (r["total_cents"], r["id"]))
        return {"query": request, "ranked": ranked, "excluded": excluded}
