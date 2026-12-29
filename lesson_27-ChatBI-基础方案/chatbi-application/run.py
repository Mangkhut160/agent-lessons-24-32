#!/usr/bin/env python3
"""
ChatBI 统一入口

用法:
    python run.py web        # 启动 Streamlit Web UI
    python run.py cli        # 启动 CLI 命令行客户端
    python run.py mcp        # 启动 MCP Server
    python run.py index      # 重建 Few-shot 与专有名词索引
    python run.py api        # 启动 FastAPI 服务
    python run.py eval       # 运行评估测试（需先启动 MCP Server）
    python run.py import     # 导入电商数据
"""

import sys


def main():
    if len(sys.argv) < 2:
        print(__doc__.strip())
        sys.exit(1)

    command = sys.argv[1]
    # 移除 command 参数，让子模块的 argparse 正常工作
    sys.argv = [sys.argv[0]] + sys.argv[2:]

    if command == "web":
        import streamlit.web.cli as stcli
        sys.argv = ["streamlit", "run", "chatbi/interfaces/web.py"]
        stcli.main()

    elif command == "cli":
        from chatbi.interfaces.cli import run
        run()

    elif command == "mcp":
        from chatbi.mcp_server.server import main as mcp_main
        mcp_main()

    elif command == "index":
        from chatbi.scripts.build_indexes import main as index_main
        index_main()

    elif command == "api":
        import uvicorn
        from chatbi.config import API_HOST, API_PORT
        uvicorn.run(
            "chatbi.interfaces.api:app",
            host=API_HOST,
            port=API_PORT,
            reload=False,
        )

    elif command == "eval":
        from chatbi.evaluation.runner import main as eval_main
        eval_main()

    elif command == "import":
        from chatbi.scripts.import_data import main as import_main
        import_main()

    else:
        print(f"未知命令: {command}")
        print(__doc__.strip())
        sys.exit(1)


if __name__ == "__main__":
    main()
