# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

**static-lab** is a **2nd-level capability repo** in the Deentra / Solare Industriale content system (see the repo-architecture schema): it produces **all static creativities** — photos, illustrations, charts/infographics, carousel slides (and, later, presentations) — for any channel (Webflow, LinkedIn, Meta, TikTok, YouTube thumbnails).

It works **as a function**, with no hidden state:

```
brief.json  →  rendered assets in out_dir  +  <slug>.static.json sidecar  +  stdout marker STATIC_SIDECAR=<abs path>
```

Same brief in → same artifacts out. It is called **downward only** by 1st-level orchestrators (article-lab, topic-lab, other-web-pages) and is opened directly only for maintenance or ad-hoc one-off renders. It **never** calls other repos, never writes to Webflow, never publishes, never reads the caller's internals.

## The seam (what lives here vs. in the caller)

- **Brief-*making* stays with the caller.** article-lab's `image-prompt` / `inline-visuals` (and topic-lab's brief-makers) decide *what* to depict and write the full prompt — palette hexes, style constraints, text-in-image, everything — **baked into the prompt string**. static-lab **never modifies a prompt**.
- **Rendering lives here.** The OpenAI `gpt-image-2` call + the compression ladder (ported from article-lab's `image-gen` / `inline-visuals-gen` render steps).
- Identity (`brand`, `character`) travels in the brief; small facts (`facts.palette`, …) arrive **embedded verbatim** by the orchestrator (provenance + future native chart rendering — the renderer does not consume them in v1); heavy brand assets (logos, fonts) would be read via the sibling path `..\brand-<id>\` resolved from the brief's `brand` field — reserved, not used by v1.

## How to run it

Single entry point (cwd = this repo root):

```
python scripts\render_brief.py <path-to-brief.json> [--dry-run] [--skip-existing] [--only=id1,id2]
```

- `--dry-run` — validate the brief only, no network, no OPENAI_API_KEY needed.
- `--skip-existing` — don't re-render assets whose output file already exists (saves generation cost on re-runs; they count as delivered in the sidecar with status `SKIPPED_EXISTS`).
- `--only=` — render a subset of asset ids (retry just the failed ones after a `PARTIAL`).

Requirements: Python 3.8+, Pillow (`pip install Pillow`), `OPENAI_API_KEY` in env (fallback: `KEY=VALUE` lines in `<repo_root>\.env`, gitignored). Callers typically export the key before dispatching (article-lab sources `.env_<site>`).

Interactive use: the `/render-brief` skill (`.claude/skills/render-brief/SKILL.md`) wraps the script — give it a brief path, or just a prompt + size and it composes an ad-hoc brief first.

## Input contract (brief.json, `brief_version` "1")

Machine-readable schema: `schema/brief.schema.json`. Worked examples: `schema/examples/` (hero, body-visuals batch, carousel).

Standard envelope header (identical across all 2nd-level repos):

```json
{
  "brief_version": "1",
  "brand": "deentra | solareindustriale | <future-brand-id>",
  "character": "davide | federico | marco | null",
  "source": { "type": "article | topic | page | adhoc", "ref": "<url or path or label>" },
  "out_dir": "<abs path — usually a subfolder of the caller's run_dir>",
  "facts": { "palette": { "primary": "#01A75B" }, "voice": null, "constants": [] },
  "payload": { }
}
```

static-lab payload — a **batch of assets** (hero = 1 asset, body visuals = 2–3, carousel = N slides sharing a `group`):

```json
"payload": {
  "slug": "<kebab-case job slug>",
  "assets": [
    {
      "id": "hero",                     // unique in the brief; names the file <slug>-<id>.<ext>
      "type": "photo",                  // photo | illustration | chart | carousel-slide | pptx (reserved)
      "prompt": "<full English prompt, authoritative>",
      "width": 1920, "height": 1088,   // native gpt-image-2 size: sides ÷16, aspect 1:3..3:1, max 3840×2160
      "format": "auto",                 // auto | webp | jpeg (auto = WebP ladder, then JPEG; never PNG)
      "max_bytes": 400000,              // hard cap, ladder must land under it
      "alt": "<Italian SEO alt>", "caption": null,
      "target": "main-image",           // opaque caller tag, echoed in the sidecar (e.g. CMS field)
      "channel": "webflow",             // webflow | li | meta | tt | yt — informational
      "group": null                     // groups slides of one carousel
    }
  ]
}
```

## Output contract

1. **Assets** written into `out_dir` as `<slug>-<assetId>.webp|jpg` (deterministic names — a re-run on the same brief overwrites).
2. **Sidecar** `<slug>.static.json` in `out_dir`:
   ```json
   {
     "status": "OK | PARTIAL | SKIPPED | FAILED",
     "artifacts": [ "<abs paths of delivered files>" ],
     "meta": {
       "capability": "static", "brand": "...", "slug": "...", "source": { },
       "model": "gpt-image-2",
       "assets": [ { "id", "status", "path", "format", "width", "height", "bytes", "quality", "alt", "caption", "target", "channel", "group", "error" } ],
       "counts": { "total", "ok", "failed" }, "duration_ms": 0
     }
   }
   ```
3. **Stdout marker, last line**: `STATIC_SIDECAR=<abs path>` — what the caller parses (same mechanism as motion-video-lab's `YOUTUBE_SIDECAR=`). The caller reads **only the sidecar**, never this repo's internals.

Exit codes: `0` OK · `3` PARTIAL/SKIPPED · `2` validation error (no sidecar written) · `4` FAILED.

## Critical gotchas

- **One OpenAI call per asset, never auto-retry the generation** — it costs money (~$0.04+/image). Only the compression ladder retries (WebP q=85→45, then JPEG q=85→45). To retry failed assets after a `PARTIAL`, re-run with `--only=<failed ids>`.
- **The byte cap is hard.** If JPEG q=45 still exceeds `max_bytes`, the asset FAILS with measured sizes — never accept-and-warn.
- **Dimensions must be ÷16** (gpt-image-2 flexible native size). That's why the "16:9" sizes are 1920×1088 and 1088×1088 for squares — validation rejects e.g. 1080.
- **Never edit prompts.** No palette injection, no translation, no "improvements". If a creative looks off-brand, the fix belongs in the **caller's** brief-maker.
- **Sibling paths, never user-absolute paths in code/docs** — the repo lives beside its siblings under `Repository\`; refer to `..\brand-<id>\` etc. relative to this repo root (the MauroBonomi stale-path lesson from article-lab).
- **Marker discipline**: `STATIC_SIDECAR=` must stay the **last stdout line**; diagnostics go to stderr or above the marker.
- `out/` is the default workspace for standalone/ad-hoc runs and is **gitignored** — orchestrated runs write into the caller's `run_dir` via `out_dir` instead.

## When to update what

- Render behavior (API call, ladder, sidecar shape) → `scripts/render_brief.py` (and keep `schema/brief.schema.json` + this file in sync).
- Contract evolution → bump `brief_version`, keep v1 accepted during migration.
- Interactive wrapper behavior → `.claude/skills/render-brief/SKILL.md`.
- New creative capability (native chart rendering, pptx) → new `type` handling in the script; `pptx` may split into its own repo later without breaking consumers (callers only see the envelope).
