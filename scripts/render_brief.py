#!/usr/bin/env python3
"""
static-lab — render_brief.py
The repo's single entry point: brief.json in -> rendered creas + sidecar + stdout marker out.

Usage:
    python scripts/render_brief.py <path-to-brief.json> [--dry-run] [--skip-existing] [--only=id1,id2] [--skip-style-lint]

Contract (standard 2nd-level envelope, brief_version "1"):
    IN   brief.json  — header {brief_version, brand, source, out_dir, facts} + payload {slug, creas[]}
         crea types: image | infographic (one prompt -> one file)
                     carousel           (one crea -> N slides, shared technical params)
    OUT  files written into out_dir:
             image/infographic  ->  <slug>-<creaId>.<ext>
             carousel           ->  <slug>-<creaId>-<slideId>.<ext>
         sidecar <slug>.static.json written into out_dir
         stdout LAST line: STATIC_SIDECAR=<abs path to sidecar>

Exit codes:
    0 = OK (every crea fully delivered)   3 = PARTIAL/SKIPPED
    2 = brief validation error            4 = FAILED (nothing delivered)

Environment:
    OPENAI_API_KEY  — required for rendering (not for --dry-run). Explicit env wins;
                      fallback: KEY=VALUE lines in <repo_root>/.env.
    STATIC_VERBOSE=1 — log every compression-ladder attempt to stderr.

Rules (ported from article-lab image-gen / inline-visuals-gen):
    - ONE OpenAI call per file, never auto-retry the generation (it costs money).
      Only the compression ladder retries (WebP q=85..45, then JPEG q=85..45).
    - gpt-image-2 flexible native size: sides divisible by 16, aspect between 1:3 and 3:1,
      max 3840x2160. No crop, no upscale (defensive resize only if API returns odd size).
    - Hard per-crea byte cap (default 400_000, applies to EACH file). Never silently exceeded.
    - Continue-on-failure per crea (and per slide inside a carousel).
    - Prompts are authoritative and NEVER modified here (prompt-making is the caller's
      job — or the /crea skill's, which writes the brief before calling this script).

Style lint (runs during validation, also on --dry-run — no network):
    Every hex color in every prompt must be a color of the brief's brand, read from the
    brand's DTCG token SOURCES at the pinned submodule vendor/brand-<brand>/tokens/**/*.json
    (the sources carry the scope annotations; the built dist/ files do not — dist/ is
    git-ignored in the brand repos and does not exist in a submodule checkout). A hex is
    rejected when it is not a brand token at all, or when every token carrying it is
    scoped out of general use by its $description ("LOGO ONLY", "VIDEO ONLY",
    "SITE LEGACY", "SITE — ...", "DO NOT use"). facts.palette entries get the same
    check as WARNINGS only (they are provenance, never injected). Missing/empty token
    sources are a HARD validation error (exit 2): with submodules, absence means the
    checkout is not initialized — run `git submodule update --init`.
    Bypass explicitly with --skip-style-lint (e.g. a deviation approved by the brand
    owner) — never silently.
"""

import base64
import io
import json
import os
import re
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
CREA_TYPES = {"image", "infographic", "carousel"}
FORMATS = {"auto", "webp", "jpeg"}
MAX_SLIDES = 10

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


def sanitize_slug(raw):
    s = str(raw or "").strip().lower()
    return "".join(c for c in s if c.isalnum() or c == "-").strip("-")


def check_dims(tag, w, h, errors):
    if not (isinstance(w, int) and isinstance(h, int)):
        errors.append(f"{tag}: width/height must be integers")
        return
    if w % 16 or h % 16:
        errors.append(f"{tag}: {w}x{h} — sides must be divisible by 16 (gpt-image-2 flexible size)")
    if w > MAX_SIDE_W or h > MAX_SIDE_H:
        errors.append(f"{tag}: {w}x{h} exceeds max {MAX_SIDE_W}x{MAX_SIDE_H}")
    if h and not (1 / 3 <= w / h <= 3):
        errors.append(f"{tag}: aspect {w / h:.2f} outside 1:3 .. 3:1")


