from datetime import datetime

from app import bot, tick, weather
from app.bot import IST
from app.store import FileStore
from app.telegram import FakeTelegram

STUDENT, PARENT = 111, 222


def setup(tmp_path):
    st = FileStore(tmp_path / "d.json")
    st.put("users", "u1", {"id": "u1", "name": "राहुल", "lang": "hi", "chat_id": STUDENT, "threshold": 10})
    st.put("members", "m1", {"id": "m1", "owner_id": "u1", "name": "माँ", "relation": "माँ", "city": "लखनऊ",
                             "lat": None, "lon": None, "phone": "9999900000", "lang": "hi",
                             "checkin_time": "20:30", "chat_id": PARENT, "status": "LINKED"})
    weather.OVERRIDE["temp"] = 4.0
    return st, FakeTelegram()


def cb(data, chat=PARENT, msg=5):
    return {"update_id": 1, "callback_query": {"id": "c", "data": data, "message": {"message_id": msg, "chat": {"id": chat}}}}


def t(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=IST)


def answer_red(st, tg, now_):
    for q, v in [("h", "coal"), ("v", "closed"), ("b", "yes"), ("p", "yes")]:
        bot.handle_update(st, tg, cb(f"a:m1:2026-12-20:{q}:{v}"), now_)


def test_full_night_red_and_morning_escalation(tmp_path):
    st, tg = setup(tmp_path)
    tick.tick(st, tg, t(2026, 12, 20, 20, 31))
    assert len(tg.to(PARENT)) == 1 and "4°C" in tg.to(PARENT)[0]["text"]
    answer_red(st, tg, t(2026, 12, 20, 20, 40))
    ck = st.get("checkins", "m1#2026-12-20")
    assert ck["risk"]["level"] == "RED" and ck["state"] == "AWAITING_ACTION"
    assert any("🔴" in m["text"] for m in tg.to(STUDENT))
    assert ck["explanation"]["live_ai"] is False and ck["explanation"]["call_script"]
    bot.handle_update(st, tg, cb("x:m1:2026-12-20:done"), t(2026, 12, 20, 20, 50))
    assert st.get("checkins", "m1#2026-12-20")["state"] == "ACTION_DONE"
    # morning: question sent once, then 08:30 missed, 09:30 escalated, nothing repeats
    tick.tick(st, tg, t(2026, 12, 21, 7, 30))
    assert st.get("checkins", "m1#2026-12-20")["morning"] == "SENT"
    tick.tick(st, tg, t(2026, 12, 21, 8, 30))
    assert st.get("checkins", "m1#2026-12-20")["morning"] == "MISSED"
    tick.tick(st, tg, t(2026, 12, 21, 9, 30))
    assert st.get("checkins", "m1#2026-12-20")["morning"] == "ESCALATED"
    n = len(tg.sent)
    tick.tick(st, tg, t(2026, 12, 21, 9, 31))
    tick.tick(st, tg, t(2026, 12, 21, 9, 32))
    assert len(tg.sent) == n                           # idempotent
    bot.handle_update(st, tg, cb("m:m1:2026-12-20:ok"), t(2026, 12, 21, 9, 40))
    assert st.get("checkins", "m1#2026-12-20")["morning"] == "OK"


def test_warm_night_sends_nothing(tmp_path):
    st, tg = setup(tmp_path)
    weather.OVERRIDE["temp"] = 15.0
    tick.tick(st, tg, t(2026, 12, 20, 20, 31))
    assert tg.sent == []


def test_before_checkin_time_sends_nothing(tmp_path):
    st, tg = setup(tmp_path)
    tick.tick(st, tg, t(2026, 12, 20, 19, 0))
    assert tg.sent == []


def test_reminder_and_no_reply_alert_once(tmp_path):
    st, tg = setup(tmp_path)
    tick.tick(st, tg, t(2026, 12, 20, 20, 31))
    for mi in (15, 16, 17):
        tick.tick(st, tg, t(2026, 12, 20, 21, mi))
    assert sum("बाकी है" in m["text"] for m in tg.to(PARENT)) == 1
    for mi in (0, 1, 2):
        tick.tick(st, tg, t(2026, 12, 20, 22, mi))
    assert sum("22:00" in m["text"] for m in tg.to(STUDENT)) == 1


def test_green_flow_no_student_push(tmp_path):
    st, tg = setup(tmp_path)
    tick.tick(st, tg, t(2026, 12, 20, 20, 31))
    for q, v in [("h", "none"), ("v", "closed"), ("p", "no")]:       # no fuel -> no 'burns' question
        bot.handle_update(st, tg, cb(f"a:m1:2026-12-20:{q}:{v}"), t(2026, 12, 20, 20, 40))
    assert st.get("checkins", "m1#2026-12-20")["risk"]["level"] == "GREEN"
    assert tg.to(STUDENT) == []


def test_unwell_alerts_student_immediately(tmp_path):
    st, tg = setup(tmp_path)
    tick.tick(st, tg, t(2026, 12, 20, 20, 31))
    answer_red(st, tg, t(2026, 12, 20, 20, 40))
    bot.handle_update(st, tg, cb("x:m1:2026-12-20:unwell"), t(2026, 12, 20, 21, 0))
    assert st.get("checkins", "m1#2026-12-20")["unwell"] is True
    assert any("🆘" in m["text"] for m in tg.to(STUDENT))
    tick.tick(st, tg, t(2026, 12, 21, 9, 45))          # emergency stays; no extra morning spam
    assert st.get("checkins", "m1#2026-12-20")["morning"] is None


def test_stale_and_foreign_buttons_ignored(tmp_path):
    st, tg = setup(tmp_path)
    tick.tick(st, tg, t(2026, 12, 20, 20, 31))
    bot.handle_update(st, tg, cb("a:m1:2026-12-20:h:coal", chat=999), t(2026, 12, 20, 20, 32))   # wrong chat
    bot.handle_update(st, tg, cb("a:m1:2026-12-20:h:wood"), t(2026, 12, 20, 20, 32))              # invalid value
    bot.handle_update(st, tg, cb("a:m1:2026-12-19:h:coal"), t(2026, 12, 20, 20, 32))              # other night
    assert st.get("checkins", "m1#2026-12-20")["answers"] == {}


def test_linking(tmp_path):
    st, tg = setup(tmp_path)
    st.put("members", "m2", {"id": "m2", "owner_id": "u1", "name": "दादी", "relation": "दादी", "city": "x", "lat": None,
                             "lon": None, "phone": "", "lang": "hi", "checkin_time": "20:30", "chat_id": None, "status": "PENDING"})
    bot.handle_update(st, tg, {"message": {"chat": {"id": 333}, "text": "/start inv_m2"}})
    assert "दादी" in tg.to(333)[0]["text"]
    bot.handle_update(st, tg, cb("join:m2", chat=333))
    assert st.get("members", "m2")["status"] == "LINKED"
    assert any("जुड़ गए" in m["text"] for m in tg.to(STUDENT))
