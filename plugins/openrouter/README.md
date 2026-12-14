# openrouter plugin

One skill that lets Claude generate images, video, speech, music and
transcripts, chat with any model about images, PDFs, audio or video, and call
any other OpenRouter endpoint. Model choices are families (Nano Banana, GPT
Image, FLUX, Veo, Seedance, ElevenLabs, Lyria and more) that resolve to the
newest model in OpenRouter's live catalog (cached six hours), so new releases
are used without updating the plugin.

## Install and set up

Get a key at openrouter.ai/settings/keys, then pick the guide for where you
use Claude. Full steps are in the repository README.

**A. Claude Code (plugin + network secret).**

1. Install: in the CLI run
   `claude plugin marketplace add vprovorov/openrouter-skill`, then
   `claude plugin install openrouter@openrouter-skill`. For cloud sessions
   (claude.ai/code, cloud and scheduled tasks), upload `openrouter-plugin.zip`
   from the latest release under Plugins > Add > Upload plugin.
2. Key: add a network secret on the cloud environment (session menu > More >
   Edit environment > Network secrets): type Bearer, websites `openrouter.ai`
   and `*.openrouter.ai`, header `Authorization`, prefix `Bearer`. Claude never
   sees the key. On your own machine, set `OPENROUTER_API_KEY` or a `.env` file
   instead.
3. Check: start a new session and ask Claude to run the OpenRouter doctor.

**B. Claude chats (skill + key skill).**

1. Install: upload `openrouter-plugin.zip` from the latest release under
   Plugins > Add > Upload plugin.
2. Network: allow `openrouter.ai` under Settings > Capabilities.
3. Key: ask Claude to "set up my OpenRouter key". It builds a separate
   `openrouter-key` skill (one `key.env` file) for you to save, so updates of
   this plugin never lose the key.
4. Check: ask Claude to run the OpenRouter doctor.

To update, install or upload the new release the same way; the network
secret and the `openrouter-key` skill stay as they are.

## Use

Ask in plain language: "make a 16:9 poster of ...", "animate this photo",
"read this aloud", "transcribe this recording", "compose a short jingle".
Claude keeps doing all text work and reads PDFs, images and documents itself;
the skill calls OpenRouter only for media and audio/video Claude cannot handle,
or when you ask for a specific model.
Change defaults with `~/.config/openrouter-skill/config.json` or
`OPENROUTER_<TASK>_MODEL` environment variables. See the repository README for
the full guide. Not affiliated with OpenRouter or Anthropic. MIT license.
