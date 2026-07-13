---
name: crea
description: "Mode 2 di static-lab — l'utente CHIEDE una crea in linguaggio naturale ('crea una foto/infografica/carosello su…') e questa skill SCRIVE il prompt di generazione seguendo docs/prompt-guide.md, compone il brief.json (envelope standard) in out\\<slug>\\ e lo renderizza via scripts/render_brief.py. Risolve brand, tipo (image | infographic | carousel) e parametri tecnici (size ÷16, max_bytes) dalla richiesta. Usa quando: 'crea una grafica', 'fammi una foto per…', 'genera un'infografica', 'carosello per Instagram/LinkedIn', 'crea', senza un brief già pronto."
---

# crea (Mode 2 — request in, crea out)

The user describes what they want; this skill turns it into a rendered crea. It is the ONLY place in static-lab where prompts are *written* — and it writes them by following **`docs/prompt-guide.md`** (read it before writing any prompt; it is the single source of truth for per-type prompt structure, palette hexes, surface-fill rules, text-in-image rules).

## Step 1 — Resolve the parameters

From the user's request, resolve (ask **only** what is genuinely ambiguous, in one `AskUserQuestion` round at most):

| Param | How to resolve |
|---|---|
| `brand` | required: `deentra` \| `solareindustriale` \| other brand id with a sibling `..\brand-<id>\` repo. Infer from context; ask if unclear. |
| `type` | from intent: photo/picture/illustration → `image` · chart/schema/diagram/timeline/process → `infographic` · carousel/slides/swipe post → `carousel` |
| `width×height` | from the channel/aspect asked. Must be ÷16: 16:9 → `1920×1088` · square → `1088×1088` · 4:5 → `1088×1360` · 9:16 → `1088×1920`. Nudge invalid requests to the nearest valid size and say so. |
| `max_bytes` | default `400000`; override only if the user states a cap |
| `format` | default `auto` |
| slide count | carousel only: from the request; default 3 (cover + content + CTA), max 10 |

## Step 2 — Write the prompt(s)

Read `docs/prompt-guide.md` and follow the section for the resolved type:
- `image` → photographic structure (mode, subject, light, camera, micro-imperfections, negatives, "no text").
- `infographic` → flat vector structure, palette hexes with surface-fill rule, every visible Italian label quoted exactly.
- `carousel` → one design-system clause repeated **verbatim** in every slide prompt; slide roles cover/content/CTA; per-slide exact text.

Write Italian `alt` for each crea (per-slide for carousels).

## Step 3 — Compose the brief

Write `out\<slug>\brief.json` (slug: kebab-case from the subject) with the standard envelope:
- `brief_version: "1"`, `brand`, `source: {"type": "adhoc", "ref": "<short label of the request>"}`
- `out_dir`: the **absolute** path of that same `out\<slug>\` folder (gitignored — creas never enter git)
- `facts.palette`: the brand palette hexes (verbatim from the prompt-guide table)
- `payload.creas[]`: one crea per requested deliverable, per `schema/brief.schema.json`

## Step 4 — Render and report

Run Mode 1 exactly as the `render-brief` skill does (dry-run → real run → parse `STATIC_SIDECAR=` → read sidecar). Then show the user: the files produced (paths, sizes), the prompt(s) used (so they can ask for tweaks), and — on `PARTIAL` — the `--only=` retry command.

If the user asks for a variation ("più chiara", "cambia il titolo"), edit the prompt in the existing `out\<slug>\brief.json` and re-render **only that crea** with `--only=<id>` (never re-render untouched creas — generations cost money).

## Invariants

- Prompts follow the guide; palette hexes come from the guide's table, baked into the prompt text (the renderer never injects them).
- One generation call per file; no auto-retry; re-renders always via `--only=`.
- Everything lands under `out\` (gitignored). Never write to the repo root, never commit creas.
