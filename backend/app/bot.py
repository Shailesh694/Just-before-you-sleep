"""Telegram conversation logic: linking, the 3-4 questions, results, alerts, morning check.
One entry point: handle_update(store, tg, update). Works for polling and for webhook."""
from datetime import datetime
from zoneinfo import ZoneInfo

from . import copy as C
from . import explainer, rules
from . import store as S

IST = ZoneInfo("Asia/Kolkata")
CLOCK = {"fixed": None}          # demo mode can freeze the clock


def real_now():
    return datetime.now(IST)


def now():
    return CLOCK["fixed"] or real_now()


def ck_key(member_id, d):
    return f"{member_id}#{d}"


def latest_checkin(store, member_id):
    cks = [c for c in store.all("checkins") if c["member_id"] == member_id]
    return max(cks, key=lambda c: c["date"]) if cks else None


def log(ck, now_, text):
    ck["events"].append({"t": now_.strftime("%H:%M"), "text": text})
    ck["updated"] = now_.isoformat()


def save(store, ck):
    store.put("checkins", ck["id"], ck)


def owner_of(store, m):
    return store.get("users", m["owner_id"]) or {}


# ---------- sending helpers ----------

def q_message(lang, m, ck, q):
    buttons = [[(label, f"a:{m['id']}:{ck['date']}:{q}:{val}")] for val, label in C.opts(lang, q)]
    return C.t(lang, "q_" + q), buttons


def start_checkin(store, tg, m, night_date, temp, now_):
    ck = {
        "id": ck_key(m["id"], night_date), "member_id": m["id"], "date": str(night_date),
        "state": "AWAITING_ANSWERS", "temp": temp, "answers": {}, "risk": None, "action": None,
        "morning": None, "unwell": False, "flags": {}, "events": [], "updated": now_.isoformat(),
    }
    lang = m.get("lang", "hi")
    intro = (C.t(lang, "intro", city=m.get("city", ""), temp=f"{round(temp)}°C") if temp is not None
             else C.t(lang, "intro_notemp"))
    text, buttons = q_message(lang, m, ck, "h")
    tg.send(m["chat_id"], intro + "\n\n" + text, buttons)
    log(ck, now_, "चेक-इन भेजा" + (f" ({round(temp)}°C)" if temp is not None else ""))
    save(store, ck)
    return ck


def notify_student(store, tg, m, ck, key, now_):
    owner = owner_of(store, m)
    lang = owner.get("lang", "hi")
    risk = ck.get("risk") or {}
    reason = C.t(lang, "reason_" + risk["rule_id"]) if risk.get("rule_id") else ""
    script = C.t(lang, "script")
    if key in ("s_red", "s_amber") and risk.get("rule_id"):       # AI only words the call script, never the risk
        ex = explainer.explain(lang, m["name"], m.get("relation", ""), risk["level"], reason)
        ck["explanation"] = ex
        script = ex["call_script"]
    text = C.t(lang, key, name=m["name"], relation=m.get("relation", ""), reason=reason,
               phone=m.get("phone") or C.t(lang, "nophone"), script=script)
    if owner.get("chat_id"):
        tg.send(owner["chat_id"], text)
        log(ck, now_, "आपको अलर्ट भेजा: " + key)
    else:
        log(ck, now_, "विद्यार्थी का Telegram जुड़ा नहीं है")
    if key in ("s_red", "s_unwell", "s_escalated"):
        S.publish_alert(f"Sone Se Pehle: {m['name']}", text)


def send_morning(tg, m, ck):
    lang = m.get("lang", "hi")
    d = ck["date"]
    tg.send(m["chat_id"], C.t(lang, "morning", name=m["name"]),
            [[(C.t(lang, "btn_ok"), f"m:{m['id']}:{d}:ok")], [(C.t(lang, "btn_unwell"), f"m:{m['id']}:{d}:unwell")]])


# ---------- incoming updates ----------

def handle_update(store, tg, upd, now_=None):
    now_ = now_ or now()
    if "message" in upd:
        _on_message(store, tg, upd["message"])
    elif "callback_query" in upd:
        _on_callback(store, tg, upd["callback_query"], now_)


def _on_message(store, tg, msg):
    chat = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if text.startswith("/start"):
        parts = text.split(maxsplit=1)
        payload = parts[1] if len(parts) > 1 else ""
        if payload.startswith("own_"):
            u = store.get("users", payload[4:])
            if not u:
                return tg.send(chat, C.t("hi", "bad_link"))
            u["chat_id"] = chat
            store.put("users", u["id"], u)
            return tg.send(chat, C.t(u.get("lang", "hi"), "owner_linked"))
        if payload.startswith("inv_"):
            m = store.get("members", payload[4:])
            if not m:
                return tg.send(chat, C.t("hi", "bad_link"))
            lang = m.get("lang", "hi")
            owner = owner_of(store, m)
            return tg.send(chat, C.t(lang, "welcome", name=m["name"], student=owner.get("name", "आपके अपने")),
                           [[(C.t(lang, "btn_join"), f"join:{m['id']}"), (C.t(lang, "btn_no"), "no")]])
        return tg.send(chat, C.t("hi", "hello"))
    if text == "/stop":
        for m in store.all("members"):
            if m.get("chat_id") == chat:
                m["chat_id"], m["status"] = None, "PENDING"
                store.put("members", m["id"], m)
        return tg.send(chat, C.t("hi", "stopped"))


