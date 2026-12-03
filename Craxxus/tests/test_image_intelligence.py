from pathlib import Path
import sys, json
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_image_intelligence_tools_registered():
    from registry import Registry
    r=Registry()
    for name in ("image_search","image_asset_fetch","image_design_blueprint","visual_piece_create","image_project_critique","image_project_revision"):
        assert r.has(name), name


def test_blueprint_and_piece(tmp_path, monkeypatch):
    import tools.image_intelligence as ii
    monkeypatch.setattr(ii, "PIECES", tmp_path)
    b=ii.image_design_blueprint("poster", "luxury", "event", 1080, 1350, "NIGHT", "Details")
    assert b["ok"] and b["blueprint"]["composition"]["grid"] == "12-column"
    p=ii.visual_piece_create("badge", "test_badge", 128, 128, "#fff", "#111", 2, "A")
    assert p["ok"] and Path(p["path"]).exists() and "<svg" in p["svg"]


def test_targeted_revision_preserves_other_layers(tmp_path, monkeypatch):
    import tools.image_studio as st
    import tools.image_intelligence as ii
    monkeypatch.setattr(st, "ROOT", tmp_path)
    p=st.image_project_create("revision_test", 800, 600)
    assert p["ok"]
    st.image_layer_add("revision_test", "text", {"name":"Headline","text":"Old","x":10,"y":10,"width":300,"height":80})
    st.image_layer_add("revision_test", "shape", {"name":"Background","x":0,"y":0,"width":800,"height":600})
    r=ii.image_project_revision("revision_test", "Headline", {"text":"New","x":50})
    assert r["ok"]
    d=st.image_project_open("revision_test")["project_data"]
    assert d["pages"][0]["layers"][0]["text"] == "New"
    assert d["pages"][0]["layers"][1]["name"] == "Background"


def test_critique_flags_out_of_bounds(tmp_path, monkeypatch):
    import tools.image_studio as st
    import tools.image_intelligence as ii
    monkeypatch.setattr(st, "ROOT", tmp_path)
    assert st.image_project_create("critique_test", 100, 100)["ok"]
    st.image_layer_add("critique_test", "text", {"name":"Headline","text":"Hi","x":90,"y":90,"width":50,"height":20})
    r=ii.image_project_critique("critique_test")
    assert r["ok"] and any(x["type"]=="out_of_bounds" for x in r["issues"])


def test_piece_can_render_png_when_renderer_available(tmp_path, monkeypatch):
    import tools.image_intelligence as ii
    monkeypatch.setattr(ii, "PIECES", tmp_path)
    p=ii.visual_piece_create("spark", "spark_test", 64, 64)
    assert p["ok"]
    if p.get("png_path"):
        assert Path(p["png_path"]).exists()
