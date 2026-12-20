"""Tiny Telegram Bot API client (raw HTTP) + a fake for tests / no-token dev mode."""
import httpx


def _markup(buttons):
    if not buttons:
        return None
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]}


class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}"

    def _call(self, method, **params):
        r = httpx.post(f"{self.base}/{method}", json=params, timeout=40)
        data = r.json()
        if not data.get("ok"):
            print("telegram error:", method, data)
        return data.get("result")

    def me(self):
        return self._call("getMe")

    def delete_webhook(self):
        return self._call("deleteWebhook")

    def send(self, chat_id, text, buttons=None):
        p = {"chat_id": chat_id, "text": text}
        m = _markup(buttons)
        if m:
            p["reply_markup"] = m
        return self._call("sendMessage", **p)

    def edit(self, chat_id, message_id, text, buttons=None):
        p = {"chat_id": chat_id, "message_id": message_id, "text": text}
        m = _markup(buttons)
        if m:
            p["reply_markup"] = m
        return self._call("editMessageText", **p)

    def answer(self, callback_id):
        return self._call("answerCallbackQuery", callback_query_id=callback_id)

    def updates(self, offset):
        return self._call("getUpdates", offset=offset, timeout=25) or []


class FakeTelegram:
    """Records messages instead of sending them."""

    def __init__(self, echo=False):
        self.sent = []
        self.echo = echo
        self._n = 100

    def _rec(self, kind, chat_id, text, buttons):
        self._n += 1
        self.sent.append({"kind": kind, "chat_id": chat_id, "text": text, "buttons": buttons})
        if self.echo:
            print(f"[FAKE TELEGRAM -> {chat_id}] {text[:80]!r}")
        return {"message_id": self._n}

    def me(self):
        return {"username": "FakeBot"}

    def delete_webhook(self):
        return True

    def send(self, chat_id, text, buttons=None):
        return self._rec("send", chat_id, text, buttons)

    def edit(self, chat_id, message_id, text, buttons=None):
        return self._rec("edit", chat_id, text, buttons)

    def answer(self, callback_id):
        return True

    def to(self, chat_id):
        return [m for m in self.sent if m["chat_id"] == chat_id]
