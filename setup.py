"""Only this preparation step uses the internet."""

import os
import platform
import shutil
import subprocess
import sys
import tarfile
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WIN = os.name == "nt"
PY = ROOT / (".venv/Scripts/python.exe" if WIN else ".venv/bin/python")


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def prepare():
    if sys.version_info[:2] != (3, 12):
        sys.exit("Use Python 3.12.")
    if not all(shutil.which(tool) for tool in ("npm", "curl", "node")):
        sys.exit("Install Node 22.12+ with npm and curl first.")
    version = subprocess.check_output(
        ["node", "-p", "process.versions.node"], text=True
    ).strip()
    if tuple(map(int, version.split(".")[:2])) < (22, 12):
        sys.exit("Use Node 22.12+ with npm.")
    if platform.machine().lower() not in ("amd64", "x86_64"):
        sys.exit("Requires x64 Windows or Ubuntu.")
    if not PY.exists():
        venv.create(ROOT / ".venv", with_pip=True)
    run(
        PY,
        "-m",
        "pip",
        "install",
        "-r",
        "requirements.lock",
        "--disable-pip-version-check",
    )
    run(PY, __file__, "assets")
    npm = shutil.which("npm.cmd" if WIN else "npm")
    run(
        npm, "--prefix", "frontend", "ci", "--ignore-scripts", "--no-audit", "--no-fund"
    )
    run(npm, "--prefix", "frontend", "run", "build")


def install_windows_runtime(archive, directory):
    """Restore missing files from the verified zip without rewriting shared files."""
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as runtime:
        for entry in runtime.infolist():
            name = entry.filename
            if Path(name).name != name or not (
                name == "llama-server.exe" or name.endswith(".dll")
            ):
                continue
            destination = directory / name
            if destination.exists():
                continue
            with runtime.open(entry) as src, destination.open("xb") as dst:
                shutil.copyfileobj(src, dst)


def assets():
    from backend.model import CONFIG, HASH, HOME, SERVER, WEIGHT, checksum
    from backend.semantic import DIGEST, WEIGHTS

    HOME.mkdir(exist_ok=True, parents=True)

    def fetch(url, path, digest):
        if path.exists():
            if checksum(path) != digest:
                sys.exit("Checksum mismatch. Move the damaged file aside: " + path.name)
            return
        temp = path.with_suffix(".part")
        run(
            "curl",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "-fL",
            "--retry",
            "3",
            "-o",
            str(temp),
            url,
        )
        if checksum(temp) != digest:
            sys.exit("Download checksum mismatch. Check connection.")
        temp.rename(path)

    fetch(
        CONFIG.url,
        WEIGHT,
        HASH,
    )
    fetch(
        "https://huggingface.co/second-state/All-MiniLM-L6-v2-Embedding-GGUF/resolve/"
        "544f204f2eaa2d71361ffc74d6df7170285b286a/" + WEIGHTS.name,
        WEIGHTS,
        DIGEST,
    )
    archive = HOME / ("runtime.zip" if WIN else "runtime.tar.gz")
    fetch(
        "https://github.com/ggml-org/llama.cpp/releases/download/b13755/llama-b13755-bin-"
        + ("win-cpu-x64.zip" if WIN else "ubuntu-x64.tar.gz"),
        archive,
        "8ef46ae03336652efd4066b942d3ceae539f1eafda8c587bbe2179be04cb2489"
        if WIN
        else "933075d95c12d31442211819f5a253c9f632c3c3e09b6c02cf5f9df551cf4113",
    )
    if WIN:
        install_windows_runtime(archive, SERVER.parent)
    elif not SERVER.exists():
        with tarfile.open(archive) as t:
            t.extractall(HOME / "runtime", filter="data")
        shutil.copytree(
            next((HOME / "runtime").rglob("llama-server")).parent,
            SERVER.parent,
            dirs_exist_ok=True,
        )
    if not SERVER.is_file():
        sys.exit("Missing llama-server after unpacking.")


if __name__ == "__main__":
    if sys.argv[1:] == ["assets"]:
        assets()
    else:
        prepare()
