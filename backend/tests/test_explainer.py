import json

from app import explainer


def _good(*a, **k):
    return json.dumps({"summary": "माँ के कमरे में बंद कमरे में अंगीठी जलेगी।", "call_script": "माँ, अंगीठी बाहर रख दीजिए।"}, ensure_ascii=False)


def test_provider_none_uses_template(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "none")
    r = explainer.explain("hi", "माँ", "माँ", "RED", "कारण")
    assert r["live_ai"] is False and r["call_script"]


def test_live_ai_accepted(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    monkeypatch.setattr(explainer, "_run_agent", _good)
    r = explainer.explain("hi", "माँ", "माँ", "RED", "कारण")
    assert r["live_ai"] is True and "अंगीठी" in r["call_script"]


def test_markdown_fenced_json_is_ok(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    monkeypatch.setattr(explainer, "_run_agent", lambda *a, **k: "```json\n" + _good() + "\n```")
    assert explainer.explain("hi", "x", "y", "RED", "z")["live_ai"] is True


def test_bad_output_falls_back(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    for bad in ["not json", json.dumps({"summary": "x" * 500, "call_script": "ok"}), json.dumps({"summary": "ok"})]:
        monkeypatch.setattr(explainer, "_run_agent", lambda *a, _b=bad, **k: _b)
        assert explainer.explain("hi", "x", "y", "RED", "z")["live_ai"] is False


def test_exception_falls_back(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")

    def boom(*a, **k):
        raise RuntimeError("no credentials")
    monkeypatch.setattr(explainer, "_run_agent", boom)
    assert explainer.explain("hi", "x", "y", "RED", "z")["live_ai"] is False


def test_agent_never_changes_level(monkeypatch):
    # the explainer has no way to return a level: its output only has summary / call_script / live_ai
    monkeypatch.setenv("MODEL_PROVIDER", "bedrock")
    monkeypatch.setattr(explainer, "_run_agent", lambda *a, **k: json.dumps({"summary": "a", "call_script": "b", "level": "GREEN"}))
    r = explainer.explain("hi", "x", "y", "RED", "z")
    assert set(r) == {"summary", "call_script", "live_ai"}
