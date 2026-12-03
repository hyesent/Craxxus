from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_all_modes_have_workflow_labels():
    text = Path(__file__).resolve().parents[1].joinpath("agent.py").read_text()
    for label in ("Understanding the request", "Checking relevant memory", "Looking at the project context", "Working through the task", "Verifying the result", "Preparing the response"):
        assert label in text


def test_progress_protocol_exists():
    text = Path(__file__).resolve().parents[1].joinpath("agent.py").read_text()
    for marker in ('"type": "work_start"', '"type": "progress"', '"type": "work_end"'):
        assert marker in text
    assert "chain-of-thought" in text


def test_ui_renders_progress_protocol():
    text = Path(__file__).resolve().parents[1].joinpath("ui", "app.js").read_text()
    assert 'case "work_start"' in text
    assert 'case "progress"' in text
    assert 'case "work_end"' in text


def test_image_studio_has_research_and_blueprint_phases():
    text = Path(__file__).resolve().parents[1].joinpath("agent.py").read_text()
    assert "Researching references and assets" in text
    assert "Building the design blueprint" in text
    assert "Critiquing and verifying the artifact" in text