def validate_brief(brief):
    """Return (slug, out_dir, creas, errors). Structural validation only — no network."""
    errors = []

    if str(brief.get("brief_version", "")) != "1":
        errors.append(f"brief_version must be \"1\" (got {brief.get('brief_version')!r})")
    if not brief.get("brand"):
        errors.append("brand is required")
    out_dir = str(brief.get("out_dir", "")).strip()
    if not out_dir:
        errors.append("out_dir is required (absolute path)")

    payload = brief.get("payload") or {}
    slug = sanitize_slug(payload.get("slug"))
    if not slug:
        errors.append("payload.slug is required (kebab-case)")

    creas = payload.get("creas") or []
    if not isinstance(creas, list) or not creas:
        errors.append("payload.creas must be a non-empty array")
        creas = []

    seen_ids = set()
    for i, c in enumerate(creas):
        tag = f"creas[{i}]"
        cid = sanitize_slug(c.get("id"))
        if not cid:
            errors.append(f"{tag}: id is required (kebab-case)")
        elif cid in seen_ids:
            errors.append(f"{tag}: duplicate id '{cid}'")
        seen_ids.add(cid)

        ctype = c.get("type")
        if ctype not in CREA_TYPES:
            errors.append(f"{tag}: type '{ctype}' not in {sorted(CREA_TYPES)}")

        check_dims(tag, c.get("width"), c.get("height"), errors)

        fmt = c.get("format", "auto")
        if fmt not in FORMATS:
            errors.append(f"{tag}: format '{fmt}' not in {sorted(FORMATS)}")

        mb = c.get("max_bytes", DEFAULT_MAX_BYTES)
        if not isinstance(mb, int) or mb <= 0:
            errors.append(f"{tag}: max_bytes must be a positive integer")

        if ctype == "carousel":
            if c.get("prompt"):
                errors.append(f"{tag}: carousel takes 'slides', not a top-level 'prompt'")
            slides = c.get("slides") or []
            if not isinstance(slides, list) or len(slides) < 2:
                errors.append(f"{tag}: carousel needs slides[] with at least 2 entries")
                slides = []
            if len(slides) > MAX_SLIDES:
                errors.append(f"{tag}: carousel has {len(slides)} slides (max {MAX_SLIDES})")
            seen_slides = set()
            for j, s in enumerate(slides):
                stag = f"{tag}.slides[{j}]"
                sid = sanitize_slug(s.get("id") or f"slide-{j + 1}")
                if sid in seen_slides:
                    errors.append(f"{stag}: duplicate slide id '{sid}'")
                seen_slides.add(sid)
                if not str(s.get("prompt", "")).strip():
                    errors.append(f"{stag}: prompt is required")
        elif ctype in ("image", "infographic"):
            if c.get("slides"):
                errors.append(f"{tag}: 'slides' only allowed on type carousel")
            if not str(c.get("prompt", "")).strip():
                errors.append(f"{tag}: prompt is required")

    return slug, out_dir, creas, errors


# --- Style lint: prompt hexes vs the brand's token sources ---------------------

HEX_RE = re.compile(r"#[0-9A-Fa-f]{8}\b|#[0-9A-Fa-f]{6}\b")
# A token is out of scope for creas when its $description carries a scope marker:
# "LOGO ONLY", "VIDEO ONLY", "SITE LEGACY", a leading "SITE — ...", or "DO NOT".
SCOPE_RE = re.compile(r"\b[A-Z][A-Z-]{2,}\s+(?:ONLY|LEGACY)\b|\bDO NOT\b|^[A-Z][A-Z-]{2,}\s*—")


def _walk_token_values(node, path, out):
    """Collect (hex, dotted_path, description, scoped) from a DTCG token tree."""
    if not isinstance(node, dict):
        return
    if "$value" in node:
        val = node.get("$value")
        if isinstance(val, str):
            desc = str(node.get("$description", ""))
            marker = SCOPE_RE.search(desc)
            for h in HEX_RE.findall(val):
                out.append((h.lower(), path, desc, marker.group(0) if marker else None))
        return
    for k, v in node.items():
        if not str(k).startswith("$"):
            _walk_token_values(v, f"{path}.{k}" if path else str(k), out)


