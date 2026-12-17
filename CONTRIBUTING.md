# Contributing

Thanks for helping! The app is a small Python codebase, so it's easy to find your way around.

## Get set up
1. Install Python 3.11 (tick "Add python.exe to PATH") and [VB-Cable](https://vb-audio.com/Cable/).
2. Clone the repo and run **`setup.bat`**. It creates `.venv`, installs everything, runs the tests and builds the app.
3. While developing, skip the 5–10 minute build and run from source:
   ```
   .venv\Scripts\python voicechanger\app.py
   ```

## Where things are
| File | What it does |
|---|---|
| `voicechanger/app.py` | tkinter GUI, saving and loading `settings.json` |
| `voicechanger/engine.py` | audio streams, and the per-block chain: gain → noise cancellation → gate → voice → effects → limiter |
| `voicechanger/dsp.py` | pitch/formant shifter (phase vocoder), RNNoise wrapper |
| `voicechanger/rvc.py` | real-time RVC AI voice: worker thread, SOLA crossfade, buffering |
| `voicechanger/presets.py` | built-in voices, stored as data. Adding a voice is usually one line here |
| `voicechanger/VoiceChanger.spec` | PyInstaller build recipe |

The audio callback runs every 5.3 ms (256 samples at 48 kHz). Anything slow, such as model loading, file I/O or AI inference, must stay out of `engine.process()`.

## Making a change
1. Create a branch: `git checkout -b my-change`.
2. Run the tests before pushing:
   ```
   cd voicechanger
   ..\.venv\Scripts\python test_engine.py
   ..\.venv\Scripts\python test_rvc.py     # if you touched AI voices (needs an NVIDIA GPU)
   ```
3. Push and open a pull request. Say what you changed, and how it sounded or what you measured if it affects audio.

## Please don't commit
- Voice models (`.pth`, `.index`). They're large and belong to their creators. Share a link instead.
- `dist/`, `build/` or `.venv/` (the `.gitignore` already skips them).
- Your `settings.json` or `voicechanger.log`. They contain your own file paths.

## Ideas
Open items are tracked in [ROADMAP.md](ROADMAP.md) and the GitHub Issues: hotkeys, tray icon, soundboard, Beatrice v2 for lower AI delay, and moving AI inference into a separate process so loading a voice can't stutter the audio.
