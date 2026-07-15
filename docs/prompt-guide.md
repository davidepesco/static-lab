# Prompt guide — how to write generation prompts per crea type

Single source of truth for writing `gpt-image-2` prompts in this system. Consumed by the `/crea` skill (Mode 2: user asks for a crea, the prompt gets written here-style), and referenceable by callers' brief-makers (article-lab `image-prompt` / `inline-visuals`, future topic-lab).

## Universal rules (every type)

1. **English, one paragraph, ≤ ~1000 characters.** Longer prompts dilute; the model follows the first concrete instructions best.
2. **One concrete subject per crea.** Name the real-world thing ("a torque wrench on a rail clamp", "a 4-step timeline"), never abstractions ("innovation", "energy of the future").
3. **State the style explicitly and early** — the model defaults to generic stock otherwise.
4. **Text-in-image**: only when the design requires it (infographics, carousel slides). Keep labels **short (≤ 5 words), Italian, and quoted exactly** in the prompt ("Italian labels exactly: 'Domanda', 'Istruttoria', …"). Never rely on the model to invent copy — spell every visible string. For `image` type: always end with "no text".
5. **Palette is baked into the prompt as hex values** — the renderer never injects it — and the hexes are **never hardcoded in this repo**. Before writing any prompt, read the brand facet of the pinned submodule resolved from the brief's `brand`: **`vendor\brand-<id>\visual\tokens.md`** (narrative summary for visual labs; the DTCG JSON in `vendor\brand-<id>\tokens\` is authoritative if they disagree). Take from it, verbatim:
   - the **role hexes** (primary / accent / CTA / field / ink) — use roles as the brand defines them, don't assume every brand has the same set;
   - the **pairing rules** (which text color sits on which surface) — they are brand-specific bindings, not universal rules;
   - the **bans** (hues the brand forbids) — a banned color never appears in a prompt, not even in a negative clause.

   The renderer **enforces** this: `render_brief.py` lints every prompt hex against the brand's token sources and rejects the brief (exit 2, also on `--dry-run`) if a hex is not a brand token or is scoped ("LOGO ONLY", "VIDEO ONLY", …). Copy hexes exactly from the facet — a typo'd hex fails the lint.
6. **Visible Italian text follows the brand voice**: for headlines, labels and CTAs check `vendor\brand-<id>\voice\tone-band.md`, `vendor\brand-<id>\voice\terminology.md` and `vendor\brand-<id>\messaging\` for tone and preferred wording.
7. **No logos, no brand names, no watermarks** in the image (logos get overlaid downstream if ever needed).
8. **Close with negative constraints** — the last sentence lists what to avoid ("no gradients, no 3D, no photo elements" / "no CGI look, no stock-photo gloss, no text").
9. **Sizes** must be ÷16 (gpt-image-2 native flexible size). Standard picks: `1920×1088` (16:9 — Webflow hero/body), `1088×1088` (square — feed), `1088×1360` (4:5 portrait — IG/LI feed & carousels), `1088×1920` (9:16 — story/reel cover).

## type: image (photo / illustration)

Goal: a hyperrealistic editorial photograph (or, if explicitly asked, a flat illustration) that doesn't read as stock or CGI.

Structure the prompt in this order:
1. **Shot framing + genre**: "Wide documentary photograph of…", "Close-up still life of…", "Environmental shot of…". Pick one of three modes: *active scene* (a person mid-action), *still life* (components/documents), *environment* (place/infrastructure).
2. **The one subject, mid-action or in context**, with 2–3 physical details (worn gloves, dusty panel edge, coffee ring on the datasheet).
3. **Light**: natural and specific ("golden hour low sun flare", "overcast diffuse daylight", "cool morning shadow side").
4. **Camera**: focal length + aperture + angle ("35mm, f/5.6, eye-level slightly low angle").
5. **Micro-imperfections**: mild sensor grain, slight haze, realistic color grade — these kill the CGI look.
6. **Negatives**: "no CGI look, no stock-photo gloss, no text" (+ "no people" if faces are unwanted).

## type: infographic (chart / schema / diagram / timeline)

Goal: a flat editorial visual that carries **one idea** with brand colors and short Italian labels.

Structure:
1. **Open with**: "Clean editorial infographic, flat vector style on white background:".
2. **The structure**: name the layout explicitly — "horizontal timeline in 4 steps", "two-column comparison", "flat bar chart with three bars", "decision tree with 3 branches".
3. **Color assignment per element with hexes**, respecting the brand's pairing rules — hexes and pairings from `vendor\brand-<id>\visual\tokens.md`, e.g. "rounded rectangles in <primary hex> with <its paired text color>; step numbers in <accent hex> circles with <its paired text color>".
4. **Every visible string quoted exactly**, ≤ 5 words each, max ~6 labels total. More text = garbled text.
5. **Whitespace**: "generous whitespace, generous margins".
6. **Negatives**: "no gradients, no 3D, no photo elements, no logos".

Rule of thumb: if the data needs precision (exact numbers users will read), an infographic *image* is the wrong tool — that's a job for article-lab's `seo-tables` (indexable HTML). Infographics show *shape*, not datasets.

## type: carousel (N slides, one design system)

Goal: 2–10 slides that read as ONE designed object when swiped.

1. **Define the design system once, repeat it VERBATIM in every slide prompt** — same opening clause in each slide ("Instagram carousel slide, flat bold design system: <primary hex> + <accent hex> accents…", hexes from the brand facet). Consistency across independent generations comes only from prompt repetition; the model has no memory between slides.
2. **Slide roles**: slide 1 = cover (big headline + swipe cue, solid brand-primary or brand-field background per the facet); middle slides = one idea each (headline + one visual element); last slide = CTA ("a <CTA/accent hex> rounded-rectangle button shape with <its paired text color> exactly '…'").
3. **Alternate backgrounds** for rhythm (brand-colored cover → field content slides → brand-colored closer), but keep the palette clause identical.
4. **Each slide's text quoted exactly**, one headline per slide, ≤ 8 words.
5. **Portrait 4:5 (1088×1360)** is the default for IG/LI carousels; square 1088×1088 acceptable.
6. Same negatives on every slide: "no photos, no clutter, no logos".

## Alt text (all types)

Italian, one sentence, describes what is *seen* (not the article topic), no "immagine di". Goes in the crea's `alt` (per-slide for carousels).
