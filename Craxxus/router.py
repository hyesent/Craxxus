"""
Two-pass router.

Pass 1 (this module): decide which tool groups the responder needs.
Pass 2 (agent.py):    run with only those tools loaded.

Design:
- Heuristic first. If it's confident, skip the LLM entirely.
- If unsure, DEFAULT TO CHAT, not "all". Loading tools is the expensive,
  error-prone choice — only do it on a clear signal.
- The LLM is asked to CONFIRM or CORRECT the heuristic guess, not to
  pick from scratch. Smaller decision surface = fewer mistakes.
- "all" only fires when the heuristic found *something* and the LLM
  also found *something* but they disagree. Uncertainty = chat.
"""

import json
import re
import time
from pathlib import Path

from config import (
    ROOT, ROUTER_HISTORY_TURNS, ROUTER_LOG, ROUTER_HEURISTIC_FIRST, AGENT_MODEL,
)
from llm import chat_stream
from prompts import ROUTER_PROMPT


# ============================================================
# group → tool names
# ============================================================

GROUP_TOOLS: dict[str, list[str]] = {
    "files":    ["fs_read", "fs_write", "fs_list", "fs_move", "fs_delete"],
    "search":   ["find", "grep", "diff"],
    "shell":    ["shell"],
    "web":      ["web_search", "web_fetch", "web_crawl", "http_request"],
    "weather":  ["weather"],
    "svg":      ["svg_create", "svg_render", "svg_preview"],
    "python":   ["python_eval", "python_run"],
    "data":     ["json_query", "sqlite_query", "sqlite_tables", "csv_query"],
    "docs":     ["pdf_extract", "docx_extract", "xlsx_extract", "csv_summary",
                 "zip_create", "zip_extract", "zip_list", "tar_create", "tar_extract", "tar_list",
                 "pdf_from_text", "pdf_from_markdown", "pdf_merge",
                 "pdf_extract_pages", "markdown_to_html"],
    "media":    ["image_info", "image_resize", "image_crop", "image_rotate",
                 "image_add_text", "tts_speak"],
    "image_workspace": ["image_canvas", "image_compose", "image_compose_from_json", "image_convert", "image_validate", "image_compare", "image_project_create", "image_project_open", "image_project_list", "image_layer_add", "image_layer_update", "image_layer_delete", "image_layer_reorder", "image_layer_duplicate", "image_layer_group", "image_layout_arrange", "image_text_style", "image_effect_apply", "image_template_create", "image_checkpoint", "image_export_project", "image_search", "image_asset_fetch", "image_design_blueprint", "visual_piece_create", "image_project_critique", "image_project_revision", "image_visual_analyze", "design_grammar", "typography_analyze", "image_project_design_map", "image_project_qa", "parse_design_revision", "pixel_inspect", "pixel_defect_report", "pixel_compare", "render_pixel_qa", "visual_quality_score", "visual_optimize_plan", "visual_optimize", "optimizer_manifest", "visual_objective_score", "visual_acceptance_gate", "visual_stop_decision", "visual_optimize_multiobjective", "visual_design_manifest", "image_grounding_packet", "provenance_record", "grounding_claim_gate", "grounding_audit", "evidence_conflict_check"],
    "memory":   ["index_add", "index_search", "index_rebuild", "index_stats"],
    "ocr":      ["ocr_image"],
    "vision":   ["detect_objects"],
    "images":   ["screenshot", "screenshot_region"],
    "system":   ["clipboard_read", "clipboard_write", "notify", "system_stats",
                 "window_list", "window_focus", "gui_click", "gui_type",
                 "process_list", "process_kill", "process_find_port",
                 "net_info", "service_list", "service_control",
                 "env_get", "env_set", "startup_list", "disk_usage"],
    "git":      ["git_status", "git_log", "git_diff", "git_commit",
                 "git_add", "git_branch_create", "git_branch_delete", "git_checkout",
                 "git_fetch", "git_show", "git_stash_list", "git_stash_pop",
                 "git_branch", "git_merge", "git_push", "git_pull",
                 "git_clone", "git_stash", "git_reset", "git_reflog",
                 "git_blame", "git_remote"],
    "github":   ["github_auth_status", "github_auth_login", "github_auth_logout",
                 "github_repo_list", "github_repo_create", "github_pr_create", "github_issue_create"],
    "vscode":   ["vscode_status", "vscode_open", "vscode_open_file", "vscode_extensions"],
    "docker":   ["docker_ps", "docker_images", "docker_start", "docker_stop",
                 "docker_logs"],
    "build":    ["run_script", "pip_install", "pip_list", "pip_freeze",
                 "serve_folder", "serve_stop", "serve_list"],
    "schedule": ["timer_add", "timer_list", "timer_cancel",
                 "watch_add", "watch_list", "watch_remove",
                 "calendar_add", "calendar_list"],
    "code":     ["delegate_code"],
    "code_project": ["project_tree", "project_search", "project_dependencies", "code_check", "project_test", "backup_file", "apply_patch", "rollback_file", "code_review"],
    "code_quality": ["code_format", "code_lint", "explain_code", "generate_tests", "analyze_errors", "apply_multi_patch", "audit_code"],
    "social":   ["reverse_image_search", "social_extract", "social_crossref",
                 "social_filename_trace", "social_scam_signals", "social_campaign_link_create",
                 "social_campaign_link_list", "social_campaign_link_disable", "social_campaign_events",
                 "social_ip_intel", "social_profile_bundle", "social_evidence_report"],
    "facts":    ["fact_add", "fact_list", "fact_get", "fact_delete",
                 "fact_delete_category"],
    "macros":   ["save_macro", "list_macros", "get_macro", "delete_macro"],
    "planning": ["make_plan"],
}

try:
    from router_groups import get_extra_groups
    GROUP_TOOLS.update(get_extra_groups())
except Exception:
    pass


def configure_available_tools(tool_names) -> None:
    """Drop stale tool names from routing groups so the router matches the registry."""
    available = set(tool_names)
    for group, names in GROUP_TOOLS.items():
        GROUP_TOOLS[group] = [name for name in names if name in available]


