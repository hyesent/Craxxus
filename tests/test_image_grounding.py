from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_grounding_packet_records_source_and_observed_image_facts(tmp_path):
    from PIL import Image
    from tools.image_grounding import image_grounding_packet
    p = tmp_path / 'grounded.png'
    Image.new('RGB', (64, 32), (10, 20, 30)).save(p)
    r = image_grounding_packet(str(p), source_kind='user_provided')
    assert r['ok']
    assert r['source']['kind'] == 'user_provided'
    assert len(r['source']['sha256']) == 64
    assert r['facts']['width'] == 64 and r['facts']['height'] == 32


def test_claim_gate_blocks_unsupported_facts_and_labels_inference():
    from tools.image_grounding import grounding_claim_gate
    evidence = {'facts': {'width': 64, 'height': 32, 'format': 'PNG'}}
    blocked = grounding_claim_gate(['PNG', 'the image contains a person'], evidence)
    assert blocked['grounded'] is False
    assert blocked['claims'][0]['status'] == 'supported'
    assert blocked['claims'][1]['status'] == 'unsupported'
    inferred = grounding_claim_gate(['the image contains a person'], evidence, allow_inference=True)
    assert inferred['claims'][0]['status'] == 'inferred'


def test_conflicting_evidence_is_not_silently_resolved():
    from tools.image_grounding import evidence_conflict_check
    r = evidence_conflict_check([
        {'facts': {'width': 120}},
        {'facts': {'width': 240}},
    ])
    assert r['ok'] and r['has_conflicts']
    assert r['conflicts'][0]['field'] == 'width'


def test_final_grounding_audit_separates_creative_choices():
    from tools.image_grounding import grounding_audit
    r = grounding_audit(
        request='make a luxury poster',
        evidence={'facts': {'format': 'PNG'}},
        proposed_facts=['PNG', 'the subject is a celebrity'],
        proposed_design_choices=['use high contrast serif typography'],
    )
    assert r['ok']
    assert r['safe_to_state_facts'] is False
    assert r['audit']['claims'][1]['status'] == 'unsupported'
    assert r['design_choices'][0]['label'] == 'creative_decision'
