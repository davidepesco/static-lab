# static-lab

**All static creativities ("creas"), as a function.** 2nd-level capability repo of the Deentra / Solare Industriale content system: images, infographics, carousels for Webflow, LinkedIn, Meta, TikTok, YouTube.

```
brief.json ──▶ python scripts/render_brief.py ──▶ creas in out_dir
                                                  <slug>.static.json    (sidecar)
                                                  STATIC_SIDECAR=<path> (stdout, last line)
```

**Input** — one `brief.json` (standard envelope: `brief_version, brand, source, out_dir, facts` — no character, creas have no voice) + payload `{slug, creas[]}`:

| Field | Meaning |
|---|---|
| `type` | `image` (photo/illustration) · `infographic` (chart/schema/diagram) · `carousel` (one crea, 2–10 `slides[]`) |
| `prompt` | full English generation prompt, authoritative (per-slide for carousels) |
| `width×height` | native gpt-image-2 size, ÷16 — `1920×1088`, `1088×1088`, `1088×1360`, `1088×1920` |
| `format` / `max_bytes` | `auto\|webp\|jpeg` · hard per-file weight cap (default 400 KB) |
| `alt` `caption` `target` `channel` | pass-through metadata echoed in the sidecar |

Schema: [`schema/brief.schema.json`](schema/brief.schema.json) · examples: [`schema/examples/`](schema/examples/).

**Two modes**
- **Mode 1** (`/render-brief` or the script): a caller-written brief → rendered creas. Prompts never touched.
- **Mode 2** (`/crea`): describe the crea in natural language → the skill writes the prompt per [`docs/prompt-guide.md`](docs/prompt-guide.md), composes the brief in gitignored `out/<slug>/`, renders it. `/crea` with no arguments opens the browser builder [`tools/crea-builder.html`](tools/crea-builder.html), which collects every input and emits the `/crea --brand=… --type=… --size=… --max-kb=… --format=… [--slides=N] "<descrizione>"` command to paste back.

**Output** — `<slug>-<creaId>[-<slideId>].webp|jpg` + sidecar + `STATIC_SIDECAR=` marker. Callers read only the sidecar. Generated creas are never committed (`out/` is gitignored).

Quick start:

```
pip install Pillow
set OPENAI_API_KEY=sk-...            # or put it in .env (gitignored)
python scripts\render_brief.py schema\examples\brief.carousel.json --dry-run
```

Full contract, seam rules and gotchas: [`CLAUDE.md`](CLAUDE.md).