ALL_GROUPS: set[str] = set(GROUP_TOOLS.keys())
PLANNING_TOOL = "make_plan"



# Tool-level routing: groups are only the first filter. The model should see
# the smallest useful set of concrete tools for the request.
_TOOL_HINTS: dict[str, tuple[str, ...]] = {
    "fs_read": ("read file", "open file", "contents of", "read the"),
    "fs_write": ("write file", "create file", "save to", "put this in", "overwrite"),
    "fs_list": ("list files", "show files", "directory listing", "what files"),
    "fs_move": ("move file", "rename file", "rename folder"),
    "fs_delete": ("delete file", "remove file", "delete folder"),
    "find": ("find files", "files named", "glob", "find all"),
    "grep": ("search contents", "which files mention", "grep", "text inside files"),
    "diff": ("compare files", "compare changes", "compare the changes", "show the diff", "what changed"),
    "web_search": ("search web", "google", "look up", "find online", "latest"),
    "web_fetch": ("fetch url", "open url", "open this url", "read website", "specific url"),
    "web_crawl": ("crawl", "crawl website", "site map", "all pages"),
    "http_request": ("http request", "post request", "api request", "headers", "request body"),
    "svg_create": ("simple svg", "svg logo", "svg icon", "svg badge", "simple diagram"),
    "svg_render": ("render svg", "png from svg", "show svg as image"),
    "svg_preview": ("preview svg", "open svg"),
    "python_eval": ("calculate", "compute", "quick python", "check with python", "math"),
    "python_run": ("generate", "create artifact", "create file", "programmatically", "chart", "plot", "svg", "infographic", "dashboard", "visualization"),
    "json_query": ("json", "query json", "extract json"),
    "sqlite_query": ("sqlite query", "database query", "select from database"),
    "sqlite_tables": ("sqlite tables", "database tables", "list tables"),
    "csv_query": ("query csv", "filter csv", "sort csv", "csv rows"),
    "csv_summary": ("summarize csv", "csv summary", "csv overview"),
    "pdf_extract": ("read pdf", "read this pdf", "extract pdf", "pdf text", "summarize pdf", "summarize this pdf"),
    "pdf_extract_pages": ("extract pdf pages", "pages from pdf"),
    "pdf_from_text": ("create pdf from text", "make pdf from text"),
    "pdf_from_markdown": ("markdown to pdf", "create pdf from markdown"),
    "pdf_merge": ("merge pdf", "combine pdf"),
    "docx_extract": ("word document", "docx", "read word"),
    "xlsx_extract": ("excel", "xlsx", "spreadsheet rows"),
    "markdown_to_html": ("markdown to html", "convert markdown to html"),
    "zip_create": ("create zip", "zip files", "compress into zip"),
    "zip_extract": ("extract zip", "unzip"),
    "zip_list": ("list zip", "zip contents"),
    "tar_create": ("create tar", "tar archive"),
    "tar_extract": ("extract tar", "untar"),
    "tar_list": ("list tar", "tar contents"),
    "image_info": ("image dimensions", "image metadata", "exif", "image format"),
    "image_resize": ("resize image", "change image size"),
    "image_crop": ("crop image", "crop photo"),
    "image_rotate": ("rotate image", "turn image"),
    "image_add_text": ("add text to image", "text on image"),
    "image_canvas": ("create image canvas", "create canvas", "blank canvas", "image background"),
    "image_compose": ("compose image", "compose images", "combine images", "place image", "layer image", "design graphic", "poster", "flyer", "thumbnail", "social graphic"),
    "image_compose_from_json": ("compose from layers", "layer specification", "image layout"),
    "image_convert": ("convert image", "png to jpg", "jpg to png", "webp", "tiff"),
    "image_validate": ("validate image", "check image", "verify image", "image integrity"),
    "image_compare": ("compare images", "image diff", "visual diff", "compare pictures"),
    "image_project_create": ("create image project", "new image project", "new design project"),
    "image_project_open": ("open image project", "load image project"),
    "image_project_list": ("list image projects", "show image projects"),
    "image_layer_add": ("add layer", "create layer", "new layer", "add image layer"),
    "image_layer_update": ("edit layer", "update layer", "change layer"),
    "image_layer_delete": ("delete layer", "remove layer"),
    "image_layer_reorder": ("reorder layer", "move layer", "change layer order", "bring layer forward", "send layer backward"),
    "image_layer_duplicate": ("duplicate layer", "copy layer"),
    "image_layer_group": ("group layers", "make layer group", "group these layers"),
    "image_layout_arrange": ("align layers", "align objects", "distribute layers", "arrange layers", "center layers"),
    "image_text_style": ("typography", "text style", "font style", "letter spacing", "line spacing", "text alignment"),
    "image_effect_apply": ("drop shadow", "apply shadow", "blur layer", "glow layer", "gradient layer", "rounded corners", "blend mode", "visual effect"),
    "image_template_create": ("create template", "use template", "poster template", "flyer template", "social post template", "thumbnail template", "certificate template", "invitation template", "wallpaper template"),
    "image_checkpoint": ("visual checkpoint", "checkpoint image", "render checkpoint", "inspect design"),
    "image_export_project": ("export image project", "export design", "export poster", "export social post", "export project"),
    "image_search": ("image search", "search images", "find visual reference", "find image reference", "search for an image"),
    "image_asset_fetch": ("fetch image asset", "download image asset", "import image from web", "use this image"),
    "image_design_blueprint": ("design blueprint", "visual blueprint", "plan the design", "layout plan", "design plan"),
    "visual_piece_create": ("create visual piece", "create icon", "create badge", "small badge", "create decorative element", "create shape", "create pattern", "draw a small piece"),
    "image_project_critique": ("critique design", "check composition", "visual critique", "design qa", "inspect design quality"),
    "image_project_revision": ("tweak design", "tweak image", "tweak the headline", "tweak headline", "make the headline bigger", "change the headline", "move the logo", "tweak the logo", "change the text style", "targeted image edit"),
    "image_visual_analyze": ("analyze image", "analyze this image", "visual analysis", "analyze the visual", "image composition analysis"),
    "design_grammar": ("design grammar", "design rules", "visual rules", "art direction rules"),
    "typography_analyze": ("analyze typography", "check typography", "font hierarchy", "text hierarchy"),
    "image_project_design_map": ("design map", "map the layers", "show design structure", "understand the layers"),
    "image_project_qa": ("deep design qa", "deep design check", "design quality audit", "visual quality audit"),
    "pixel_inspect": ("pixel inspect", "pixel level", "pixel-level", "actual pixels"),
    "pixel_defect_report": ("pixel defects", "render defects", "pixel audit", "clipping", "visual artifacts"),
    "pixel_compare": ("pixel compare", "image delta", "render compare", "before after pixels"),
    "render_pixel_qa": ("render pixel qa", "render inspect", "render and inspect", "pixel qa"),
    "parse_design_revision": ("parse design tweak", "understand tweak", "interpret design change"),
    "weather": ("weather", "forecast", "temperature outside", "will it rain", "rain today", "weather today"),
    "tts_speak": ("text to speech", "tts", "make audio"),
    "ocr_image": ("ocr", "read text from image", "extract text from image"),
    "detect_objects": ("detect objects", "objects in image", "find cars", "find people"),
    "screenshot": ("screenshot", "capture screen", "screen capture"),
    "screenshot_region": ("screen region", "region screenshot", "crop screen"),
    "clipboard_read": ("clipboard", "read clipboard"),
    "clipboard_write": ("copy to clipboard", "write clipboard", "put on clipboard"),
    "notify": ("notify", "notification", "desktop notification"),
    "system_stats": ("cpu", "ram", "memory usage", "system stats", "computer performance"),
    "process_list": ("processes", "running processes", "top processes"),
    "process_kill": ("kill process", "terminate process"),
    "process_find_port": ("port", "what uses port", "process on port"),
    "net_info": ("network interfaces", "network info", "ip addresses"),
    "service_list": ("services", "list services"),
    "service_control": ("start service", "stop service", "restart service"),
    "env_get": ("environment variable", "env var", "read env"),
    "env_set": ("set environment variable", "set env var"),
    "startup_list": ("startup programs", "startup apps"),
    "disk_usage": ("disk usage", "space used", "storage"),
    "git_status": ("git status", "working tree", "current branch and changes"),
    "git_log": ("git log", "commit history", "recent commits"),
    "git_diff": ("git diff", "changes in git", "unstaged changes"),
    "git_add": ("git add", "stage changes", "staging"),
    "git_commit": ("git commit", "commit changes", "make commit"),
    "git_branch": ("list branches", "git branches", "what branches exist", "show branches"),
    "git_branch_create": ("create branch", "new branch", "create a new git branch", "new git branch"),
    "git_branch_delete": ("delete branch", "remove branch"),
    "git_checkout": ("checkout branch", "switch branch", "switch ref"),
    "git_fetch": ("git fetch", "fetch remotes"),
    "git_show": ("git show", "show commit", "show ref"),
    "git_stash": ("git stash", "stash changes"),
    "git_stash_list": ("stash list", "list stashes"),
    "git_stash_pop": ("stash pop", "restore stash"),
    "git_merge": ("merge branch", "git merge"),
    "git_push": ("git push", "push changes"),
    "git_pull": ("git pull", "pull changes"),
    "git_clone": ("git clone", "clone repository"),
    "git_reset": ("git reset", "reset git"),
    "git_reflog": ("git reflog", "recover git ref"),
    "git_blame": ("git blame", "who edited line", "who edited this line"),
    "git_remote": ("git remote", "list remotes"),
    "github_auth_status": ("github connected", "github login status", "is github connected"),
    "github_auth_login": ("connect github", "login to github", "link github account", "authenticate github"),
    "github_auth_logout": ("disconnect github", "logout github", "unlink github"),
    "github_repo_list": ("my github repos", "list github repositories", "github repositories"),
    "github_repo_create": ("create github repo", "create github repository", "new github repo"),
    "github_pr_create": ("create pull request", "open a pull request", "github pull request"),
    "github_issue_create": ("create github issue", "open github issue"),
    "vscode_status": ("vscode status", "is vscode installed", "check vscode"),
    "vscode_open": ("open in vscode", "open project in vscode", "open folder in vscode", "launch vscode"),
    "vscode_open_file": ("open file in vscode", "open this file in vscode"),
    "vscode_extensions": ("vscode extensions", "installed vscode extensions", "list vscode extensions"),
    "docker_ps": ("docker containers", "list containers", "docker ps"),
    "docker_images": ("docker images", "list docker images"),
    "docker_start": ("start container", "docker start"),
    "docker_stop": ("stop container", "docker stop"),
    "docker_logs": ("container logs", "docker logs"),
    "pip_install": ("pip install", "install python package"),
    "pip_list": ("pip list", "installed packages"),
    "pip_freeze": ("pip freeze", "requirements list"),
    "run_script": ("run script", "run this python script", "execute python script", "run ps1", "run bat", "run shell script"),
    "serve_folder": ("serve folder", "start local server", "static server"),
    "serve_stop": ("stop server", "stop local server"),
    "serve_list": ("running servers", "list servers"),
    "timer_add": ("remind me", "set timer", "reminder"),
    "timer_list": ("list timers", "pending timers", "show timers"),
    "timer_cancel": ("cancel timer", "cancel reminder"),
    "watch_add": ("watch folder", "watch directory", "when a file appears"),
    "watch_list": ("list watches", "folder watches"),
    "watch_remove": ("remove watch", "stop watching folder"),
    "calendar_add": ("calendar event", "add meeting", "calendar appointment"),
    "calendar_list": ("list calendar", "calendar events"),
    "delegate_code": ("write code", "debug code", "refactor code", "implement code", "coding task"),
    "project_tree": ("project structure", "project tree", "inspect project", "inspect folder", "map project"),
    "project_search": ("search project", "search codebase", "search entire project", "search project files", "find in project"),
    "project_dependencies": ("dependencies", "dependency files", "requirements", "package json", "project dependencies"),
    "code_check": ("syntax check", "check code", "compile project", "validate syntax"),
    "project_test": ("run tests", "run test suite", "test project", "test everything", "run all tests"),
    "backup_file": ("backup file", "create code backup"),
    "apply_patch": ("apply patch", "patch file", "edit code", "modify code"),
    "rollback_file": ("rollback file", "restore backup", "undo code change"),
    "code_format": ("format code", "format this code", "format project", "black", "prettier", "ruff format"),
    "code_lint": ("lint code", "lint project", "run linter", "ruff check", "eslint", "flake8"),
    "explain_code": ("explain code", "explain this function", "explain function", "what does this code do", "understand this code"),
    "generate_tests": ("generate tests", "write tests", "create tests", "add test coverage"),
    "analyze_errors": ("analyze errors", "analyze test failures", "analyze logs", "diagnose failure", "why did this fail"),
    "apply_multi_patch": ("apply multiple patches", "patch multiple files", "multi file patch", "edit multiple files"),
    "code_review": ("review code", "code review", "diagnose bug", "analyze code"),
    "audit_code": ("audit code", "review code", "check code"),
    "reverse_image_search": ("reverse image", "reverse search", "where this image appears"),
    "social_extract": ("social profile", "profile bio", "public profile"),
    "social_crossref": ("compare profiles", "cross reference profiles", "profile inconsistencies"),
    "social_filename_trace": ("facebook filename", "profile id from filename"),
    "social_scam_signals": ("scam signals", "scam checklist", "risk signals in profile"),
    "social_campaign_link_create": ("tracking link", "trackable link", "campaign link", "investigation link", "bait link", "decoy link", "generate a link", "generate tracking link", "create a tracking link"),
    "social_campaign_link_list": ("list tracking links", "show campaign links", "show tracking links"),
    "social_campaign_link_disable": ("disable tracking link", "disable campaign link"),
    "social_campaign_events": ("link clicks", "link visits", "tracking events", "who clicked", "campaign clicks", "clicks on my campaign link", "visits on my tracking link"),
    "social_ip_intel": ("ip intelligence", "ip lookup", "inspect ip", "analyze ip", "ip address"),
    "social_profile_bundle": ("extract profiles", "extract social profiles", "multiple social profiles"),
    "social_evidence_report": ("social evidence", "social investigation report", "investigate these profiles", "profile evidence report"),
    "save_macro": ("save macro", "save routine"),
    "list_macros": ("list macros", "saved macros"),
    "get_macro": ("run macro", "run routine", "get macro"),
    "delete_macro": ("delete macro", "remove macro"),
    "fact_add": ("remember that", "remember my", "save fact"),
    "fact_list": ("list facts", "my saved facts"),
    "fact_get": ("get fact", "remembered fact"),
    "fact_delete": ("forget fact", "delete remembered fact"),
    "fact_delete_category": ("forget category", "delete facts in category"),
    "index_add": ("index file", "index folder", "add to memory index"),
    "index_search": ("semantic memory", "search memory", "what did i tell you", "what do you remember", "remember earlier"),
    "index_rebuild": ("rebuild index", "reset semantic index"),
    "index_stats": ("memory index stats", "index statistics"),
    "make_plan": ("plan", "step by step", "multi step", "then", "after that"),
}

