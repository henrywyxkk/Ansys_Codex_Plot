from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path


APP_DIR = Path.home() / "AppData" / "Roaming" / "MaxwellPlotter"
CONFIG_PATH = APP_DIR / "config.json"


@dataclass
class AppConfig:
    last_output_dir: str = ""
    image_width_px: int = 1600
    image_height_px: int = 1000
    image_dpi: int = 200


def load_config() -> AppConfig:
    if not CONFIG_PATH.exists():
        return AppConfig()
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return AppConfig(**{**asdict(AppConfig()), **data})
    except Exception:
        return AppConfig()


def save_config(config: AppConfig) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(asdict(config), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
