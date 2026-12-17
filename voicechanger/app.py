"""Voice Changer app: pick devices and a voice, change every setting live. Settings are saved to settings.json."""
import json
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import pedalboard
import sounddevice as sd

import engine
from presets import PRESETS, ai_voice

HERE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
SETTINGS = HERE / "settings.json"
if sys.stdout is None:  # windowed .exe has no console; libraries' progress bars/logging would crash writing to None
    sys.stdout = sys.stderr = open(HERE / "voicechanger.log", "a", buffering=1, encoding="utf-8")
OFF = "(off)"
AI_KEYS = ("model", "index", "index_rate", "f0", "block", "slack")


def fx_params(fx):
    """Names of an effect's numeric settings (room_size, drive_db, ...)."""
    return [a for a in dir(fx) if not a.startswith("_") and type(getattr(fx, a)) in (int, float)]


def clone_fx(f):
    g = type(f)()
    for a in fx_params(f):
        setattr(g, a, getattr(f, a))
    return g


def make_fx(type_name):
    """Effect from a saved class name; only real pedalboard effects (settings.json is user-editable)."""
    cls = getattr(pedalboard, str(type_name), None)
    if not (isinstance(cls, type) and issubclass(cls, pedalboard.Plugin)):
        raise ValueError(f"unknown effect {type_name!r}")
    return cls()


def voice_state(p):
    s = {"pitch": p["pitch"], "formant": p["formant"], "layer": p["layer"] and list(p["layer"]),
         "fx": [{a: getattr(f, a) for a in fx_params(f)} for f in p["fx"]],
         "fx_types": [type(f).__name__ for f in p["fx"]]}
    s.update({k: p[k] for k in AI_KEYS if k in p})
    return s


def apply_state(p, s):
    p["pitch"], p["formant"] = float(s["pitch"]), float(s["formant"])
    if p["layer"] and s.get("layer"):
        p["layer"][:] = [float(v) for v in s["layer"]]
    for f, vals in zip(p["fx"], s["fx"]):
        for a, v in vals.items():
            if a in fx_params(f):
                setattr(f, a, float(v))
    if "model" in p:
        p["index_rate"] = min(max(float(s.get("index_rate", 0.5)), 0.0), 1.0)
        p["block"] = min(max(float(s.get("block", 0.06)), 0.03), 0.5)
        p["slack"] = min(max(float(s.get("slack", 0.03)), 0.0), 0.5)
        p["f0"] = s.get("f0") if s.get("f0") in ("rmvpe", "pm") else "rmvpe"


