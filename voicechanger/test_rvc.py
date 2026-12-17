"""AI voice end-to-end check (needs PyTorch + GPU). Run: python test_rvc.py
Uses a randomly initialised RVC v2 48 kHz model: output is gibberish, but speed and plumbing are real."""
import tempfile
import time
from pathlib import Path

import numpy as np
import torch
from infer_rvc_python.lib.infer_pack.models import SynthesizerTrnMs768NSFsid

import engine
from app import apply_state, make_fx, voice_state
from presets import PRESETS, ai_voice

SR = 48000
cfg = [1025, 32, 192, 192, 768, 2, 6, 3, 0, "1", [3, 7, 11], [[1, 3, 5]] * 3, [12, 10, 2, 2], 512, [24, 20, 4, 4],
       109, 256, 48000]
fake = Path(tempfile.gettempdir()) / "voicechanger_fake_rvc.pth"
torch.save({"config": cfg, "weight": SynthesizerTrnMs768NSFsid(*cfg, is_half=False).state_dict(), "f0": 1,
            "version": "v2"}, fake)

engine.models_dir = str(Path(__file__).parent / "models")
engine.denoise_on = False
engine.add_voice("Test AI", ai_voice(str(fake), fx=[make_fx("Reverb")]))
engine.activate("Test AI")
assert engine.process(np.zeros(256, np.float32)).any() == False, "must stay silent while loading"
deadline = time.time() + 300
while engine.ai_status["Test AI"] == "loading" and time.time() < deadline:
    time.sleep(0.5)
assert engine.ai_status["Test AI"] == "ready", engine.ai_status["Test AI"]

x = (0.2 * np.sin(2 * np.pi * 150 * np.arange(3 * SR // 256 * 256) / SR)).astype(np.float32)  # whole blocks
out = []
for i in range(0, len(x), 256):  # real-time pacing
    out.append(engine.process(x[i:i + 256]))
    time.sleep(256 / SR)
stage = engine.ai["Test AI"]
y = np.concatenate(out)
assert all(len(o) == 256 for o in out) and np.isfinite(y).all() and np.abs(y[SR:]).max() > 0.01
assert stage.error is None, stage.error
assert stage.infer_ms < stage.block_s * 1000, f"too slow: {stage.infer_ms:.0f} ms per {stage.block_s * 1000:.0f} ms"
print(f"conversion {stage.infer_ms:.0f} ms per {stage.block_s * 1000:.0f} ms block, AI delay ~{stage.latency_ms():.0f} ms, "
      f"gaps {stage.underruns}")
# crackle was hundreds of gaps; a few are allowed when another app shares the GPU
assert stage.underruns <= 5, f"{stage.underruns} gaps: margin isn't covering inference time (heard as crackle)"

# silence in -> silence out (RVC would otherwise turn mic hiss into static)
hiss = (np.random.default_rng(1).standard_normal(SR // 256 * 256) * 1e-4).astype(np.float32)  # -80 dB
stage.silence_db = -50
quiet = []
for i in range(0, len(hiss), 256):
    quiet.append(stage(hiss[i:i + 256]))  # the stage alone: the voice's reverb would ring on after it
    time.sleep(256 / SR)
assert not np.concatenate(quiet)[SR // 2:].any(), "AI must output silence when the input is below the gate"

# too slow for the block (GPU busy): delay must stay bounded instead of growing forever
assert stage.block_s * 1000 >= stage.infer_ms, "load should grow the block to fit the model"
stage.block_s = 0.02  # far shorter than a conversion takes
stage.reset()
for i in range(0, 2 * SR // 256 * 256, 256):
    stage(x[i % len(x):i % len(x) + 256])
    time.sleep(256 / SR)
backlog = len(stage.pending) + sum(map(len, list(stage.inq)))
assert backlog < 3 * stage.block and stage.latency_ms() < 500, f"backlog {backlog}, delay {stage.latency_ms():.0f} ms"
print(f"forced too-slow: backlog {backlog} samples, delay {stage.latency_ms():.0f} ms, gaps {stage.underruns}")

# AI voice survives save -> load (the app rebuilds it from settings.json)
p = PRESETS["Test AI"]
p["index_rate"], p["f0"], p["fx"][0].room_size = 0.8, "pm", 0.2
state = voice_state(p)
rebuilt = ai_voice(state["model"], state["index"], [make_fx(t) for t in state["fx_types"]])
apply_state(rebuilt, state)
assert voice_state(rebuilt) == state
try:
    make_fx("os")
    raise AssertionError("settings.json must not be able to create arbitrary objects")
except ValueError:
    pass
print("ok")
