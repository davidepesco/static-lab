# static-lab

**All static creativities, as a function.** 2nd-level capability repo of the Deentra / Solare Industriale content system: photos, illustrations, charts, carousel slides (pptx reserved) for Webflow, LinkedIn, Meta, TikTok, YouTube.

```
brief.json ──▶ python scripts/render_brief.py ──▶ assets in out_dir
                                                  <slug>.static.json   (sidecar)
                                                  STATIC_SIDECAR=<path> (stdout, last line)
```

- **Input**: one `brief.json` — standard envelope (`brief_version, brand, character, source, out_dir, facts`) + payload `{slug, assets[]}` where each asset = `id · type · prompt · width×height (÷16) · format · max_bytes · alt/caption · target · channel · group`. Schema in [`schema/brief.schema.json`](schema/brief.schema.json), examples in [`schema/examples/`](schema/examples/).
- **Engine**: OpenAI `gpt-image-2`, native flexible size (no crop/upscale), WebP→JPEG compression ladder under a hard byte cap (default 400 KB). One generation call per asset, no auto-retry.
- **Output**: `<slug>-<assetId>.webp|jpg` + sidecar + marker. The caller reads only the sidecar.
- **Callers**: article-lab, topic-lab, other-web-pages — brief-*making* (prompts) stays with them; this repo only renders.

Quick start:

```
pip install Pillow
set OPENAI_API_KEY=sk-...            # or put it in .env (gitignored)
python scripts\render_brief.py schema\examples\brief.hero.json --dry-run
```

Full contract, gotchas and seam rules: [`CLAUDE.md`](CLAUDE.md).
