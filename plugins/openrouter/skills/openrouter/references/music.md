# Music prompt guide

Read this before writing any `music` command. Default family: `lyria`
(Google Lyria Pro). `lyria-clip` makes short clips. Music goes through the
chat-completions audio path, the least standardized one; if a model errors,
show the error and try another from `models chat --output audio`.

## Prompt structure

Lead with the genre, then add detail:

1. **Genre**, or a blend: "synthwave", "acoustic folk with lo-fi drums".
2. **Tempo and key**: "around 90 BPM", "in D minor".
3. **Mood**: upbeat, melancholic, dreamy, tense, triumphant.
4. **Instruments** and how they interact: "warm Rhodes chords, brushed drums,
   upright bass walking under a muted trumpet melody". Lyria chooses
   instruments itself unless you name them.
5. **Structure** with section tags or arrows:
   `[Intro] -> [Verse 1] -> [Chorus] -> [Bridge] -> [Outro]`.
6. **Timing cues**: "build to a beat drop at 12 seconds", "fade out at the end".
7. **Vocals or not**: say "Instrumental only" when there should be no voice.
8. **Use**: "podcast intro", "background loop for a product video".

**Length is not controlled by the prompt.** Tested on OpenRouter: `lyria-clip`
returns about 30 seconds and `lyria` about 60 seconds or more, whatever the
prompt says. For a shorter piece use `--model lyria-clip --duration 15`; the
skill cuts it with a fade-out (needs ffmpeg). Write the prompt so the music
works when cut: "strong opening, hook in the first 10 seconds".

Do not name real artists or copyrighted songs; describe the sound instead
("bright 80s synth-pop with gated reverb drums").

## Lyrics and vocals

Put lyrics under a `Lyrics:` header, one section tag per block. Parentheses
mark backing vocals or ad-libs:

    Upbeat indie pop, 118 BPM, in G major. Female soprano lead, airy, with
    handclaps and jangly guitars. [Intro] -> [Verse 1] -> [Chorus] -> [Outro]

    Lyrics:
    [Verse 1]
    Morning light on the harbor wall
    Coffee cold but I hear you call
    [Chorus]
    We are moving on (moving on)
    Every road is a song

Voice profiles that work: "Female Soprano", "Female Alto", "Male Tenor",
"Male Baritone", plus timbre ("breathy", "raspy", "bright"). Spoken-word parts
and vocal chops can be described too.

## Examples

    music "Podcast intro. Modern cinematic electronic, 100 BPM, confident and
    curious. Pulsing analog bass, crisp hi-hats, a rising synth arpeggio from
    the first second. Instrumental only." --model lyria-clip --duration 15

    Lo-fi hip hop loop, 80 BPM, rainy evening mood. Dusty vinyl crackle, mellow
    piano chords, soft boom-bap drums, subtle bass. Instrumental only.

## Output

The skill saves WAV or MP3 depending on what the model returns (raw PCM is
wrapped as 48 kHz stereo WAV; adjust with `--pcm-rate` and `--pcm-channels`
if playback speed sounds wrong).
