"""导入英语四六级真题清单（本地 SQLite 或 Supabase）。

先执行对应迁移，再运行本脚本。音频默认从 data/english/audio 读取，
也可用 --audio-dir 指向运维拷贝的音频包。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.exam_importer import import_exam_manifest  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="导入英语四六级真题清单")
    parser.add_argument(
        "manifest",
        nargs="?",
        default=str(ROOT / "data" / "english-exams-manifest.json"),
    )
    parser.add_argument(
        "--audio-dir", default=str(ROOT / "data" / "english" / "audio")
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        print("清单不存在：%s" % manifest_path, file=sys.stderr)
        return 1
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    result = import_exam_manifest(data, args.audio_dir, dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
