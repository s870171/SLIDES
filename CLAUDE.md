# CLAUDE.md — Narrated Deck Generator

## Project Goal
Build a command-line tool that takes a PowerPoint deck and a narration script and produces:

- An MP4 video with synchronized per-slide AI narration (ElevenLabs)
- A modified `.pptx` with per-slide audio embedded and auto-advance timings set

Personal tool. Local run only. No web UI, no hosting, no auth.

## Inputs

- `deck.pptx` — source slides (**137 slides** for first run)
- `narration.txt` — narration script, where slide boundaries are marked by `<break time="2s"/>` on its own line
- `config.yaml` — see below

## Config schema
```yaml
elevenlabs_api_key: "..."
voice_id: "..."
model_id: "eleven_multilingual_v2"
voice_settings:
  stability: 0.5
  similarity_boost: 0.75
output_dir: "./build"
video_resolution: [1920, 1080]
```

## Pipeline stages
Build as separate scripts under `src/`, each runnable independently so we can re-run any stage without repeating earlier ones. Stage outputs cached in `build/`.

### Stage 1 — `split_narration.py`
- Read `narration.txt`
- Split on `<break time="2s"/>` appearing on its own line (regex: `\n\s*<break\s+time="2s"\s*/>\s*\n`)
- Strip all `<break time="2s"/>` tags that sit at slide boundaries (beginning/end of a chunk). Keep breaks that are mid-slide — those produce intentional pauses in ElevenLabs output.
- Validate: chunk count must equal slide count in `deck.pptx`. Hard fail with clear message if mismatch (e.g., "Expected 137 chunks, got 135. Check boundaries near chunks 73, 98.")
- Output: `build/chunks/slide_001.txt … slide_NNN.txt`

### Stage 2 — `generate_audio.py`
- For each `slide_NNN.txt`, call ElevenLabs API
- Use the `text-to-speech-with-timestamps` endpoint (returns audio + character-level alignment JSON) — we want the timestamps saved even though Phase 1 doesn't use them; Phase 2 (highlights) will
- Save `build/audio/slide_NNN.mp3` and `build/audio/slide_NNN.json` (timestamps)
- Resume logic: skip slides that already have both files. Critical for 137-slide runs — if the API rate-limits or errors partway through, re-running picks up where it left off.
- Rate limit: 1 concurrent request, small sleep between calls. Don't parallelize — not worth the complexity for a one-time run.
- Log progress: `Generated 47/137 — slide_047.mp3 (14.2s audio, 2,143 chars)`
- On failure of any single slide, log clearly but continue to the next. Print a summary of failed slide numbers at the end.

### Stage 3 — `render_slides.py`
- Convert `deck.pptx` to per-slide PNG images at configured resolution
- Use LibreOffice headless: `libreoffice --headless --convert-to pdf deck.pptx` then `pdftoppm` to PNG. Check at project start that `libreoffice` and `pdftoppm` are on PATH; fail loudly with install instructions if not.
- Alternative: if LibreOffice produces ugly rendering (it sometimes butchers fonts and SmartArt), fall back to `python-pptx + PIL` to composite. Default: try LibreOffice first, inspect output, decide.
- Output: `build/slides/slide_001.png … slide_NNN.png`

### Stage 4 — `build_video.py`
- For each slide: compute audio duration from the MP3, create a video segment of that PNG shown for that duration, muxed with that audio
- Concatenate all segments into `build/deck.mp4`
- Use `ffmpeg` directly via subprocess, not moviepy — faster and fewer dependency issues
- H.264, AAC audio, yuv420p pixel format for universal compatibility

### Stage 5 — `build_pptx.py`
- Load `deck.pptx` with `python-pptx`
- For each slide, insert the corresponding MP3 as audio shape
- Set audio to auto-play on slide load, hide audio icon during show
- Set slide transition to "Advance on time" with the audio duration
- Save as `build/deck_narrated.pptx`
- Known limitation: `python-pptx` has weak support for advance-on-time transitions. If it doesn't work cleanly, write the advance timings into XML directly (`p:transition` with `advTm` attribute). Document the XML fallback in a comment.

## Orchestrator — `run.py`
```
python run.py --config config.yaml --stages all
python run.py --config config.yaml --stages 1,2    # just narration split + audio gen
python run.py --config config.yaml --stages 2 --slides 47,98    # regenerate specific slides
```

## Non-negotiables
- **Idempotent stages.** Every stage checks for existing outputs and skips unless `--force` is passed.
- **Loud failures.** No silent `try/except`. If anything breaks, print what broke, which slide, and the next step.
- **No web UI, no Docker, no cloud.** Runs on my laptop.
- **Type hints on all public functions.** Use `pathlib.Path`, never string paths.
- **Log to both stdout and `build/run.log`.** Timestamped.

## Out of scope for this build
- AI laser highlight / signaling overlays (Phase 2 — separate project later)
- Web UI / SaaS
- Multi-voice / per-slide voice switching
- Subtitle generation

## Test plan
Before running on the full 137-slide deck:
1. Create `test_deck.pptx` with 3 slides
2. Create `test_narration.txt` with 3 chunks separated by `<break time="2s"/>` lines
3. Run full pipeline, inspect `build/deck.mp4` and `build/deck_narrated.pptx`
4. Verify: audio plays per slide, slides advance automatically, timings match audio lengths
5. Only then run on the full deck

## Repo layout
```
narrated-deck/
├── CLAUDE.md
├── config.yaml
├── deck.pptx
├── narration.txt
├── requirements.txt
├── src/
│   ├── split_narration.py
│   ├── generate_audio.py
│   ├── render_slides.py
│   ├── build_video.py
│   ├── build_pptx.py
│   └── run.py
└── build/                # gitignored
    ├── chunks/
    ├── audio/
    ├── slides/
    ├── deck.mp4
    ├── deck_narrated.pptx
    └── run.log
```

## Build order
1. Stage 1 (splitter) + 3-slide test file → verify chunking works
2. Stage 2 with 3 slides → verify ElevenLabs output quality and resume logic
3. Stage 3 → decide LibreOffice vs python-pptx rendering path
4. Stage 4 → minimal MP4 assembly
5. Stage 5 → embedded-audio pptx
6. Orchestrator + flags
7. Run full 137-slide deck

## Things to watch for
1. The chunk count mismatch will happen. With 137 boundaries and a hand-edited script, there will be off-by-one errors. The validation in Stage 1 is the most important guardrail.
2. LibreOffice rendering is the most likely failure point. Fonts, SmartArt, gradient fills — LibreOffice occasionally mangles these. Manual PowerPoint PNG export is the fallback; Stage 3 should skip rendering if the PNGs already exist.
3. ElevenLabs cost check before Stage 2. Generate slide 1 first, listen, decide on voice before burning credits on the rest.
