# openrouter plugin

One skill that lets Claude generate images, video, speech, music and
transcripts, chat with any model about images, PDFs, audio or video, and call
any other OpenRouter endpoint. Model choices are families (Nano Banana, GPT
Image, FLUX, Veo, Seedance, ElevenLabs, Lyria and more) that resolve to the
newest model in OpenRouter's live catalog (cached six hours), so new releases
are used without updating the plugin.

## Install

In Claude Code:

```
claude plugin marketplace add vprovorov/openrouter-skill
claude plugin install openrouter@openrouter-skill
```

In the Claude apps, upload `openrouter-plugin.zip` from the latest release under Plugins > Add > Upload plugin.

## Setup

Add an OpenRouter key the way that fits where you use Claude:

- **Claude Code cloud sessions** (claude.ai/code, cloud tasks, scheduled
  tasks): a network secret for `openrouter.ai` and `*.openrouter.ai` (header
  `Authorization`, prefix `Bearer`) on the cloud environment, so Claude never
  sees the key.
- **Regular claude.ai chats:** ask Claude to "set up my OpenRouter key". The
  skill saves the key as a separate `openrouter-key` skill (one `key.env`
  file) for you to save, so updates of this plugin never lose it. Allow
  `openrouter.ai` under Settings > Capabilities. Cloud sessions pick up the
  saved skill too.
- **Locally:** the `OPENROUTER_API_KEY` environment variable or a `.env` file
  with `OPENROUTER_API_KEY=...` in the working folder.

Then ask Claude to run the OpenRouter doctor to confirm the key works.

## Use

Ask in plain language: "make a 16:9 poster of ...", "animate this photo",
"read this aloud", "transcribe this recording", "compose a short jingle".
Claude keeps doing all text work and reads PDFs, images and documents itself;
the skill calls OpenRouter only for media and audio/video Claude cannot handle,
or when you ask for a specific model.
Change defaults with `~/.config/openrouter-skill/config.json` or
`OPENROUTER_<TASK>_MODEL` environment variables. See the repository README for
the full guide. Not affiliated with OpenRouter or Anthropic. MIT license.
