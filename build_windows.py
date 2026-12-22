from pathlib import Path
import hashlib, shutil, subprocess, sys, urllib.request, zipfile, os

os.chdir(Path(__file__).resolve().parent)
if sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
    raise SystemExit("Please use 64-bit Python 3.12")
run = subprocess.check_call
python = Path(".venv/Scripts/python.exe")
if not python.exists():
    run([sys.executable, "-m", "venv", ".venv"])
run([python, "-m", "pip", "install", "-r", "requirements.txt"])
run([python, "-c", "import libusb_package, shutil; shutil.copyfile(libusb_package.get_library_path(), 'libusb-1.0.dll')"])
if not Path("ffmpeg.exe").exists():
    archive = Path(".venv/ffmpeg.zip")
    urllib.request.urlretrieve("https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/ffmpeg-9.0.2-full_build.zip", archive)
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != "759d0a9831c436a0eb331ad36f236c06cb04aaa0005da46571f0e9d3d9206f6b":
            raise SystemExit("FFmpeg ZIP checksum mismatch")
    with zipfile.ZipFile(archive) as z:
        entry, = [s for s in z.namelist() if s.endswith("/bin/ffmpeg.exe")]
        with z.open(entry) as src, archive.with_suffix(".tmp").open("wb") as dst:
            shutil.copyfileobj(src, dst)
    archive.with_suffix(".tmp").replace("ffmpeg.exe")
run([python, "-m", "PyInstaller", "--noconfirm", "ElfcastPlayer.spec"])
run([r"dist\ElfcastPlayer\ElfcastPlayer.exe", "--check"])
print("OK: dist/ElfcastPlayer/ElfcastPlayer.exe")
