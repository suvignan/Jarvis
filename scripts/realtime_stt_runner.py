"""Repo-root wrapper for the Phase 3B.3 realtime STT scenario runner."""
from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    backend_dir = repo_root / "jarvis" / "backend"
    sys.path.insert(0, str(backend_dir))
    os.chdir(backend_dir)

    try:
        runpy.run_path(str(backend_dir / "scripts" / "realtime_stt_runner.py"), run_name="__main__")
        return 0
    except SystemExit as exc:
        if isinstance(exc.code, int):
            return exc.code
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
