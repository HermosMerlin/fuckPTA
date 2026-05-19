"""项目内诊断文件输出。"""

from __future__ import annotations

from datetime import datetime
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

    def write_json_path(self, path: str | Path, payload: Any) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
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
        return self.build_sample_paths("inspection", slug)

    def build_sample_paths(
        self,
        page_kind: str,
        slug: str,
        captured_at: str | None = None,
    ) -> dict[str, Path]:
        kind_dir = self.inspection_dir / (page_kind or "page")
        kind_dir.mkdir(parents=True, exist_ok=True)
        timestamp = self._format_capture_stamp(captured_at)
        capture_dir = kind_dir / timestamp
        suffix = 1
        while capture_dir.exists():
            suffix += 1
            capture_dir = kind_dir / f"{timestamp}-{suffix:02d}"
        capture_dir.mkdir(parents=True, exist_ok=True)
        safe_slug = slug or "page"
        return {
            "dir": capture_dir,
            "html": capture_dir / f"{safe_slug}.html",
            "text": capture_dir / f"{safe_slug}.txt",
            "json": capture_dir / f"{safe_slug}.json",
            "screenshot": capture_dir / f"{safe_slug}.png",
        }

    @staticmethod
    def _format_capture_stamp(captured_at: str | None) -> str:
        if captured_at:
            try:
                return datetime.fromisoformat(captured_at).strftime("%Y%m%d-%H%M%S")
            except ValueError:
                return captured_at.replace(":", "").replace("/", "-").replace(" ", "_")
        return datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
