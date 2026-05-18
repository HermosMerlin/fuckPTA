"""项目内诊断文件输出。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pta_models import dataclass_to_dict


class DiagnosticRecorder:
    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.inspection_dir = self.data_dir / "inspection"
        self.inspection_dir.mkdir(parents=True, exist_ok=True)

    def write_json(self, name: str, payload: Any) -> Path:
        target = self.data_dir / name
        target.write_text(
            json.dumps(dataclass_to_dict(payload), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return target

    def write_text(self, path: str | Path, content: str) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def build_inspection_paths(self, slug: str) -> dict[str, Path]:
        return {
            "html": self.inspection_dir / f"{slug}.html",
            "text": self.inspection_dir / f"{slug}.txt",
            "json": self.inspection_dir / f"{slug}.json",
            "screenshot": self.inspection_dir / f"{slug}.png",
        }
