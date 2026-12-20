"""FastAPI app: dashboard API + demo controls + Telegram webhook. Runs locally with uvicorn, or on AWS Lambda via Mangum."""
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Request   # noqa: E402
from fastapi.responses import FileResponse             # noqa: E402
from pydantic import BaseModel                         # noqa: E402

from . import bot, tick as ticker, weather             # noqa: E402
from .store import LOCK, get_store                     # noqa: E402
from .telegram import FakeTelegram, Telegram           # noqa: E402

STATIC = Path(__file__).parent / "static"
_tg = None
BOT = {"username": os.getenv("BOT_USERNAME", "YourBot")}


def get_tg():
    global _tg
    if _tg is None:
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        _tg = Telegram(token) if token else FakeTelegram(echo=True)
    return _tg


def _poll_loop(tg):
    offset = 0
    while True:
        try:
            for u in tg.updates(offset):
                offset = u["update_id"] + 1
                with LOCK:
                    bot.handle_update(get_store(), tg, u)
        except Exception as e:
            print("poll error:", e)
            time.sleep(3)


def _scheduler_loop(tg):
    while True:
        try:
            with LOCK:
                ticker.tick(get_store(), tg)
        except Exception as e:
            print("tick error:", e)
        time.sleep(20)


@asynccontextmanager
async def lifespan(app):
    tg = get_tg()
    get_store()
    if isinstance(tg, Telegram):
        me = tg.me()
        if me:
            BOT["username"] = me["username"]
        if os.getenv("TELEGRAM_MODE", "polling") == "polling":
            tg.delete_webhook()
            threading.Thread(target=_poll_loop, args=(tg,), daemon=True).start()
    else:
        print("No TELEGRAM_BOT_TOKEN set: running in dev mode, messages are printed, not sent.")
    if os.getenv("RUN_SCHEDULER", "true") == "true":
        threading.Thread(target=_scheduler_loop, args=(tg,), daemon=True).start()
    yield


app = FastAPI(title="Sone Se Pehle", lifespan=lifespan)


# ---------- models ----------
class LoginIn(BaseModel):
    name: str


class MemberIn(BaseModel):
    owner_id: str
    name: str
    relation: str = "अन्य"
    city: str
    phone: str = ""
    lang: str = "hi"


class OwnerIn(BaseModel):
    owner_id: str


class TempIn(BaseModel):
    temp: float | None = None


class JumpIn(BaseModel):
    owner_id: str
    when: str   # evening | morning | 0830 | 0930


# ---------- helpers ----------
def _owner(store, owner_id):
    u = store.get("users", owner_id)
    if not u:
        raise HTTPException(404, "owner not found")
    return u


def _tg_url(owner_id):
    return f"https://t.me/{BOT['username']}?start=own_{owner_id}"


def _invite_url(member_id):
    return f"https://t.me/{BOT['username']}?start=inv_{member_id}"


PRIORITY = ["EMERGENCY", "ESCALATED", "RED", "MORNING_MISSED", "AMBER", "AWAITING", "ACTION_DONE",
            "GREEN", "MORNING_OK", "IDLE", "PENDING"]


def _status(m, ck):
    if m["status"] != "LINKED":
        return "PENDING"
    if not ck:
        return "IDLE"
    if ck.get("unwell"):
        return "EMERGENCY"
    mo = ck.get("morning")
    if mo == "ESCALATED":
        return "ESCALATED"
    if mo == "MISSED":
        return "MORNING_MISSED"
    if mo == "OK":
        return "MORNING_OK"
    if ck["state"] == "AWAITING_ANSWERS":
        return "AWAITING"
    if ck["state"] == "ACTION_DONE":
        return "ACTION_DONE"
    return (ck.get("risk") or {}).get("level", "AWAITING")


def _member_view(store, m):
    ck = bot.latest_checkin(store, m["id"])
    risk = (ck or {}).get("risk") or {}
    return {
        "id": m["id"], "name": m["name"], "relation": m.get("relation", ""), "city": m.get("city", ""),
        "phone": m.get("phone", ""), "status": _status(m, ck), "level": risk.get("level"),
        "reason": bot.C.t("hi", "reason_" + risk["rule_id"]) if risk.get("rule_id") else "",
        "temp": (ck or {}).get("temp"), "date": (ck or {}).get("date"),
        "events": ((ck or {}).get("events") or [])[-8:],
        "explanation": (ck or {}).get("explanation"),
        "invite_url": _invite_url(m["id"]) if m["status"] != "LINKED" else None,
    }


# ---------- routes ----------
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "store": os.getenv("STORE", "file"), "telegram": isinstance(get_tg(), Telegram)}