def _on_callback(store, tg, cb, now_):
    data = cb.get("data", "")
    chat = cb["message"]["chat"]["id"]
    msg_id = cb["message"]["message_id"]
    tg.answer(cb["id"])
    p = data.split(":")

    if p[0] == "join":
        m = store.get("members", p[1])
        if not m:
            return
        m["chat_id"], m["status"] = chat, "LINKED"
        store.put("members", m["id"], m)
        tg.edit(chat, msg_id, C.t(m.get("lang", "hi"), "linked"))
        owner = owner_of(store, m)
        if owner.get("chat_id"):
            tg.send(owner["chat_id"], C.t(owner.get("lang", "hi"), "s_member_linked", name=m["name"]))
        return
    if p[0] == "no":
        return tg.edit(chat, msg_id, C.t("hi", "declined"))
    if p[0] not in ("a", "x", "m") or len(p) < 4:
        return

    mid, date = p[1], p[2]
    m = store.get("members", mid)
    ck = store.get("checkins", ck_key(mid, date))
    if not m or not ck or m.get("chat_id") != chat:
        return
    lang = m.get("lang", "hi")

    if p[0] == "a":                                   # an answer to a question
        if ck["state"] != "AWAITING_ANSWERS" or len(p) != 5:
            return
        q, val = p[3], p[4]
        allowed = {"h": rules.HEAT, "v": rules.VENT, "b": ("yes", "no"), "p": ("yes", "no")}
        if q not in allowed or val not in allowed[q] or q in ck["answers"]:
            return
        ck["answers"][q] = val
        nq = _next_q(ck["answers"])
        if nq:
            text, buttons = q_message(lang, m, ck, nq)
            tg.edit(chat, msg_id, text, buttons)
            save(store, ck)
        else:
            _finish(store, tg, m, ck, msg_id, now_)
        return

    act = p[3]
    if act == "unwell":                               # from evening result or morning message
        return _unwell(store, tg, m, ck, chat, msg_id, now_)
    if p[0] == "x" and act == "done" and ck["state"] in ("AWAITING_ACTION", "ACTION_REFUSED"):
        ck["state"], ck["action"] = "ACTION_DONE", "DONE"
        log(ck, now_, "उन्होंने ‘कर लिया’ दबाया")
        tg.edit(chat, msg_id, C.t(lang, "done"))
        notify_student(store, tg, m, ck, "s_done", now_)
        save(store, ck)
    elif p[0] == "x" and act == "refuse" and ck["state"] == "AWAITING_ACTION":
        ck["state"], ck["action"] = "ACTION_REFUSED", "REFUSED"
        log(ck, now_, "उन्होंने बताया कि वे नहीं कर सकते")
        tg.edit(chat, msg_id, C.t(lang, "refused", student=owner_of(store, m).get("name", "")))
        notify_student(store, tg, m, ck, "s_refused", now_)
        save(store, ck)
    elif p[0] == "m" and act == "ok":
        ck["morning"] = "OK"
        log(ck, now_, "सुबह: सब ठीक हैं")
        tg.edit(chat, msg_id, C.t(lang, "morning_ok"))
        notify_student(store, tg, m, ck, "s_morning_ok", now_)
        save(store, ck)


def _next_q(a):
    if "h" not in a:
        return "h"
    if "v" not in a:
        return "v"
    if a["h"] in rules.FUEL and "b" not in a:
        return "b"
    if "p" not in a:
        return "p"
    return None


def _finish(store, tg, m, ck, msg_id, now_):
    a, lang = ck["answers"], m.get("lang", "hi")
    burns = (a.get("b") == "yes") if a["h"] in rules.FUEL else None
    res = rules.assess(a["h"], a["v"], burns, a["p"] == "yes")
    ck["risk"] = res
    level = res["level"]
    chat, d, mid = m["chat_id"], ck["date"], m["id"]
    if level == "GREEN":
        tip = C.t(lang, "tip_electric") if a["h"] == "electric" else (C.t(lang, "tip_out") if a["h"] in rules.FUEL else "")
        ck["state"] = "ANSWERED"
        tg.edit(chat, msg_id, C.t(lang, "green", tip=tip))
    else:
        reason = C.t(lang, "reason_" + res["rule_id"])
        text = C.t(lang, "red" if level == "RED" else "amber", reason=reason) + "\n\n" + C.t(lang, "symptoms")
        ck["state"] = "AWAITING_ACTION"
        tg.edit(chat, msg_id, text, [
            [(C.t(lang, "btn_done"), f"x:{mid}:{d}:done")],
            [(C.t(lang, "btn_cant"), f"x:{mid}:{d}:refuse")],
            [(C.t(lang, "btn_unwell"), f"x:{mid}:{d}:unwell")],
        ])
    log(ck, now_, f"नतीजा: {level} ({res['rule_id']})")
    if level != "GREEN":
        notify_student(store, tg, m, ck, "s_red" if level == "RED" else "s_amber", now_)
    save(store, ck)


def _unwell(store, tg, m, ck, chat, msg_id, now_):
    ck["unwell"], ck["state"] = True, "EMERGENCY"
    log(ck, now_, "उन्होंने बताया: तबीयत ठीक नहीं")
    tg.edit(chat, msg_id, C.t(m.get("lang", "hi"), "emergency", student=owner_of(store, m).get("name", "")))
    notify_student(store, tg, m, ck, "s_unwell", now_)
    save(store, ck)
