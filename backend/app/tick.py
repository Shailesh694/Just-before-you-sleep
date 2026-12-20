"""The scheduler. tick(now) is idempotent: it checks saved flags before every action, so it is safe to run
every few seconds locally (a thread) or every 5 minutes on AWS (EventBridge -> Lambda)."""
import os
from datetime import date, datetime, time, timedelta

from . import bot, weather
from .bot import IST


def night_date_for(now_):
    """A 'night' starts in the evening; before noon we are still in last evening's night."""
    return now_.date() if now_.hour >= 12 else (now_ - timedelta(days=1)).date()


def at(d, hh, mm):
    return datetime.combine(d, time(hh, mm), tzinfo=IST)


def tick(store, tg, now_=None):
    now_ = now_ or bot.now()
    nd = night_date_for(now_)
    for m in store.all("members"):
        if m.get("status") != "LINKED" or not m.get("chat_id"):
            continue
        owner = store.get("users", m["owner_id"]) or {}
        hh, mm = map(int, m.get("checkin_time", "20:30").split(":"))

        ck = store.get("checkins", bot.ck_key(m["id"], nd))
        if ck is None:
            if now_.date() == nd and now_ >= at(nd, hh, mm):
                temp = weather.night_min_temp(m.get("lat"), m.get("lon"), nd)
                if temp is None or temp <= owner.get("threshold", 10):
                    bot.start_checkin(store, tg, m, nd, temp, now_)
        elif ck["state"] == "AWAITING_ANSWERS":
            fl = ck["flags"]
            if not fl.get("reminded") and now_ >= at(nd, 21, 15):
                fl["reminded"] = True
                tg.send(m["chat_id"], bot.C.t(m.get("lang", "hi"), "reminder", name=m["name"]))
                bot.log(ck, now_, "याद दिलाया")
                bot.save(store, ck)
            if not fl.get("soft") and now_ >= at(nd, 22, 0):
                fl["soft"] = True
                bot.notify_student(store, tg, m, ck, "s_noreply", now_)
                bot.save(store, ck)

        for d in (nd, nd - timedelta(days=1)):          # morning steps for tonight's and last night's check-in
            c = store.get("checkins", bot.ck_key(m["id"], d))
            if c:
                _morning(store, tg, m, c, now_)


def _morning(store, tg, m, ck, now_):
    if ck.get("unwell") or ck.get("morning") == "OK":
        return
    nxt = date.fromisoformat(ck["date"]) + timedelta(days=1)
    changed = False
    if ck.get("morning") is None and now_ >= at(nxt, 7, 30):
        bot.send_morning(tg, m, ck)
        ck["morning"] = "SENT"
        bot.log(ck, now_, "सुबह की पुष्टि भेजी")
        changed = True
    if ck.get("morning") == "SENT" and now_ >= at(nxt, 8, 30):
        ck["morning"] = "MISSED"
        bot.notify_student(store, tg, m, ck, "s_missed", now_)
        changed = True
    if ck.get("morning") == "MISSED" and now_ >= at(nxt, 9, 30):
        ck["morning"] = "ESCALATED"
        bot.notify_student(store, tg, m, ck, "s_escalated", now_)
        changed = True
    if changed:
        bot.save(store, ck)


def lambda_handler(event, context):
    """AWS entry point: EventBridge Scheduler calls this every 5 minutes."""
    from .store import LOCK, get_store
    from .telegram import Telegram
    with LOCK:
        tick(get_store(), Telegram(os.environ["TELEGRAM_BOT_TOKEN"]))
    return {"ok": True}
