---
name: crea
description: "Mode 2 di static-lab — l'utente CHIEDE una crea in linguaggio naturale ('crea una foto/infografica/carosello su…') e questa skill SCRIVE il prompt di generazione seguendo docs/prompt-guide.md per la struttura e il submodule pinnato vendor\\brand-<id>\\ per lo stile (palette, pairing, voce — mai hardcoded qui), compone il brief.json (envelope standard) in out\\<slug>\\ e lo renderizza via scripts/render_brief.py. Invocata SENZA argomenti apre il command builder browser (tools/crea-builder.html) dove l'utente compila tutti gli input e copia il comando /crea con i flag (--brand --type --size --max-kb --format --slides). Risolve brand, tipo (image | infographic | carousel) e parametri tecnici (size ÷16, max_bytes). Usa quando: 'crea una grafica', 'fammi una foto per…', 'genera un'infografica', 'carosello per Instagram/LinkedIn', 'crea', senza un brief già pronto."
---

# crea (Mode 2 — request in, crea out)

The user describes what they want; this skill turns it into a rendered crea. It is the ONLY place in static-lab where prompts are *written* — and it writes them from two sources, both read before writing any prompt:

1. **`docs/prompt-guide.md`** — the single source of truth for per-type prompt *structure* (anatomy, text-in-image rules, sizes, negatives).
2. **The brand submodule `vendor\brand-<id>\`** (pinned checkout resolved from `brand` — ops manual: `docs/submodules-howto.md` in motion-video-lab) — the single source of truth for *style*: palette hexes, pairing rules and bans from `visual\tokens.md` (the DTCG tokens in `tokens\` win if they disagree); tone and wording of visible Italian text from `voice\` and `messaging\`. **No palette hex or style rule is ever hardcoded in static-lab.**

## Step 0 — No arguments? Open the builder

If `/crea` is invoked **without any argument** (no flags, no description), do NOT start asking questions in the terminal. Open the browser command builder and stop:

```powershell
Start-Process "file:///<repo_root path with / separators>/tools/crea-builder.html"
```

Tell the user: compila i parametri nel builder, clicca **Copia comando** e incolla qui il comando `/crea …` generato. (Fallback if the browser can't open: one `AskUserQuestion` round covering brand / type / size, then proceed.)

The builder emits the canonical flag form:

```
/crea --brand=<deentra|solareindustriale> --type=<image|infographic|carousel> --size=<WxH> --max-kb=<N> --format=<auto|webp|jpeg> [--slides=<2..10>] "<descrizione in italiano>"
```

## Step 1 — Resolve the parameters

Explicit flags (from the builder or typed by hand) **win**; anything missing is inferred from the natural-language request. Ask **only** what is genuinely ambiguous, in one `AskUserQuestion` round at most:

| Param | Flag | How to resolve without flag |
|---|---|---|
| `brand` | `--brand=` | required: `deentra` \| `solareindustriale` \| other brand id mounted at `vendor\brand-<id>\`. Infer from context; ask if unclear. |
| `type` | `--type=` | from intent: photo/picture/illustration → `image` · chart/schema/diagram/timeline/process → `infographic` · carousel/slides/swipe post → `carousel` |
| `width×height` | `--size=WxH` | from the channel/aspect asked. Must be ÷16: 16:9 → `1920×1088` · square → `1088×1088` · 4:5 → `1088×1360` · 9:16 → `1088×1920`. Nudge invalid requests to the nearest valid size and say so. |
| `max_bytes` | `--max-kb=` (KB → ×1000) | default `400000`; override only if the user states a cap |
| `format` | `--format=` | default `auto` |
| slide count | `--slides=` | carousel only: from the request; default 3 (cover + content + CTA), max 10 |

The quoted trailing string is the **description**: the subject, message and any exact text the crea must show (the builder appends optional notes as `. Note: …`).

## Step 2 — Read the brand facet, then write the prompt(s)

First read the brand's style sources (pinned submodule, read-only — NEVER edit inside `vendor\`):
- **`vendor\brand-<id>\visual\tokens.md`** — role hexes (primary/accent/CTA/field/ink), pairing rules (which text color on which surface), bans (colors the brand forbids — never use them, not even in negatives). If the narrative disagrees with the DTCG JSON in `vendor\brand-<id>\tokens\`, the tokens win.
- **`vendor\brand-<id>\voice\tone-band.md`**, **`voice\terminology.md`**, **`messaging\`** — only when the crea shows text (infographic labels, carousel headlines/CTA): tone and preferred wording for the visible Italian strings.

If `vendor\brand-<id>\` is missing or empty, STOP: the submodule is not initialized — tell the user to run `git submodule update --init` (never invent a palette).

Then read `docs/prompt-guide.md` and follow the section for the resolved type:
- `image` → photographic structure (mode, subject, light, camera, micro-imperfections, negatives, "no text").
- `infographic` → flat vector structure, brand hexes with the brand's pairing rules, every visible Italian label quoted exactly.
- `carousel` → one design-system clause repeated **verbatim** in every slide prompt; slide roles cover/content/CTA; per-slide exact text.

Write Italian `alt` for each crea (per-slide for carousels).

## Step 3 — Compose the brief

Write `out\<slug>\brief.json` (slug: kebab-case from the subject) with the standard envelope:
- `brief_version: "1"`, `brand`, `source: {"type": "adhoc", "ref": "<short label of the request>"}`
- `out_dir`: the **absolute** path of that same `out\<slug>\` folder (gitignored — creas never enter git)
- `facts.palette`: the brand palette hexes (verbatim from `vendor\brand-<id>\visual\tokens.md`, provenance only — the renderer never injects them)
- `payload.creas[]`: one crea per requested deliverable, per `schema/brief.schema.json`

## Step 4 — Render and report

Run Mode 1 exactly as the `render-brief` skill does (dry-run → real run → parse `STATIC_SIDECAR=` → read sidecar). Then show the user: the files produced (paths, sizes), the prompt(s) used (so they can ask for tweaks), and — on `PARTIAL` — the `--only=` retry command.

If the user asks for a variation ("più chiara", "cambia il titolo"), edit the prompt in the existing `out\<slug>\brief.json` and re-render **only that crea** with `--only=<id>` (never re-render untouched creas — generations cost money).

## Invariants

- Prompts follow the guide for structure; palette hexes, pairing rules and voice come from the pinned brand submodule `vendor\brand-<id>\` at prompt-writing time, baked into the prompt text (the renderer never injects them). Nothing style-related is hardcoded in static-lab; brand changes arrive via pin bumps, never by editing `vendor\`.
- One generation call per file; no auto-retry; re-renders always via `--only=`.
- Everything lands under `out\` (gitignored). Never write to the repo root, never commit creas.
