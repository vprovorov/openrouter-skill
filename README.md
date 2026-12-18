# OpenRouter skill for Claude

Give Claude one skill that generates **images, video, speech, music and
transcripts**, and calls any other [OpenRouter](https://openrouter.ai)
endpoint when you ask for a specific model. Add your OpenRouter key once and
ask in plain language:

> "Make a 16:9 poster of a lighthouse in a storm, 2K"
> "Turn this photo into a 6 second video with sound"
> "Read this paragraph aloud in a calm female voice"
> "Transcribe meeting.m4a with speaker labels"
> "Compose a 30 second upbeat synthwave intro"

For media (images, video, speech, transcription, music) the skill does not
pin a model version. It keeps **model families** (Nano Banana, GPT Image,
FLUX, Veo, Seedance, ElevenLabs, Lyria and more) and reads OpenRouter's live
catalog to use the newest model in each family (see
[How "newest" is decided](#how-newest-is-decided)). When a provider ships a
new version, you get it on the next run after the six-hour catalog cache
expires, without updating the skill. `chat` (`openrouter/auto`) and `embed`
have fixed defaults.

The skill adds to Claude, it does not replace it. Claude still does all the
text work (writing, summarizing, translating, code, analysis) and reads your
PDFs, images and documents itself. OpenRouter is called only for what Claude
cannot do on its own: generating media, listening to audio and video, or when
you explicitly ask for another model. That keeps your costs down and your
files with Claude unless a third-party model is actually needed.

This is a community project. It is not made or endorsed by OpenRouter or
Anthropic.

## What it can do

| Capability | Default family (newest model wins) | Examples of other families |
|---|---|---|
| Images: create, edit, transparent PNG, SVG | `nano-banana` (Google) | `gpt-image`, `gpt-image-fast`, `flux`, `seedream`, `recraft-vector` |
| Image sets at about half price (Batch API, results within 24 h) | Nano Banana 2.1 | any image model with a batch variant |
| Video: text, first/last frame, references, edit, extend | `gemini-omni` (Google) | `veo`, `veo-fast`, `veo-lite`, `seedance`, `flux-video` |
| Speech: voices, inline audio tags, dialogue, voice cloning | `eleven` (ElevenLabs, voice `liam`) | `gemini-tts` |
| Transcription: languages, diarization, timestamps | `scribe` (ElevenLabs) | `gemini-transcribe`, `gpt-transcribe` |
| Music | `lyria` (Google) | `lyria-clip` |
| Ask another model, or about audio and video Claude cannot hear | `openrouter/auto` | any of 400+ models |
| Embeddings, rerank, image jobs, anything else | | `raw` command |

Run `resolve` to see which exact model each family points to today.

The skill ships prompt guides that Claude reads before writing a prompt:
`references/images.md` (Nano Banana 3 parameters, up to 14 reference images,
editing, transparency), `references/speech.md` (ElevenLabs v4 audio tags,
pauses, pronunciation, transcription), `references/video.md` and
`references/music.md`.

## Install and set up

Get a key at [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys)
and add credits. Then follow the one guide that matches where you use Claude.
Each guide covers installing, adding the key, checking it and updating.

| You use Claude in | Follow | The key lives in |
|---|---|---|
| Claude Code: the CLI, claude.ai/code, desktop and mobile cloud tasks, scheduled tasks | [A. Claude Code](#a-claude-code-plugin--network-secret) | a **network secret** on the cloud environment (or `OPENROUTER_API_KEY` on your own machine) |
| Regular claude.ai chats (web, desktop, mobile) | [B. Claude chats](#b-claude-chats-skill--key-skill) | a small companion skill, **`openrouter-key`**, that the skill builds for you |

Never paste the key into a chat, an issue or a screenshot, except in the
chat key setup of guide B.

### A. Claude Code: plugin + network secret

The key stays outside the session as a network secret, so Claude never sees
it. Every cloud session in that environment gets it.

**1. Install the plugin.**

- **Claude Code CLI** (on your machine):

  ```bash
  claude plugin marketplace add vprovorov/openrouter-skill
  ```

  ```bash
  claude plugin install openrouter@openrouter-skill
  ```

- **Cloud sessions** (claude.ai/code, desktop and mobile cloud tasks,
  scheduled tasks): download `openrouter-plugin.zip` from the
  [latest release](https://github.com/vprovorov/openrouter-skill/releases/latest),
  then in Claude open **Plugins** in the sidebar (claude.ai/plugins), select
  **Add > Upload plugin** and choose the zip. Uploaded plugins are available in
  your cloud sessions.

**2. Add the key as a network secret.**

1. Open any cloud session at [claude.ai/code](https://claude.ai/code).
2. Select **⋯** next to the session title, then **More** > **Edit environment**.
   The dialog shows which environment you are editing.
3. Select **Network secrets** > **Add secret** and fill in:
   - **Secret type:** Bearer
   - **Allowed websites:** type `openrouter.ai`, press Enter, then type
     `*.openrouter.ai` and press Enter (each host becomes a chip)
   - **Path prefixes:** leave empty
   - **Custom headers:** Header name `Authorization`, Prefix `Bearer`,
     Value: your key
4. Select **Add**. The secret is saved right away; you cannot view the value
   again afterwards.

When the skill finds no key locally, it sends requests without an
Authorization header and the proxy attaches the secret on the way out, only
for OpenRouter hosts.

**On your own machine** there is no proxy: set the key as an environment
variable, `OPENROUTER_API_KEY=sk-or-v1-...`, or put the same line in a `.env`
file in the folder you work in.

**3. Check it.** Start a new session in that environment and ask Claude to
"run the OpenRouter doctor". A working setup shows `auth: OK` and your
credits. `doctor` reports HTTP 401 and exits with code 1 when the key is
missing: the secret belongs to one environment, so a session that started
before you added it, or runs in another environment (project threads use the
project's environment), does not get it.

**4. Update.** CLI: `claude plugin marketplace update openrouter-skill`.
Cloud sessions: upload the new `openrouter-plugin.zip` over the old plugin.
The network secret stays as it is.

### B. Claude chats: skill + key skill

Chats have no secret store, and a key placed inside this skill would vanish
on the next update. So the skill keeps the key in a separate skill,
`openrouter-key`, that holds only a `key.env` file and is never updated from
GitHub. The script finds it automatically wherever Claude mounts it.

**1. Install the skill.** Download `openrouter-plugin.zip` from the
[latest release](https://github.com/vprovorov/openrouter-skill/releases/latest).
In Claude, open **Plugins** in the sidebar (claude.ai/plugins), select
**Add > Upload plugin** and choose the zip. Older layouts show
**Customize > Skills > + > Upload a skill** instead; there, upload a zip of
the `plugins/openrouter/skills/openrouter` folder.

**2. Let chats reach OpenRouter.** **Settings > Capabilities** on personal
plans, **Admin settings > Capabilities** on Team and Enterprise. "Package
managers only" does not include it; add `openrouter.ai` to the allowed
domains or allow all domains.

**3. Create the key skill.**

1. In a chat, ask Claude: "set up my OpenRouter key" (or "run setup-key").
2. Choose how to hand over the key:
   - **Claude saves it:** attach a `.env` or text file with the key, or paste
     it. Claude checks it with OpenRouter and builds `openrouter-key.skill`.
     A pasted key stays in that chat's history, so consider a separate key
     with a credit limit for chats.
   - **Key never enters the chat:** Claude builds the package with an empty
     template. Unzip it (a `.skill` file is a zip; rename it to `.zip` if your
     system asks), put your key after `OPENROUTER_API_KEY=` in
     `openrouter-key/key.env`, and zip the `openrouter-key` folder again.
3. Save `openrouter-key.skill` from the file card, or upload it under
   **Customize > Skills**.

**4. Check it.** Tell Claude you saved the key skill and ask it to run the
doctor. A working setup looks like this:

```
key source: openrouter-key skill (/mnt/skills/user/openrouter-key/key.env)
auth: OK
credits: 9.87 USD left
```

The saved skill often appears in the same chat within a minute; if not, it
works from the next chat.

**5. Update.** Upload the new `openrouter-plugin.zip` over the old one. Leave
`openrouter-key` alone: it is a separate skill, so the key survives.

**Notes on the key skill.** The key file is `key.env`, not `.env`, on
purpose: saving a skill drops hidden files (names that start with a dot), so
a package with only `.env` is saved without its key. If `doctor` says
`openrouter-key skill: found ... but it holds no key`, you saved such a
package (from version 1.3.0, or a template you did not fill in); ask Claude to
run `setup-key` again and save the new package over the old one. To change
the key, repeat step 3; to remove it, delete the `openrouter-key` skill. Any
skill and Claude in any chat can read the file, as with any key stored in a
skill, so use a key you can revoke. Cloud sessions pick up the key skill
too, so it also works there without a network secret.

### Other agents that read skills

Copy `plugins/openrouter/skills/openrouter` into your skills directory, for
example `~/.claude/skills/openrouter`, and set `OPENROUTER_API_KEY` or a
`.env` file as on your own machine in guide A. It needs only Python 3.9+, no
packages. Check with:

```bash
python3 scripts/openrouter.py doctor
```

## Choose your own defaults

You never need to edit the skill. Put only the settings you want to change in
a user config, at `~/.config/openrouter-skill/config.json`, at the path in
`OPENROUTER_SKILL_CONFIG`, or as `openrouter.config.json` in your working
folder:

```json
{
  "tasks": {
    "image": {"family": "gpt-image", "resolution": "2K", "aspect_ratio": "16:9"},
    "video": {"family": "veo", "duration": 6, "generate_audio": false},
    "tts":   {"family": "gemini-tts", "voices": {"google/": "Puck"}}
  },
  "families": {
    "hailuo": {"match": "^minimax/hailuo-[0-9.]+$", "catalog": "video"}
  }
}
```

Or set one environment variable per task, which also works in cloud
environments where files do not persist:

```bash
OPENROUTER_IMAGE_MODEL=flux
OPENROUTER_VIDEO_MODEL=google/veo-3.1-fast     # pinned: no auto-update
OPENROUTER_TTS_MODEL=latest:elevenlabs         # newest ElevenLabs voice model
```

A model setting can be:

| Form | Meaning |
|---|---|
| `nano-banana` or `family:nano-banana` | newest model matching the family's regex |
| `latest:bytedance` | newest model from a vendor in that task's catalog |
| `openai/gpt-image-2.6-sunburst` | exactly this model, never auto-updated |

### How "newest" is decided

A family is a regular expression over OpenRouter model ids, plus the catalog
it lives in (`image`, `video`, `tts`, `stt`, `chat`, `embed`). Among the
matches, the one with the highest version number in its name wins
(`nano-banana-3` beats `nano-banana-2.1`), and release date breaks ties.
Batch and variant ids with a `:` suffix are skipped. Set `"rank": "created"`
on a family to rank purely by release date; `latest:VENDOR` always ranks by
release date. The catalog is cached for six hours; `--refresh` reloads it. When a family moves to a new model the skill
prints `UPDATE: family 'x' now resolves to ...`.

## Command line

Claude runs the script for you, but it works on its own too:

```bash
S=plugins/openrouter/skills/openrouter/scripts/openrouter.py

python3 $S image "isometric tiny greenhouse, soft light" --aspect 4:3 --resolution 2K
python3 $S image "remove the background" --ref product.jpg --transparent
python3 $S image "flat fox logo" --model recraft-vector --format svg
python3 $S video "drone shot over autumn forest at sunrise" --duration 8 --aspect 16:9
python3 $S video "she turns and smiles" --first-frame portrait.png --model veo
python3 $S tts "Welcome back!" --voice sarah --instructions "warm, upbeat"
python3 $S transcribe interview.mp3 --diarize --language en --out interview.json
python3 $S music "lo-fi hip hop, 80 bpm, rainy evening, instrumental"
python3 $S chat "What is said in this clip?" --file clip.mp4 --model latest:google
python3 $S models video --limit 10
python3 $S resolve
python3 $S image "test" --dry-run              # request + ESTIMATE, nothing sent
python3 $S batch-images prompts.jsonl --run art --max-usd 3 --out-dir art/
python3 $S batch-status BATCH_ID --wait --out-dir art/
python3 $S spend --run art                    # what the run cost, credits left
python3 $S raw GET /credits
python3 $S setup-key --from-file my.env       # chats: build openrouter-key.skill
```

Every generation command accepts `--model`, `--out`, `--dry-run` (print the
request and the estimated cost without spending credits), `--refresh`,
`--run NAME`, `--max-usd N` and `--extra '{"any": "json"}'`
for provider-specific options. Settings the chosen model does not support are
dropped or moved to the nearest allowed value, with a note.

## Costs and privacy

You pay OpenRouter for what you generate. Before sending, the script prints
`ESTIMATE:` from the live catalog price. If you set a spend cap (`--max-usd`,
`OPENROUTER_MAX_USD`, or `"spend": {"max_usd_per_call": N, "max_usd_per_run": N}`
in your config; none by default), it refuses any call, or any call of a
`--run`, that would pass it before anything is sent. After the call
it prints `COST:` and writes it to a ledger
(`~/.cache/openrouter-skill/ledger.jsonl`, or `OPENROUTER_LEDGER`); `spend`
sums it by run and model. Video and 4K or 8K images are the expensive ones;
for many images use `batch-images` at about half price.

Prompts and files go to OpenRouter and the model provider it routes to;
see OpenRouter's privacy settings for provider data policies. The script never
prints your key and sends it only to the OpenRouter API (`openrouter.ai` and
its regional subdomains, checked on the parsed URL). Other downloads (image
and audio links, signed video URLs, redirects that leave OpenRouter) go out
without it, and `raw` refuses URLs on other hosts.
If you want OpenRouter for media only, set `OPENROUTER_MEDIA_ONLY=1` (or
`"policy": {"media_only": true}`): `chat`, `embed` and text calls through
`raw` are refused, except for models matching `OPENROUTER_TEXT_ALLOW`.

## Repository layout

```
.claude-plugin/marketplace.json          marketplace with one plugin
plugins/openrouter/.claude-plugin/       plugin manifest and icon
plugins/openrouter/skills/openrouter/
  SKILL.md                               instructions Claude follows
  config.json                            built-in families and defaults
  scripts/openrouter.py                  the CLI (standard library only)
tests/test_openrouter.py                 regression tests (standard library, no network)
.github/workflows/test.yml               runs the tests on every push and pull request
.github/workflows/release.yml            builds openrouter-plugin.zip and publishes a release
.github/release-notes/vX.Y.Z.md          notes for each release
```

## Releasing a new version

1. Bump the version in `plugins/openrouter/.claude-plugin/plugin.json` and
   `VERSION` in `scripts/openrouter.py` (the workflow refuses a mismatch).
2. Optionally add `.github/release-notes/vX.Y.Z.md`; without it GitHub writes
   notes from the commits.
3. Merge or push the change to `main`. A push to `main` that changes
   `plugin.json` starts the release by itself when its version has no tag
   yet; if the version was already released, the run does nothing. You can
   also push a tag `vX.Y.Z`, or open **Actions > Release > Run workflow** and
   enter `X.Y.Z`. The workflow builds `openrouter-plugin.zip` and publishes
   the release, so the install link above always points at the newest plugin.

Contributions of new families are welcome: add them to `config.json` with a
regex that matches only one model line, and check them with `resolve`.

## Contributors

- Vladimir Provorov
- Claude Opus (Anthropic)

Thanks to Roman Zelentsov for a thorough review of 1.3.2 that found the key
scoping, chat audio and `doctor` exit code issues fixed in 1.3.3.

## License

MIT
