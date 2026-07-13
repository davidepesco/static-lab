#!/usr/bin/env python3
"""
static-lab — render_brief.py
The repo's single entry point: brief.json in -> rendered assets + sidecar + stdout marker out.

Usage:
    python scripts/render_brief.py <path-to-brief.json> [--dry-run] [--skip-existing] [--only=id1,id2]

Contract (standard 2nd-level envelope, brief_version "1"):
    IN   brief.json  — header {brief_version, brand, character, source, out_dir, facts} + payload {slug, assets[]}
    OUT  assets written into out_dir as <slug>-<assetId>.<ext>
         sidecar <slug>.static.json written into out_dir
         stdout LAST line: STATIC_SIDECAR=<abs path to sidecar>

Exit codes:
    0 = OK (all assets rendered)      3 = PARTIAL (some assets failed/skipped)
    2 = brief validation error        4 = FAILED (no asset rendered)

Environment:
    OPENAI_API_KEY  — required for rendering (not for --dry-run). Explicit env wins;
                      fallback: KEY=VALUE lines in <repo_root>/.env.
    STATIC_VERBOSE=1 — log every compression-ladder attempt to stderr.

Rules (ported from article-lab image-gen / inline-visuals-gen):
    - ONE OpenAI call per asset, never auto-retry the generation (it costs money).
      Only the compression ladder retries (WebP q=85..45, then JPEG q=85..45).
    - gpt-image-2 flexible native size: sides divisible by 16, aspect between 1:3 and 3:1,
      max 3840x2160. No crop, no upscale (defensive resize only if API returns odd size).
    - Hard per-asset byte cap (default 400_000). Never silently exceeded.
    - Continue-on-failure per asset; the sidecar records per-asset status.
    - Prompts are authoritative and NEVER modified here (brief-making is the caller's job).
"""

import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

ENDPOINT = "https://api.openai.com/v1/images/generations"
MODEL = "gpt-image-2"
QUALITY_LADDER = [85, 75, 65, 55, 45]
TIMEOUT_S = 180
DEFAULT_MAX_BYTES = 400_000
MAX_SIDE_W, MAX_SIDE_H = 3840, 2160
ASSET_TYPES = {"photo", "illustration", "chart", "carousel-slide", "pptx"}
FORMATS = {"auto", "webp", "jpeg"}

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERBOSE = os.environ.get("STATIC_VERBOSE", "") == "1"


def vlog(msg):
    if VERBOSE:
        print(msg, file=sys.stderr)