_STOPWORDS = {
    "a","an","the","to","of","for","and","or","in","on","with","my","me",
    "this","that","it","please","can","you","i","is","are","do","does","make",
    "create","get","show","give","want","need","use","using","from","as","into",
}

def _tokens(text: str) -> set[str]:
    return {x for x in re.findall(r"[a-z0-9_]+", (text or "").lower()) if x not in _STOPWORDS and len(x) > 1}


def _tool_score(name: str, schema: dict, message: str) -> float:
    low = (message or "").lower()
    q = _tokens(message)
    name_tokens = set(name.lower().split("_")) - _STOPWORDS
    desc = (schema.get("description") or "").lower()
    desc_tokens = _tokens(desc)
    score = 0.0
    score += 4.0 * len(q & name_tokens)
    score += 1.5 * len(q & desc_tokens)
    for hint in _TOOL_HINTS.get(name, ()):
        if hint in low:
            score += 9.0 if " " in hint else 6.0
    # Exact tool name is decisive.
    if name.lower() in low:
        score += 30.0
    return score


def _select_tools(groups: set[str], message: str) -> list[str]:
    """Select concrete tools after group routing; avoid dumping whole groups into the LLM."""
    candidates = []
    for g in sorted(groups):
        candidates.extend(GROUP_TOOLS.get(g, []))
    candidates = list(dict.fromkeys(candidates))
    if not candidates:
        return []

    # Explicit tool-name mentions always win.
    low = (message or "").lower()
    explicit = [n for n in candidates if n.lower() in low]
    if explicit:
        return explicit[:8]

    # Score against the actual registered schemas when available.
    try:
        from registry import Registry
        schemas = {s.get("name"): s for s in Registry().schemas}
    except Exception:
        schemas = {}
    scored = sorted(
        ((n, _tool_score(n, schemas.get(n, {}), message)) for n in candidates),
        key=lambda x: x[1], reverse=True,
    )

    positive = [(n, s) for n, s in scored if s > 0]
    if not positive:
        return candidates[:min(3, len(candidates))]

    # Explicit intent hints beat generic description overlap. This is what
    # prevents "list timers" from exposing calendar/watch tools, or
    # "read this PDF" from exposing every PDF operation.
    hint_hits = []
    qwords = set(re.findall(r"[a-z0-9_]+", (message or "").lower()))
    low = (message or "").lower()
    for n, _ in positive:
        hs = 0.0
        for h in _TOOL_HINTS.get(n, ()):
            hlow = h.lower()
            hwords = [w for w in re.findall(r"[a-z0-9_]+", hlow) if w not in _STOPWORDS]
            if hlow in low:
                # More specific multi-word intents beat broad phrases such as
                # "campaign link" when the request actually says "clicks on my campaign link".
                hs = max(hs, 8.0 + 2.0 * len(hwords) if len(hwords) > 1 else 6.0)
            elif hwords and all(w in qwords for w in hwords):
                # Allow natural insertions: "list my timers" matches "list timers".
                hs = max(hs, 7.0 + 2.0 * len(hwords) if len(hwords) > 1 else 5.0)
        if hs:
            hint_hits.append((n, hs))
    if hint_hits:
        best_hint = max(v for _, v in hint_hits)
        return [n for n, v in hint_hits if v == best_hint][:4]

    top = positive[0][1]
    if len(positive) == 1 or (len(positive) > 1 and positive[1][1] < top * 0.65):
        return [positive[0][0]]
    selected = [n for n, s in positive if s >= max(3.0, top * 0.65)][:4]
    return selected or [positive[0][0]]

