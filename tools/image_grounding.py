"""Grounding and provenance safeguards for Image Studio.

The goal is simple: the creative director may invent *design choices*, but it
must not invent *facts about an image, asset, source, brand, or reference*.
This module creates compact evidence packets and deterministic claim gates.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _tokens(s: Any) -> set[str]:
    return {x for x in re.findall(r"[a-z0-9]+", _norm(s)) if len(x) > 2}


def image_grounding_packet(path: str, source_kind: str = "user_provided", source: str = "",
                           known_facts: dict | None = None, uncertainty: list[str] | None = None) -> dict:
    """Create an evidence packet containing only inspectable facts and provenance."""
    p = Path(path).expanduser()
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        stat = p.stat()
        facts = dict(known_facts or {})
        packet = {
            "packet_version": 1,
            "ok": True,
            "subject": str(p),
            "source": {
                "kind": source_kind or "unknown",
                "locator": source or str(p),
                "sha256": _sha256(p),
                "size_bytes": stat.st_size,
            },
            "facts": facts,
            "uncertainty": list(uncertainty or []),
            "rules": [
                "facts must be supported by this packet or another explicit evidence packet",
                "design suggestions are not factual evidence",
                "unknown fields must remain unknown rather than being filled by guesswork",
            ],
        }
        try:
            from PIL import Image
            with Image.open(p) as im:
                packet["facts"].update({
                    "format": im.format,
                    "width": im.width,
                    "height": im.height,
                    "mode": im.mode,
                    "frames": getattr(im, "n_frames", 1),
                })
        except Exception as e:
            packet["uncertainty"].append(f"image_metadata_unavailable:{type(e).__name__}")
        return packet
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def provenance_record(kind: str, locator: str, basis: str = "", confidence: str = "verified",
                      sha256: str = "", notes: str = "") -> dict:
    """Normalize provenance for an asset/reference/evidence source."""
    allowed = {"user_provided", "local_generated", "web_reference", "web_asset", "tool_observed", "inferred", "unknown"}
    k = kind if kind in allowed else "unknown"
    c = confidence if confidence in {"verified", "high", "medium", "low", "unknown"} else "unknown"
    return {"ok": True, "provenance": {"kind": k, "locator": str(locator or ""),
            "basis": str(basis or ""), "confidence": c, "sha256": str(sha256 or ""), "notes": str(notes or "")}}


def grounding_claim_gate(claims: list | None, evidence: list | dict | None = None,
                         allow_inference: bool = False) -> dict:
    """Classify claims as supported, weakly supported, inferred, or unsupported.

    Matching is intentionally conservative: exact fact values are strongest;
    token overlap only produces weak support and never becomes verified fact.
    """
    if not isinstance(claims, list):
        return {"ok": False, "error": "claims must be an array"}
    packets = evidence if isinstance(evidence, list) else [evidence] if isinstance(evidence, dict) else []
    facts = []
    for packet in packets:
        if not isinstance(packet, dict):
            continue
        pf = packet.get("facts")
        if isinstance(pf, dict):
            facts.extend((str(k), v) for k, v in pf.items())
        for item in packet.get("evidence", []) if isinstance(packet.get("evidence"), list) else []:
            if isinstance(item, dict) and "claim" in item:
                facts.append(("evidence", item.get("claim")))
    out = []
    for raw in claims:
        claim = str(raw).strip()
        nt = _norm(claim)
        status = "unsupported"
        basis = None
        for key, value in facts:
            nv = _norm(value)
            if nt and nt == nv:
                status, basis = "supported", key
                break
            if nt and isinstance(value, (str, int, float, bool)) and nt in nv:
                status, basis = "weakly_supported", key
        if status == "unsupported" and allow_inference:
            # Inference is explicitly labelled; it is never silently promoted to fact.
            status = "inferred"
            basis = "model_inference_allowed"
        out.append({"claim": claim, "status": status, "basis": basis})
    blocked = [x for x in out if x["status"] == "unsupported"]
    return {"ok": True, "grounded": not blocked, "claims": out,
            "policy": "unsupported claims must not be stated as facts"}


def grounding_audit(request: str = "", evidence: list | dict | None = None,
                    proposed_facts: list | None = None, proposed_design_choices: list | None = None) -> dict:
    """Final pre-response audit separating factual claims from creative choices."""
    facts = proposed_facts or []
    gate = grounding_claim_gate(facts, evidence, allow_inference=False)
    choices = [str(x) for x in (proposed_design_choices or [])]
    return {"ok": True, "request": str(request or ""), "audit": gate,
            "design_choices": [{"choice": x, "label": "creative_decision"} for x in choices],
            "safe_to_state_facts": gate.get("grounded", False),
            "instruction": "If a fact is not grounded, say unknown/not verified or inspect the source; never fabricate it."}


def evidence_conflict_check(evidence: list | None = None) -> dict:
    """Find contradictory scalar facts across evidence packets."""
    packets = evidence if isinstance(evidence, list) else []
    by_key: dict[str, list[Any]] = {}
    for packet in packets:
        if not isinstance(packet, dict):
            continue
        for k, v in (packet.get("facts") or {}).items():
            if isinstance(v, (str, int, float, bool)):
                by_key.setdefault(str(k), []).append(v)
    conflicts=[]
    for key, vals in by_key.items():
        unique=[]
        for v in vals:
            if v not in unique: unique.append(v)
        if len(unique) > 1:
            conflicts.append({"field": key, "values": unique, "status": "conflict"})
    return {"ok": True, "conflicts": conflicts, "has_conflicts": bool(conflicts),
            "instruction": "Do not choose one conflicting fact silently; inspect or ask for resolution."}


TOOLS = {
    "image_grounding_packet": {"fn": image_grounding_packet, "schema": {
        "name": "image_grounding_packet", "description": "Create a provenance-backed evidence packet for an image without inventing facts.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "source_kind": {"type": "string"}, "source": {"type": "string"},
            "known_facts": {"type": "object"}, "uncertainty": {"type": "array"}}, "required": ["path"]}}},
    "provenance_record": {"fn": provenance_record, "schema": {
        "name": "provenance_record", "description": "Record where a visual asset or reference came from and how certain it is.",
        "parameters": {"type": "object", "properties": {
            "kind": {"type": "string"}, "locator": {"type": "string"}, "basis": {"type": "string"},
            "confidence": {"type": "string"}, "sha256": {"type": "string"}, "notes": {"type": "string"}},
            "required": ["kind", "locator"]}}},
    "grounding_claim_gate": {"fn": grounding_claim_gate, "schema": {
        "name": "grounding_claim_gate", "description": "Check proposed factual claims against explicit evidence and block unsupported claims.",
        "parameters": {"type": "object", "properties": {
            "claims": {"type": "array"}, "evidence": {"type": "array"}, "allow_inference": {"type": "boolean"}},
            "required": ["claims"]}}},
    "grounding_audit": {"fn": grounding_audit, "schema": {
        "name": "grounding_audit", "description": "Audit factual claims versus creative design choices before final Image Studio output.",
        "parameters": {"type": "object", "properties": {
            "request": {"type": "string"}, "evidence": {"type": "array"}, "proposed_facts": {"type": "array"},
            "proposed_design_choices": {"type": "array"}}, "required": []}}},
    "evidence_conflict_check": {"fn": evidence_conflict_check, "schema": {
        "name": "evidence_conflict_check", "description": "Detect contradictory scalar facts across visual evidence packets.",
        "parameters": {"type": "object", "properties": {"evidence": {"type": "array"}}, "required": ["evidence"]}}},
}
