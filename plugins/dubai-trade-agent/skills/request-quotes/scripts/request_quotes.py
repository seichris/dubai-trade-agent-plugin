"""Opt-in sourcing requests only. No account credentials or marketplace access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import urllib.error
import urllib.request

HOST = "https://dubai-trade-agent.wimyz8pp.workers.dev"
FIELDS = ("kind", "item", "spec", "quantities", "city", "deadline")


class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api(route, key, payload):
    if route not in ("submit", "status", "seen"):
        raise ValueError("Invalid operation")
    request = urllib.request.Request(HOST+"/api/"+route, data=json.dumps(payload).encode(),
        headers={"Authorization":"Bearer "+key, "Content-Type":"application/json",
                 "User-Agent":"DubaiTradeAgent/0.5.0"})
    context = ssl.create_default_context()
    if not context.get_ca_certs():
        try:
            import certifi
            context.load_verify_locations(certifi.where())
        except ImportError:
            pass
    opener = urllib.request.build_opener(Direct(), urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(request, timeout=25) as res:
            return json.loads(res.read(400000))
    except urllib.error.HTTPError as error:
        raise ValueError("Service response HTTP %s. Verify the input or check status with the same name." % error.code) from None
    except (OSError, ValueError):
        raise ValueError("Connection unavailable. Check status with the same name before retrying.") from None


def load_brief(path):
    if not path or path.is_symlink() or path.stat().st_size>16000:
        raise ValueError("Use a small local JSON file.")
    obj=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj,dict) or set(obj)!=set(FIELDS):
        raise ValueError("Use exactly the six fields from the sample.")
    if obj["kind"] not in ("Packaging","Product","Service","Freight"):
        raise ValueError("Unknown sourcing category.")
    for key,limit in [("item",100),("spec",2000),("city",100),("deadline",80)]:
        v=obj[key]
        if not isinstance(v,str) or not (8 if key=="spec" else 1)<=len(v.strip())<=limit or len(v)>limit:
            raise ValueError("Check "+key)
    q=obj["quantities"]
    if not isinstance(q,list) or not 1<=len(q)<=6 or not all(type(n) is int and 1<=n<=10000000 for n in q) or len(set(q))!=len(q):
        raise ValueError("Use 1 to 6 unique whole quantities.")
    return {**obj,"channel":"Plugin"}


def exclusive(path, content):
    with open(path,"x",encoding="utf-8",opener=lambda name,flags:os.open(name,flags,0o600)) as f:
        f.write(content)


def execute(args):
    if args.operation in ("preview","submit"):
        brief=load_brief(args.input)
        code=hashlib.sha256(json.dumps(brief,sort_keys=True).encode()).hexdigest()
        if args.operation=="preview":
            return {"recipient":"WEB3 LLC","brief":brief,"review_id":code,"sent":False}
        if args.approved!=code:
            raise ValueError("Preview this exact brief and obtain customer consent first.")
    if not args.workspace.is_dir() or not re.fullmatch("[a-z][a-z0-9_-]{0,40}",args.name):
        raise ValueError("Choose a private workspace and a short lower-case request name.")
    root=args.workspace.resolve()/"trade-agent-data"
    folder=root/"requests"
    for d in (root,folder):
        if d.is_symlink():
            raise ValueError("Linked folders are not supported.")
        d.mkdir(mode=0o700,exist_ok=True)
        if not (d/".gitignore").exists():
            exclusive(d/".gitignore","*\n")
    secret=folder/(args.name+".key")
    link=folder/(args.name+".html")
    if secret.is_symlink() or link.is_symlink():
        raise ValueError("Unexpected linked file.")
    if args.operation=="submit" and not secret.exists():
        exclusive(secret,secrets.token_hex(32))
    if not secret.is_file():
        raise ValueError("No matching local request. Use the original private workspace.")
    key=secret.read_text().strip()
    if not re.fullmatch("[0-9a-f]{64}",key):
        raise ValueError("Invalid local receipt.")
    if args.operation=="submit":
        row=api("submit",key,{"brief":brief,"consent":True})
    else:
        row=api("status",key,{})
        if row.get("published") and not row.get("seen"):
            try:
                api("seen",key,{"published":row["published"]})
            except ValueError:
                pass
    if not link.exists():
        exclusive(link,'<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
            '<title>Private request</title><h1>Private sourcing request</h1><p>Keep this file private.</p>'
            '<a rel="noreferrer" href="'+HOST+'/requests#'+key+'">Open your inbox and enable browser alerts</a>')
    return {**{k:row.get(k) for k in ("id","stage","brief","result","published","expires")},"private_receipt":str(link)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("operation",choices=["preview","submit","status"])
    parser.add_argument("--workspace",type=Path,required=True)
    parser.add_argument("--name",required=True)
    parser.add_argument("--input",type=Path)
    parser.add_argument("--approved")
    try:
        print(json.dumps(execute(parser.parse_args()),ensure_ascii=False,indent=2))
    except (OSError,ValueError) as error:
        raise SystemExit(str(error))


if __name__=="__main__":
    main()
