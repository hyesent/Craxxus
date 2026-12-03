from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _project(st, name="multi"):
    assert st.image_project_create(name, 400, 300, '#ffffff')['ok']
    st.image_layer_add(name, 'text', {'name':'headline','role':'headline','x':20,'y':20,'width':300,'height':50,'text':'HELLO','size':36})
    st.image_layer_add(name, 'text', {'name':'logo','role':'brand','x':300,'y':240,'width':70,'height':30,'text':'BRAND','size':14})
    return name


def test_objectives_are_separate(tmp_path, monkeypatch):
    import tools.image_studio as st
    monkeypatch.setattr(st, 'ROOT', tmp_path)
    from tools.visual_multiobjective import visual_objective_score
    r=visual_objective_score(_project(st), target_format='instagram_post')
    assert r['ok']
    assert set(['hierarchy','readability','composition','pixel_quality','brand_preservation','message_preservation','target_format_fitness']) <= set(r['objectives'])


def test_acceptance_gate_protects_brand_and_message(tmp_path, monkeypatch):
    import tools.image_studio as st
    monkeypatch.setattr(st, 'ROOT', tmp_path)
    from tools.visual_multiobjective import visual_acceptance_gate
    base={'ok':True,'objectives':{'hierarchy':70,'readability':70,'composition':70,'pixel_quality':70,'brand_preservation':100,'message_preservation':100,'target_format_fitness':70}}
    cand={'ok':True,'objectives':{'hierarchy':90,'readability':90,'composition':70,'pixel_quality':70,'brand_preservation':80,'message_preservation':100,'target_format_fitness':70}}
    r=visual_acceptance_gate('x',base,cand,1)
    assert r['ok'] and not r['accepted'] and 'brand_preservation' in r['protected_regressions']


def test_stop_decision_converges(tmp_path, monkeypatch):
    from tools.visual_multiobjective import visual_stop_decision
    r=visual_stop_decision([{'accepted':False,'meaningful_gain':False},{'accepted':False,'meaningful_gain':False}],2)
    assert r['ok'] and r['stop']


def test_manifest_preserves_message_fingerprint(tmp_path, monkeypatch):
    import tools.image_studio as st
    monkeypatch.setattr(st, 'ROOT', tmp_path)
    from tools.visual_multiobjective import visual_design_manifest
    name=_project(st)
    r=visual_design_manifest(name)
    assert r['ok'] and any(x[1]=='HELLO' for x in r['text_fingerprint'])


def test_multiobjective_optimizer_does_not_touch_locked_brand(tmp_path, monkeypatch):
    import tools.image_studio as st
    monkeypatch.setattr(st, 'ROOT', tmp_path)
    from tools.visual_multiobjective import visual_optimize_multiobjective
    name='multi_lock'; assert st.image_project_create(name,400,300,'#fff')['ok']
    st.image_layer_add(name,'text',{'name':'headline','x':-10,'y':20,'width':200,'height':40,'text':'HELLO','size':36})
    st.image_layer_add(name,'text',{'name':'logo','role':'brand','x':300,'y':250,'width':80,'height':30,'text':'BRAND','size':14,'locked':True})
    before=st.image_project_open(name)['project_data']['pages'][0]['layers'][1]
    r=visual_optimize_multiobjective(name,max_iterations=1,min_gain=0.1)
    after=st.image_project_open(name)['project_data']['pages'][0]['layers'][1]
    assert r['ok'] and before==after
