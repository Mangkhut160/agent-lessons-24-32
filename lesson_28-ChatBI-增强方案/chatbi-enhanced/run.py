#!/usr/bin/env python3
"""
ChatBI 增强版统一入口

用法:
    python run.py seed       # 初始化 SQLite Demo 七表数据
    python run.py index      # 构建表/列/口径/维度/Few-shot 向量索引
    python run.py api        # 启动 OpenAPI (POST /query)
    python run.py web        # 启动 Streamlit Web
    python run.py cli        # 研发调试 CLI
    python run.py mcp        # 启动 MCP 沙盒工具（validate_sql / run_sql）
    python run.py eval       # 引擎 EX + 产品回归（两本账分开）
    python run.py sft-export # 导出 SFT 混合样本 jsonl
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main():
    if len(sys.argv) < 2:
        print(__doc__.strip())
        sys.exit(1)

    command = sys.argv[1]
    sys.argv = [sys.argv[0]] + sys.argv[2:]

    if command == "seed":
        from chatbi.scripts.seed_sqlite import main as seed_main
        seed_main()
    elif command == "index":
        from chatbi.scripts.build_index import main as index_main
        index_main()
    elif command == "api":
        from chatbi.interfaces.api import main as api_main
        api_main()
    elif command == "web":
        import streamlit.web.cli as stcli
        sys.argv = ["streamlit", "run", str(ROOT / "chatbi" / "interfaces" / "web.py")]
        stcli.main()
    elif command == "cli":
        from chatbi.interfaces.cli import run
        run()
    elif command == "mcp":
        from chatbi.mcp_server.server import main as mcp_main
        mcp_main()
    elif command == "eval":
        from chatbi.evaluation.runner import main as eval_main
        eval_main()
    elif command == "sft-export":
        from chatbi.training.sft_samples import export_jsonl
        path = export_jsonl(ROOT / "data" / "sft_mix.jsonl")
        print(f"已导出 {path}")
    else:
        print(f"未知命令: {command}")
        print(__doc__.strip())
        sys.exit(1)


if __name__ == "__main__":
    main()