# ============================================================
# deterministic triggers (checked before anything else)
# ============================================================

CANNED_TRIGGERS = (
    "what can you do", "what can you do for me",
    "what are you able to do", "your capabilities",
    "what are your abilities", "list your skills",
    "what skills do you have", "what can you actually do",
)

IDENTITY_TRIGGERS = (
    "who are you", "who made you", "who created you", "who built you",
    "what is your name", "what's your name",
    "are you claude", "are you gpt", "are you chatgpt",
    "are you gemini", "are you llama", "are you grok", "are you copilot",
)

GREETING_RE = re.compile(
    r"^(hi|hey|hello|yo|sup|hiya|howdy|good morning|good evening|good afternoon|"
    r"thanks|thank you|ty|cheers|cool|nice|ok|okay|k|bye|goodbye)\b[\s!.,]*$",
    re.IGNORECASE,
)


def _deterministic_mode(text: str) -> str | None:
    """Return 'canned', 'identity', 'chat', or None (no match)."""
    low = (text or "").lower().strip()
    if not low:
        return "chat"

    if any(t in low for t in CANNED_TRIGGERS):
        return "canned"

    if any(t in low for t in IDENTITY_TRIGGERS):
        return "identity"

    if GREETING_RE.match(low):
        return "chat"

    # short non-command messages (< 4 words) with no path, no URL,
    # no file extension → chat
    words = low.split()
    if len(words) <= 3 and not PATH_RE.search(text) and not URL_RE.search(text):
        # check for any tool keyword
        for words_tuple in KEYWORDS.values():
            if any(w in low for w in words_tuple):
                return None
        return "chat"

    return None


