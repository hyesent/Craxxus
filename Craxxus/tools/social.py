"""Reverse image search, profile extraction, cross-ref, scam signals."""

import json
import re
import socket
import secrets
import time
import ipaddress
from pathlib import Path

from config import ROOT

from config import FILES_DIR

SOCIAL_DATA_DIR = ROOT / "social"
SOCIAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
CAMPAIGNS_FILE = SOCIAL_DATA_DIR / "campaigns.json"
EVENTS_FILE = SOCIAL_DATA_DIR / "events.jsonl"


MAX_CHARS = 6000


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


# ---------- reverse image search ----------

def reverse_image_search(image_path: str) -> dict:
    """Search for where an image appears using free engines."""
    try:
        from PicImageSearch import Yandex, GoogleLens, Tineye
    except ImportError:
        return {"ok": False, "error": "PicImageSearch not installed: pip install PicImageSearch"}

    p = _resolve(image_path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    results = {}

    for name, EngineClass in (("yandex", Yandex), ("googlelens", GoogleLens), ("tineye", Tineye)):
        try:
            with EngineClass() as engine:
                resp = engine.search(str(p))
            items = []
            for r in (resp.raw or [])[:20]:
                items.append({
                    "title": getattr(r, "title", "") or "",
                    "url": getattr(r, "url", "") or "",
                    "source": getattr(r, "source", "") or "",
                    "thumbnail": getattr(r, "thumbnail", "") or "",
                })
            results[name] = {"ok": True, "count": len(items), "results": items}
        except Exception as e:
            results[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {"ok": True, "engines": results}


# ---------- profile extraction ----------

def social_extract(url: str) -> dict:
    """Read a public social profile."""
    try:
        import httpx
        from bs4 import BeautifulSoup
    except ImportError:
        return {"ok": False, "error": "httpx or bs4 not installed"}

    try:
        r = httpx.get(url, timeout=15, follow_redirects=True,
                      headers={"User-Agent": "Mozilla/5.0"})
    except Exception as e:
        return {"ok": False, "error": f"fetch failed: {type(e).__name__}: {e}"}

    if r.status_code != 200:
        return {"ok": False, "error": f"HTTP {r.status_code}"}

    soup = BeautifulSoup(r.text, "html.parser")
    title = (soup.title.string if soup.title and soup.title.string else "").strip()
    meta_desc = ""
    m = soup.find("meta", attrs={"name": "description"})
    if m and m.get("content"):
        meta_desc = m["content"]

    # og tags
    og = {}
    for prop in ("og:title", "og:description", "og:image", "og:url", "og:type"):
        tag = soup.find("meta", attrs={"property": prop})
        if tag and tag.get("content"):
            og[prop] = tag["content"]

    return {
        "ok": True,
        "url": url,
        "title": title,
        "description": meta_desc,
        "og": og,
        "content_preview": soup.get_text(" ", strip=True)[:2000],
    }


# ---------- cross-reference ----------

def social_crossref(profiles: list) -> dict:
    """Compare profiles and return evidence differences; never label a person."""
    if not isinstance(profiles, list) or len(profiles) < 2:
        return {"ok": False, "error": "need at least 2 profiles"}

    fields = {
        "name": lambda p: (p.get("name") or p.get("title") or "").strip(),
        "location": lambda p: (p.get("location") or "").strip(),
        "work": lambda p: str(p.get("work") or "").strip(),
        "education": lambda p: str(p.get("education") or "").strip(),
        "profile_picture": lambda p: (p.get("profile_pic_url") or p.get("og", {}).get("og:image") or "").strip(),
    }
    evidence=[]
    for field, getter in fields.items():
        vals=[getter(p) for p in profiles if isinstance(p,dict)]
        norm={v.casefold() for v in vals if v}
        if len(norm)>1:
            evidence.append({"field":field,"values":[v for v in vals if v],"signal":"difference_across_profiles"})
    return {"ok":True,"profile_count":len(profiles),"evidence":evidence,"signal_count":len(evidence),
            "note":"Differences are evidence to review, not proof of deception or identity mismatch."}

# ---------- filename trace ----------

FB_ID_RE = re.compile(r"(\d{8,20})")

def social_filename_trace(filename: str) -> dict:
    """Extract a Facebook ID from an image filename."""
    base = Path(filename).name
    ids = FB_ID_RE.findall(base)
    candidates = [f"https://facebook.com/profile.php?id={i}" for i in ids]
    return {
        "ok": True,
        "filename": base,
        "ids_found": ids,
        "profile_urls": candidates,
        "note": "Only works on downloaded Facebook images whose filename is unchanged.",
    }


# ---------- scam/risk signals ----------

SCAM_PATTERNS = {
    "investment_language": ("crypto", "bitcoin", "investment", "forex", "trading", "profit", "returns", "guaranteed"),
    "off_platform_contact": ("whatsapp", "telegram", "signal group"),
    "status_claims": ("millionaire", "successful", "entrepreneur", "lambo"),
    "urgency_or_trust_language": ("trust me", "urgent", "act now", "don't tell", "keep this secret"),
}

def social_scam_signals(profile_text: str = "", profile: dict | None = None) -> dict:
    """Surface textual risk indicators with matched evidence; does not classify a person as a scammer."""
    text=(profile_text or "").lower()
    if profile:
        def add(v):
            nonlocal text
            if isinstance(v,str): text += " " + v.lower()
            elif isinstance(v,dict):
                for vv in v.values(): add(vv)
            elif isinstance(v,list):
                for vv in v: add(vv)
        add(profile)
    matches=[]
    for category, words in SCAM_PATTERNS.items():
        hit=sorted({w for w in words if w in text})
        if hit: matches.append({"category":category,"matched":hit})
    return {"ok":True,"categories":matches,"category_count":len(matches),
            "matched_terms":sum(len(x["matched"]) for x in matches),
            "assessment":"signals_present" if matches else "no_matching_textual_signals",
            "note":"These are heuristic textual indicators only; they do not establish fraud, identity, or intent."}

# ---------- trackable investigation links ----------

def _load_campaigns():
    try:
        data=json.loads(CAMPAIGNS_FILE.read_text(encoding="utf-8")) if CAMPAIGNS_FILE.exists() else {}
        return data if isinstance(data,dict) else {}
    except Exception:
        return {}

def _save_campaigns(data):
    tmp=CAMPAIGNS_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,indent=2),encoding='utf-8')
    tmp.replace(CAMPAIGNS_FILE)