def die(msg, code):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def load_env_fallback():
    """If OPENAI_API_KEY is absent, try <repo_root>/.env (KEY=VALUE lines)."""
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return
    env_path = os.path.join(REPO_ROOT, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def validate_brief(brief):
    """Return (slug, out_dir, assets, errors). Structural validation only — no network."""
    errors = []

    if str(brief.get("brief_version", "")) != "1":
        errors.append(f"brief_version must be \"1\" (got {brief.get('brief_version')!r})")
    if not brief.get("brand"):
        errors.append("brand is required")
    out_dir = brief.get("out_dir", "").strip()
    if not out_dir:
        errors.append("out_dir is required (absolute path)")

    payload = brief.get("payload") or {}
    slug = str(payload.get("slug", "")).strip().lower()
    slug = "".join(c for c in slug if c.isalnum() or c == "-").strip("-")
    if not slug:
        errors.append("payload.slug is required (kebab-case)")

    assets = payload.get("assets") or []
    if not isinstance(assets, list) or not assets:
        errors.append("payload.assets must be a non-empty array")
        assets = []

    seen_ids = set()
    for i, a in enumerate(assets):
        tag = f"assets[{i}]"
        aid = str(a.get("id", "")).strip()
        if not aid:
            errors.append(f"{tag}: id is required")
        elif aid in seen_ids:
            errors.append(f"{tag}: duplicate id '{aid}'")
        seen_ids.add(aid)

        atype = a.get("type", "photo")
        if atype not in ASSET_TYPES:
            errors.append(f"{tag}: type '{atype}' not in {sorted(ASSET_TYPES)}")

        if atype != "pptx":
            if not str(a.get("prompt", "")).strip():
                errors.append(f"{tag}: prompt is required")
            w, h = a.get("width"), a.get("height")
            if not (isinstance(w, int) and isinstance(h, int)):
                errors.append(f"{tag}: width/height must be integers")
            else:
                if w % 16 or h % 16:
                    errors.append(f"{tag}: {w}x{h} — sides must be divisible by 16 (gpt-image-2 flexible size)")
                if w > MAX_SIDE_W or h > MAX_SIDE_H:
                    errors.append(f"{tag}: {w}x{h} exceeds max {MAX_SIDE_W}x{MAX_SIDE_H}")
                ratio = w / h
                if ratio < 1 / 3 or ratio > 3:
                    errors.append(f"{tag}: aspect {ratio:.2f} outside 1:3 .. 3:1")

        fmt = a.get("format", "auto")
        if fmt not in FORMATS:
            errors.append(f"{tag}: format '{fmt}' not in {sorted(FORMATS)}")

        mb = a.get("max_bytes", DEFAULT_MAX_BYTES)
        if not isinstance(mb, int) or mb <= 0:
            errors.append(f"{tag}: max_bytes must be a positive integer")

    return slug, out_dir, assets, errors


def openai_generate(api_key, prompt, width, height):
    """One generation call. Returns PIL.Image or raises RuntimeError with a clean message."""
    from PIL import Image

    body = json.dumps({"model": MODEL, "prompt": prompt, "size": f"{width}x{height}", "n": 1}).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT, data=body, method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    vlog(f"POST {ENDPOINT} (model={MODEL}, size={width}x{height})")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8")).get("error", {})
            err_msg, err_code = err.get("message", ""), err.get("code", "")
        except Exception:
            err_msg, err_code = "", ""
        if e.code == 401:
            raise RuntimeError("Invalid OpenAI API key")
        if e.code == 403 or err_code == "model_not_found":
            raise RuntimeError(f"{MODEL} not available for this key")
        if e.code == 400:
            raise RuntimeError(f"OpenAI rejected request: {err_msg or 'bad request'}")
        if e.code == 429:
            raise RuntimeError("Rate limited by OpenAI (no auto-retry)")
        raise RuntimeError(f"OpenAI HTTP {e.code}: {err_msg or 'unknown'}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network failure: {e.reason}")

    data = payload.get("data") or []
    b64 = data[0].get("b64_json") if data else None
    if not b64:
        raise RuntimeError("Response missing b64_json")
    try:
        img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    except Exception as e:
        raise RuntimeError(f"Failed to decode image: {e}")
    if img.size != (width, height):
        vlog(f"WARNING: API returned {img.size}, expected {width}x{height}; realigning with resize")
        img = img.resize((width, height), Image.LANCZOS)
    return img


def compress(img, fmt_pref, max_bytes):
    """WebP->JPEG quality ladder. Returns (bytes, fmt, quality) or raises RuntimeError."""
    last = {}
    orders = {"auto": ["WEBP", "JPEG"], "webp": ["WEBP"], "jpeg": ["JPEG"]}
    for fmt in orders[fmt_pref]:
        for q in QUALITY_LADDER:
            buf = io.BytesIO()
            if fmt == "WEBP":
                img.save(buf, format="WEBP", quality=q, method=6)
            else:
                img.save(buf, format="JPEG", quality=q, optimize=True, progressive=True)
            size = buf.tell()
            vlog(f"{fmt} q={q} -> {size/1024:.1f} KB " + ("OK" if size <= max_bytes else "too big"))
            last[fmt] = size
            if size <= max_bytes:
                return buf.getvalue(), fmt, q
    detail = ", ".join(f"{f} q={QUALITY_LADDER[-1]}: {s/1024:.1f}KB" for f, s in last.items())
    raise RuntimeError(f"Cannot compress under {max_bytes/1024:.0f}KB ({detail})")


def main():
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith("--")}
    paths = [a for a in args if not a.startswith("--")]
    if len(paths) != 1:
        die("usage: render_brief.py <brief.json> [--dry-run] [--skip-existing] [--only=id1,id2]", 2)
    dry_run = "--dry-run" in flags
    skip_existing = "--skip-existing" in flags
    only = None
    for f in flags:
        if f.startswith("--only="):
            only = {s.strip() for s in f[len("--only="):].split(",") if s.strip()}

    brief_path = os.path.abspath(paths[0])
    if not os.path.isfile(brief_path):
        die(f"brief not found: {brief_path}", 2)
    with open(brief_path, "r", encoding="utf-8") as f:
        try:
            brief = json.load(f)
        except json.JSONDecodeError as e:
            die(f"brief is not valid JSON: {e}", 2)

    slug, out_dir, assets, errors = validate_brief(brief)
    if errors:
        for e in errors:
            print(f"VALIDATION: {e}", file=sys.stderr)
        die(f"{len(errors)} validation error(s) in {brief_path}", 2)

    if dry_run:
        print(f"Brief OK: {len(assets)} asset(s), slug={slug}, out_dir={out_dir}")
        return

    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        die("Pillow not installed. Run: pip install Pillow", 2)

    load_env_fallback()
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        die("OPENAI_API_KEY not set (env or <repo_root>/.env)", 2)

    os.makedirs(out_dir, exist_ok=True)
    t0 = time.time()
    results = []

    for a in assets:
        aid = a["id"]
        entry = {
            "id": aid, "type": a.get("type", "photo"), "status": None, "path": None,
            "format": None, "width": a.get("width"), "height": a.get("height"),
            "bytes": None, "quality": None,
            "alt": a.get("alt"), "caption": a.get("caption"),
            "target": a.get("target"), "channel": a.get("channel"), "group": a.get("group"),
            "error": None,
        }
        results.append(entry)

        if only is not None and aid not in only:
            entry["status"] = "SKIPPED_FILTERED"
            continue
        if entry["type"] == "pptx":
            entry["status"] = "SKIPPED_UNSUPPORTED"
            entry["error"] = "pptx rendering is reserved for a future version"
            print(f"Skipped ({aid}): pptx not supported in v1")
            continue

        if skip_existing:
            existing = [os.path.join(out_dir, f"{slug}-{aid}.{e}") for e in ("webp", "jpg")]
            hit = next((p for p in existing if os.path.isfile(p)), None)
            if hit:
                entry["status"] = "SKIPPED_EXISTS"
                entry["path"] = os.path.abspath(hit)
                entry["bytes"] = os.path.getsize(hit)
                entry["format"] = "WEBP" if hit.endswith(".webp") else "JPEG"
                print(f"Skipped ({aid}): exists at {entry['path']}")
                continue

        try:
            img = openai_generate(api_key, a["prompt"].strip(), a["width"], a["height"])
            max_bytes = a.get("max_bytes", DEFAULT_MAX_BYTES)
            blob, fmt, q = compress(img, a.get("format", "auto"), max_bytes)
            ext = "webp" if fmt == "WEBP" else "jpg"
            abs_path = os.path.abspath(os.path.join(out_dir, f"{slug}-{aid}.{ext}"))
            with open(abs_path, "wb") as fh:
                fh.write(blob)
            entry.update(status="OK", path=abs_path, format=fmt, bytes=len(blob), quality=q)
            print(f"Saved: {abs_path} ({fmt}, {len(blob)/1024:.1f} KB, q={q})")
        except RuntimeError as e:
            entry["status"] = "FAILED"
            entry["error"] = str(e)
            print(f"FAILED ({aid}): {e}", file=sys.stderr)

    ok = sum(1 for r in results if r["status"] in ("OK", "SKIPPED_EXISTS"))
    failed = sum(1 for r in results if r["status"] == "FAILED")
    attempted = sum(1 for r in results if r["status"] != "SKIPPED_FILTERED")
    if attempted == 0 or (ok == 0 and failed == 0):
        status = "SKIPPED"          # nothing rendered, nothing failed (filtered / all unsupported)
    elif ok == attempted:
        status = "OK"               # every attempted asset delivered
    elif ok > 0:
        status = "PARTIAL"          # some delivered, some failed/unsupported
    else:
        status = "FAILED"

    sidecar = {
        "status": status,
        "artifacts": [r["path"] for r in results if r["status"] in ("OK", "SKIPPED_EXISTS") and r["path"]],
        "meta": {
            "capability": "static",
            "brief_version": "1",
            "brand": brief.get("brand"),
            "character": brief.get("character"),
            "slug": slug,
            "source": brief.get("source"),
            "model": MODEL,
            "assets": results,
            "counts": {"total": len(results), "ok": ok, "failed": failed},
            "duration_ms": int((time.time() - t0) * 1000),
        },
    }
    sidecar_path = os.path.abspath(os.path.join(out_dir, f"{slug}.static.json"))
    with open(sidecar_path, "w", encoding="utf-8") as f:
        json.dump(sidecar, f, ensure_ascii=False, indent=2)

    # Machine-parseable marker — MUST be the last stdout line.
    print(f"STATIC_SIDECAR={sidecar_path}")

    sys.exit({"OK": 0, "PARTIAL": 3, "SKIPPED": 3, "FAILED": 4}[status])


if __name__ == "__main__":
    main()
