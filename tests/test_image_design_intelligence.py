from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_visual_analyze(tmp_path):
    from PIL import Image
    from tools.image_design_intelligence import image_visual_analyze
    p=tmp_path/'a.png'; Image.new('RGB',(120,80),(20,40,80)).save(p)
    r=image_visual_analyze(str(p)); assert r['ok'] and r['width']==120 and r['orientation']=='landscape' and r['palette']


def test_design_grammar_and_typography():
    from tools.image_design_intelligence import design_grammar, typography_analyze
    g=design_grammar('poster', 'event', 'young adults', 'luxury')
    assert g['ok'] and g['grammar']['content_priority'][0]=='headline'
    t=typography_analyze('A very long headline that should probably be shorter', role='headline', size=20)
    assert t['ok'] and t['typography']['issues']


def test_revision_parser():
    from tools.image_design_intelligence import parse_design_revision
    r=parse_design_revision('make the headline bigger and move it down')
    assert r['ok'] and r['target']=='headline' and r['updates']['_intent']=='increase_size' and r['updates']['_intent_position']=='move'


def test_design_map_and_qa(tmp_path, monkeypatch):
    import tools.image_studio as st
    from tools.image_design_intelligence import image_project_design_map, image_project_qa
    monkeypatch.setattr(st,'ROOT',tmp_path)
    assert st.image_project_create('qa',400,300)['ok']
    st.image_layer_add('qa','text',{'name':'Headline','role':'headline','text':'Hello','x':20,'y':20,'width':200,'height':50})
    dm=image_project_design_map('qa'); assert dm['ok'] and dm['design_map']['layer_count']==1
    q=image_project_qa('qa'); assert q['ok'] and 'suggested_fixes' in q
