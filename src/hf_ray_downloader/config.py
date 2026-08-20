from pathlib import Path

import yaml

from .models import DownloadConfig


def load_config(path: Path) -> DownloadConfig:
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    return DownloadConfig.model_validate(raw)
