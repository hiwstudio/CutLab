# Talk Edit

Re-edits a recorded talk into a tight social video: picks the best lines in story order,
removes fillers and restarts, cuts on the quietest point between words, and adds
word-synced captions, punch-in zooms, motion graphics, SFX, music and a -14 LUFS master.

Use it for **your own long recording** (a talking head, a ramble, a podcast take) that
should become one finished video. For pulling many short clips out of a long video, use
Clipinn or Viral Clip Engine instead.

Built from the proven Smart System Guy Video 01 pipeline: a 15-minute ramble became a
5:17 cut. Replaying that plan through this engine reproduces the original cut piece
for piece.

## Run

From the CutLab root (`scripts\engine.ps1 talk ...` = `py talkedit.py ...` in this folder):

```powershell
scripts\engine.ps1 talk new my-talk C:\Videos\talk.mp4 C:\Videos\extra.mp4 --keys m,f
scripts\engine.ps1 talk transcribe my-talk
# agent writes engines\talk-edit\projects\my-talk\plan.py (below)
scripts\engine.ps1 talk preview my-talk        # then READ preview.txt
scripts\engine.ps1 talk jointest my-talk m 123.40 128.00   # only for a bad join
scripts\engine.ps1 talk cut my-talk
scripts\engine.ps1 talk render my-talk --frames 0-300      # quick look first
scripts\engine.ps1 talk render my-talk
scripts\engine.ps1 talk master my-talk --music calm/some-bed.mp3
```

`<project>` is a name under `projects/` (Git-ignored) or any folder path. Output:
`out/final-no-music.mp4` and, with `--music`, `out/final.mp4`. Both are 1080x1920 at 30 fps
by default (`new --size 1920x1080` for landscape).

`project.json` lists the sources. Each has a short key (`m`, `f`, ...), a `gain`
(loudness match between recordings), and `punch_in` (alternating zoom to hide jump cuts;
on for the first source only by default).

## Agent workflow (operator mode: you are the editor, no LLM API)

1. **Read the whole transcript**: `transcripts/<key>.txt`. Each word appears as `word@start`.
2. **Write `plan.py`**: start from `examples/plan.example.py`.
   - `KEEP`: `(key, a, b)` source ranges **in story order**, not recording order. Lead
     with the strongest line as a hook. Every whole word whose **start** is inside
     `[a, b]` is kept.
   - `DROP`: `(key, word_start)` fillers and restarts inside kept ranges, such as "um",
     "you understand", "like" and repeated words. Keep a "like" that carries meaning.
3. **`preview`**, then **read `preview.txt` start to finish**. Whisper's word edges are off by
   up to 0.2 s and it silently drops words, so only a transcript of the cut itself shows
   broken sentences and smudged joins. Fix a bad join with `jointest` (transcribe a few
   candidate start points) and record the winner in `START_AT`. Rerun `preview` until
   every sentence finishes.
4. **Graphics**: in `OVERLAYS`, anchor every time to a spoken word with a source anchor
   `"@<key><seconds>"`, e.g. `"@m151.10"`. Anchors still hold after `KEEP` changes.
   Give flows an `"at"` list so each step lands on its word.
5. **`cut`**, then `render --frames` for a sample, check it, then the full `render`, then `master`.
   Captions come from the preview transcript when it matches the current cut. Otherwise
   `cut` warns you.

## Plan keys

| Key | Meaning |
|---|---|
| `KEEP` | `[(key, a, b), ...]` ranges in story order |
| `DROP` | `[(key, word_start), ...]` words removed inside ranges; one that matches nothing is an error |
| `START_AT` | `[(key, first_word_start, cut_time), ...]` join overrides verified with `jointest` |
| `PHRASE_FIXES` | `[("chat jbt", "ChatGPT\|"), ...]` caption fixes on the preview transcript; `\|` splits per word, `""` hides a word |
| `FIXES` | `[("mp4", "MP4"), ...]` single-word caption replacements |
| `FIXAT` | `[(key, word_start, "Text"), ...]` one mis-heard word (used only without a preview) |
| `HL` | words highlighted in the accent colour |
| `OVERLAYS` | graphics, see below |
| `SFX` | `[{"s": "@m58.44", "src": "whoosh/whoosh-01.mp3", "vol": 0.35}, ...]`: a file under `public/`, or from the shared [production-assets](https://github.com/hiwstudio/production-assets) `sfx/` library (`$HOME\assets` or `ALLTRON_ASSETS`) |
| `THEME` | colour overrides: `ink`, `ink2`, `paper`, `muted`, `green`, `accent` |
| `ZOOMS` | punch-in cycle, default `[1.0, 1.12, 1.05, 1.16]` |

Overlay types (`s`/`e` are anchors, output seconds, or `"END"`):

| `t` | Fields |
|---|---|
| `kicker` | `text`, optional `y`: small label pill |
| `headline` | `lines`, `accent` (line index): full-frame serif card |
| `image` | `src` (under `public/`), `mode` `full`/`card`, `pan` `zoom`/`down`, `panPct`, `caption` |
| `video` | `src`, `from` (seconds), `mode`, `caption`: muted b-roll |
| `stat` | `items: [{value, suffix, label}]`, `note`: counting numbers |
| `terminal` | `title`, `lines`: typed-out terminal (`$`/`>` lines green, `✓` lines accent) |
| `flow` | `title`, `steps`, `verdict`, `good`, `at`: steps stacked on their spoken words |
| `endcard` | `kicker`, `title` (`\n` for line breaks), `rows`, `cta`, `handle` |

## Rules that came from real mistakes

- Select words by **start** time. Selecting by end time dropped the last word of 11 ranges.
- Cuts snap to the quietest 10 ms near each word edge and are frame-aligned, so 60+ joins
  don't drift captions.
- Mix music in `master`, not in the composition, so the no-music version costs nothing.
- Never report a cut done without reading `preview.txt`.
