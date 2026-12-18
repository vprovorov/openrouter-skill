# Image prompt guide

Read this before writing any `image` command. Default model family: `nano-banana`
(Nano Banana 3, `google/gemini-nano-banana-3`, at the time of writing).

## What Nano Banana 3 accepts on OpenRouter

Live values from `GET /api/v1/images/models` (re-check with `models image --search nano`):

| Parameter | Values | Flag |
|---|---|---|
| `resolution` | `1K`, `2K`, `4K`, `8K` | `--resolution` |
| `aspect_ratio` | `1:1 2:3 3:2 3:4 4:3 4:5 5:4 9:16 16:9 21:9 1:4 4:1 1:8 8:1` | `--aspect` |
| `background` | `auto`, `transparent`, `opaque` | `--transparent` or `--background` |
| `input_references` | 0 to 14 images | `--ref` (repeatable) |
| `n` | 1 only | |
| `seed` | any integer, best effort | `--seed` |

Not available for Nano Banana 3 through OpenRouter: `quality`, `output_format`
(always PNG), `markup`, layer decomposition and SVG output. Google advertises
layers and editable SVG for Nano Banana 3 in its own API and apps, but the
OpenRouter Images API only returns layers for Seedream
(`--model seedream --extra '{"provider":{"options":{"seed":{"layer_decomposition":true,"layer_decomposition_options":{"max_images":6}}}}}'`)
and SVG for vectorization models (`--model recraft-vector --format svg`).

Pricing: output image tokens (about $30 per million). Native generation is 1K
and 2K; 4K and 8K are upscales and cost more. Start at 1K for drafts.
`--dry-run` prints the estimate. For many images that can wait up to a day,
use `batch-images` (about half price; Nano Banana 2.1, prompt-only), see
"Many images" in SKILL.md.

## Prompt structure

Write one self-contained description, not a command. Order that works:

1. **Output type and use**: "Product photo for an online store", "Flat vector
   sticker", "Book cover, front only".
2. **Subject**: who or what, with distinguishing details (materials, age,
   clothing, expression, brand-free).
3. **Composition**: framing (close-up, wide, overhead), placement ("subject on
   the left third, empty space on the right for text"), point of view.
4. **Setting and background**.
5. **Light**: "soft window light from the left", "golden hour backlight",
   "studio three-point lighting".
6. **Style and medium**: photograph (camera, lens: "85mm, f/1.8, shallow depth
   of field"), watercolor, isometric 3D render, flat vector, ink sketch.
7. **Palette**: exact hex codes ("background #0F172A, accent #F59E0B"). Nano
   Banana 3 follows hex codes closely.
8. **Text in the image**: the exact words in double quotes, the font by name
   and its placement: `Title "CLOUD CITY" in Futura Bold, white, centered top`.
   Keep on-image text short; split long copy into several short lines.
9. **Constraints**: "no watermark", "no extra text", "hands fully visible".

Example:

    Book cover, front only, for a technical guide. A minimalist city skyline
    made of server racks at dusk, centered, seen from a low angle. Deep navy
    sky #0B1B3A fading to amber #F59E0B at the horizon. Title "AZURE NATIVE"
    in Inter Black, white, large, top third; subtitle "Integration Patterns"
    in Inter Regular below it. Clean, flat illustration style, subtle grain,
    no other text.

## Reference images (`--ref`, up to 14)

Each `--ref` is a local path or an http(s) URL; local files are sent as base64.
Say in the prompt what each reference is for, in the order passed:

    --ref face.jpg --ref jacket.png --ref style.jpg
    "Use the person from image 1, wearing the jacket from image 2, painted in
     the style of image 3. Keep the face identical to image 1."

Patterns:

- **Edit an image**: pass it as the only `--ref` and describe only the change,
  then name what must stay: "Replace the sky with a stormy sunset. Keep the
  people, their poses and the buildings unchanged."
- **Character consistency across a series**: generate a clean reference sheet
  first (front view, neutral background), then pass it as `--ref` in every
  later prompt with "same character as the reference".
- **Product placement**: pass the product photo and describe the new scene;
  add "keep the label text and logo exactly as in the reference".
- **Style transfer**: pass a style reference and say "match the palette,
  brushwork and lighting of the reference, not its content".
- **Composite**: several objects, one per reference, plus placement in words
  ("the lamp from image 2 on the desk, to the left of the laptop from image 3").
  There is no bounding-box parameter; describe placement in the prompt.
- **Real-world subjects** (a car model, a landmark): find a clear photo on the
  web and pass its direct URL; accuracy improves a lot. Wikimedia works well:
  `https://commons.wikimedia.org/wiki/Special:FilePath/<File name>.jpg`.
- **Iterate**: pass the previous output as `--ref` and change one thing at a
  time. Multi-turn sessions are not available through this endpoint, so the
  previous image is the memory.

## Transparent output

`--transparent` sets `background: transparent` (PNG with alpha). Also say it in
the prompt for subjects with fine edges: "isolated subject, clean edges, no
shadow, no backdrop". To cut a subject out of a photo: pass the photo as `--ref`
with `--transparent` and "the red chair only, everything else removed".

## Aspect and size by use

| Use | Aspect | Resolution |
|---|---|---|
| Social post | 1:1 or 4:5 | 1K to 2K |
| Phone wallpaper, story, short-video cover | 9:16 | 2K |
| Slide, YouTube thumbnail, blog header | 16:9 | 2K |
| Book cover (6x9 in) | 2:3 | 2K, or 4K for print |
| Website hero, ultra-wide banner | 21:9, 4:1, 8:1 | 2K to 4K |
| Tall infographic strip | 1:4, 1:8 | 2K to 4K |
| Print poster | 2:3 or 3:4 | 4K to 8K |

## Choosing another model

- `gpt-image` (OpenAI): `quality` up to `max`, `n` up to 10, GIF animation
  (`--format gif --extra '{"frame_count":12}'`), `--markup` for marked edits.
- `flux`: photoreal, `quality` `low` or `high` only.
- `seedream`: layer decomposition (see above), strong at posters.
- `recraft-vector`: real SVG output for logos and icons.

## Common fixes

- Garbled text: shorten it, put it in quotes, name the font, raise resolution.
- Wrong count of objects: state the number and list them.
- Unwanted changes in edits: add an explicit "keep unchanged" list.
- Too generic: add a concrete light setup and a lens.