# ============================================================
# heuristic signals
# ============================================================

EXT_TO_GROUP = {
    ".pdf": "docs", ".docx": "docs", ".doc": "docs",
    ".xlsx": "docs", ".xls": "docs", ".csv": "data",
    ".zip": "docs", ".tar": "docs", ".gz": "docs", ".tgz": "docs",
    ".png": "vision", ".jpg": "vision", ".jpeg": "vision",
    ".gif": "vision", ".webp": "vision",
    ".svg": "svg",
    ".txt": "files", ".md": "files", ".json": "data",
    ".py": "python",
    ".ics": "schedule",
    ".db": "data", ".sqlite": "data",
    ".mp3": "media", ".wav": "media", ".m4a": "media",
}

PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\|~/|(?<![\w:/])/[^\s]+|"
    r"\b[\w\-./]+\.(?:txt|py|json|md|csv|pdf|png|jpg|jpeg|svg|zip|docx|xlsx|log|gz|tar|ics|db|sqlite|mp3|wav)\b)"
)

URL_RE = re.compile(r"https?://|www\.[a-z0-9\-]+\.", re.IGNORECASE)


KEYWORDS: dict[str, tuple] = {
    "facts":   ("remember that", "remember my", "note that",
                "my favorite", "i prefer", "i always", "i never",
                "my name is", "call me"),
    "memory":  ("index this", "index the", "recall", "forget",
                "what did i", "did i tell you", "what do you remember", "remember earlier"),
    "system":  ("clipboard", "notify", "notification", "ram",
                "cpu", "battery", "disk usage", "system stats",
                "process list", "running processes", "kill process",
                "what's using port", "network interface", "env var",
                "environment variable", "windows service", "startup"),
    "images":  ("screenshot", "screen capture", "screen shot", "capture screen"),
    "vision":  ("what's in this image", "what is in this image",
                "identify this image", "detect objects", "what objects",
                "find all cars", "find all people", "what's in the picture"),
    "macros":  ("macro", "routine"),
    "docs":    ("zip", "unzip", "tar ", ".tar", ".zip",
                "pdf", "docx", "xlsx", "excel", "spreadsheet",
                "read a pdf", "summarize this doc",
                "create a pdf", "merge pdf", "make a pdf"),
    "web":     ("search", "google", "look up", "find online",
                "browse", "fetch", "crawl", "website", "site",
                "url", "http", "download page"),
    "svg":     ("logo", "svg", "icon", "draw ", "badge", "diagram"),
    "python":  ("chart", "plot ", "graph", "calculate", "compute",
                "fibonacci", "prime", "run a script", "run the script"),
    "ocr":     ("ocr", "read text from", "read text in image", "read the text in this image", "extract text from image",
                "what does this image say", "what does the image say"),
    "search":  ("find files", "find all", "which files",
                "search file contents", "grep for", "look for files",
                "search inside", "find any", "compare files", "compare changes", "compare the changes", "show the diff", "what changed"),
    "shell":   ("run command", "terminal", "shell command", "cli ",
                "run this in the terminal"),
    "data":    ("json file", "query the", "sqlite", "database",
                "query this csv", "filter the csv"),
    "media":   ("resize image", "resize this image", "resize photo", "crop image", "crop this image", "crop photo",
                "rotate image", "rotate this image", "tts", "text to speech", "audio file"),
    "image_workspace": ("image search", "visual reference", "grounding", "provenance", "evidence", "verify visual facts", "hallucination", "web image", "draw a small piece", "create icon", "design blueprint", "critique design", "tweak design", "compose image", "compose images", "combine images", "promotional graphic", "social graphic", "poster", "flyer", "thumbnail", "image canvas", "convert image", "png to jpg", "jpg to png", "validate image", "check image", "image is valid", "valid image", "image integrity", "compare images", "compare these images", "image diff", "visual diff", "image project", "image workspace", "layers", "layer", "reorder layer", "duplicate layer", "group layers", "align layers", "distribute layers", "typography", "font", "text style", "letter spacing", "line spacing", "drop shadow", "blur", "glow", "gradient", "rounded corners", "blend mode", "template", "visual checkpoint", "pixel optimize", "optimize visual", "auto improve design", "closed loop visual", "render and compare", "visual optimizer", "export image project", "multi-page design", "social post template", "certificate", "invitation", "wallpaper"),
    "git":     ("git ", "commit", "repository", "repo status", "branches", "who edited", "blame",
                "git log", "git diff", "git branch", "git push",
                "git pull", "git status"),
    "github":  ("pull request", "open a pr", "merge the pr",
                "create an issue", "my repos", "github"),
    "docker":  ("docker", "container", "image list", "compose up"),
    "build":   ("install ", "pip install", "npm install",
                "run the script", "serve this folder", "start a server"),
    "schedule":("remind me", "schedule", "set a timer", "timer",
                "watch folder", "watch this", "calendar", "ics",
                "add a meeting"),
    "code_project": ("project", "codebase", "inspect project", "inspect this folder", "whole folder", "entire folder", "build a website", "build website", "build an app", "build app", "build a project", "create a website", "create website", "create an app", "create app", "landing page", "payment landing page", "product showcase", "ecommerce", "e-commerce", "checkout", "payment page", "website project", "app project", "project folder", "coding workspace", "open coding workspace", "find bugs", "fix project", "debug project", "test project", "run tests", "dependencies", "syntax check", "apply patch", "rollback", "add a function to my app", "add a function to the app", "copy function", "copy-to-clipboard", "copy to clipboard in my app", "implement this in my app", "implement this in the project"),
    "code_quality": ("format code", "format this code", "format this python project", "format project", "lint code", "lint this codebase", "lint project", "explain code", "explain this function", "what does this code do", "generate tests", "write tests", "create tests", "analyze errors", "analyze test failures", "diagnose failure", "patch multiple files", "multi file"),
    "code":    ("write a function", "write python function", "write a python function", "write a script", "write a class",
                "refactor", "implement", "debug this", "fix the code",
                "write code", "generate code", "add a method",
                "add a function", "code that", "script that"),
    "social":  ("reverse image", "reverse search", "check this profile",
                "scam", "cross-reference", "osint", "tracking link", "trackable link",
                "campaign link", "investigation link", "bait link", "decoy link", "clickbait link",
                "link clicks", "link visits", "ip intelligence", "ip lookup", "inspect ip",
                "social evidence", "profile evidence"),
    "files":   ("write file", "save file", "create file", "list files",
                "list my files", "read file", "read the file",
                "move file", "rename file", "delete file", "copy file"),
}


