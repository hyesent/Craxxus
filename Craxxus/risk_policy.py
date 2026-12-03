"""Central action-risk policy for Craxxus.

Every tool execution can be classified before dispatch. The policy is deliberately
conservative for destructive/external side effects and permissive for read-only work.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RiskDecision:
    level: str                 # read|reversible|external|destructive|irreversible|uncertain
    action: str                # allow|verify|confirm|block
    reason: str

    @property
    def requires_confirmation(self) -> bool:
        return self.action in {"confirm", "block"}


# Explicit tool families are more reliable than descriptions alone.
_READ_EXACT = {"github_auth_status", "github_repo_list"}

_READ_PREFIXES = (
    "read", "list", "get", "find", "search", "query", "extract", "inspect",
    "project_tree", "project_search", "project_dependencies", "code_check",
    "code_review", "audit_code", "explain_code", "image_info", "image_compare",
    "vision", "ocr_image", "social_extract", "social_crossref", "social_ip_intel",
    "git_status", "git_log", "git_diff", "git_show", "git_branch", "git_remote",
    "docker_ps", "docker_images", "docker_logs", "pip_list", "pip_freeze",
    "timer_list", "watch_list", "calendar_list", "fact_list", "fact_get", "index_search",
)

_REVERSIBLE = {
    "image_resize", "image_crop", "image_rotate", "image_add_text", "image_convert",
    "image_compose", "image_compose_from_json", "image_canvas", "svg_create", "svg_render",
    "svg_preview", "python_run", "python_eval", "code_format", "code_lint", "generate_tests",
    "apply_patch", "apply_multi_patch", "backup_file", "git_add", "git_stash",
    "git_stash_pop", "serve_folder", "serve_stop", "timer_add", "watch_add", "calendar_add",
    "save_macro", "index_add", "index_rebuild", "image_project_create", "image_layer_add",
}

_EXTERNAL = {
    "web_search", "web_fetch", "crawl_web", "http_get", "social_campaign_link_create",
    "social_campaign_link_disable", "social_campaign_events", "git_push", "git_pull",
    "git_clone", "pip_install", "docker_start", "docker_stop", "service_control",
    "env_set", "startup_add", "startup_remove", "send_email", "calendar_add",
}

_GITHUB_EXTERNAL = {
    "github_auth_login", "github_auth_logout", "github_repo_create",
    "github_pr_create", "github_issue_create",
}

_DESTRUCTIVE = {
    "fs_delete", "fs_remove", "trash_delete", "process_kill", "git_reset", "git_branch_delete",
    "git_checkout", "git_merge", "rollback_file", "zip_extract", "tar_extract", "archive_extract",
    "docker_stop", "service_control", "env_set", "startup_remove", "delete_macro", "fact_delete",
    "fact_delete_category", "index_rebuild",
}

_IRREVERSIBLE = {
    "fs_delete", "process_kill", "git_push", "git_reset", "git_branch_delete",
    "git_merge", "social_campaign_link_create", "social_campaign_link_disable",
    "send_email",
}


def classify_tool(tool_name: str, schema: dict | None = None) -> RiskDecision:
    name = str(tool_name or "").strip().lower()
    if not name:
        return RiskDecision("uncertain", "verify", "No concrete tool is required; this is a reasoning-only step.")
    if name in _READ_EXACT:
        return RiskDecision("read", "allow", f"{name} is treated as read-only.")
    if name in _IRREVERSIBLE:
        return RiskDecision("irreversible", "confirm", f"{name} can create an irreversible or externally visible side effect.")
    if name in _DESTRUCTIVE:
        return RiskDecision("destructive", "confirm", f"{name} can destroy, overwrite, or materially alter state.")
    if name in _EXTERNAL or name in _GITHUB_EXTERNAL:
        return RiskDecision("external", "confirm", f"{name} can affect an external system or service.")
    if name in _REVERSIBLE or name.startswith(("image_", "svg_", "code_", "git_")):
        return RiskDecision("reversible", "verify", f"{name} changes local state but is normally recoverable.")
    if name.startswith(_READ_PREFIXES) or any(name.startswith(p) for p in _READ_PREFIXES):
        return RiskDecision("read", "allow", f"{name} is treated as read-only.")
    desc = str((schema or {}).get("description") or "").lower()
    side_effect_words = ("delete", "remove", "destroy", "overwrite", "publish", "send", "push", "install", "stop", "kill")
    if any(w in name or w in desc for w in side_effect_words):
        return RiskDecision("destructive", "confirm", f"{name} appears to have a meaningful side effect.")
    return RiskDecision("uncertain", "verify", f"{name} has no explicit risk classification; verify its result before completion.")


def mode_risk_policy(mode: str) -> dict:
    """Return policy knobs for a top-level mode."""
    mode = str(mode or "general").lower()
    if mode == "conversation":
        return {"allow_tools": False, "auto_confirm": False}
    if mode == "coding":
        return {"allow_tools": True, "auto_confirm": False, "prefer_verify": True}
    if mode == "image":
        return {"allow_tools": True, "auto_confirm": False, "prefer_verify": True}
    if mode == "planning":
        return {"allow_tools": True, "auto_confirm": False, "prefer_verify": True}
    return {"allow_tools": True, "auto_confirm": False, "prefer_verify": True}
