from pending_actions import put, get, clear, is_confirmation


def test_pending_action_roundtrip(tmp_path, monkeypatch):
    import pending_actions
    monkeypatch.setattr(pending_actions, "PENDING_DIR", tmp_path)
    action = put("chat1", "fs_delete", {"path": "/tmp/x"}, "destructive", "destructive")
    loaded = get("chat1")
    assert loaded["id"] == action["id"]
    assert loaded["tool"] == "fs_delete"
    clear("chat1")
    assert get("chat1") is None


def test_confirmation_is_strict():
    assert is_confirmation("confirm")
    assert is_confirmation("YES")
    assert not is_confirmation("yes please delete everything")
