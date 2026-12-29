import subprocess
import sys
import time
from pathlib import Path

import psutil

child = subprocess.Popen(
    [sys.executable, str(Path(__file__).with_name("browser.py")), "--real"]
)
p = psutil.Process(child.pid)
peaks = [0, 0, 0]
free = []
while child.poll() is None:
    time.sleep(0.5)
    free.append(psutil.virtual_memory().available)
    try:
        procs = [p] + p.children(recursive=True)
    except psutil.Error:
        break
    sums = [0, 0, 0]
    for proc in procs:
        try:
            n = proc.name().lower()
            group = 0 if "python" in n else 1 if "llama" in n else 2
            sums[group] += proc.memory_info().rss
        except psutil.Error:
            pass
    peaks = [max(x, y) for x, y in zip(peaks, sums)]
print(
    "sampled_MB python,model,browser_driver",
    [x // 10**6 for x in peaks],
    "min_free_MB",
    min(free) // 10**6,
)
sys.exit(child.wait())