def load_brand_colors(brand):
    """Scan vendor/brand-<brand>/tokens/**/*.json (DTCG sources in the pinned
    submodule — they carry the scope annotations, the built dist/ does not).
    Returns (colors, tokens_dir) where colors maps lowercased hex ->
    {"paths": [...], "scope": marker or None}. A hex carried by ANY scoped token
    is treated as scoped (strict). Empty dict if nothing found."""
    tokens_dir = os.path.normpath(os.path.join(REPO_ROOT, "vendor", f"brand-{brand}", "tokens"))
    colors = {}
    if not os.path.isdir(tokens_dir):
        return colors, tokens_dir
    for root, _dirs, files in os.walk(tokens_dir):
        for fn in files:
            if not fn.endswith(".json"):
                continue
            fpath = os.path.join(root, fn)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    tree = json.load(f)
            except (OSError, json.JSONDecodeError):
                vlog(f"style lint: cannot read {fpath}, skipping file")
                continue
            found = []
            _walk_token_values(tree, "", found)
            rel = os.path.relpath(fpath, tokens_dir)
            for h, tpath, _desc, marker in found:
                entry = colors.setdefault(h, {"paths": [], "scope": None})
                entry["paths"].append(f"{rel}:{tpath}")
                if marker and not entry["scope"]:
                    entry["scope"] = marker
    return colors, tokens_dir


def lint_style(brief, creas):
    """Check every prompt hex against the brand's token colors.
    Returns (errors, warnings). Missing token sources -> HARD error (with
    submodules, absence means the checkout is not initialized, not a
    legitimate brand-without-repo state)."""
    brand = str(brief.get("brand") or "").strip()
    colors, tokens_dir = load_brand_colors(brand)
    if not colors:
        return [f"no color tokens found at {tokens_dir} - brand submodule not "
                f"initialized? Run: git submodule update --init"], []

    def check(tag, text, sink):
        for h in HEX_RE.findall(str(text or "")):
            info = colors.get(h.lower())
            if info is None:
                sink.append(f"{tag}: {h} is not a color of brand '{brand}' (no token in {tokens_dir})")
            elif info["scope"]:
                sink.append(f"{tag}: {h} is scoped '{info['scope']}' for brand '{brand}' "
                            f"({info['paths'][0]}) — not usable in creas")

    errors = []
    for i, c in enumerate(creas):
        tag = f"creas[{i}]"
        if c.get("type") == "carousel":
            for j, s in enumerate(c.get("slides") or []):
                check(f"{tag}.slides[{j}]", s.get("prompt"), errors)
        else:
            check(tag, c.get("prompt"), errors)

    warnings = []
    palette = (brief.get("facts") or {}).get("palette") or {}
    if isinstance(palette, dict):
        for k, v in palette.items():
            check(f"facts.palette.{k}", v, warnings)
    return errors, warnings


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


def render_file(api_key, prompt, crea, out_dir, filename_stem, skip_existing):
    """Generate + compress + save one file. Returns a file-entry dict (status OK/SKIPPED_EXISTS/FAILED)."""
    entry = {"status": None, "path": None, "format": None, "bytes": None, "quality": None,
             "width": crea["width"], "height": crea["height"], "error": None}

    if skip_existing:
        for ext in ("webp", "jpg"):
            p = os.path.join(out_dir, f"{filename_stem}.{ext}")
            if os.path.isfile(p):
                entry.update(status="SKIPPED_EXISTS", path=os.path.abspath(p),
                             bytes=os.path.getsize(p), format="WEBP" if ext == "webp" else "JPEG")
                print(f"Skipped ({filename_stem}): exists at {entry['path']}")
                return entry

    try:
        img = openai_generate(api_key, prompt.strip(), crea["width"], crea["height"])
        blob, fmt, q = compress(img, crea.get("format", "auto"), crea.get("max_bytes", DEFAULT_MAX_BYTES))
        ext = "webp" if fmt == "WEBP" else "jpg"
        abs_path = os.path.abspath(os.path.join(out_dir, f"{filename_stem}.{ext}"))
        with open(abs_path, "wb") as fh:
            fh.write(blob)
        entry.update(status="OK", path=abs_path, format=fmt, bytes=len(blob), quality=q)
        print(f"Saved: {abs_path} ({fmt}, {len(blob)/1024:.1f} KB, q={q})")
    except RuntimeError as e:
        entry["status"] = "FAILED"
        entry["error"] = str(e)
        print(f"FAILED ({filename_stem}): {e}", file=sys.stderr)
    return entry


