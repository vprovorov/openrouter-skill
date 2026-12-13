---
name: openrouter
description: >-
  Generate media Claude cannot make itself, through OpenRouter: images (create,
  edit, transparent PNG, SVG), video (text-to-video, image-to-video, edit,
  extend), speech (TTS, voice cloning, multi-speaker), transcription of audio
  and video (STT, diarization), music, embeddings, or any other OpenRouter
  endpoint. Use whenever the user asks to generate, draw, render, animate,
  voice, narrate, transcribe, compose or score something, or names an
  OpenRouter model (Nano Banana, GPT Image, FLUX, Seedream, Recraft, Veo,
  Gemini Omni, Seedance, ElevenLabs, Scribe, Lyria and others). Not for
  reading PDFs, images or documents, or for writing, summarizing or
  translating text: Claude does those itself. Picks the newest model in each
  preferred family automatically.
---

# OpenRouter

One script, `scripts/openrouter.py` (Python 3.9+, standard library only),
covers every OpenRouter generation API. Run it from the folder where outputs
should land; pass `--out` for a specific file name.

## Claude first, OpenRouter for what Claude cannot do

This skill extends Claude; it does not replace it. Before any call, check
whether Claude can do the step with its own abilities and the tools and skills
already in the session. OpenRouter costs the user money and sends their files
to a third party, so use it only for what Claude cannot do itself.

**Claude always does text work itself.** Writing, rewriting, editing,
summarizing, translating, explaining, answering, reasoning, coding, analysis
and data work are Claude's job, never a call to another model. That includes
the text that goes into a generation: Claude writes the image or video
prompt, the narration script, the lyrics and the dialogue, then passes them
to the media model.

**Claude reads inputs itself first.** PDFs, images, screenshots, charts,
scans, Word, Excel and PowerPoint files, CSV and other documents: read them
with Claude's own vision and the session's file skills (for example the
`pdf`, `docx`, `xlsx` and `pptx` skills or file-reading tools). Do not send
them to OpenRouter just to have them read.

**Use OpenRouter when:**
- the output is media Claude cannot produce: an image (beyond diagrams and
  charts Claude can draw as SVG or code), video, speech, music;
- the input is something Claude cannot perceive here: audio, or the motion
  and sound of a video (transcription, "what is said in this recording",
  "what happens in this clip"). Frames Claude can extract and look at itself
  come first when the question is about what is visible;
- Claude's own reading clearly failed and the user wants another try (for
  example a scan too poor to read); say so before calling;
- the user explicitly asks for a specific OpenRouter model or for another
  model's opinion ("ask GPT about this", "compare with Gemini"). Then use
  `chat` with that model, and still write the final answer yourself.

When in doubt, do it with Claude and mention that OpenRouter is available if
the user wants a specific model.

## Before the first call

Run `python3 scripts/openrouter.py doctor`. It reports where the key comes from
and whether OpenRouter accepts it. If auth fails, the right fix depends on
where you are running:

