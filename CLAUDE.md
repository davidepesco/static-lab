# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

**static-lab** is a **2nd-level capability repo** in the Deentra / Solare Industriale content system (see the repo-architecture schema): it produces **all static creativities ("creas")** — images (photo/illustration), infographics (chart/schema/diagram/timeline), carousels — for any channel (Webflow, LinkedIn, Meta, TikTok, YouTube thumbnails). Presentations (pptx) are a future extension.

It works **as a function**, with no hidden state:

```
brief.json  →  rendered creas in out_dir  +  <slug>.static.json sidecar  +  stdout marker STATIC_SIDECAR=<abs path>
```

Same brief in → same files out. It is called **downward only** by 1st-level orchestrators (article-lab, topic-lab, other-web-pages) and is opened directly for maintenance or ad-hoc creas. It **never** calls other repos, never writes to Webflow, never publishes, never reads the caller's internals. **Generated creas never enter git** — standalone output goes to the gitignored `out/`; orchestrated output goes to the caller's `run_dir` via the brief's `out_dir`.

## Two modes

- **Mode 1 — brief in, creas out** (the function): the caller has already written the `brief.json`, prompts included. Entry: `python scripts\render_brief.py <brief>` or the `/render-brief` skill. Prompts are **never modified** here.
- **Mode 2 — request in, creas out** (`/crea` skill): the user asks in natural language ("crea un'infografica su…"); the skill **writes the prompt** following `docs/prompt-guide.md` (the single source of truth on how to write prompts per crea type — structure, palette hexes, surface-fill rules, text-in-image rules), composes the brief in `out\<slug>\brief.json`, then runs Mode 1 on it. Mode 2 is the only place in this repo where prompts get written. **`/crea` with no arguments opens the browser command builder** `tools/crea-builder.html` (single-file, dependency-free — same pattern as article-lab's `article-upgrade-command-builder.html`): the user fills brand / type / size / weight / format / slides / description, clicks *Copia comando*, and pastes back the canonical flag form `/crea --brand=… --type=… --size=WxH --max-kb=… --format=… [--slides=N] "<descrizione>"`. Explicit flags always win over natural-language inference.

## The seam (what lives here vs. in the caller)

- **Orchestrated flows**: brief-*making* stays with the caller (article-lab's `image-prompt` / `inline-visuals`, topic-lab's brief-makers) — they decide *what* to depict and write the full prompt, palette hexes baked in. Callers' prompt-makers can align to `docs/prompt-guide.md`.
- **Rendering lives here**: the OpenAI `gpt-image-2` call + compression ladder (ported from article-lab's `image-gen` / `inline-visuals-gen` render steps).
- Identity (`brand`) travels in the brief — **no `character` field: static creas have no voice.** Small facts (`facts.palette`) arrive embedded verbatim (provenance only in v1 — the renderer never injects them into prompts). Heavy brand assets (logos, fonts) would be read via the sibling path `..\brand-<id>\` resolved from `brand` — reserved, not used by v1.

## How to run it

Single render entry point (cwd = this repo root):

```
python scripts\render_brief.py <path-to-brief.json> [--dry-run] [--skip-existing] [--only=id1,id2]
```

- `--dry-run` — validate the brief only, no network, no OPENAI_API_KEY needed.
- `--skip-existing` — don't re-render files that already exist (saves generation cost; they count as delivered with `SKIPPED_EXISTS`).
- `--only=` — render a subset of **crea ids** (retry just the failed ones after a `PARTIAL`).

Requirements: Python 3.8+, Pillow (`pip install Pillow`), `OPENAI_API_KEY` in env (fallback: `KEY=VALUE` lines in `<repo_root>\.env`, gitignored). Callers typically export the key before dispatching (article-lab sources `.env_<site>`).

## Input contract (brief.json, `brief_version` "1")

Machine-readable schema: `schema/brief.schema.json`. Worked examples: `schema/examples/` (hero image, infographic, carousel).

```json
{
  "brief_version": "1",
  "brand": "deentra | solareindustriale | <future-brand-id>",
  "source": { "type": "article | topic | page | adhoc", "ref": "<url or path or label>" },
  "out_dir": "<abs path — caller's run_dir subfolder, or static-lab's out\\<slug>\\ for standalone>",
  "facts": { "palette": { "primary": "#01A75B" }, "constants": [] },
  "payload": {
    "slug": "<kebab-case job slug>",
    "creas": [
      {
        "id": "hero",                       // unique in the brief
        "type": "image",                    // image | infographic | carousel
        "prompt": "<full English prompt>",  // image/infographic; carousels use slides[].prompt
        "width": 1920, "height": 1088,     // ÷16, aspect 1:3..3:1, max 3840×2160
        "format": "auto",                   // auto | webp | jpeg (never PNG)
        "max_bytes": 400000,                // hard cap PER FILE
        "alt": "<Italian alt>", "caption": null,
        "target": "main-image",             // opaque caller tag, echoed in sidecar (e.g. CMS field)
        "channel": "webflow"                // webflow | li | meta | tt | yt — informational
      },
      {
        "id": "ig-carousel",
        "type": "carousel",                 // ONE crea = N slides, shared technical params
        "width": 1088, "height": 1360,
        "slides": [
          { "id": "slide-1", "prompt": "<cover prompt>", "alt": "…" },
          { "id": "slide-2", "prompt": "<content prompt>", "alt": "…" }
        ]
      }
    ]
  }
}
```

Common sizes (÷16): `1920×1088` 16:9 · `1088×1088` square · `1088×1360` 4:5 · `1088×1920` 9:16.

## Output contract

1. **Files** in `out_dir`: `<slug>-<creaId>.webp|jpg` (image/infographic) · `<slug>-<creaId>-<slideId>.webp|jpg` (carousel slides). Deterministic names — re-runs overwrite.
2. **Sidecar** `<slug>.static.json` in `out_dir`:
   ```json
   {
     "status": "OK | PARTIAL | SKIPPED | FAILED",
     "artifacts": [ "<abs paths of delivered files>" ],
     "meta": {
       "capability": "static", "brand": "...", "slug": "...", "source": { },
       "model": "gpt-image-2",
       "creas": [ { "id", "type", "status", "width", "height", "alt", "caption", "target", "channel",
                    "files": [ { "slide_id?", "status", "path", "format", "bytes", "quality", "alt?", "error" } ] } ],
       "counts": { "creas", "creas_ok", "files" }, "duration_ms": 0
     }
   }
   ```
3. **Stdout marker, last line**: `STATIC_SIDECAR=<abs path>` — what the caller parses (same mechanism as motion-video-lab's `YOUTUBE_SIDECAR=`). The caller reads **only the sidecar**.

Exit codes: `0` OK · `3` PARTIAL/SKIPPED · `2` validation error (no sidecar written) · `4` FAILED.

## Critical gotchas

- **One OpenAI call per file, never auto-retry the generation** — it costs money (~$0.04+/image). Only the compression ladder retries (WebP q=85→45, then JPEG q=85→45). To retry after a `PARTIAL`, re-run with `--only=<failed crea ids>`.
- **The byte cap is hard and per-file.** If JPEG q=45 still exceeds `max_bytes`, the file FAILS with measured sizes — never accept-and-warn.
- **Dimensions must be ÷16** (gpt-image-2 flexible native size) — that's why "16:9" is 1920×1088 and squares are 1088, not 1080/1080. Validation rejects the rest.
- **Never edit prompts in Mode 1.** If an orchestrated crea looks off-brand, the fix belongs in the **caller's** brief-maker. In Mode 2, prompt edits happen in the ad-hoc brief and re-render with `--only=`.
- **Carousel consistency comes from the prompt, not the model**: each slide is an independent generation — the design-system clause must be repeated verbatim in every slide prompt (see `docs/prompt-guide.md`).
- **Sibling paths, never user-absolute paths in code/docs** — refer to `..\brand-<id>\` etc. relative to this repo root (the MauroBonomi stale-path lesson from article-lab).
- **Marker discipline**: `STATIC_SIDECAR=` must stay the **last stdout line**; diagnostics go to stderr or above the marker.

## When to update what

- Render behavior (API call, ladder, sidecar shape) → `scripts/render_brief.py` (keep `schema/brief.schema.json` + this file in sync).
- How prompts should be written (styles, palette, per-type structure) → `docs/prompt-guide.md` — never duplicate those rules in the skills.
- Mode 2 flow (parameter resolution, brief composition) → `.claude/skills/crea/SKILL.md`.
- Mode 1 wrapper → `.claude/skills/render-brief/SKILL.md`.
- Contract evolution → bump `brief_version`, keep v1 accepted during migration.
- New crea type (e.g. `pptx`) → new type in the script + schema + a prompt-guide section; may split into its own repo later without breaking consumers (callers only see the envelope).
