from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_pixel_inspect_and_defects(tmp_path):
    from PIL import Image
    from tools.pixel_visual_intelligence import pixel_inspect, pixel_defect_report
    p=tmp_path/'a.png'
    Image.new('RGB',(120,80),(255,255,255)).save(p)
    r=pixel_inspect(str(p)); assert r['ok'] and r['size']['width']==120 and r['pixels']['contrast_std']==0
    d=pixel_defect_report(str(p)); assert d['ok'] and any(x['type']=='highlight_clipping' for x in d['findings'])


def test_pixel_compare(tmp_path):
    from PIL import Image
    from tools.pixel_visual_intelligence import pixel_compare
    a=tmp_path/'a.png'; b=tmp_path/'b.png'
    Image.new('RGB',(64,64),(0,0,0)).save(a)
    Image.new('RGB',(64,64),(255,255,255)).save(b)
    r=pixel_compare(str(a),str(b)); assert r['ok'] and r['changed_share']==1.0 and r['strong_change_share']==1.0


def test_render_pixel_qa_is_grounded(tmp_path, monkeypatch):
    import tools.image_studio as st
    from tools.pixel_visual_intelligence import render_pixel_qa
    monkeypatch.setattr(st,'ROOT',tmp_path)
    # image_studio checkpoint uses FILES_DIR for output; use a valid project state.
    assert st.image_project_create('pixqa_unique',100,80,background='#ffffff')['ok']
    r=render_pixel_qa('pixqa_unique',label='test')
    assert r['ok'] and r['pixel_report']['evidence_scope'].startswith('pixel measurements only')
