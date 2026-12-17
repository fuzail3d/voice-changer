# -*- mode: python ; coding: utf-8 -*-
# Rebuild: python -m PyInstaller VoiceChanger.spec --noconfirm
# Folder build (dist/VoiceChanger/VoiceChanger.exe): PyTorch for AI voices is several GB, and a one-file exe
# would unpack all of it on every launch.
import importlib.util
import os

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

RNNOISE = os.path.join(importlib.util.find_spec("pyrnnoise").submodule_search_locations[0], "rnnoise.dll")
# soxr (resampler used by librosa) keeps its C++ runtime DLL in a sibling soxr.libs folder PyInstaller doesn't see
SOXR_LIBS = os.path.join(os.path.dirname(importlib.util.find_spec("soxr").submodule_search_locations[0]), "soxr.libs")

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[(RNNOISE, '.')]  # noise cancellation; dsp.py loads it from the app folder
             + [(os.path.join(SOXR_LIBS, f), 'soxr.libs') for f in os.listdir(SOXR_LIBS)],
    datas=copy_metadata("transformers") + copy_metadata("huggingface-hub") + copy_metadata("tokenizers")
          + copy_metadata("safetensors") + copy_metadata("torch"),
    # pkg_resources loads its vendored libs (appdirs, packaging, ...) indirectly, so PyInstaller misses them
    hiddenimports=collect_submodules("infer_rvc_python") + collect_submodules("pkg_resources._vendor")
                  + ["pkg_resources.extern"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tensorflow", "jax", "matplotlib", "IPython", "pandas"],
    noarchive=False,
    optimize=0,
    module_collection_mode={"infer_rvc_python": "pyz+py"},  # its @torch.jit.script functions need .py source
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='VoiceChanger',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='VoiceChanger')
