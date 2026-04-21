"""Obsidian vault path resolution + markdown write helpers.

Vault path kaynağı (öncelik sırası):
  1. VI_OBSIDIAN_VAULT env var (.env)
  2. obsidian.json config (Windows: %APPDATA%/obsidian/obsidian.json)
  3. RuntimeError
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


def _obsidian_config_path() -> Optional[Path]:
    appdata = os.environ.get("APPDATA")
    if appdata:
        p = Path(appdata) / "obsidian" / "obsidian.json"
        if p.exists():
            return p
    home = Path.home() / ".config" / "obsidian" / "obsidian.json"
    if home.exists():
        return home
    return None


def _vault_from_obsidian_config() -> Optional[Path]:
    cfg = _obsidian_config_path()
    if not cfg:
        return None
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    vaults = data.get("vaults", {})
    # İlk 'open' vault tercih; yoksa herhangi biri.
    open_vaults = [v for v in vaults.values() if v.get("open")]
    chosen = open_vaults[0] if open_vaults else (next(iter(vaults.values()), None))
    if not chosen:
        return None
    path = chosen.get("path")
    return Path(path) if path else None


def resolve_vault_path() -> Path:
    """Obsidian vault root path'i bul."""
    env = os.environ.get("VI_OBSIDIAN_VAULT", "").strip()
    if env:
        return Path(env)
    from_cfg = _vault_from_obsidian_config()
    if from_cfg:
        return from_cfg
    raise RuntimeError(
        "Obsidian vault path bulunamadı. VI_OBSIDIAN_VAULT env var tanımla "
        "veya Obsidian'ı en az bir kere açarak vault register et."
    )


def write_markdown(vault_root: Path, rel_path: str, content: str) -> Path:
    """Vault altında markdown dosyası yaz (parent dirs otomatik)."""
    target = vault_root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target