def _heuristic_groups(text: str, attachments: list | None) -> tuple[set[str], bool]:
    """
    Returns (groups, confident).
    confident=True means: skip the LLM pass.
    """
    groups: set[str] = set()
    low = (text or "").lower().strip()

    # IP-intelligence requests must outrank generic web-search phrases like
    # "look up". An IP address in an investigation context is not a web query.
    if re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", low) and any(k in low for k in ("ip", "address", "lookup", "look up", "inspect", "analyze")):
        return {"social"}, True

    if attachments:
        for a in attachments or []:
            typ = (a.get("type") or "").lower()
            name = (a.get("name") or "").lower()
            ext = Path(name).suffix.lower()
            if typ in GROUP_TOOLS:
                groups.add(typ)
            if ext in EXT_TO_GROUP:
                groups.add(EXT_TO_GROUP[ext])
        groups.add("files")

    has_url = bool(URL_RE.search(text or ""))
    has_image_context = any(x in low for x in ("image", "picture", "photo", "screenshot"))
    if PATH_RE.search(text or "") and not has_url:
        groups.add("files")
    if has_url:
        groups.add("web")

    for group, words in KEYWORDS.items():
        if any(w in low for w in words):
            groups.add(group)

    # Concrete image operations should route to the image workspace even when
    # the user uses natural wording such as "this photo" or "these images".
    if has_image_context or any(x in low for x in ("photo", "photos", "picture", "pictures")):
        if any(x in low for x in ("compose", "combine", "place", "position", "poster", "flyer", "graphic", "thumbnail", "convert", "valid", "integrity", "compare", "difference", "diff")):
            groups.add("image_workspace")
        if any(x in low for x in ("resize", "crop", "rotate")):
            groups.add("media")
        if any(x in low for x in ("read text", "read the text", "what does", "ocr", "extract text")):
            groups.add("ocr")

    # Strong intent families suppress generic keyword collisions.
    if has_image_context and ("vision" in groups or "ocr" in groups or "social" in groups or "image_workspace" in groups or "media" in groups):
        groups.discard("search")
        groups.discard("web")
        groups.discard("files")

    # Image workspace operations are concrete media operations, so avoid generic
    # Python/SVG routing when the user is asking for a raster composition/edit.
    if "image_workspace" in groups:
        groups.discard("python")
        groups.discard("svg")
        groups.discard("media")
        groups.discard("search")
    if has_url:
        groups.discard("files")

    if "code_project" in groups:
        groups.discard("python")
        groups.discard("search")
        # Building/fixing a project is not automatically web research. Web tools
        # can be added later by the plan when a concrete research step needs them.
        groups.discard("web")
    if "code_quality" in groups:
        # Quality operations are specific enough to avoid the broad project/code groups.
        groups.discard("code_project")
        groups.discard("code")
        groups.discard("python")
        groups.discard("search")
    if "git" in groups and any(x in low for x in ("branch", "blame", "commit", "push", "pull", "status", "diff")):
        groups.discard("files")

    if not groups:
        # If keyword routing missed, score the actual registered tools directly.
        # This gives every tool a chance without exposing the whole registry to the model.
        try:
            from registry import Registry
            reg = Registry()
            scored = sorted(
                ((name, _tool_score(name, reg.schema(name) or {}, text)) for name in reg.names()),
                key=lambda x: x[1], reverse=True,
            )
            if scored and scored[0][1] >= 7.0:
                best = scored[0][0]
                for g, names in GROUP_TOOLS.items():
                    if best in names:
                        groups.add(g)
                        break
        except Exception:
            pass
        if not groups:
            # nothing obvious — let the LLM decide, but default to chat if it fails
            return set(), False

    if len(groups) == 1 and len(low) < 200:
        return groups, True
    if len(low) < 120:
        return groups, True

    return groups, False