**Claude Code and other cloud sessions** (claude.ai/code, desktop or mobile
cloud tasks, scheduled tasks, Claude Code CLI): use a **network secret**.
Claude never sees the key. Tell the user: in the session, **⋯** next to the
title > Edit environment > Network secrets > Add secret; allowed websites
`openrouter.ai` and `*.openrouter.ai`; header `Authorization`, prefix
`Bearer`, value = the key; then start a new session in that environment. The
secret belongs to that one environment, so the session must use it (project
threads use the project's environment). With no key found locally the script
sends requests without an Authorization header so the secret can be attached.
Do not ask for the key in the chat here. `OPENROUTER_API_KEY` or `--key-file`
also work locally.

**Regular claude.ai chats** (no secret store): the skill saves the key itself
as a separate tiny skill, `openrouter-key`, that holds only a `key.env` file.
It lives apart from this skill, so updating or reinstalling this skill never
loses the key. See "Set up the key for chats" below. A saved `openrouter-key`
skill is also picked up in Claude Code cloud sessions, so it is a working
fallback there when no network secret is set.

Never print, echo or log the key, and never put it on a command line.

## Set up the key for chats

Use when `doctor` fails in a regular chat, or the user asks to set up, add or
change their OpenRouter key there.

1. Offer the two ways and let the user choose:
   - **Claude saves it** (easiest): the user attaches a `.env` or text file
     with the key, or pastes it. Say once that a pasted key stays in this
     chat's history, and suggest a separate OpenRouter key with a credit
     limit for chats.
   - **Key never enters the chat**: you build a package with an empty
     template; the user unzips it (rename `.skill` to `.zip` if needed),
     fills in `key.env` on their computer, zips the `openrouter-key` folder
     again and uploads it.
2. Build the package in the outputs folder:
   - attached file: `setup-key --from-file PATH`
   - pasted key: write it to a temporary file with the file tool (not echo or
     a command line), run `setup-key --from-file THAT_FILE`, then delete it
   - template: `setup-key --template`
   `setup-key` checks the key with OpenRouter first and packages nothing if
   it is rejected (add `--no-check` only when the sandbox cannot reach
   openrouter.ai).
3. Send `openrouter-key.skill` to the user with your file-sending tool. Tell
   them they can save it from the file card or upload it under Customize >
   Skills; it replaces an earlier `openrouter-key`. To rotate the key, repeat
   these steps.
4. When the user says they saved it, run `doctor`. Success is
   `key source: openrouter-key skill (.../openrouter-key/key.env)` plus a
   credits line. The saved skill often shows up in the same session within a
   minute; if `doctor` does not find it yet, it works from the next chat.
   If `doctor` says the skill was found "but it holds no key", the package
   lost its key file on save (packages from 1.3.0 used a hidden `.env`, which
   saving drops): run `setup-key` again and have the user save the new
   package over the old one.
5. The chat also needs network access to `openrouter.ai`: Settings >
   Capabilities on personal plans (Admin settings > Capabilities on Team and
   Enterprise). "Package managers only" does not include it; add
   `openrouter.ai` to the allowed domains or allow all domains.

The script finds the key skill by itself (`/mnt/skills/*/openrouter-key/`,
`~/.claude/skills/openrouter-key/`, or next to this skill) and reads
`key.env`, then `.env`. Lookup order: `--key-file`, `OPENROUTER_API_KEY`,
`.env` in the working folder, the `openrouter-key` skill, then the network
secret.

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
| Image edit | `image "WHAT TO CHANGE" --ref original.png` (keeps the original's aspect ratio unless `--aspect` is given) |
| Video | `video "PROMPT" [--duration 8] [--resolution 1080p] [--aspect 9:16] [--no-audio] [--first-frame IMG] [--last-frame IMG] [--ref IMG\|VIDEO\|AUDIO ...]` |
| Video edit/extend | `video "PROMPT" --previous-job JOB_ID --task extend` |
| Resume a video | `video-status JOB_ID --out clip.mp4` |
| Speech | `tts "[warm] TEXT with inline audio tags" [--voice liam] [--language ru] [--timestamps] [--format mp3] [--wait-cost]` |
| Dialogue | `tts --script turns.json` with `[{"text":..,"voice":..}, ...]` (native on Gemini TTS; turn by turn elsewhere) |
| Transcribe | `transcribe FILE_OR_URL [--language ru] [--diarize] [--timestamps] [--out t.txt]` |
| Music | `music "PROMPT: genre, mood, instruments, lyrics if any" [--duration 15]` |
| Ask another model (only per "Claude first" above) | `chat "QUESTION" [--file clip.mp3 --file clip.mp4] [--model ...]` |
| Embeddings | `embed --text "..." [--text-file lines.txt]` |
| Anything else | `raw POST /images/jobs --json body.json` (any OpenRouter endpoint; other hosts are refused) |
| Discover | `models [image\|video\|tts\|stt\|chat\|embed] [--search NAME]`, `resolve` |
| Cost of a generation | `cost GENERATION_ID` (TTS prints its id; the cost is posted ~20 s later) |
| Key for chats | `setup-key --from-file FILE` / `--template` (builds `openrouter-key.skill`) |

Every generation command takes `--model`, `--out`, `--extra '{json}'` (merged
into the request for provider-specific options), `--dry-run` and `--refresh`.

`--model` accepts an exact id (`openai/gpt-image-2.6-sunburst`), a family name
from config.json (`veo`, `flux`, `gemini-tts`), `family:NAME`, or
`latest:VENDOR` (newest model from that vendor for the task, e.g.
`latest:bytedance`).

## Choosing models

Each task has a default in `config.json`, usually a *family*: a regex over
model ids. The script reads OpenRouter's live catalog (cached 6 hours) and
picks the highest version number in the family, with the release date as a
tie-breaker, so new releases are used once the cache is reloaded. `chat`
(`openrouter/auto`) and `embed` have fixed defaults. When a family moves to a new model the script prints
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