def main():
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith("--")}
    paths = [a for a in args if not a.startswith("--")]
    if len(paths) != 1:
        die("usage: render_brief.py <brief.json> [--dry-run] [--skip-existing] [--only=id1,id2] [--skip-style-lint]", 2)
    dry_run = "--dry-run" in flags
    skip_existing = "--skip-existing" in flags
    skip_style_lint = "--skip-style-lint" in flags
    only = None
    for f in flags:
        if f.startswith("--only="):
            only = {s.strip() for s in f[len("--only="):].split(",") if s.strip()}

    brief_path = os.path.abspath(paths[0])
    if not os.path.isfile(brief_path):
        die(f"brief not found: {brief_path}", 2)
    with open(brief_path, "r", encoding="utf-8-sig") as f:
        try:
            brief = json.load(f)
        except json.JSONDecodeError as e:
            die(f"brief is not valid JSON: {e}", 2)

    slug, out_dir, creas, errors = validate_brief(brief)
    if errors:
        for e in errors:
            print(f"VALIDATION: {e}", file=sys.stderr)
        die(f"{len(errors)} validation error(s) in {brief_path}", 2)

    if skip_style_lint:
        print("STYLE: lint bypassed via --skip-style-lint", file=sys.stderr)
    else:
        style_errors, style_warnings = lint_style(brief, creas)
        for w in style_warnings:
            print(f"STYLE: {w}", file=sys.stderr)
        if style_errors:
            for e in style_errors:
                print(f"STYLE: {e}", file=sys.stderr)
            die(f"{len(style_errors)} style lint error(s) in {brief_path} "
                "(prompt hexes vs brand tokens; bypass only with --skip-style-lint)", 2)

    if dry_run:
        n_files = sum(len(c.get("slides") or [None]) for c in creas)
        print(f"Brief OK: {len(creas)} crea(s) / {n_files} file(s), slug={slug}, out_dir={out_dir}")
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

    for c in creas:
        cid = sanitize_slug(c["id"])
        crea_result = {
            "id": cid, "type": c["type"], "status": None,
            "width": c.get("width"), "height": c.get("height"),
            "alt": c.get("alt"), "caption": c.get("caption"),
            "target": c.get("target"), "channel": c.get("channel"),
            "files": [],
        }
        results.append(crea_result)

        if only is not None and cid not in only:
            crea_result["status"] = "SKIPPED_FILTERED"
            continue

        if c["type"] == "carousel":
            for j, s in enumerate(c["slides"]):
                sid = sanitize_slug(s.get("id") or f"slide-{j + 1}")
                fe = render_file(api_key, s["prompt"], c, out_dir, f"{slug}-{cid}-{sid}", skip_existing)
                fe["slide_id"] = sid
                fe["alt"] = s.get("alt")
                crea_result["files"].append(fe)
            ok_n = sum(1 for fe in crea_result["files"] if fe["status"] in ("OK", "SKIPPED_EXISTS"))
            crea_result["status"] = ("OK" if ok_n == len(crea_result["files"])
                                     else "PARTIAL" if ok_n else "FAILED")
        else:
            fe = render_file(api_key, c["prompt"], c, out_dir, f"{slug}-{cid}", skip_existing)
            crea_result["files"].append(fe)
            crea_result["status"] = "OK" if fe["status"] in ("OK", "SKIPPED_EXISTS") else "FAILED"

    attempted = [r for r in results if r["status"] != "SKIPPED_FILTERED"]
    ok = sum(1 for r in attempted if r["status"] == "OK")
    if not attempted:
        status = "SKIPPED"
    elif ok == len(attempted):
        status = "OK"
    elif any(r["status"] in ("OK", "PARTIAL") for r in attempted):
        status = "PARTIAL"
    else:
        status = "FAILED"

    artifacts = [fe["path"] for r in results for fe in r["files"]
                 if fe["status"] in ("OK", "SKIPPED_EXISTS") and fe["path"]]

    sidecar = {
        "status": status,
        "artifacts": artifacts,
        "meta": {
            "capability": "static",
            "brief_version": "1",
            "brand": brief.get("brand"),
            "slug": slug,
            "source": brief.get("source"),
            "model": MODEL,
            "creas": results,
            "counts": {"creas": len(results), "creas_ok": ok, "files": len(artifacts)},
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
