# Voice Changer — Roadmap

A free, Voicemod-style real-time voice changer for Windows. It sits between your mic and the game, Discord or OBS.

```
Real mic ──► [our app: capture → effects chain → output] ──► VB-Cable Input
                                                                    │
Game / Discord / OBS  ◄── picks "CABLE Output" as its microphone ◄──┘
                     (optional) monitor copy ──► your headphones
```

**Status:** Phases 0–2 done. Phase 3 partly done: tkinter GUI (`voicechanger/app.py`) with RNNoise noise cancellation, built to `voicechanger/dist/VoiceChanger/VoiceChanger.exe`. Still to do in Phase 3: tray icon, hotkeys, soundboard. Phase 4 (RVC) works: load any RVC `.pth` + `.index` in the app. Measured on an RTX 3080 Ti: ~50 ms per 60 ms step, **~210–260 ms total delay**. Beatrice v2 (lower delay) is not done yet.

## Key decisions (all free)

| Piece | Choice | Why |
|---|---|---|
| Virtual mic | **VB-Audio Virtual Cable** (free for personal use) | Writing our own Windows audio driver needs a paid code-signing certificate. Don't build one; have the user install VB-Cable and detect it. |
| Language | **Python 3.11** | Every library we need (DSP and AI) is in Python. Latency is fine if the audio callback only runs NumPy and native code. |
| Audio I/O | `sounddevice` (PortAudio, WASAPI) | Duplex stream, picks the input and output devices, small block sizes. |
| Pitch and formant | Own phase vocoder in `dsp.py` (NumPy) | Real-time pitch shift **with separate formant shift**, which makes "woman" sound like a woman, not a chipmunk. Adds 16 ms. `python-stretch` and pedalboard's `PitchShift` both failed on real-time 256-sample blocks. |
| Effects | `pedalboard` (Spotify, GPL-3) | Reverb, delay, EQ, distortion, chorus, bitcrush, compressor, all native C++. |
| AI voices (later) | **RVC** (Retrieval-based Voice Conversion) | Free and open source; runs on a consumer GPU. |
| UI | PySide6 (Qt) | Real desktop app with a tray icon. Start with a CLI and add this in Phase 3. |
| Packaging | PyInstaller + Inno Setup | Both free. |

**Anti-cheat:** the app never touches the game process. The game just sees a microphone (VB-Cable), so Vanguard (Valorant) has no reason to flag it. Keep it that way: no injection, no hooks into games.

**License note:** `pedalboard` is GPL-3, so if you distribute the app, its source must be GPL-compatible. That's fine for a free, open project.

---

## Phase 0 — Passthrough (½–1 day)
The goal is to prove the in-between layer works before adding any effects.
- Install VB-Cable. Write a script that lists devices and opens a duplex stream: mic → VB-Cable Input.
- Add a monitor toggle that sends a copy to your headphones.
- Measure round-trip latency. **Measured: ~47–49 ms** (WASAPI shared mode adds ~22 ms per side; exclusive mode was worse on this PC). Bluetooth mics add another 100+ ms on top.
- **Done when:** in Discord or Valorant you select "CABLE Output" as the mic and a friend hears you normally.

## Phase 1 — DSP engine and basic voices (3–5 days)
- Build the effect chain: noise gate → pitch/formant shift → EQ → effects → limiter.
- Store each voice as a **preset**: a small JSON or dict of parameters. The engine has one code path; voices are only data.
- Starting presets (assuming a male input voice; tune by ear):

| Voice | Pitch (semitones) | Formant (semitones) | Extras |
|---|---|---|---|
| Child | +7 | +5 | high-shelf boost |
| Girl | +6 | +4 | light air/brightness |
| Woman | +4 | +2.5 | slight high-shelf |
| Old man | −2 | −1 | light tremolo (shaky voice), low-pass 7 kHz, mild saturation |
| Deep / Demon | −6 | −4 | distortion, reverb |
| Robot | 0 | 0 | ring modulator / bitcrush |

- **Done when:** you can switch presets live without clicks or dropouts, at under 40 ms latency.

## Phase 2 — Valorant-style character presets (3–5 days)
These are **effect chains inspired by** each agent, not copies of the actor's voice. That is how Voicemod does it too.

