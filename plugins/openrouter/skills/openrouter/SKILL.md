---
name: openrouter
description: >-
  Generate media and call any model through OpenRouter: images (create, edit,
  transparent PNG, SVG), video (text-to-video, image-to-video, edit, extend),
  speech (TTS, voice cloning, multi-speaker), transcription (STT, diarization),
  music, chat with image/PDF/audio/video attachments, embeddings, or any other
  OpenRouter endpoint. Use whenever the user asks to generate, draw, render,
  animate, voice, narrate, transcribe, compose or score something, or names an
  OpenRouter model (Nano Banana, GPT Image, FLUX, Seedream, Recraft, Veo,
  Gemini Omni, Seedance, ElevenLabs, Scribe, Lyria and others). Picks the
  newest model in each preferred family automatically.
---

# OpenRouter

One script, `scripts/openrouter.py` (Python 3.9+, standard library only),
covers every OpenRouter generation API. Run it from the folder where outputs
should land; pass `--out` for a specific file name.

## Before the first call

Run `python3 scripts/openrouter.py doctor`. It reports where the key comes from
and whether OpenRouter accepts it. If auth fails, tell the user the options
(do not ask them to paste the key into the chat):

1. **Network secret** (Claude cloud environments, preferred: Claude never sees
   the key). Environment settings > Network secrets > Add secret; allowed
   websites `openrouter.ai` and `*.openrouter.ai`; header `Authorization`,
   prefix `Bearer`, value = the key. With no key found locally the script sends
   requests without an Authorization header so the secret can be attached.
2. `OPENROUTER_API_KEY` environment variable.
3. A `.env` file with `OPENROUTER_API_KEY=sk-or-v1-...` in the working folder,
   or `--key-file PATH`.

Never print, echo or log the key.

## Prompt guides: read before writing a prompt

Each guide lists what the default model accepts on OpenRouter, how to
structure the prompt, and worked examples. Read the matching one first:

| Task | Guide |
|---|---|
| image, image edit, reference images, transparency | `references/images.md` |
| tts (ElevenLabs audio tags, voices, pauses, pronunciation), transcribe | `references/speech.md` |
| video, image-to-video, edit, extend | `references/video.md` |
| music, lyrics | `references/music.md` |

## Commands

| Task | Command |
|---|---|
| Image | `image "PROMPT" [--aspect 16:9] [--resolution 2K] [--transparent] [--format png\|webp\|svg] [--ref IMG ...]` |
| Image edit | `image "WHAT TO CHANGE" --ref original.png` |
| Video | `video "PROMPT" [--duration 8] [--resolution 1080p] [--aspect 9:16] [--no-audio] [--first-frame IMG] [--last-frame IMG] [--ref IMG\|VIDEO\|AUDIO ...]` |
| Video edit/extend | `video "PROMPT" --previous-job JOB_ID --task extend` |
| Resume a video | `video-status JOB_ID --out clip.mp4` |
| Speech | `tts "[warm] TEXT with inline audio tags" [--voice liam] [--language ru] [--timestamps] [--format mp3] [--wait-cost]` |
| Dialogue | `tts --script turns.json` with `[{"text":..,"voice":..}, ...]` (native on Gemini TTS; turn by turn elsewhere) |
| Transcribe | `transcribe FILE_OR_URL [--language ru] [--diarize] [--timestamps] [--out t.txt]` |
| Music | `music "PROMPT: genre, mood, instruments, lyrics if any" [--duration 15]` |
| Ask a model | `chat "QUESTION" [--file photo.jpg --file doc.pdf --file clip.mp3] [--model ...]` |
| Embeddings | `embed --text "..." [--text-file lines.txt]` |
| Anything else | `raw POST /images/jobs --json body.json` (any endpoint) |
| Discover | `models [image\|video\|tts\|stt\|chat\|embed] [--search NAME]`, `resolve` |
| Cost of a generation | `cost GENERATION_ID` (TTS prints its id; the cost is posted ~20 s later) |

Every generation command takes `--model`, `--out`, `--extra '{json}'` (merged
into the request for provider-specific options), `--dry-run` and `--refresh`.

`--model` accepts an exact id (`openai/gpt-image-2.6-sunburst`), a family name
from config.json (`veo`, `flux`, `gemini-tts`), `family:NAME`, or
`latest:VENDOR` (newest model from that vendor for the task, e.g.
`latest:bytedance`).

## Choosing models

Each task has a default in `config.json`, usually a *family*: a regex over
model ids. The script reads OpenRouter's live catalog (cached 6 hours) and
picks the highest version in the family, so new releases are used as soon as
OpenRouter lists them. When a family moves to a new model the script prints
`UPDATE: family ... now resolves to ...`; mention that to the user.

When the user names a model or a provider, pass it with `--model`. When they
ask what is available, run `models <catalog>`. Parameters the chosen model does
not support are dropped or snapped to the nearest allowed value with a NOTE;
pass those notes on to the user.

### Changing defaults for a user

Do not edit this skill's files. Write a user config with only the keys to
change, at `~/.config/openrouter-skill/config.json` (or the path in
`OPENROUTER_SKILL_CONFIG`, or `./openrouter.config.json`):

```json
{"tasks": {"image": {"family": "gpt-image", "resolution": "2K"},
           "video": {"family": "veo", "duration": 6}},
 "families": {"hailuo": {"match": "^minimax/hailuo-[0-9.]+$", "catalog": "video"}}}
```

Or set one env var per task: `OPENROUTER_IMAGE_MODEL=flux`,
`OPENROUTER_VIDEO_MODEL=google/veo-3.1-fast`, `OPENROUTER_TTS_MODEL=latest:elevenlabs`.
In ephemeral cloud sessions, env vars on the environment are the durable place.
To stop auto-updates for a task, set `"model"` (exact id) instead of `"family"`.

## Writing good prompts (short version; the guides above have the detail)

- Image: one self-contained visual description (subject, composition, setting,
  light, style, palette, exact text in quotes, hex colors, font names). Say
  what each `--ref` image is for.
- Video: shot type, subject and action, camera movement, lighting, sound,
  dialogue as `Speaker: "line"`.
- Music: genre, tempo, mood, instruments, structure, lyrics or "Instrumental only".
- TTS: ElevenLabs takes delivery cues as English audio tags inside the text
  (`[whispers]`, `[excited]`, `[pause]`); Gemini TTS takes them in
  `--instructions` and reads the text verbatim.

## Output and costs

Each command prints `SAVED: path`, `MODEL_USED: id` and, when OpenRouter
reports it, `COST: $x`. TTS returns raw audio with no cost in it; it prints
`GENERATION_ID:` instead (pass `--wait-cost` to wait for the cost, or run
`cost ID` later). Show or send the saved file to the user and name the
model used. Video jobs can take minutes; if `PENDING:` is printed, resume with
`video-status`. Video, 4K images and long audio cost noticeably more; confirm
before generating many of them or long clips.

Music models choose their own length (`lyria-clip` about 30 s, `lyria` 60 s
or more) and ignore a length in the prompt. For a short jingle use
`--model lyria-clip --duration 15`: the clip is cut with a fade-out (needs
ffmpeg). The cheapest video is usually `--model veo-lite` (720p, 4-8 s).

Music via chat-completions audio models is the least standardized path: if a
music model returns an error, show it and try `--extra '{"audio":{"format":"wav"}}'`
or another model from `models chat --output audio`.
