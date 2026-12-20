import pytest

pytest.importorskip("moto")
from moto import mock_aws  # noqa: E402


def _env(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "x")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")
    monkeypatch.delenv("AWS_ENDPOINT_URL", raising=False)


def test_dynamo_roundtrip(monkeypatch):
    _env(monkeypatch)
    with mock_aws():
        from app.store import DynamoStore
        s = DynamoStore()
        s.put("members", "a", {"name": "माँ"})
        assert s.get("members", "a") == {"name": "माँ"}
        assert len(s.all("members")) == 1
        s.delete("members", "a")
        assert s.get("members", "a") is None


def test_sns_alert(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setenv("SNS_ENABLED", "true")
    with mock_aws():
        from app.store import publish_alert
        assert publish_alert("subject", "message") is True
