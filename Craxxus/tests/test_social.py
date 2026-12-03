import json
from pathlib import Path
import tools.social as social


def test_campaign_link_lifecycle(tmp_path, monkeypatch):
    monkeypatch.setattr(social, "CAMPAIGNS_FILE", tmp_path / "campaigns.json")
    monkeypatch.setattr(social, "EVENTS_FILE", tmp_path / "events.jsonl")
    created = social.social_campaign_link_create("https://example.com", label="test", base_url="https://craxxus.example")
    assert created["ok"]
    assert created["url"].startswith("https://craxxus.example/track/")
    token = created["token"]
    listed = social.social_campaign_link_list()
    assert listed["count"] == 1
    assert listed["campaigns"][0]["token"] == token
    disabled = social.social_campaign_link_disable(token)
    assert disabled["ok"] and disabled["enabled"] is False
    assert social.social_campaign_link_list()["count"] == 0


def test_ip_intel_private():
    result = social.social_ip_intel("127.0.0.1")
    assert result["ok"]
    assert result["loopback"] is True
    assert result["global"] is False


def test_social_signals_are_evidence_not_verdict():
    result = social.social_scam_signals("contact me on Telegram about guaranteed crypto returns")
    assert result["ok"]
    assert result["assessment"] == "signals_present"
    assert "note" in result
