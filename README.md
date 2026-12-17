# Voice Changer

A free, real-time voice changer for Windows, in the style of Voicemod. It sits between your mic and your games or Discord:

```
mic -> noise cancellation -> voice (effects or AI model) -> VB-Cable -> game / Discord uses "CABLE Output" as its mic
```

## Features
- **Basic voices:** Child, Girl, Woman, Old man, Deep / Demon, Robot. Uses its own pitch + formant shifter, about 16 ms of delay.
- **Valorant-inspired effect voices:** Omen, Viper, Cypher, Reyna, Jett, Phoenix, Gekko.
- **AI voices:** load any RVC v1/v2 `.pth` model (plus optional `.index`), e.g. from Hugging Face. On an RTX 3080 Ti the total delay is about 210–260 ms.
- **Noise cancellation (RNNoise)**, noise gate, mic boost and a limiter.
- **GUI** that shows every setting of every effect, live, with settings saved to `settings.json`.

## Setup
1. Install [VB-Cable](https://vb-audio.com/Cable/) and reboot.
2. Install Python 3.11, then the packages in `requirements.txt` (follow the notes in that file for PyTorch and `infer-rvc-python`).
3. Run `python voicechanger/app.py`, pick your mic, set **Send to** to *CABLE Input*, and press **Start**.
4. In your game or Discord, choose **CABLE Output** as your microphone.

To add an AI voice, click **+ Add AI voice…** and pick the `.pth` file, then the `.index` file. The first one downloads about 550 MB of shared base models. If a male voice goes into a female model, set **Pitch shift** to about +12.

## Build the .exe
```
cd voicechanger
python -m PyInstaller VoiceChanger.spec --noconfirm
```
The output is `voicechanger/dist/VoiceChanger/VoiceChanger.exe`, a folder build of about 5 GB because PyTorch is bundled. Close the app before rebuilding: a rebuild replaces the whole folder, including `settings.json`.

## Tests
```
cd voicechanger
python test_engine.py   # DSP, presets, noise cancellation, settings
python test_rvc.py      # AI voice end to end (needs PyTorch + GPU)
```

See [ROADMAP.md](ROADMAP.md) for the plan and status.
