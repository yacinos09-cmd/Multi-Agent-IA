"""Construction Windows x64 native ou croisée avec Python embarqué et NSIS."""

from pathlib import Path
import hashlib, os, subprocess, sys, shutil, urllib.request, zipfile

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
runtime = ROOT / "app/runtime"
archive = ROOT / "python-embed.zip"
if not archive.exists():
    urllib.request.urlretrieve(
        "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
        archive,
    )
if (
    hashlib.sha256(archive.read_bytes()).hexdigest()
    != "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
):
    raise ValueError("SHA-256 Python")
runtime.mkdir(exist_ok=True)
with zipfile.ZipFile(archive) as z:
    z.extractall(runtime)
(runtime / "python312._pth").write_text(
    "python312.zip\n.\n..\nimport site\n", encoding="ascii"
)
if "--staged" not in sys.argv:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--target",
            str(runtime),
            "--platform",
            "win_amd64",
            "--python-version",
            "3.12",
            "--only-binary=:all:",
            "--no-compile",
            "-r",
            "requirements.txt",
        ],
        check=True,
    )
shutil.copyfile(
    next((runtime / "numpy.libs").glob("msvcp140-*.dll")), runtime / "msvcp140.dll"
)
compiler = shutil.which("makensis") or r"C:\Program Files (x86)\NSIS\makensis.exe"
for script in ["launcher", "setup"]:
    subprocess.run([compiler, "build/" + script + ".nsi"], check=True)
print("SHA256", hashlib.sha256(Path("Studio-Setup.exe").read_bytes()).hexdigest())
