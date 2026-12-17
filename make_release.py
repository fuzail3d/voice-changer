"""Package the built app for a GitHub release: python make_release.py  ->  release/

Zips voicechanger/dist/VoiceChanger (without personal settings, logs or downloaded models), then splits the zip
into parts under GitHub's 2 GB per-file limit and writes join.bat to put them back together.
"""
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "voicechanger" / "dist" / "VoiceChanger"
OUT = ROOT / "release"
NAME = "VoiceChanger-Windows.zip"
PART = 1900 * 1024 ** 2  # GitHub release assets must be < 2 GiB
SKIP_FILES = {"settings.json", "voicechanger.log"}  # personal: paths, devices
SKIP_DIRS = {"models"}  # base models download on first AI use


def main():
    assert (SRC / "VoiceChanger.exe").exists(), "build first: run setup.bat"
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob(NAME + "*"):
        old.unlink()
    whole = OUT / NAME
    with zipfile.ZipFile(whole, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in sorted(SRC.rglob("*")):
            rel = f.relative_to(SRC)
            if f.is_file() and rel.name not in SKIP_FILES and rel.parts[0] not in SKIP_DIRS:
                zf.write(f, Path("VoiceChanger") / rel)
    with zipfile.ZipFile(whole) as zf:
        assert zf.testzip() is None, "zip is corrupt"

    parts, digest = [], hashlib.sha256()
    with open(whole, "rb") as src:
        while True:
            part = OUT / f"{NAME}.{len(parts) + 1:03d}"
            written = 0
            with open(part, "wb") as dst:
                while written < PART and (buf := src.read(min(64 * 1024 ** 2, PART - written))):
                    dst.write(buf)
                    digest.update(buf)
                    written += len(buf)
            if not written:
                part.unlink()
                break
            parts.append(part)
    with open(whole, "rb") as f:
        assert digest.hexdigest() == hashlib.file_digest(f, "sha256").hexdigest(), "parts don't add up to the zip"
    whole.unlink()

    (OUT / "join.bat").write_text(
        "@echo off\r\ncd /d \"%~dp0\"\r\n"
        f"copy /b {'+'.join(p.name for p in parts)} {NAME} >nul || (echo Missing parts? & pause & exit /b 1)\r\n"
        f"echo Done: now extract {NAME}\r\npause\r\n")
    for p in parts:
        print(f"{p.name}  {p.stat().st_size / 1024 ** 3:.2f} GB")
    print("join.bat")


if __name__ == "__main__":
    main()
