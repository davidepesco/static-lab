---
name: render-brief
description: "Renderizza un brief.json di static-lab (standard 2nd-level envelope) in asset statici — foto, illustrazioni, chart, slide carosello — via scripts/render_brief.py: una chiamata gpt-image-2 per asset a size nativa (lati ÷16), ladder di compressione WebP→JPEG sotto max_bytes, sidecar <slug>.static.json + marker STATIC_SIDECAR=. Accetta un path a un brief esistente OPPURE compone un brief ad-hoc da prompt+size forniti a mano (uso one-off: 'genera una grafica/foto'). Usa quando: 'render brief', 'genera asset dal brief', 'crea una grafica', 'crea una foto/illustrazione', 'render-brief'."
---

# render-brief

Thin interactive wrapper around the repo's single function: `scripts/render_brief.py`. Two modes.

## Mode 1 — brief path provided (the normal, orchestrated path)

Input: an absolute path to a `brief.json` (typically written by a 1st-level orchestrator into its own run_dir).

1. Validate first, free: `python scripts\render_brief.py <brief> --dry-run` (cwd = this repo root). If validation fails, report the `VALIDATION:` lines and stop — do not guess-fix someone else's brief; the fix belongs to the caller.
2. Ensure `OPENAI_API_KEY` is in env (fallback `.env` in repo root is handled by the script). If absent → stop with the error, don't hunt for keys elsewhere.
3. Run for real: `python scripts\render_brief.py <brief>` (add `--skip-existing` if the user asks to reuse previous renders, `--only=<ids>` to retry a subset).
4. Capture stdout; parse the **last line** `STATIC_SIDECAR=<abs path>`; read the sidecar.
5. Report: overall `status`, per-asset table (id · status · size KB · quality · path), and the sidecar path. On `PARTIAL`, list the failed ids and the ready-to-paste retry command with `--only=`.

## Mode 2 — no brief, just a request ("crea una grafica/foto…")

The user supplies at minimum a prompt idea; you compose a minimal ad-hoc brief, then run Mode 1 on it.

1. Resolve parameters (ask only if genuinely ambiguous):
   - `brand` — required (`deentra` | `solareindustriale`); pick from context if obvious.
   - `prompt` — write the full English generation prompt from the user's request. Bake brand palette hexes in **only if the user wants brand styling** (deentra: green `#01A75B` + yellow `#FFD033`; solare: green `#006B1F` + yellow `#FFD033`, purple CTA `#8F00FF`).
   - `width`/`height` — must be ÷16, aspect 1:3..3:1, max 3840×2160. Nudge common requests to the nearest valid size: 16:9 → 1920×1088 · square → 1088×1088 · 9:16 → 1088×1920 · 4:5 portrait → 1088×1360.
   - `max_bytes` — default 400000 unless the user states a cap.
   - `type` — photo | illustration | chart | carousel-slide, from intent.
2. Write the brief to `out\adhoc-<slug>\brief.json` with `source: {"type": "adhoc", "ref": "<short label>"}`, `out_dir` = that same folder (absolute), a slug derived from the subject, one asset per requested creative.
3. Run Mode 1 steps 2–5 on it.

## Invariants (from CLAUDE.md — do not violate)

- Never modify a prompt inside an existing brief; never auto-retry a failed generation (money) — offer the `--only=` retry command instead.
- `STATIC_SIDECAR=` stays the last stdout line of the script; don't echo anything after capturing it.
- Standalone/ad-hoc output goes under `out\` (gitignored), never the repo root.
