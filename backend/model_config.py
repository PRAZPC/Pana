"""Pinned, offline model profiles. Selection is explicit and process-wide."""

import os
from dataclasses import dataclass, replace
from pathlib import Path

HOME = Path(os.getenv("PANA_HOME", Path.home() / ".pana")).resolve()


@dataclass(frozen=True)
class Profile:
    name: str
    repo: str
    filename: str
    sha256: str
    quantization: str = "Q4_K_M"
    runtime: str = "b13755"
    context: int = 2048
    threads: int = 4
    batch: int = 512
    max_tokens: int = 56
    temperature: float = 0
    template: str = "native GGUF"
    revision: str = "main"

    @property
    def weight(self):
        return HOME / self.filename

    @property
    def url(self):
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.filename}"


PROFILES = {
    "qwen25": Profile(
        "qwen25",
        "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    ),
    "qwen3_4b_2507": Profile(
        "qwen3_4b_2507",
        "unsloth/Qwen3-4B-Instruct-2507-GGUF",
        "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597",
        revision="18727206c51467496bfba014368bd0a30e97f411",
    ),
    "lfm25": Profile(
        "lfm25",
        "LiquidAI/LFM2.5-1.2B-Instruct-GGUF",
        "LFM2.5-1.2B-Instruct-Q4_K_M.gguf",
        "b1b3de114215d9507409a662a501a631095a479a419584e8a2ded6304b19b4f5",
    ),
}


def selected():
    key = os.environ.get("PANA_MODEL", "qwen25")
    if key not in PROFILES:
        raise SystemExit(
            f"Choose PANA_MODEL from {', '.join(PROFILES)}. No fallback was started."
        )
    return PROFILES[key]


def reader_profile():
    """Keep the pinned comparison profiles intact, extending only Reader."""
    profile = selected()
    if profile.name == "qwen25":
        return replace(profile, context=12288)
    return profile
