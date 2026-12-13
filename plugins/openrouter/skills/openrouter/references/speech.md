# Speech prompt guide (TTS and transcription)

Read this before writing any `tts` or `transcribe` command. Default family:
`eleven` (ElevenLabs Eleven v4, `elevenlabs/eleven-v4`), default voice `liam`.

## ElevenLabs Eleven v4 on OpenRouter

Live values from `GET /api/v1/audio/speech/models` (re-check with `models tts --search eleven`):

| Parameter | Values | Flag |
|---|---|---|
| `voice` | `adam alice bella bill brian callum charlie chris daniel eric george harry jessica laura liam lily matilda river roger sarah will`, or a custom/cloned ElevenLabs voice ID | `--voice` |
| `response_format` | `mp3`, `pcm` (OpenRouter default is `pcm`; the skill asks for `mp3`) | `--format` |
| `timestamp_granularities` | `word`, `character` | `--timestamps` (saves `.words.json`) |
| language | ISO 639-1 via `provider.options.elevenlabs.language_code`; otherwise detected from the text | `--language ru` |

Not supported on Eleven v4: `instructions` (the skill drops it with a note),
`speed` (no speed slider on v4), native multi-speaker input (the skill
synthesizes `--script` turns one by one and joins the MP3), SSML `<break>`
tags. Input limit is about 10,000 characters per request; split longer text
at paragraph boundaries and join the files.

**Delivery is controlled in the text itself**, with audio tags, punctuation and
capitals.

## Audio tags

A tag is a short direction in square brackets, written in lowercase English
even when the text is in another language. It is not spoken.

- **Placement**: right before the words it affects. A delivery tag carries
  forward until the next tag; a sound tag plays once.
- **Combine** inside one bracket: `[whispering, playful]`. Use one tag per
  clause; contradictory tags blur the result.
- **Free-form is allowed**: `[like a sports commentator, speeding up]`,
  `[nervous, trying to sound confident]`. Describe something audible; stage
  directions such as `[standing]` or `[music]` do nothing or come out as noise.
- **Ambiguous cues can turn into sound effects**. For voice quality say it
  explicitly: `[low, gravelly voice]`, not `[gravel]`.
- Tags work best when the voice already has that range. If a tag misses, try a
  neighbouring one (`[let down]` instead of `[despair]`) and regenerate.

Tags that are known to work on v4 (also v4 Turbo and v3):

| Kind | Tags |
|---|---|
| Energy up | `[excited]` `[playful]` `[amazed]` `[powerful]` `[proud]` `[optimistic]` `[startled]` |
| Heated | `[mad]` `[aggressive]` `[bitter]` `[critical]` `[sarcastic]` |
| Tense | `[anxious]` `[stressed]` `[scared]` `[confused]` `[vulnerable]` |
| Low energy | `[tired]` `[bored]` `[distant]` `[despair]` `[let down]` |
| Calm | `[peaceful]` `[content]` `[curious]` `[thoughtful]` `[warm]` |
| Volume | `[whispers]` `[softly]` `[quietly]` `[shouts]` `[low, threatening]` |
| Pace | `[slowly]` `[rushed]` `[drawn out]` `[speedy]` `[snappy]` `[pause]` `[long pause]` |
| Reactions | `[laughs]` `[laughs harder]` `[chuckles]` `[sighs]` `[gasps]` `[clears throat]` `[crying]` |
| Accent | `[British accent]` `[Irish accent]` `[strong French accent]` |
| Sound effects | `[applause]` `[clapping]` `[footsteps]` `[door creaking]` `[thunder rumbling]` `[dog barking]` |

## Pauses, emphasis, pronunciation

- Pauses: `[pause]`, `[long pause]`, an ellipsis `...`, a dash, or a paragraph
  break. Exact durations are not controllable; trim in post if needed.
- Emphasis: CAPITALS on the stressed word ("It was a VERY long day"),
  exclamation and question marks.
- Pronunciation: IPA between slashes, with stress marks: `/ˌbaɪoʊˈkemɪstri/`.
  Spell out tricky acronyms as you want them read ("A-W-S", "Azure").
- Numbers, dates and units are normalized automatically; write them out
  ("twenty twenty-six") when a specific reading matters.
- Context helps v4: a full paragraph sounds more natural than isolated lines.

## Examples

Narration (Liam, English):

    tts "[warm] Welcome back. [thoughtful] Today we look at something most
    teams get wrong... [slowly] identity. [excited] And by the end, you will
    know EXACTLY how to fix it." --voice liam --out intro.mp3

Russian with explicit language (tags stay in English, `[спокойно]` would not work):

    tts "[calm] Добро пожаловать. [excited] Сегодня мы разберём самое
    главное!" --language ru

Dialogue on ElevenLabs (two voices, joined automatically):

    turns.json: [{"text": "[curious] So how does the proxy add the key?", "voice": "liam"},
                 {"text": "[laughs] It never touches the session at all.", "voice": "sarah"}]
    tts --script turns.json --out dialogue.mp3

Do not write speaker names into `text`; they will be read aloud.

## Other TTS families

- `gemini-tts` (Google): delivery goes in `--instructions` ("warm, slow,
  smiling"), never in the text, because Gemini reads text verbatim. Native
  multi-speaker with per-turn `instructions`. Output `pcm` or `wav` only.
- Voice cloning: `--ref sample.mp3` (one to three clips of 2 s to 6 min) on
  models that support it (Fish Audio, HeyGen, Seed Audio); ElevenLabs on
  OpenRouter uses its preset or account voices instead.

## Transcription (`transcribe`)

Default family `scribe` (ElevenLabs Scribe). Useful flags:

- `--language ru` when known; improves accuracy and speed.
- `--diarize` to label speakers; `--timestamps` for segment and word times
  (both switch to `verbose_json`; use `--out file.json`).
- `--keyterms Azure Entra OpenRouter` to bias rare words and names.
- `--prompt "Technical talk about cloud identity"` gives context on models
  that accept it.

Files are sent as base64; for large recordings pass a public URL instead.