# ============================================================
# artifact strategy detection
# ============================================================

# Complex/programmatic SVG requests should never enter the small JSON-spec
# svg_create path.  That tool is intentionally limited to simple artwork.
# Detect the *shape of the job*, not merely the word "svg".
_COMPLEX_SVG_MARKERS = (
    "programmatically", "programmatic", "generate with python", "use python",
    "python to generate", "python generate", "save it as", "save as",
    "return the file", "return the artifact", "file/artifact", "artifact",
    "infographic", "architecture", "dashboard", "visualization", "visualisation",
    "full viewbox", "viewbox=", "viewbox ", "coordinate space", "responsive",
    "preserveaspectratio", "nested groups", "nested group", "clip path", "clippath",
    "gradient", "gradients", "shadow", "shadows", "filter", "filters", "glow",
    "arrow", "arrows", "timeline", "gauge", "chart", "grid", "circuit",
    "20 elements", "25 elements", "30 elements", "multiple groups", "complex svg",
    "complex svg", "complex diagram", "large svg", "detailed svg",
)

_COMPLEX_SVG_STRUCTURAL = (
    re.compile(r"\b\d{3,5}\s*[x×]\s*\d{3,5}\b"),
    re.compile(r"\b\d+\s+(?:positioned\s+)?elements?\b"),
    re.compile(r"\b\d+\s+nested\s+groups?\b"),
    re.compile(r"\b\d+\s+(?:rounded\s+)?cards?\b"),
    re.compile(r"\b\d+\s+(?:distinct\s+)?(?:visual\s+)?elements?\b"),
)


def _is_complex_svg_request(text: str) -> bool:
    """Return True when an SVG request needs programmatic generation.

    This is deliberately conservative: simple logos/icons/diagrams continue to
    use svg_create, while requests describing a generated artifact, a sizeable
    canvas, programmatic construction, or advanced SVG primitives go to Python.
    """
    low = (text or "").lower()
    score = sum(1 for marker in _COMPLEX_SVG_MARKERS if marker in low)
    structural = sum(1 for rx in _COMPLEX_SVG_STRUCTURAL if rx.search(low))

    # Explicit programmatic intent is decisive. This can be an SVG request or
    # a visual artifact request whose format is implied by the artifact itself.
    if any(x in low for x in (
        "programmatically", "programmatic", "generate with python",
        "use python", "python to generate", "python generate",
    )):
        return True

    # A request with several advanced/layout signals is clearly beyond the
    # JSON construction helper even if it never says "Python" or repeats "SVG".
    strong_visual = any(x in low for x in (
        "infographic", "dashboard", "architecture diagram", "complex diagram",
        "complex svg", "detailed svg", "large svg",
    ))
    if ("svg" in low and (score >= 3 or structural >= 2)) or strong_visual:
        return True

    # Large, detailed visual artifacts should also take the Python path.
    if (score >= 2 and structural >= 1):
        return True

    return False


def _complex_svg_route(text: str, t0: float) -> dict | None:
    """Hard-route complex SVG generation to Python before normal SVG heuristics."""
    if not _is_complex_svg_request(text):
        return None
    # Expose ONLY python_run for this class of request. Do not give the model
    # svg_create as a fallback: that is precisely the wrong generation path.
    return _result({"python"}, ["python_run"], "agent",
                   "complex-svg-heuristic", "", t0)


# ============================================================
# LLM pass
# ============================================================

def _parse_groups(raw: str) -> set[str]:
    if not raw:
        return set()
    lines = raw.strip().lower().splitlines()[:3]
    joined = " ".join(lines)
    joined = re.sub(r"[^a-z,\s]", " ", joined)

    parts = re.split(r"[,\s]+", joined)
    out: set[str] = set()
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if p == "chat":
            out.add("chat")
        elif p == "all":
            out.add("all")
        elif p in ALL_GROUPS:
            out.add(p)
    return out


def _router_context(history: list[dict] | None) -> str:
    if not history:
        return ""
    recent = []
    for t in history[-ROUTER_HISTORY_TURNS * 2:]:
        role = t.get("role")
        if role not in ("user", "assistant"):
            continue
        content = (t.get("content") or "").strip().replace("\n", " ")
        if not content:
            continue
        recent.append(f"{role}: {content[:180]}")
    return ("Recent conversation:\n" + "\n".join(recent) + "\n\n") if recent else ""


def _route_with_llm(message: str, history: list[dict] | None) -> str:
    ctx = _router_context(history)
    user_block = f"{ctx}User message: {message}"

    messages = [
        {"role": "system", "content": ROUTER_PROMPT},
        {"role": "user", "content": user_block},
    ]

    buf = []
    try:
        for ev in chat_stream(messages, tools=None, model=AGENT_MODEL):
            if ev["type"] == "text":
                buf.append(ev["text"])
            elif ev["type"] == "done":
                break
    except Exception:
        return ""
    return "".join(buf).strip()