def _base_url(base_url: str|None):
    if base_url: return base_url.rstrip('/')
    try:
        from config import UI_HOST, UI_PORT
        host='localhost' if UI_HOST in ('0.0.0.0','127.0.0.1') else UI_HOST
        return f'http://{host}:{UI_PORT}'
    except Exception:
        return 'http://127.0.0.1:8765'

def social_campaign_link_create(destination: str, label: str = 'campaign', base_url: str = '', landing_title: str = 'Continue', redirect: bool = False) -> dict:
    """Create a tokenized, user-controlled investigation link. Logs visits; never collects credentials."""
    if not destination.startswith(('http://','https://')):
        return {"ok":False,"error":"destination must be http:// or https://"}
    token=secrets.token_urlsafe(12)
    data=_load_campaigns()
    data[token]={"token":token,"label":label[:120],"destination":destination,"landing_title":landing_title[:160],
                 "redirect":bool(redirect),"created_at":time.time(),"enabled":True,"events":0}
    _save_campaigns(data)
    return {"ok":True,"token":token,"url":f"{_base_url(base_url)}/track/{token}",
            "destination":destination,"mode":"redirect" if redirect else "landing_notice",
            "note":"Share only where permitted. The endpoint records request metadata such as IP, time, user-agent and referrer; it does not collect credentials or device files."}

def social_campaign_link_list(include_disabled: bool=False) -> dict:
    data=_load_campaigns()
    items=[v for v in data.values() if include_disabled or v.get('enabled',True)]
    return {"ok":True,"campaigns":items,"count":len(items)}

def social_campaign_link_disable(token: str) -> dict:
    data=_load_campaigns()
    if token not in data: return {"ok":False,"error":"unknown token"}
    data[token]['enabled']=False; data[token]['disabled_at']=time.time(); _save_campaigns(data)
    return {"ok":True,"token":token,"enabled":False}

def social_campaign_events(token: str = '', limit: int = 100) -> dict:
    limit=max(1,min(int(limit),1000)); rows=[]
    if EVENTS_FILE.exists():
        for line in EVENTS_FILE.read_text(encoding='utf-8',errors='replace').splitlines()[-5000:]:
            try:
                e=json.loads(line)
                if not token or e.get('token')==token: rows.append(e)
            except Exception: pass
    return {"ok":True,"events":rows[-limit:],"count":len(rows[-limit:])}

def social_ip_intel(ip: str) -> dict:
    """Inspect an IP using local classification, reverse DNS and optional public metadata."""
    try: obj=ipaddress.ip_address(ip)
    except ValueError: return {"ok":False,"error":"invalid IP address"}
    out={"ok":True,"ip":ip,"version":obj.version,"private":obj.is_private,"loopback":obj.is_loopback,
         "global":obj.is_global,"reserved":obj.is_reserved,"multicast":obj.is_multicast}
    try: out['reverse_dns']=socket.gethostbyaddr(ip)[0]
    except Exception: out['reverse_dns']=None
    if obj.is_global:
        try:
            import httpx
            r=httpx.get(f'https://ipwho.is/{ip}',timeout=6)
            if r.status_code==200:
                d=r.json()
                if d.get('success'):
                    out['geolocation']={k:d.get(k) for k in ('country','region','city','latitude','longitude','timezone')}
                    out['network']={k:d.get(k) for k in ('isp','org','asn','domain')}
        except Exception as e:
            out['metadata_note']=f'optional public lookup unavailable: {type(e).__name__}'
    return out