| Agent | Starting point | How close DSP can get |
|---|---|---|
| **Omen** | pitch −4, formant −2, an octave-down copy mixed in at ~30%, dark low-pass, short metallic delay plus a large reverb | Very close, because his voice *is* an effect |
| **Viper** | pitch −1, band-pass 300 Hz–3.5 kHz with a small-room reflection (gas-mask feel), slight saturation | Good |
| **Cypher** | low-pass ~4 kHz (mask muffle), light chorus | Partial: his identity is mostly the accent |
| **Reyna** | (from male) pitch +5, formant +3, plus a faint −12 st layer at ~15% and a dark reverb | Partial |
| **Jett** | pitch +6, formant +4, bright EQ | Partial |
| **Phoenix** | pitch +1, presence boost around 3 kHz, mild saturation | Partial |
| **Gekko** | pitch +3, formant +2 (younger), bright | Partial |

DSP changes *timbre*, not accent or speaking style. Phase 4 trains AI models on each agent's real voice to get the actual sound. These presets stay as the low-latency fallback.

## Phase 3 — Usable app (1–2 weeks)
- PySide6 window: device pickers, a preset grid, a monitor toggle, an input level meter.
- System tray, start with Windows, remember the last preset.
- **Global hotkeys** to switch voice and toggle the effect on/off (`keyboard` or `pynput` library).
- First-run check: if VB-Cable isn't installed, show the download link and explain the steps.
- Optional (Voicemod has it): a **soundboard** that plays clips into the same output stream.

## Phase 4 — Real-time AI voice conversion (2–4 weeks)
Zero delay doesn't exist for any voice changer, Voicemod included. The real targets:
- **Under ~60 ms:** you can't feel it while talking.
- **Under ~150 ms:** nobody else can tell, because game voice chat already adds 100–200 ms of network delay.
- **Don't monitor your own AI voice** in your headphones while talking. Hearing yourself late is what makes any delay feel bad.

Two engines, both free. Build both behind the same preset interface:

| Engine | Latency | Hardware | Quality |
|---|---|---|---|
| **Beatrice v2** (trainer is open source) | **~50 ms** | Runs on the **CPU**, no GPU needed | Good, built for real-time |
| **RVC** (tuned) | ~80–150 ms | NVIDIA GPU (RTX 3060 or better) | Best |

- **Beatrice v2 is the default** for "instant" in-game use; RVC is the high-quality option.
- RVC low-latency settings: the `rmvpe` pitch method, fp16, a small chunk size (~0.1–0.2 s), a small "extra" context, and WASAPI/ASIO devices.
- Reuse `w-okada/voice-changer` (MIT), which already runs both engines in real time, as the reference or as the backend. Don't write inference from scratch.
- **Agent voice models (personal use):** one RVC model per agent.
  1. Collect 10–30 minutes of each agent's voice lines: the Valorant wiki audio, or YouTube "all voice lines" videos (download with `yt-dlp`).
  2. Remove music, SFX and the game's built-in effects with **Ultimate Vocal Remover** (free). Cut out silence and overlapping voices.
  3. Train a **Beatrice v2** model (for in-game, low latency) and/or an **RVC** model (for best quality) on the same clean audio. Either works on a local GPU or free Google Colab. For RVC, about 200–300 epochs is usually enough.
  4. Load the model as a preset. For Omen, add the Phase 2 effect chain on top of the model, because his in-game voice is processed.
- Before training, check sites like voice-models.com: community RVC models for these agents may already exist.
- Keep the models private: don't share them or ship them inside the app. Riot and the voice actors own those voices.

## Phase 5 — Ship it (3–5 days)
- PyInstaller build plus an Inno Setup installer, with a link to VB-Cable (bundling it requires VB-Audio's permission).
- Optional AI model download, so the base installer stays small.
- A crash log file, and a "reset audio devices" button (the most common support issue).

---

## Suggested folder layout
```
voicechanger/
  engine.py      # duplex stream + effect chain (Phase 0–1)
  presets.py     # all voices as data (Phase 1–2)
  app.py         # PySide6 UI, tray, hotkeys (Phase 3)
  rvc/           # AI backend (Phase 4)
```

## Next step
Phase 0: `pip install sounddevice numpy`, install VB-Cable, and write the passthrough script.
