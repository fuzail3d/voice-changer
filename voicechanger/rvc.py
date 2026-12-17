"""Real-time RVC (AI voice conversion): 48 kHz blocks in/out, the model runs on a worker thread.

Each step converts the last ~0.5 s of audio (context) and keeps only the newest block, then
SOLA-crossfades it onto the previous block so the seams don't click (same idea as RVC's own realtime GUI).
Models: any RVC v1/v2 .pth (+ optional .index), e.g. from Hugging Face.
"""
import collections
import os
import threading
import time
from math import gcd
from pathlib import Path

import numpy as np
import torch
from scipy.signal import resample_poly

RATE = 48000
BASE_URL = "https://huggingface.co/r3gm/sonitranslate_voice_models/resolve/main/rmvpe.pt"
_base = {}  # HuBERT + RMVPE are shared by every voice; loaded once
_base_lock = threading.Lock()


def _base_models(models_dir):
    """HuBERT (speech content) and RMVPE (pitch tracker). First call downloads ~550 MB from Hugging Face."""
    from infer_rvc_python.lib.rmvpe import RMVPE
    from infer_rvc_python.main import Config, download_manager, load_hu_bert

    with _base_lock:
        if not _base:
            config = Config()
            os.makedirs(models_dir, exist_ok=True)
            rmvpe = download_manager(BASE_URL, str(models_dir))
            _base.update(config=config, hubert=load_hu_bert(config),
                         rmvpe=RMVPE(rmvpe, is_half=config.is_half, device=config.device))
    return _base