def finish_for_mode(groups: set[str], message: str, source: str = "mode") -> dict:
    """Build a constrained routing result for an explicitly selected top-level mode."""
    t0 = time.time()
    groups = set(groups) & set(GROUP_TOOLS.keys())
    tools = _select_tools(groups, message)
    multi_action = bool(re.search(r"\b(and then|then|after that|step by step|first|next|finally)\b", (message or "").lower()))
    if multi_action and PLANNING_TOOL not in tools:
        tools.append(PLANNING_TOOL)
    return _result(groups, tools, "agent", source, "", t0)


def expand_route(result: dict, message: str, max_tools: int = 32) -> dict:
    """Safely broaden a failed route without exposing the entire toolbox."""
    groups=set(result.get("groups") or ())
    if not groups:
        groups, _ = _heuristic_groups(message, None)
    names=[]
    for g in sorted(groups):
        names.extend(GROUP_TOOLS.get(g, []))
    # Keep make_plan available but never expose the global registry as recovery.
    names=list(dict.fromkeys(names))[:max_tools]
    if PLANNING_TOOL in result.get("tools", []) and PLANNING_TOOL not in names:
        names.append(PLANNING_TOOL)
    return _result(groups, names, "agent", "expanded-group-route", result.get("raw", ""), time.time())


# ============================================================
# public API
# ============================================================

def route(
    message: str,
    history: list[dict] | None = None,
    attachments: list | None = None,
) -> dict:
    from config import SMART_ROUTING

    t0 = time.time()

    if not SMART_ROUTING:
        # Even with smart routing disabled, never expose the entire registry to
        # a small model. Use deterministic heuristics; ambiguity falls back to chat.
        groups, _ = _heuristic_groups(message, attachments)
        return _finish(groups, "heuristic-disabled", "", t0, message) if groups else _result(set(), [], "chat", "disabled-chat", "", t0)

    # ---- deterministic modes ----
    det = _deterministic_mode(message or "")
    if det == "canned":
        return {
            "ok": True, "groups": set(), "tools": [],
            "mode": "canned", "source": "deterministic",
            "raw": "", "elapsed": 0.0,
        }
    if det == "identity":
        return {
            "ok": True, "groups": set(), "tools": [],
            "mode": "identity", "source": "deterministic",
            "raw": "", "elapsed": 0.0,
        }
    if det == "chat":
        return _result(set(), [], "chat", "deterministic", "", t0)

    # ---- artifact strategy ----
    # This runs before generic keyword routing and before the LLM. A complex
    # SVG generation request must not even expose svg_create to the model.
    complex_svg = _complex_svg_route(message or "", t0)
    if complex_svg is not None:
        return complex_svg

    # ---- heuristic ----
    heur_groups, heur_confident = _heuristic_groups(message, attachments)

    if ROUTER_HEURISTIC_FIRST and heur_confident:
        if not heur_groups:
            return _result(set(), [], "chat", "heuristic", "", t0)
        return _finish(heur_groups, "heuristic", "", t0, message)

    # ---- LLM confirm/correct ----
    raw = _route_with_llm(message or "", history or [])
    parsed = _parse_groups(raw)

    # LLM said chat AND heuristic found nothing → chat
    if "chat" in parsed and not heur_groups:
        return _result(set(), [], "chat", "llm", raw, t0)

    # Never dump the entire toolbox into the model. If the router says "all",
    # keep the deterministic heuristic groups when available; otherwise chat.
    if "all" in parsed:
        if heur_groups:
            return _finish(heur_groups, "llm+heuristic-constrained", raw, t0, message)
        return _result(set(), [], "chat", "llm-defaulted", raw, t0)

    parsed.discard("chat")
    combined = parsed | heur_groups

    # nothing matched anywhere → DEFAULT TO CHAT (was: "all")
    if not combined:
        return _result(set(), [], "chat", "fallback-chat", raw, t0)

    source = "llm+heuristic" if heur_groups else "llm"
    return _finish(combined, source, raw, t0, message)


def _finish(groups: set[str], source: str, raw: str,
            t0: float, message: str) -> dict:
    tools: list[str] = _select_tools(groups, message)

    multi_action = bool(re.search(r"\b(and then|then|after that|step by step|first|next|finally)\b", (message or "").lower()))
    if multi_action or len(message or "") > 220:
        if PLANNING_TOOL in GROUP_TOOLS.get("planning", []) or PLANNING_TOOL in {s for s in tools}:
            tools.append(PLANNING_TOOL)
        elif PLANNING_TOOL not in tools:
            # make_plan is a registered planning helper, not a whole tool group.
            tools.append(PLANNING_TOOL)

    if not tools:
        # shouldn't happen — groups non-empty means tools non-empty.
        # but guard anyway: default to chat, not all.
        return _result(set(), [], "chat", "fallback-chat", raw, t0)

    return _result(groups, tools, "agent", source, raw, t0)


def _result(groups: set[str], tools, mode: str, source: str,
            raw: str, t0: float) -> dict:
    return {
        "ok": True,
        "groups": groups,
        "tools": tools,
        "mode": mode,
        "source": source,
        "raw": raw,
        "elapsed": round(time.time() - t0, 2),
    }


# ============================================================
# logging
# ============================================================

def log_route(message: str, result: dict) -> None:
    if not ROUTER_LOG:
        return
    try:
        path = ROOT / "router_log.jsonl"
        entry = {
            "ts": time.time(),
            "message": (message or "")[:300],
            "mode": result.get("mode"),
            "groups": sorted(result.get("groups", [])),
            "source": result.get("source"),
            "elapsed": result.get("elapsed"),
            "raw": (result.get("raw") or "")[:120],
        }
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ============================================================
# under-route detection
# ============================================================

UNDER_ROUTE_SIGNALS = (
    "i can't", "i cannot", "i don't have", "i do not have",
    "i'm not able", "i am not able", "i would need",
    "i need access", "unable to", "don't have access",
    "no way to", "there's no tool", "there is no tool",
    "i don't have the ability", "i lack", "i'm unable",
    "i am unable",
)


def looks_under_routed(reply: str) -> bool:
    if not reply:
        return False
    low = reply.lower()
    return any(sig in low for sig in UNDER_ROUTE_SIGNALS)