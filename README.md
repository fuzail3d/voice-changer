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

## Install
First install [VB-Cable](https://vb-audio.com/Cable/) and reboot. Then choose one of these:

**A. Download the ready-made app (no Python needed)**
1. From [Releases](../../releases/latest), download every `VoiceChanger-Windows.zip.00x` part and `join.bat` into one folder.
2. Run `join.bat`, then extract `VoiceChanger-Windows.zip`.
3. Run `VoiceChanger\VoiceChanger.exe`.

**B. Build it yourself (for contributors)**
1. Install Python 3.11 and tick "Add python.exe to PATH".
2. Clone this repo and double-click **`setup.bat`**. It installs everything into `.venv`, runs the tests and builds the app. It needs about 12 GB of disk and takes 15–30 minutes the first time.
3. Run `voicechanger\dist\VoiceChanger\VoiceChanger.exe`. Run `setup.bat` again after pulling changes.

## Use it
1. Pick your mic, set **Send to** to *CABLE Input*, and press **Start**.
2. In your game or Discord, choose **CABLE Output** as your microphone.
3. Click a voice. All of its settings appear on the right and change the sound live. Click **Save** to keep them.

To add an AI voice, click **+ Add AI voice…** and pick the `.pth` file, then the `.index` file. The first one downloads about 550 MB of shared base models. If a male voice goes into a female model, set **Pitch shift** to about +12.

## Contributing
See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, code layout, tests and what not to commit. [ROADMAP.md](ROADMAP.md) has the plan and what's left to do.

## License
GPL-3.0 (see [LICENSE](LICENSE)). The app bundles [pedalboard](https://github.com/spotify/pedalboard), which is GPL-3.0. Voice models are not included. Use models you have the rights to, for personal use.
