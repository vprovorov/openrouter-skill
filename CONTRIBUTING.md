# Contributing

Ideas, bug reports and pull requests are welcome. Open an issue with the
**Bug report** or **Idea or feedback** template, or send a pull request.

## Ground rules

- **Never commit a key.** No `.env`, `key.env`, `openrouter_key.txt` or
  `.skill` packages; `.gitignore` covers them, but check your diff.
- The script uses the **Python standard library only** (3.9+). Please keep it
  that way so the skill runs anywhere without installs.
- **Claude first.** The skill is for what Claude cannot do itself (media
  generation, listening to audio and video, or an explicitly requested
  model). Text work and reading documents stay with Claude; see SKILL.md.

## Adding or fixing a model family

Families live in `plugins/openrouter/skills/openrouter/config.json`: a regex
over OpenRouter model ids plus the catalog it belongs to. Make the regex
match only one model line, then check it:

```bash
S=plugins/openrouter/skills/openrouter/scripts/openrouter.py
python3 $S models image --search flux     # see the ids
python3 $S resolve                        # every family and what it points to now
python3 $S image "test" --model flux --dry-run
```

`--dry-run` prints the request without spending credits.

## Checking a change

```bash
python3 -m py_compile plugins/openrouter/skills/openrouter/scripts/openrouter.py
python3 -m unittest discover -s tests -v    # no key, no network, no credits
python3 $S doctor
```

The tests run local HTTP servers in place of OpenRouter. Add one for any bug
you fix.

If you change what the skill tells Claude, update `SKILL.md` and, where users
would notice, the README.

## Releases

Bump the version in `plugins/openrouter/.claude-plugin/plugin.json` and
`VERSION` in `scripts/openrouter.py`, and add
`.github/release-notes/vX.Y.Z.md`. Merging a version bump into `main`
publishes the release with `openrouter-plugin.zip` automatically. Docs-only
changes need no version bump.
