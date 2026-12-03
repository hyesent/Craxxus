"""Regression tests for narrow, intent-first tool routing."""
from registry import Registry
import router

REG = Registry()
router.configure_available_tools(REG.names())

CASES = [
    ("git status", ["git_status"]),
    ("create a new git branch called feature/test", ["git_branch_create"]),
    ("what branches exist", ["git_branch"]),
    ("who edited this line", ["git_blame"]),
    ("compare the changes in these files", ["diff"]),
    ("read this PDF and summarize it", ["pdf_extract"]),
    ("merge these PDFs", ["pdf_merge"]),
    ("list what is inside archive.zip", ["zip_list"]),
    ("unzip archive.zip", ["zip_extract"]),
    ("resize this image to 800 wide", ["image_resize"]),
    ("crop this image", ["image_crop"]),
    ("what does this image say", ["ocr_image"]),
    ("find all cars in this image", ["detect_objects"]),
    ("take a screenshot", ["screenshot"]),
    ("search the web for the latest Python version", ["web_search"]),
    ("open this URL https://example.com", ["web_fetch"]),
    ("crawl this website", ["web_crawl"]),
    ("make a simple red circle SVG", ["svg_create"]),
    ("create a complex AI architecture SVG with gradients, filters, nested groups and a 1800x1000 canvas", ["python_run"]),
    ("generate an infographic showing an AI architecture", ["python_run"]),
    ("calculate 12345 * 6789", ["python_eval"]),
    ("write a Python function that parses JSON", ["delegate_code"]),
    ("run this Python script", ["run_script"]),
    ("install requests", ["pip_install"]),
    ("list my timers", ["timer_list"]),
    ("remind me in 10 minutes", ["timer_add"]),
    ("add a calendar meeting", ["calendar_add"]),
    ("what do you remember about backups", ["index_search"]),
    ("remember that my favorite color is blue", ["fact_add"]),
    ("list my saved macros", ["list_macros"]),
    ("run my backup macro", ["get_macro"]),
    ("list docker containers", ["docker_ps"]),
    ("show docker logs", ["docker_logs"]),
    ("reverse search this image", ["reverse_image_search"]),
    ("check this profile for scam signals", ["social_scam_signals"]),
    ("generate a tracking link to https://example.com", ["social_campaign_link_create"]),
    ("show me the clicks on my campaign link", ["social_campaign_events"]),
    ("look up the IP 8.8.8.8", ["social_ip_intel"]),
    ("build a social evidence report from these profiles", ["social_evidence_report"]),
    ("what is using port 8000", ["process_find_port"]),
    ("what are my CPU and RAM usage", ["system_stats"]),
    ("list startup programs", ["startup_list"]),
    ("git push origin main", ["git_push"]),
    ("git pull", ["git_pull"]),
]


def test_narrow_routes():
    failures = []
    for message, expected in CASES:
        result = router.route(message)
        got = result["tools"]
        if got != expected:
            failures.append((message, expected, got, sorted(result["groups"])))
    assert not failures, "\n".join(map(str, failures))


def test_smart_routing_disabled_never_exposes_all_tools(monkeypatch):
    monkeypatch.setattr(router, "SMART_ROUTING", False, raising=False)
    # The implementation reads config at call time, so patch config too.
    import config
    monkeypatch.setattr(config, "SMART_ROUTING", False)
    result = router.route("hello there")
    assert result["mode"] == "chat"
    assert result["tools"] == []
    monkeypatch.setattr(config, "SMART_ROUTING", True)
