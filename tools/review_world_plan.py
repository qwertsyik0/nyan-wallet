"""Run an explicit decision plan through the local API, including normal notices.

Uses the application's review/apply transactions and idempotency keys rather
than importing the application or bypassing its ledger/notification logic.
"""
import hashlib
import hmac
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from dotenv import dotenv_values

ALIASES = {
    "стабильность": {"стабильность", "stability"},
    "экономика": {"экономика", "economy"},
    "энергетика": {"энергетика", "energy"},
    "инфраструктура": {"инфраструктура", "infrastructure"},
}


def consequences(country, plan):
    indicators = dict(country.get("indicators") or {})
    changes = {}
    for label, delta in plan["indicators"].items():
        if label not in ALIASES or not isinstance(delta, int):
            raise ValueError("Unknown indicator or non-integer delta")
        keys = [k for k in indicators if k.casefold() in ALIASES[label]]
        if not keys:
            raise ValueError("Missing indicator: " + label)
        values = {indicators[k] for k in keys}
        if len(values) != 1:
            raise ValueError("Conflicting indicator aliases: " + label)
        value = values.pop()
        if not isinstance(value, int) or not 0 <= value <= 100:
            raise ValueError("Invalid indicator value: " + label)
        for key in keys:
            changes[key] = max(0, min(100, value + delta))
    if country["budget"] < plan["cost"]:
        raise ValueError("Insufficient budget: " + country["name"])
    effects = {"budget_delta": -plan["cost"], "indicators": changes}
    for key in ("income", "expense"):
        delta = plan.get(key + "_delta", 0)
        if delta:
            value = country[key] + delta
            if not isinstance(value, int) or not 0 <= value <= 10**15:
                raise ValueError("Invalid final " + key)
            effects[key] = value
    return effects


def main():
    plan = json.load(sys.stdin)
    if not plan or len({p["id"] for p in plan}) != len(plan):
        raise ValueError("Empty plan or duplicate request IDs")
    for p in plan:
        if not isinstance(p["cost"], int) or p["cost"] < 0:
            raise ValueError("Invalid cost")
    pid = subprocess.check_output(["systemctl", "show", "nyan-wallet", "-p",
                                   "MainPID", "--value"], text=True).strip()
    if pid in ("", "0"):
        raise ValueError("nyan-wallet is not running")
    runtime = dict(x.decode().split("=", 1) for x in
        Path("/proc", pid, "environ").read_bytes().split(b"\0") if b"=" in x)
    cfg = {**dotenv_values(Path.cwd() / ".env"), **runtime}
    if not cfg.get("NYAN_TELEGRAM_RELAY_SECRET", "").strip():
        raise ValueError("Telegram relay is not enabled; nothing changed")
    owner = int(cfg["OWNER_TELEGRAM_ID"])
    token = cfg["BOT_TOKEN"]

    def api(path, payload=None):
        data = {"auth_date": str(int(time.time())), "user": json.dumps(
            {"id": owner, "first_name": "Owner"}, separators=(",", ":"))}
        secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        check = "\n".join(k + "=" + data[k] for k in sorted(data))
        data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        request = Request("http://127.0.0.1:8000/api/world" + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"X-Telegram-Init-Data": urlencode(data),
                     "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as error:
            try:
                detail = json.loads(error.read()).get("detail", "API error")
            except Exception:
                detail = "API error"
            raise ValueError(str(error.code) + ": " + str(detail)) from None

    state = api("/state")
    if not state.get("is_owner") or not state.get("season"):
        raise ValueError("Owner access or current season missing")
    sid = state["season"]["id"]
    countries = {c["id"]: dict(c) for c in state["countries"]}
    requests = {r["id"]: r for r in state["requests"]}
    work = []
    # Validate all plans and combined budgets before sending any mutation.
    for p in sorted(plan, key=lambda p: p["id"]):
        r = requests.get(p["id"])
        if not r or r["kind"] not in ("decision", "announcement"):
            raise ValueError("Request is missing or has wrong type: " + str(p["id"]))
        co = countries[r["country_id"]]
        if co["name"] != p["country"] or r["title"] != p["title"]:
            raise ValueError("Country/title mismatch: " + str(p["id"]))
        if co["player_id"] != r["author_id"]:
            raise ValueError("The country now has a different leader")
        if r["status"] == "completed":
            print("Already completed, skipped:", p["id"])
            continue
        if r["status"] == "submitted":
            effect = consequences(co, p)
        elif r["status"] == "approved" and r["comment"] == p["comment"]:
            effect = r["effects"]
            if effect.get("budget_delta") != -p["cost"]:
                raise ValueError("Saved cost differs from plan")
        else:
            raise ValueError("Request already reviewed differently: " + str(p["id"]))
        co["budget"] += effect["budget_delta"]
        if co["budget"] < 0:
            raise ValueError("Combined spending exceeds budget")
        co["indicators"] = {**co["indicators"], **effect.get("indicators", {})}
        for key in ("income", "expense"):
            if key in effect:
                co[key] = effect[key]
        work.append((p, r, effect))
    for p, r, effect in work:
        prefix = f"nyan-world:explicit-plan:{sid}:{p['id']}:v1"
        if r["status"] == "submitted":
            api("/actions", {"operation_id": str(uuid.uuid5(uuid.NAMESPACE_URL, prefix + ":review")),
                "kind": "review", "data": {"id": p["id"], "status": "approved",
                "comment": p["comment"], "effects": effect, "due_at": ""}})
        api("/actions", {"operation_id": str(uuid.uuid5(uuid.NAMESPACE_URL, prefix + ":apply")),
            "kind": "apply", "data": {"id": p["id"]}})
        print("Completed:", p["id"], p["country"], json.dumps(effect, ensure_ascii=False))
    print("Done. Cabinet notices and Telegram messages queued by the normal API.")
    print("Delivery is handled by the MJ Drive relay worker.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(str(error))
    except Exception as error:
        raise SystemExit("Stopped: " + type(error).__name__ +
                         ". Re-run the same plan; completed operations will not repeat.")
