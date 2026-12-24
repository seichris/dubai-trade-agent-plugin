"""Private RFQ ledger. Only the host's separately authorized tool can deliver messages."""
import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from tradelib.store import Store, dumps, read_json, now
from tradelib.errors import TradeError


def field(obj, key, limit=500):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise ValueError("Check field " + key)
    return value.strip()


def prepare(data):
    kind = field(data, "kind")
    if kind not in ("packaging", "product", "service"):
        raise ValueError("Expected packaging, product or service")
    quantities = data.get("quantities")
    if not isinstance(quantities, list) or not 1 <= len(quantities) <= 8 or not all(
            type(q) is int and 0 < q <= 10000000 for q in quantities):
        raise ValueError("Give 1 to 8 positive whole quantities")
    amounts = " / ".join(map(str, sorted(set(quantities))))
    en, zh = field(data, "english"), field(data, "chinese")
    city = field(data, "destination", 80)
    extra = {
        "packaging": ("Please confirm internal dimensions, material, printing, sample and die fees, and flat-packed carton sizes and weights.",
                      "请确认内尺寸、材质、印刷方式、打样费、刀模费、平铺装箱尺寸和毛重。"),
        "product": ("Please confirm the variant, sample and tooling fees, carton sizes and weights, and available test reports.",
                    "请确认型号、打样费、模具费、装箱尺寸、毛重及可提供的检测报告。"),
        "service": ("Please confirm the scope, billing unit, minimum charge, deliverables and exclusions.",
                    "请确认服务范围、计费单位、最低收费、交付内容和不包含的项目。")
    }[kind]
    messages = {
        "en": f"Hello! Could you quote {en}? Quantities / volumes: {amounts}. Destination: {city}. "
              f"{extra[0]} Please list currency, unit price at each tier, minimum order, setup, shipping and tax separately, plus lead time and quote validity. This is an inquiry only. Thank you!",
        "zh": f"您好！想咨询{zh}的报价。数量或业务量：{amounts}。目的地：{city}。{extra[1]}"
              "请分档注明币种、单价和最低起订量，分别列出前期费用、运费和税费，并说明交期和报价有效期。仅询价，暂不下单。谢谢！"
    }
    sellers = data.get("sellers")
    if not isinstance(sellers, list) or not 1 <= len(sellers) <= 10:
        raise ValueError("Shortlist 1 to 10 distinct sellers")
    seen = set()
    for seller in sellers:
        if not isinstance(seller, dict):
            raise ValueError("Expected seller object")
        market, account = field(seller, "market"), field(seller, "seller_id", 100)
        link = field(seller, "listing")
        language = seller.get("language", "zh" if market == "taobao" else "en")
        if market not in ("taobao", "aliexpress") or language not in ("en", "zh"):
            raise ValueError("Unsupported market or language")
        if not re.fullmatch(r"https://(?:[a-z0-9-]+\.)*" + market + r"\.com/[A-Za-z0-9_./%-]+(?:\?id=[0-9]+)?", link):
            raise ValueError("Use a canonical marketplace listing URL without tracking")
        key = (market, account.casefold())
        if key in seen:
            raise ValueError("Repeated seller")
        seen.add(key)
        message = messages[language]
        identity = dumps([*key, message])
        token = hashlib.sha256(identity.encode()).hexdigest()[:24]
        yield token, market, account, link, message


def run(db, data):
    db.execute("""CREATE TABLE IF NOT EXISTS requests (
        id TEXT PRIMARY KEY, market TEXT, seller_id TEXT, listing TEXT,
        message TEXT, state TEXT DEFAULT 'draft', receipt TEXT, created TEXT, updated TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS replies (
        request TEXT, ref TEXT, body TEXT, recorded TEXT, PRIMARY KEY(request,ref))""")
    op = data.get("operation")
    ids = []
    stamp = now()
    if op == "draft":
        for row in list(prepare(data)):
            db.execute("""INSERT OR IGNORE INTO requests
                (id,market,seller_id,listing,message,created,updated) VALUES(?,?,?,?,?,?,?)""",
                       (*row, stamp, stamp))
            ids.append(row[0])
    elif op in ("claim", "sent", "release", "reply"):
        token = field(data, "id", 24)
        ids.append(token)
        if op == "claim":
            if data.get("buyer_approved") is not True:
                raise ValueError("Buyer approval required for this exact seller and message")
            cursor = db.execute("UPDATE requests SET state='pending',updated=? WHERE id=? AND state='draft'", (stamp, token))
        elif op == "sent":
            cursor = db.execute("UPDATE requests SET state='sent',receipt=?,updated=? WHERE id=? AND state='pending'",
                                (field(data, "receipt"), stamp, token))
        elif op == "release":
            if data.get("confirmed_unsent") is not True:
                raise ValueError("Resolve uncertain delivery before retrying")
            cursor = db.execute("UPDATE requests SET state='draft',updated=? WHERE id=? AND state='pending'", (stamp, token))
        else:
            ref, body = field(data, "ref"), data.get("body")
            if not isinstance(body, str) or not body.strip() or len(body) > 20000:
                raise ValueError("Missing or oversized reply")
            old = db.execute("SELECT body FROM replies WHERE request=? AND ref=?", (token, ref)).fetchone()
            if old and old[0] != body:
                raise ValueError("Record a correction with a distinct reply reference")
            cursor = db.execute("UPDATE requests SET state='answered',updated=? WHERE id=? AND state IN ('sent','answered')", (stamp, token))
            if cursor.rowcount:
                db.execute("INSERT OR IGNORE INTO replies VALUES(?,?,?,?)", (token, ref, body, stamp))
        if cursor.rowcount != 1:
            raise ValueError("Unknown request or invalid transition. Inspect status before proceeding.")
    elif op != "status":
        raise ValueError("Unknown operation")
    return [dict(row, replies=[dict(x) for x in db.execute("SELECT ref,body,recorded FROM replies WHERE request=? ORDER BY rowid", (row["id"],))])
            for row in db.execute("SELECT * FROM requests ORDER BY rowid") if not ids or row["id"] in ids]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    store = Store(args.workspace)
    path = store.root / "inquiries.sqlite"
    if store.root.is_symlink() or path.is_symlink():
        raise ValueError("Choose a private workspace without linked data files")
    store.prepare()
    db = sqlite3.connect(str(path))
    try:
        db.row_factory = sqlite3.Row
        with db:
            result = run(db, read_json(args.input))
        print(dumps(result, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TradeError, sqlite3.Error, OSError) as exc:
        raise SystemExit(str(exc))
