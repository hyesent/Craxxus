from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MANIFEST_PATH = ROOT / "CAPABILITY_MANIFEST.md"
from registry import Registry
from router import configure_available_tools, route


def test_capability_manifest_exists_and_loads():
    text = MANIFEST_PATH.read_text(encoding="utf-8")
    assert MANIFEST_PATH.exists()
    assert len(text) > 5000
    assert "Software project / Coding Workspace capability" in text
    assert "Build-test-repair workflow" in text


def test_manifest_mentions_real_project_workflow():
    text = MANIFEST_PATH.read_text(encoding="utf-8").lower()
    for phrase in (
        "inspect the project folder/tree",
        "create a concrete project plan",
        "run syntax checks/builds/tests",
        "repair the implementation",
        "package the finished folder/zip",
    ):
        assert phrase in text


def test_project_requests_route_to_project_capability():
    configure_available_tools(Registry().names())
    for request in (
        "I want to build a little e-commerce website are you up to the task",
        "I'm building an app and need a copy function",
        "Build a payment landing page with a product showcase and other pages",
    ):
        result = route(request)
        assert "code_project" in result["groups"]
        assert "project_tree" in result["tools"]


def test_simple_operation_does_not_open_full_project_workflow():
    configure_available_tools(Registry().names())
    result = route("just resize this image")
    assert result["groups"] == {"media"}
    assert result["tools"] == ["image_resize"]
