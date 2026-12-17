"""Run: python test_engine.py"""
import numpy as np

import engine
from app import apply_state, voice_state
from dsp import Shifter
from engine import Bridge, process
from presets import PRESETS

SR = 48000

b = Bridge(max_blocks=2)
assert not b.pull(4).any(), "empty bridge must give silence"
for v in (1, 2, 3):
    b.push(np.full(4, v, np.float32))
assert b.pull(4)[0] == 2, "oldest block must be dropped when full (keeps delay bounded)"
assert b.pull(4)[0] == 3


def pitch_of(y):
    ac = np.fft.irfft(np.abs(np.fft.rfft(y[SR:SR + 8192])) ** 2)
    return SR / (48 + np.argmax(ac[48:960]))


buzz = (0.3 * np.sign(np.sin(2 * np.pi * 150 * np.arange(2 * SR) / SR))).astype(np.float32)
for semis in (-6, 7, 12):
    s = Shifter()
    s.set(semis, 0)
    y = np.concatenate([s(buzz[i:i + 256]) for i in range(0, len(buzz), 256)])
    assert abs(pitch_of(y) / (150 * 2 ** (semis / 12)) - 1) < 0.01, f"pitch shift {semis} off"

engine.denoise_on = False  # RNNoise (rightly) treats the synthetic buzz as noise; tested separately below
for name in PRESETS:
    engine.voice = name
    out = [process(buzz[i:i + 256]) for i in range(0, len(buzz), 256)]
    assert all(o.shape == (256,) and o.dtype == np.float32 for o in out), f"{name}: wrong block shape"
    y = np.concatenate(out)
    assert np.isfinite(y).all() and np.abs(y).max() <= 1.0 and np.abs(y[SR:]).max() > 0.01, f"{name}: bad output"

# noise cancellation: steady noise alone should come out much quieter, block sizes must stay exact
from dsp import Denoiser

d = Denoiser()
noise = (np.random.default_rng(0).standard_normal(2 * SR) * 0.02).astype(np.float32)
den = [d(noise[i:i + 256]) for i in range(0, len(noise), 256)]
assert all(len(o) == 256 for o in den)
ratio = np.sqrt((np.concatenate(den)[SR:] ** 2).mean() / (noise[SR:] ** 2).mean())
assert ratio < 0.3, f"noise only reduced to {ratio:.2f}x"
print(f"noise reduced to {ratio:.3f}x")

# saved settings round-trip (what the app's Save / Reset use)
omen = PRESETS["Omen"]
before = voice_state(omen)
omen["pitch"], omen["layer"][2] = 3.0, 0.9
omen["fx"][-1].room_size = 0.1
apply_state(omen, before)
assert voice_state(omen) == before, "apply_state must restore every setting"
print("ok")
