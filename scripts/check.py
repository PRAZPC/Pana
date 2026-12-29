import os
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
if not npm:
    raise SystemExit("Install Node and npm during setup.")
for cmd in [
    [sys.executable, "-m", "pytest", "-q"],
    [npm, "--prefix", "frontend", "test"],
    [npm, "--prefix", "frontend", "run", "build"],
    [sys.executable, "scripts/restart_check.py"],
    [sys.executable, "scripts/browser.py"],
]:
    subprocess.run(cmd, check=True, cwd=root)