def social_profile_bundle(urls: list) -> dict:
    """Extract several public profile pages in one structured operation."""
    if not isinstance(urls,list) or not urls: return {"ok":False,"error":"urls must be a non-empty list"}
    results=[]
    for u in urls[:20]:
        results.append(social_extract(str(u)))
    return {"ok":True,"profiles":results,"count":len(results)}

def social_evidence_report(profiles: list|None=None, profile_text: str='', urls: list|None=None) -> dict:
    """Build a neutral social-investigation report from supplied/public profile evidence."""
    if urls:
        bundle=social_profile_bundle(urls); profiles=bundle.get('profiles',[])
    profiles=profiles or []
    report={"ok":True,"sources":len(profiles),"cross_reference":None,"text_signals":None}
    if len(profiles)>=2: report['cross_reference']=social_crossref(profiles)
    if profile_text or profiles: report['text_signals']=social_scam_signals(profile_text, {"profiles":profiles})
    report['note']='Evidence summary only; verify findings independently and respect applicable law/policy.'
    return report

TOOLS = {
    "reverse_image_search": {"fn": reverse_image_search, "schema": {"name": "reverse_image_search", "description": "Find where an image appears across Yandex, Google Lens, and TinEye.", "parameters": {"type": "object", "properties": {"image_path": {"type": "string"}}, "required": ["image_path"]}}},
    "social_extract": {"fn": social_extract, "schema": {"name": "social_extract", "description": "Read a public social profile page (title, description, og tags, preview).", "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}}},
    "social_crossref": {"fn": social_crossref, "schema": {"name": "social_crossref", "description": "Compare several profiles and flag inconsistencies (names, locations, work, education, photos).", "parameters": {"type": "object", "properties": {"profiles": {"type": "array", "items": {"type": "object"}}}, "required": ["profiles"]}}},
    "social_filename_trace": {"fn": social_filename_trace, "schema": {"name": "social_filename_trace", "description": "Extract Facebook profile ID from an image filename.", "parameters": {"type": "object", "properties": {"filename": {"type": "string"}}, "required": ["filename"]}}},
    "social_scam_signals": {"fn": social_scam_signals, "schema": {"name": "social_scam_signals", "description": "Run a scam-signal checklist on profile text or dict.", "parameters": {"type": "object", "properties": {"profile_text": {"type": "string"}, "profile": {"type": "object"}}, "required": []}}},
    "social_campaign_link_create": {"fn": social_campaign_link_create, "schema": {"name":"social_campaign_link_create","description":"Create a tokenized investigation/campaign link on a server you control. Records visit metadata only; no credentials or device files.","parameters":{"type":"object","properties":{"destination":{"type":"string"},"label":{"type":"string"},"base_url":{"type":"string"},"landing_title":{"type":"string"},"redirect":{"type":"boolean"}},"required":["destination"]}}},
    "social_campaign_link_list": {"fn": social_campaign_link_list, "schema": {"name":"social_campaign_link_list","description":"List generated investigation campaign links.","parameters":{"type":"object","properties":{"include_disabled":{"type":"boolean"}},"required":[]}}},
    "social_campaign_link_disable": {"fn": social_campaign_link_disable, "schema": {"name":"social_campaign_link_disable","description":"Disable a generated investigation link.","parameters":{"type":"object","properties":{"token":{"type":"string"}},"required":["token"]}}},
    "social_campaign_events": {"fn": social_campaign_events, "schema": {"name":"social_campaign_events","description":"View visit events for generated investigation links.","parameters":{"type":"object","properties":{"token":{"type":"string"},"limit":{"type":"integer"}},"required":[]}}},
    "social_ip_intel": {"fn": social_ip_intel, "schema": {"name":"social_ip_intel","description":"Inspect an IP for public network/geolocation metadata and reverse DNS.","parameters":{"type":"object","properties":{"ip":{"type":"string"}},"required":["ip"]}}},
    "social_profile_bundle": {"fn": social_profile_bundle, "schema": {"name":"social_profile_bundle","description":"Extract multiple public social profile pages into structured results.","parameters":{"type":"object","properties":{"urls":{"type":"array","items":{"type":"string"}}},"required":["urls"]}}},
    "social_evidence_report": {"fn": social_evidence_report, "schema": {"name":"social_evidence_report","description":"Create a neutral evidence report from public social profiles and textual signals.","parameters":{"type":"object","properties":{"profiles":{"type":"array","items":{"type":"object"}},"profile_text":{"type":"string"},"urls":{"type":"array","items":{"type":"string"}}},"required":[]}}}
}