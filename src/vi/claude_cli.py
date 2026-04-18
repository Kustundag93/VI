"""Claude CLI subprocess helper'ları — scripts + PM subagent arasında tek kaynak.

`find_claude_binary()` CLI path'ini çözer; `run_claude_cli()` prompt gönderir ve
(returncode, stdout, stderr) döner. Üst katman (JSON parse, error stringify,
log stratejisi) caller'a bırakılır.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def find_claude_binary() -> str:
    """Claude CLI binary yolunu bul (PATH + npm yol kombinasyonu)."""
    p = shutil.which("claude")
    if p:
        return p
    cand = Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"
    if cand.exists():
        return str(cand)
    cand = Path(os.path.expanduser("~")) / "AppData" / "Roaming" / "npm" / "claude.cmd"
    if cand.exists():
        return str(cand)
    raise RuntimeError(
        "Claude CLI bulunamadı. npm install -g @anthropic-ai/claude-code yapıldı mı?"
    )


def run_claude_cli(
    user_prompt: str,
    *,
    system_prompt: str,
    binary: str | None = None,
    timeout: int = 240,
) -> tuple[int, str, str]:
    """Claude CLI'i headless çalıştır; (returncode, stdout, stderr) dön.

    `binary=None` ise otomatik `find_claude_binary()` çağırılır.
    """
    bin_path = binary or find_claude_binary()
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [bin_path, "-p",
             "--output-format", "text",
             "--append-system-prompt", system_prompt],
            input=user_prompt,
            capture_output=True, text=True, encoding="utf-8",
            timeout=timeout, errors="replace",
            cwd=tmp,
        )
    return (result.returncode, result.stdout, result.stderr)


def strip_code_fence(text: str) -> str:
    """Claude bazen JSON'u ```json ... ``` içinde döner — ilk/son fence'i sök."""
    t = text.strip()
    if t.startswith("```"):
        first_nl = t.find("\n")
        if first_nl > 0:
            t = t[first_nl + 1:]
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()