class RVCStage:
    def __init__(self, model, index="", models_dir="models", block_s=0.06, extra_s=0.25, xfade_s=0.03, search_s=0.01):
        from infer_rvc_python.main import load_trained_model

        base = _base_models(models_dir)
        self.hubert = base["hubert"]
        _, self.tgt_sr, self.net_g, self.pipe, cpt, self.version = load_trained_model(model, base["config"])
        self.pipe.model_rmvpe = base["rmvpe"]
        # fold weight-norm into the weights once instead of recomputing it ~100x per step (enc_q was deleted by the loader)
        self.net_g.dec.remove_weight_norm()
        self.net_g.flow.remove_weight_norm()
        self.if_f0 = cpt.get("f0", 1)
        self.sid = torch.tensor([0], device=self.pipe.device)
        self.index = self.big_npy = None
        if index and Path(index).exists():
            import faiss
            self.index = faiss.read_index(index)
            self.big_npy = self.index.reconstruct_n(0, self.index.ntotal)

        self.pitch, self.index_rate, self.protect = 0.0, 0.5, 0.33  # changed live by the app
        self.f0_method = "rmvpe"  # "rmvpe" = best pitch tracking (GPU); "pm" = faster, rougher (CPU)
        self.block_s, self.extra_s, self.xfade_s, self.search_s = block_s, extra_s, xfade_s, search_s
        self.infer_ms, self.error = 0.0, None
        self.max_slack_s = 0.03  # safety margin beyond inference time; covers timing wobble so there are no gaps
        self.silence_db = -50.0  # blocks quieter than this skip the AI (RVC turns mic hiss into static)
        self.inq = collections.deque()  # mic blocks from the audio callback
        self.outq = collections.deque()  # converted blocks for the audio callback
        self.lock = threading.Lock()  # reset() (GUI thread) vs. a conversion in progress
        self._reset()
        # warm-up: the first runs pay one-time GPU/TorchScript setup (~0.5 s); do it now, not while you talk
        self.ctx[:] = np.random.default_rng(0).standard_normal(len(self.ctx)).astype(np.float32) * 0.05
        for _ in range(3):
            t0 = time.perf_counter()
            self._convert()
            self.infer_ms = (time.perf_counter() - t0) * 1000
        # a block shorter than the conversion time can never keep up: grow it to fit this model on this GPU
        self.block_s = max(self.block_s, round(self.infer_ms * 1.25 / 1000 + 0.005, 2))
        self._reset()
        threading.Thread(target=self._run, daemon=True).start()

    def reset(self):
        """Forget old audio and apply block_s; call when this voice becomes active (not from the audio callback)."""
        with self.lock:
            self._reset()

    def _reset(self):
        self.block = int(self.block_s * RATE)
        self.xfade, self.search = int(self.xfade_s * RATE), int(self.search_s * RATE)
        size = int(self.extra_s * RATE) + self.xfade + self.search + self.block
        self.size = size - size % 480  # whole 10 ms frames at 16 kHz (160 samples) after /3
        self.ctx = np.zeros(self.size, np.float32)
        self.sola_buf = np.zeros(self.xfade, np.float32)
        self.fade_in = np.sin(np.linspace(0, np.pi / 2, self.xfade)) ** 2
        self.inq.clear()
        self.outq.clear()
        self.pending = np.zeros(0, np.float32)
        # head start: one block + inference time + safety margin, so the queue never runs dry before each new block
        self.out = np.zeros(self.block + self._margin(), np.float32)
        self.underruns = 0

    def _margin(self):
        infer = int(self.infer_ms / 1000 * RATE) or self.block  # not measured yet: assume a whole block
        return infer + int(self.max_slack_s * RATE)

    def __call__(self, x):
        """Audio-callback side: feed a 48 kHz block, get the same number of converted samples back."""
        self.inq.append(x)
        while self.outq:
            self.out = np.concatenate([self.out, self.outq.popleft()])
        if len(self.out) < len(x):
            # underrun: GPU fell behind. Rebuild the whole margin at once (one gap) instead of
            # scraping by on partial blocks (a click every few ms = crackle).
            self.underruns += 1
            self.out = np.concatenate([np.zeros(self._margin() + len(x), np.float32), self.out])
        max_out = 2 * self.block + self._margin()
        if len(self.out) > max_out:  # only after a long stall: drop old audio so delay can't creep up
            self.out = self.out[-max_out:]
        y, self.out = self.out[:len(x)], self.out[len(x):]
        return y

    def latency_ms(self):
        """Waiting for a full block + SOLA overlap + converted audio queued for playback right now."""
        queued = len(self.out) + sum(len(q) for q in list(self.outq))
        return (self.block + self.xfade + self.search + queued) / RATE * 1000

    def _run(self):
        while True:
            with self.lock:
                while self.inq:
                    self.pending = np.concatenate([self.pending, self.inq.popleft()])
                if len(self.pending) >= 2 * self.block:
                    # fell behind (GPU busy): skip to the newest audio, one gap instead of an ever-growing delay
                    self.pending = self.pending[-self.block:]
                    self.underruns += 1
                ready = len(self.pending) >= self.block
                if ready:
                    new, self.pending = self.pending[:self.block], self.pending[self.block:]
                    self.ctx = np.concatenate([self.ctx[len(new):], new])
                    t0 = time.perf_counter()
                    try:
                        if np.sqrt(np.mean(new ** 2)) < 10 ** (self.silence_db / 20):
                            self.outq.append(self._silence())  # quick: doesn't count as inference time
                        else:
                            self.outq.append(self._convert())
                            self.infer_ms = (time.perf_counter() - t0) * 1000
                        self.error = None
                    except Exception as e:  # keep the thread alive; the app shows the error
                        self.error = f"{type(e).__name__}: {e}"
            if not ready:
                time.sleep(0.002)

    @torch.no_grad()
    def _synth(self, wav16, pitch, pitchf, rate):
        """infer_rvc_python's VC.vc, but passes `rate` so the decoder only renders the newest part of the context
        (the expensive step), and skips its per-call cuda.empty_cache()."""
        dev, half = self.pipe.device, self.pipe.is_half
        src = torch.from_numpy(wav16).to(dev)[None]
        feats = self.hubert.extract_features(source=src.half() if half else src.float(),
                                             output_layer=9 if self.version == "v1" else 12)[0]
        if self.version == "v1":
            feats = self.hubert.final_proj(feats)
        feats0 = feats.clone()
        if self.index is not None and self.index_rate > 0:
            npy = feats[0].float().cpu().numpy()
            score, ix = self.index.search(npy, k=8)
            weight = np.square(1 / score)
            weight /= weight.sum(axis=1, keepdims=True)
            npy = np.sum(self.big_npy[ix] * np.expand_dims(weight, axis=2), axis=1)
            feats = torch.from_numpy(npy).to(dev, feats.dtype)[None] * self.index_rate + (1 - self.index_rate) * feats
        feats = torch.nn.functional.interpolate(feats.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
        feats0 = torch.nn.functional.interpolate(feats0.permute(0, 2, 1), scale_factor=2).permute(0, 2, 1)
        p_len = min(len(wav16) // 160, feats.shape[1])
        feats, feats0 = feats[:, :p_len], feats0[:, :p_len]
        lengths = torch.tensor([p_len], device=dev).long()
        if pitch is None:
            return self.net_g.infer(feats, lengths, self.sid, rate=rate)[0][0, 0].float().cpu().numpy()
        pitch, pitchf = pitch[:, :p_len], pitchf[:, :p_len]
        if self.protect < 0.5:  # keep breaths/consonants (unvoiced frames) closer to the original
            mask = torch.where(pitchf > 0, 1.0, self.protect).unsqueeze(-1).to(feats.dtype)
            feats = feats * mask + feats0 * (1 - mask)
        return self.net_g.infer(feats, lengths, pitch, pitchf, self.sid, rate=rate)[0][0, 0].float().cpu().numpy()

    def _silence(self):
        out = np.zeros(self.block, np.float32)
        out[:self.xfade] = self.sola_buf * (1 - self.fade_in)  # let the last word fade out instead of cutting off
        self.sola_buf = np.zeros(self.xfade, np.float32)  # next word fades in from silence
        return out

    def _convert(self):
        wav16 = resample_poly(self.ctx, 1, 3).astype(np.float32)
        p_len = len(wav16) // 160
        pitch = pitchf = None
        if self.if_f0:
            coarse, f0 = self.pipe.get_f0(None, wav16, p_len, self.pitch, self.f0_method, 3)
            dev = self.pipe.device
            pitch = torch.tensor(coarse[:p_len], device=dev).unsqueeze(0).long()
            pitchf = torch.tensor(f0[:p_len], device=dev).unsqueeze(0).float()
        need = self.xfade + self.search + self.block
        out = self._synth(wav16, pitch, pitchf, rate=min(1.0, (need + 0.05 * RATE) / len(self.ctx)))
        g = gcd(RATE, self.tgt_sr)
        tail = resample_poly(out[-(need * self.tgt_sr // RATE + 64):], RATE // g, self.tgt_sr // g)[-need:]
        tail = tail.astype(np.float32)

        # SOLA: shift by up to `search` samples so the new block lines up with the previous one, then crossfade
        win = tail[:self.xfade + self.search]
        cor = np.correlate(win, self.sola_buf, "valid")
        energy = np.sqrt(np.convolve(win ** 2, np.ones(self.xfade), "valid")) + 1e-8
        off = int(np.argmax(cor / energy))
        tail = tail[off:]
        tail[:self.xfade] = tail[:self.xfade] * self.fade_in + self.sola_buf * (1 - self.fade_in)
        self.sola_buf = tail[self.block:self.block + self.xfade].copy()
        return tail[:self.block]