@app.post("/api/login")
def login(b: LoginIn):
    name = b.name.strip()
    if len(name) < 2:
        raise HTTPException(400, "name too short")
    with LOCK:
        uid = uuid.uuid4().hex[:8]
        get_store().put("users", uid, {"id": uid, "name": name, "lang": "hi", "chat_id": None, "threshold": 10})
    return {"owner_id": uid, "name": name}


@app.post("/api/members")
def add_member(b: MemberIn):
    with LOCK:
        store = get_store()
        owner = _owner(store, b.owner_id)
        if len(b.name.strip()) < 1 or len(b.city.strip()) < 2:
            raise HTTPException(400, "name and city are required")
        geo = weather.geocode(b.city.strip())
        mid = uuid.uuid4().hex[:8]
        m = {"id": mid, "owner_id": b.owner_id, "name": b.name.strip(), "relation": b.relation,
             "city": (geo or {}).get("name", b.city.strip()), "lat": (geo or {}).get("lat"),
             "lon": (geo or {}).get("lon"), "phone": b.phone.strip(), "lang": b.lang if b.lang in ("hi", "en") else "hi",
             "checkin_time": "20:30", "chat_id": None, "status": "PENDING"}
        store.put("members", mid, m)
        owner["lang"] = m["lang"]          # owner alerts follow the language you pick
        store.put("users", b.owner_id, owner)
    return {**m, "invite_url": _invite_url(mid), "city_found": bool(geo)}


@app.delete("/api/members/{member_id}")
def delete_member(member_id: str):
    with LOCK:
        get_store().delete("members", member_id)
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(owner_id: str):
    with LOCK:
        store = get_store()
        owner = _owner(store, owner_id)
        members = [_member_view(store, m) for m in store.all("members") if m["owner_id"] == owner_id]
    members.sort(key=lambda v: PRIORITY.index(v["status"]))
    return {
        "owner": {"name": owner["name"], "telegram_linked": bool(owner.get("chat_id")), "telegram_url": _tg_url(owner_id)},
        "telegram_ready": isinstance(get_tg(), Telegram),
        "demo": {"temp": weather.OVERRIDE["temp"], "clock": bot.CLOCK["fixed"].strftime("%d %b %H:%M") if bot.CLOCK["fixed"] else None},
        "members": members,
    }


@app.post("/api/demo/set-temp")
def demo_set_temp(b: TempIn):
    weather.OVERRIDE["temp"] = b.temp
    return {"ok": True, "temp": b.temp}


@app.post("/api/demo/jump")
def demo_jump(b: JumpIn):
    """Demo clock: evening = send tonight's check-in now; morning/0830/0930 = jump to those times next morning."""
    with LOCK:
        store, tg = get_store(), get_tg()
        _owner(store, b.owner_id)
        today = bot.real_now().date()
        members = [m for m in store.all("members") if m["owner_id"] == b.owner_id and m["status"] == "LINKED"]
        if b.when == "evening":
            clock = ticker.at(today, 20, 35)
            bot.CLOCK["fixed"] = clock
            for m in members:
                store.delete("checkins", bot.ck_key(m["id"], today))
                temp = weather.night_min_temp(m.get("lat"), m.get("lon"), today)
                bot.start_checkin(store, tg, m, today, temp, clock)
        elif b.when in ("morning", "0830", "0930"):
            hh, mm = {"morning": (7, 30), "0830": (8, 30), "0930": (9, 30)}[b.when]
            clock = ticker.at(today + timedelta(days=1), hh, mm)
            bot.CLOCK["fixed"] = clock
            ticker.tick(store, tg, clock)
        else:
            raise HTTPException(400, "when must be evening|morning|0830|0930")
    return {"ok": True, "members": len(members)}


@app.post("/api/demo/reset")
def demo_reset(b: OwnerIn):
    with LOCK:
        store = get_store()
        bot.CLOCK["fixed"] = None
        weather.OVERRIDE["temp"] = None
        mine = {m["id"] for m in store.all("members") if m["owner_id"] == b.owner_id}
        for c in store.all("checkins"):
            if c["member_id"] in mine:
                store.delete("checkins", c["id"])
    return {"ok": True}


@app.post("/api/telegram/webhook")
async def telegram_webhook(req: Request):
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET")
    if secret and req.headers.get("x-telegram-bot-api-secret-token") != secret:
        raise HTTPException(403, "bad secret")
    upd = await req.json()
    with LOCK:
        bot.handle_update(get_store(), get_tg(), upd)
    return {"ok": True}


try:   # AWS Lambda entry point (API Gateway -> Lambda)
    from mangum import Mangum

    handler = Mangum(app, lifespan="off")
except ImportError:
    handler = None
