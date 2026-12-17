"""Real-time pitch + formant shifter (phase vocoder with a cepstral spectral envelope).

Pitch = how high the voice is. Formant = the size of the "throat" (child/woman vs man).
Shifting them separately is what stops "woman" sounding like a chipmunk.
python-stretch and pedalboard's PitchShift both broke on 256-sample real-time blocks, hence this.
"""
import ctypes
import importlib.util
import sys
from pathlib import Path

import numpy as np


def _rnnoise_dll():
    if getattr(sys, "frozen", False):  # inside the .exe: bundled by VoiceChanger.spec
        return Path(sys._MEIPASS) / "rnnoise.dll"
    # find_spec doesn't run pyrnnoise/__init__, which pulls in heavy file-I/O deps we don't need
    return Path(importlib.util.find_spec("pyrnnoise").submodule_search_locations[0]) / "rnnoise.dll"


class Denoiser:
    """RNNoise (Xiph, BSD): small neural net that removes background noise (fans, keyboard, hum).
    Works in 480-sample frames; re-blocks to any block size at the cost of 10 ms."""

    FRAME = 480

    def __init__(self):
        lib = ctypes.CDLL(str(_rnnoise_dll()))
        lib.rnnoise_create.restype = ctypes.c_void_p
        lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float),
                                              ctypes.POINTER(ctypes.c_float)]
        lib.rnnoise_process_frame.restype = ctypes.c_float
        self.lib, self.state = lib, lib.rnnoise_create(None)
        self.fin = np.zeros(0, np.float32)
        self.fout = np.zeros(self.FRAME, np.float32)  # 1 frame head start so output never runs dry

    def __call__(self, x):
        self.fin = np.concatenate([self.fin, x])
        out = [self.fout]
        while len(self.fin) >= self.FRAME:
            f = np.ascontiguousarray(self.fin[:self.FRAME] * 32768, np.float32)  # RNNoise wants 16-bit scale
            ptr = f.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
            self.lib.rnnoise_process_frame(self.state, ptr, ptr)
            out.append(f / 32768)
            self.fin = self.fin[self.FRAME:]
        buf = np.concatenate(out)
        y, self.fout = buf[:len(x)], buf[len(x):]
        return y


class Shifter:
    """Feed exactly `hop` samples per call; returns `hop` samples, delayed by n - hop samples (~16 ms at 48 kHz)."""

    def __init__(self, hop=256, n=1024, lifter=48):
        self.hop, self.n, self.lifter = hop, n, lifter  # lifter: envelope detail kept, < pitch period of deep voices
        self.win = np.hanning(n + 1)[:n]
        self.norm = hop / (self.win ** 2).sum()  # undo window gain of overlap-add
        self.k = np.arange(n // 2 + 1)
        self.expected = 2 * np.pi * hop * self.k / n
        self.inbuf = np.zeros(n)
        self.outbuf = np.zeros(n)
        self.prev_phase = np.zeros(n // 2 + 1)
        self.sum_phase = np.zeros(n // 2 + 1)
        self.set(0, 0)

    def set(self, pitch_st, formant_st):
        self.a, self.b = 2 ** (pitch_st / 12), 2 ** (formant_st / 12)

    def __call__(self, x):
        n, hop, k = self.n, self.hop, self.k
        self.inbuf[:-hop] = self.inbuf[hop:]
        self.inbuf[-hop:] = x
        X = np.fft.rfft(self.inbuf * self.win)
        mag, phase = np.abs(X), np.angle(X)

        # true frequency of each bin, from how much its phase moved since last frame
        dphi = phase - self.prev_phase - self.expected
        self.prev_phase = phase
        freq = k + (dphi + np.pi) % (2 * np.pi) / (2 * np.pi) * n / hop - n / (2 * hop)

        # split magnitude into envelope (formants) and fine structure (pitch harmonics)
        cep = np.fft.irfft(np.log(mag + 1e-9))
        cep[self.lifter:-self.lifter] = 0
        env = np.exp(np.fft.rfft(cep).real)
        fine = mag / env

        src = k / self.a  # output bin j takes input bin j/a
        fine2 = np.interp(src, k, fine, right=0)
        freq2 = np.interp(src, k, freq) * self.a
        env2 = np.interp(k / self.b, k, env, right=0)

        self.sum_phase = (self.sum_phase + 2 * np.pi * hop * freq2 / n) % (2 * np.pi)
        y = np.fft.irfft(fine2 * env2 * np.exp(1j * self.sum_phase), n) * self.win * self.norm

        self.outbuf += y
        out = self.outbuf[:hop].copy()
        self.outbuf[:-hop] = self.outbuf[hop:]
        self.outbuf[-hop:] = 0
        return out.astype(np.float32)
