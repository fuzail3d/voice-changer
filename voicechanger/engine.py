"""Audio engine: mic -> process() -> VB-Cable ("CABLE Input"), plus an optional monitor output.

Games/Discord use "CABLE Output" as their microphone. The app (app.py) drives this module.
"""
import collections
import threading

import numpy as np
import sounddevice as sd
from pedalboard import Limiter, NoiseGate, Pedalboard

from dsp import Denoiser, Shifter
from presets import PRESETS

RATE, BLOCK = 48000, 256
WASAPI = next(i for i, h in enumerate(sd.query_hostapis()) if "WASAPI" in h["name"])

voice = "Normal"
input_gain_db = 0.0
denoise_on = True
denoiser = Denoiser()
shifter, layer_shifter = Shifter(hop=BLOCK), Shifter(hop=BLOCK)
gate = NoiseGate(threshold_db=-50, ratio=10)
limiter = Limiter(threshold_db=-1)
boards = {name: Pedalboard(p["fx"]) for name, p in PRESETS.items()}
stats = {"peak": 0.0, "xruns": 0}
models_dir = "models"  # where the shared AI base models are downloaded; set by the app
ai = {}  # AI voice name -> loaded rvc.RVCStage
ai_status = {}  # AI voice name -> "loading" / "ready" / error text


def add_voice(name, p):
    PRESETS[name] = p
    boards[name] = Pedalboard(p["fx"])


def remove_voice(name):
    global voice
    if voice == name:
        voice = "Normal"  # first, so the audio callback never looks up a deleted voice
    for d in (PRESETS, boards, ai, ai_status):
        d.pop(name, None)


def activate(name):
    """Select a voice. AI voices load in the background (first time: seconds) and restart from silence."""
    global voice
    voice = name
    p = PRESETS[name]
    if "model" not in p:
        return
    if name in ai:
        ai[name].block_s = p["block"]
        ai[name].reset()
    elif ai_status.get(name) != "loading":
        ai_status[name] = "loading"
        threading.Thread(target=_load_ai, args=(name, p), daemon=True).start()


def _load_ai(name, p):
    try:
        from rvc import RVCStage  # needs PyTorch; imported only when an AI voice is used

        ai[name] = RVCStage(p["model"], p["index"], models_dir=models_dir, block_s=p["block"])
        p["block"] = ai[name].block_s  # may have grown to fit the model's speed; the app shows and saves it
        ai_status[name] = "ready"
    except Exception as e:
        ai_status[name] = f"failed: {type(e).__name__}: {e}"


def process(x):
    """Mono float32 block in, same-length block out:
    gain -> noise cancellation -> gate -> pitch/formant (+layer) or AI voice -> effects -> limiter."""
    p = PRESETS[voice]
    x = x * np.float32(10 ** (input_gain_db / 20))
    if denoise_on:
        x = denoiser(x)
    x = gate(x, RATE, reset=False)
    shifter.set(p["pitch"], p["formant"])
    y = shifter(x)  # always run, so its history is current when you switch voices
    if "model" in p:
        stage = ai.get(voice)
        if stage is None:
            return np.zeros_like(x)  # model still loading: stay silent rather than send your real voice
        stage.pitch, stage.index_rate, stage.f0_method, stage.max_slack_s = p["pitch"], p["index_rate"], p["f0"], p["slack"]
        stage.silence_db = gate.threshold_db  # the app's "Noise gate" slider also decides when the AI goes quiet
        y = stage(x)
    elif not (p["pitch"] or p["formant"]):
        y = x  # skip the shifter's 16 ms delay when it would change nothing
    if p["layer"]:
        layer_shifter.set(p["layer"][0], p["layer"][1])
        y = y + np.float32(p["layer"][2]) * layer_shifter(x)
    y = boards[voice](y, RATE, reset=False)
    return limiter(y, RATE, reset=False)


class Bridge:
    """Carries blocks from the mic callback to one output callback.
    maxlen drops the oldest audio, so the delay can never build up over time."""

    def __init__(self, max_blocks=3):
        self.q = collections.deque(maxlen=max_blocks)  # append/popleft are thread-safe

    def push(self, block):
        self.q.append(block)

    def pull(self, frames):
        try:
            return self.q.popleft()
        except IndexError:  # mic hasn't delivered yet: play silence instead of glitching
            return np.zeros(frames, np.float32)


def wasapi_devices(kind):
    """[(index, name)] of WASAPI devices; kind is "input" or "output"."""
    return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
            if d["hostapi"] == WASAPI and d[f"max_{kind}_channels"] > 0]


def default_input():
    return sd.query_hostapis(WASAPI)["default_input_device"]


def start(mic, outs):
    """Open and start mic -> each output in `outs`. Returns the streams; pass them to stop()."""
    bridges = [Bridge() for _ in outs]
    common = dict(samplerate=RATE, blocksize=BLOCK, dtype="float32", latency="low",
                  extra_settings=sd.WasapiSettings(auto_convert=True))  # resample if device isn't 48 kHz

    def on_mic(indata, frames, t, status):
        stats["xruns"] += bool(status)
        y = process(indata[:, 0].copy())  # copy: PortAudio reuses indata's buffer
        stats["peak"] = max(stats["peak"], float(np.abs(y).max()))
        for b in bridges:
            b.push(y)

    def output_callback(bridge):
        def on_out(outdata, frames, t, status):
            stats["xruns"] += bool(status)
            outdata[:] = bridge.pull(frames)[:, None]  # mono -> every output channel
        return on_out

    streams = []
    try:
        streams.append(sd.InputStream(device=mic, channels=1, callback=on_mic, **common))
        streams += [sd.OutputStream(device=o, channels=2, callback=output_callback(b), **common)
                    for o, b in zip(outs, bridges)]
        for s in streams:
            s.start()
    except Exception:
        stop(streams)
        raise
    return streams


def stop(streams):
    for s in streams:
        s.close()


def delay_ms(streams):
    """mic + cable latency + ~1 block in the bridge, + shifter (16 ms) or AI voice, +10 ms noise cancellation."""
    p = PRESETS[voice]
    if "model" in p:
        voice_ms = ai[voice].latency_ms() if voice in ai else 0
    else:
        voice_ms = 16 if p["pitch"] or p["formant"] else 0
    return (streams[0].latency + streams[1].latency + BLOCK / RATE) * 1000 + voice_ms + (10 if denoise_on else 0)