class App:
    def __init__(self, root):
        self.root, self.streams = root, []
        self.defaults = {n: voice_state(p) for n, p in PRESETS.items()}
        engine.models_dir = str(HERE / "models")
        saved = self.load()
        self.in_idx = {n: i for i, n in engine.wasapi_devices("input")}
        self.out_idx = {n: i for i, n in engine.wasapi_devices("output")}
        outs = list(self.out_idx)

        root.title("Voice Changer")
        root.protocol("WM_DELETE_WINDOW", self.close)

        dev = ttk.LabelFrame(root, text="Devices", padding=8)
        dev.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(8, 4))
        mic = sd.query_devices(engine.default_input())["name"]
        cable = next((n for n in outs if "CABLE Input" in n), outs[0])
        self.mic = self.combo(dev, 0, "Microphone", list(self.in_idx), saved.get("mic"), mic)
        self.out = self.combo(dev, 1, "Send to (game uses CABLE Output)", outs, saved.get("output"), cable)
        self.mon = self.combo(dev, 2, "Monitor (hear yourself)", [OFF] + outs, saved.get("monitor"), OFF)
        self.btn = ttk.Button(dev, text="Start", command=self.toggle)
        self.btn.grid(row=0, column=2, rowspan=3, sticky="ns", padx=(8, 0))
        if cable not in outs or "CABLE" not in cable:
            ttk.Label(dev, text="VB-Cable not found: install it from vb-audio.com/Cable", foreground="red") \
                .grid(row=3, column=0, columnspan=3, sticky="w")

        lvl = ttk.LabelFrame(root, text="Input", padding=8)
        lvl.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=4)
        self.meter = ttk.Progressbar(lvl, maximum=100, length=300)
        self.meter.grid(row=0, column=0, sticky="ew")
        self.status = ttk.Label(lvl, text="Stopped", width=32)
        self.status.grid(row=0, column=1, padx=8)
        self.scale(lvl, "Mic boost (dB)", -10, 30, engine.input_gain_db,
                   lambda v: setattr(engine, "input_gain_db", v)).grid(row=1, column=0, sticky="ew")
        self.scale(lvl, "Noise gate (dB, higher = cuts more)", -90, -20, engine.gate.threshold_db,
                   lambda v: setattr(engine.gate, "threshold_db", v), res=1).grid(row=1, column=1, sticky="ew")
        self.denoise = tk.BooleanVar(value=engine.denoise_on)
        ttk.Checkbutton(lvl, text="Noise cancellation (AI, removes fans/keyboard/hum, +10 ms)", variable=self.denoise,
                        command=lambda: setattr(engine, "denoise_on", self.denoise.get())) \
            .grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self.voices = ttk.Frame(root, padding=8)
        self.voices.grid(row=2, column=0, sticky="n")
        self.voice = tk.StringVar(value=engine.voice)
        self.build_voices()
        self.ai_label = None

        self.edit = ttk.LabelFrame(root, padding=8)
        self.edit.grid(row=2, column=1, sticky="nsew", padx=8, pady=8)
        bar = ttk.Frame(root, padding=(8, 0, 8, 8))
        bar.grid(row=3, column=0, columnspan=2, sticky="e")
        ttk.Button(bar, text="Reset this voice", command=self.reset).pack(side="left", padx=4)
        ttk.Button(bar, text="Save", command=self.save).pack(side="left")

        self.select()
        self.tick()

    # ---- widgets -------------------------------------------------------
    def combo(self, parent, row, label, values, saved, default):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8))
        c = ttk.Combobox(parent, values=values, state="readonly", width=48)
        c.set(saved if saved in values else default)
        c.grid(row=row, column=1, pady=2)
        return c

    def scale(self, parent, label, lo, hi, value, setter, res=0.5):
        s = tk.Scale(parent, label=label, from_=lo, to=hi, resolution=res, orient="horizontal", length=260)
        s.set(value)
        s.configure(command=lambda v: setter(float(v)))
        return s

    def build_voices(self):
        for w in self.voices.winfo_children():
            w.destroy()
        for group in ("Basic", "Agents", "AI"):
            box = ttk.LabelFrame(self.voices, text="AI voices (RVC models)" if group == "AI" else group, padding=6)
            box.pack(fill="x", pady=(0, 6))
            for name, p in PRESETS.items():
                if p["group"] == group:
                    ttk.Radiobutton(box, text=name, value=name, variable=self.voice, style="Toolbutton",
                                    command=self.select).pack(fill="x", pady=1)
            if group == "AI":
                ttk.Button(box, text="+ Add AI voice…", command=self.add_ai).pack(fill="x", pady=(4, 0))

    def select(self):
        name = self.voice.get()
        engine.activate(name)
        p = PRESETS[name]
        for w in self.edit.winfo_children():
            w.destroy()
        self.edit.configure(text=f"{name} settings")
        if "model" in p:
            self.ai_settings(name, p)
        else:
            self.ai_label = None
            self.scale(self.edit, "Pitch (semitones)", -12, 12, p["pitch"],
                       lambda v: p.__setitem__("pitch", v)).pack(fill="x")
            self.scale(self.edit, "Formant / throat size (semitones)", -12, 12, p["formant"],
                       lambda v: p.__setitem__("formant", v)).pack(fill="x")
        if p["layer"]:
            box = ttk.LabelFrame(self.edit, text="Layer (second voice mixed in)", padding=4)
            box.pack(fill="x", pady=4)
            for i, (label, lo, hi, res) in enumerate([("Pitch", -24, 12, 0.5), ("Formant", -12, 12, 0.5),
                                                      ("Mix", 0, 1, 0.05)]):
                self.scale(box, label, lo, hi, p["layer"][i], lambda v, i=i: p["layer"].__setitem__(i, v),
                           res).pack(fill="x")
        for fx in p["fx"]:
            box = ttk.LabelFrame(self.edit, text=type(fx).__name__, padding=4)
            box.pack(fill="x", pady=4)
            for attr in fx_params(fx):
                self.param(box, fx, attr)
        if not (p["fx"] or p["layer"]):
            ttk.Label(self.edit, text="No effects on this voice.").pack(anchor="w")
        if "model" in p:
            self.ai_footer(name, p)

    def ai_settings(self, name, p):
        self.ai_label = ttk.Label(self.edit, text="", wraplength=320, foreground="#555")
        self.ai_label.pack(anchor="w")
        files = Path(p["model"]).name + (f" + {Path(p['index']).name}" if p["index"] else " (no .index)")
        ttk.Label(self.edit, text=files, wraplength=320).pack(anchor="w", pady=(0, 4))
        self.scale(self.edit, "Pitch shift (semitones; +12 = male voice into female model)", -24, 24, p["pitch"],
                   lambda v: p.__setitem__("pitch", v), res=1).pack(fill="x")
        self.scale(self.edit, "Index strength (higher = closer to the model's accent/timbre)", 0, 1, p["index_rate"],
                   lambda v: p.__setitem__("index_rate", v), res=0.05).pack(fill="x")
        block = self.scale(self.edit, "Block size (s): smaller = less delay, needs faster GPU", 0.03, 0.3, p["block"],
                           lambda v: p.__setitem__("block", v), res=0.01)
        block.bind("<ButtonRelease-1>", lambda e: engine.activate(name))  # restart the stream with the new size
        block.pack(fill="x")
        self.block_scale = block
        self.scale(self.edit, "Safety buffer (s): smaller = less delay, more risk of gaps", 0, 0.2, p["slack"],
                   lambda v: p.__setitem__("slack", v), res=0.01).pack(fill="x")
        row = ttk.Frame(self.edit)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Pitch tracker").pack(side="left")
        f0 = ttk.Combobox(row, values=["rmvpe", "pm"], state="readonly", width=8)
        f0.set(p["f0"])
        f0.bind("<<ComboboxSelected>>", lambda e: p.__setitem__("f0", f0.get()))
        f0.pack(side="left", padx=6)
        ttk.Label(row, text="rmvpe = best, pm = faster", foreground="#555").pack(side="left")

    def ai_footer(self, name, p):
        row = ttk.Frame(self.edit)
        row.pack(fill="x", pady=(8, 0))
        sources = [n for n, q in PRESETS.items() if q["fx"] and "model" not in q]
        src = ttk.Combobox(row, values=sources, state="readonly", width=14)
        src.pack(side="left")

        def copy():
            if src.get():
                p["fx"] = [clone_fx(f) for f in PRESETS[src.get()]["fx"]]
                engine.boards[name] = pedalboard.Pedalboard(p["fx"])
                self.select()

        ttk.Button(row, text="Copy effects from", command=copy).pack(side="left", padx=4)
        ttk.Button(row, text="Remove voice", command=lambda: self.remove_ai(name)).pack(side="right")

    def param(self, box, fx, attr):
        row = ttk.Frame(box)
        row.pack(fill="x")
        ttk.Label(row, text=attr.replace("_", " "), width=22).pack(side="left")
        value = getattr(fx, attr)
        var = tk.StringVar(value=f"{value:g}")

        def apply(*_):
            try:
                setattr(fx, attr, float(var.get()))
            except (ValueError, TypeError, RuntimeError):
                pass  # out of range or not a number: keep the old value
            var.set(f"{getattr(fx, attr):g}")

        sp = ttk.Spinbox(row, from_=-1e6, to=1e6, increment=max(abs(value) * 0.1, 0.001), textvariable=var,
                         width=10, command=apply)
        sp.bind("<Return>", apply)
        sp.bind("<FocusOut>", apply)
        sp.pack(side="left")

    # ---- actions -------------------------------------------------------
    def toggle(self):
        if self.streams:
            engine.stop(self.streams)
            self.streams = []
            self.btn.configure(text="Start")
            return
        outs = [self.out_idx[self.out.get()]] + ([self.out_idx[self.mon.get()]] if self.mon.get() != OFF else [])
        try:
            self.streams = engine.start(self.in_idx[self.mic.get()], outs)
        except Exception as e:
            messagebox.showerror("Can't start audio", str(e))
            return
        engine.stats["xruns"] = 0
        self.btn.configure(text="Stop")

    def tick(self):
        self.meter["value"] = min(engine.stats["peak"], 1.0) * 100
        engine.stats["peak"] = 0.0
        self.status.configure(text=f"Delay ≈ {engine.delay_ms(self.streams):.0f} ms   glitches: {engine.stats['xruns']}"
                              if self.streams else "Stopped")
        name = self.voice.get()
        if self.ai_label is not None and self.ai_label.winfo_exists() and name in PRESETS:
            status, stage = engine.ai_status.get(name, ""), engine.ai.get(name)
            if status == "loading":
                text = "Loading model… (first time also downloads ~550 MB of base models)"
            elif stage:
                if abs(self.block_scale.get() - stage.block_s) > 0.001:  # loading may have grown the block
                    self.block_scale.set(stage.block_s)
                block_ms = stage.block_s * 1000
                text = (f"Ready · conversion {stage.infer_ms:.0f} ms per {block_ms:.0f} ms block"
                        f" · gaps: {stage.underruns}")
                if stage.infer_ms > block_ms:
                    text += " · TOO SLOW: raise block size or use pm"
                if stage.error:
                    text += f"\nError: {stage.error}"
            else:
                text = status.replace("failed:", "Failed to load:")
            self.ai_label.configure(text=text)
        self.root.after(100, self.tick)

    def reset(self):
        name = self.voice.get()
        apply_state(PRESETS[name], self.defaults[name])
        self.select()

    def add_ai(self):
        model = filedialog.askopenfilename(title="Pick an RVC model", filetypes=[("RVC model", "*.pth")])
        if not model:
            return
        index = filedialog.askopenfilename(title="Pick its .index file (Cancel if it has none)",
                                           initialdir=Path(model).parent, filetypes=[("RVC index", "*.index")])
        name = simpledialog.askstring("Name this voice", "Voice name:", initialvalue=Path(model).stem)
        if not name:
            return
        if name in PRESETS:
            messagebox.showerror("Name taken", f"There is already a voice called {name!r}.")
            return
        engine.add_voice(name, ai_voice(model, index or ""))
        self.defaults[name] = voice_state(PRESETS[name])
        self.voice.set(name)
        self.build_voices()
        self.select()

    def remove_ai(self, name):
        if messagebox.askyesno("Remove voice", f"Remove {name!r} from the app? (The model file stays on disk.)"):
            engine.remove_voice(name)
            self.defaults.pop(name, None)
            self.voice.set("Normal")
            self.build_voices()
            self.select()

    def load(self):
        try:
            s = json.loads(SETTINGS.read_text())
        except (OSError, ValueError):
            return {}
        for name, state in s.get("voices", {}).items():
            if name not in PRESETS and isinstance(state, dict) and state.get("model"):
                try:  # AI voices live only in settings.json: rebuild them first
                    fx = [make_fx(t) for t in state.get("fx_types", [])]
                    engine.add_voice(name, ai_voice(str(state["model"]), str(state.get("index", "")), fx))
                    self.defaults[name] = voice_state(PRESETS[name])
                except (ValueError, TypeError):
                    continue
            if name in PRESETS:
                try:
                    apply_state(PRESETS[name], state)
                except (KeyError, TypeError, ValueError, RuntimeError):
                    apply_state(PRESETS[name], self.defaults[name])  # damaged entry: back to defaults
        engine.input_gain_db = float(s.get("gain", 0))
        engine.gate.threshold_db = float(s.get("gate", -50))
        engine.denoise_on = bool(s.get("denoise", True))
        engine.voice = s["voice"] if s.get("voice") in PRESETS else "Normal"
        return s

    def save(self):
        s = {"voices": {n: voice_state(p) for n, p in PRESETS.items()}, "voice": engine.voice,
             "gain": engine.input_gain_db, "gate": engine.gate.threshold_db, "denoise": engine.denoise_on,
             "mic": self.mic.get(), "output": self.out.get(), "monitor": self.mon.get()}
        try:
            SETTINGS.write_text(json.dumps(s, indent=1))
        except OSError as e:
            messagebox.showerror("Can't save settings", str(e))

    def close(self):
        engine.stop(self.streams)
        self.save()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
