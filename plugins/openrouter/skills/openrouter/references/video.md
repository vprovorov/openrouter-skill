# Video prompt guide

Read this before writing any `video` command. Default family: `gemini-omni`
(Gemini Omni Flash). Check limits for the chosen model with
`models video --search <name>`: each model lists its own durations,
resolutions, aspect ratios and whether it generates audio. The skill snaps
unsupported values to the nearest allowed one and prints a NOTE.

## Prompt structure

Describe one shot (or a short sequence) like a director's note:

1. **Shot and camera**: framing (wide, medium, close-up, extreme close-up),
   angle (eye level, low angle, overhead), movement ("slow push in", "dolly
   left", "handheld", "locked off", "one continuous shot").
2. **Subject and action**: who, what they do, in order. Use present tense and
   concrete verbs. One main action per 4 to 8 seconds.
3. **Setting and time**: place, weather, time of day.
4. **Light and look**: "soft overcast light", "neon reflections on wet
   asphalt", film stock or lens feel ("35mm film, shallow depth of field").
5. **Sound** (models that generate audio): ambience, effects, music mood.
6. **Dialogue**: speaker description, colon, line in double quotes:
   `The woman in the red coat says: "We are already late."`
   Keep lines short enough to be spoken in the clip length (about 2 to 3 words
   per second).
7. **Constraints**: "no jump cuts", "no text on screen", "no music, only
   ambience".

Example:

    Medium shot, slow push in. A barista in a green apron pours latte art in a
    small sunlit cafe in the morning, steam rising from the cup. Warm, soft
    window light, shallow depth of field, 35mm film look. Sound: quiet espresso
    machine hiss, soft cafe chatter. She looks up and says: "First one's on
    the house." One continuous shot.

## Image-to-video and references

- `--first-frame img.png`: the video starts exactly on this image. Describe
  only the motion and what changes; do not re-describe the whole picture.
- `--last-frame img.png`: the video ends on this image; describe the path
  between the frames ("the camera rises and turns to reveal...").
- `--ref` (repeatable): images, videos or audio that guide the result on models
  that accept them. Character or product consistency: pass a clean reference
  image and say "the same character as the reference". Audio reference: "cut
  the visuals to the beat of the reference music".
- Good first frames come from the `image` command (Nano Banana 3) at the same
  aspect ratio as the video.

## Edit and extend

- `--previous-job JOB_ID --task edit` with a prompt describing only the change:
  "Change the butterfly to a bee, keep everything else the same."
- `--previous-job JOB_ID --task extend` continues the clip; describe what
  happens next. Gemini Omni extends in roughly 10 second steps.

## Settings by use

| Use | Aspect | Resolution | Duration |
|---|---|---|---|
| Shorts, Reels, TikTok | 9:16 | 1080p | 6 to 10 s |
| YouTube, slides | 16:9 | 1080p | 8 s |
| Draft or test | any | 720p | shortest allowed, `--model veo-lite` (cheapest) |

Video is the most expensive output. Draft at 720p and the shortest duration,
confirm the look, then render the final. Jobs take minutes; if the command
prints `PENDING`, resume with `video-status JOB_ID`.

## Common fixes

- Morphing or melting objects: fewer simultaneous actions, slower camera.
- Wrong person speaking: describe each speaker distinctly before their line.
- Unwanted cuts: add "one continuous shot, no cuts".
- Gibberish on-screen text: avoid text in video; add titles in editing.
