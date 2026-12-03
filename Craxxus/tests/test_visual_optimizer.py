from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_optimizer_plan_is_non_mutating(tmp_path, monkeypatch):
    import tools.image_studio as st
    monkeypatch.setattr(st, 'ROOT', tmp_path)
    from tools.visual_optimizer import visual_optimize_plan
    assert st.image_project_create('opt_plan', 200, 120, '#ffffff')['ok']
    st.image_layer_add('opt_plan', 'text', {'name':'tiny','x':10,'y':10,'width':100,'height':30,'text':'Hi','size':8})
    before = st.image_project_open('opt_plan')['project_data']
    r = visual_optimize_plan('opt_plan')
    after = st.image_project_open('opt_plan')['project_data']
    assert r['ok'] and r['candidate_count'] >= 1 and before == after


def test_optimizer_accepts_safe_improvement(tmp_path, monkeypatch):
    import tools.image_studio as st
    monkeypatch.setattr(st, 'ROOT', tmp_path)
    from tools.visual_optimizer import visual_optimize, visual_quality_score
    assert st.image_project_create('opt_run', 200, 120, '#ffffff')['ok']
    st.image_layer_add('opt_run', 'text', {'name':'tiny','x':10,'y':10,'width':100,'height':30,'text':'Hi','size':8})
    initial = visual_quality_score('opt_run')['score']
    r = visual_optimize('opt_run', max_iterations=1, min_improvement=0.1, label='testloop')
    assert r['ok'] and r['final_score'] >= initial


def test_optimizer_never_mutates_locked_layers(tmp_path, monkeypatch):
    import tools.image_studio as st
    monkeypatch.setattr(st, 'ROOT', tmp_path)
    from tools.visual_optimizer import visual_optimize_plan
    assert st.image_project_create('opt_lock', 200, 120, '#ffffff')['ok']
    st.image_layer_add('opt_lock', 'text', {'name':'tiny','x':10,'y':10,'width':100,'height':30,'text':'Hi','size':8,'locked':True})
    r = visual_optimize_plan('opt_lock')
    assert r['ok'] and r['candidate_count'] == 0
