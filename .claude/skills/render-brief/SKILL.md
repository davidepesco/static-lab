---
name: render-brief
description: "Mode 1 di static-lab — renderizza un brief.json GIÀ SCRITTO (standard 2nd-level envelope) in crea statiche via scripts/render_brief.py: una chiamata gpt-image-2 per file a size nativa (lati ÷16), ladder di compressione WebP→JPEG sotto max_bytes, sidecar <slug>.static.json + marker STATIC_SIDECAR=. NON scrive prompt e NON compone brief (per quello usa la skill `crea`). Usa quando: 'render brief', 'renderizza questo brief', 'esegui il brief', 'render-brief', o quando un orchestratore passa un path a brief.json."
---

# render-brief (Mode 1 — the pure function)

Thin wrapper around `scripts/render_brief.py`. Input: an absolute path to an **existing** `brief.json` (written by a 1st-level orchestrator, or by the `/crea` skill). If the user doesn't have a brief and is just asking for a creative, hand off to the **`crea`** skill instead — do not improvise a brief here.

## Steps

1. Validate first, free: `python scripts\render_brief.py <brief> --dry-run` (cwd = this repo root). This includes the **brand style lint** (prompt hexes vs the pinned submodule `vendor\brand-<id>\tokens\`; if it errors with "no color tokens found", the submodule isn't initialized — `git submodule update --init`). If validation fails, report the `VALIDATION:` / `STYLE:` lines and stop — do not guess-fix someone else's brief; the fix belongs to the caller. Never add `--skip-style-lint` on your own initiative — only if the user explicitly says the deviation is approved.
2. Ensure `OPENAI_API_KEY` is in env (fallback `.env` in repo root is handled by the script). If absent → stop with the error, don't hunt for keys elsewhere.
3. Run for real: `python scripts\render_brief.py <brief>` (add `--skip-existing` if the user asks to reuse previous renders, `--only=<creaIds>` to retry a subset).
4. Capture stdout; parse the **last line** `STATIC_SIDECAR=<abs path>`; read the sidecar.
5. Report: overall `status`, per-crea table (id · type · status · files · KB · path), and the sidecar path. On `PARTIAL`, list the failed crea ids and the ready-to-paste retry command with `--only=`.

## Invariants (from CLAUDE.md — do not violate)

- Never modify a prompt inside a brief; never auto-retry a failed generation (money) — offer the `--only=` retry command instead.
- `STATIC_SIDECAR=` stays the last stdout line of the script; don't echo anything after capturing it.
