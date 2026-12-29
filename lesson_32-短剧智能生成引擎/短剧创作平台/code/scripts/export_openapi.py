#!/usr/bin/env python3
"""导出 FastAPI OpenAPI；不启动服务，也不连接业务数据库。"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from app.main import app  # noqa: E402


def main() -> None:
    output = ROOT / "packages" / "contracts" / "openapi.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    schema = app.openapi()
    output.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"OpenAPI 已写入 {output}")


if __name__ == "__main__":
    main()
