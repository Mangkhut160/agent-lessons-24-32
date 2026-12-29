"""CLI：研发调试入口，不对业务承诺。"""

from __future__ import annotations

import uuid

from colorama import Fore, Style, init as colorama_init

from chatbi.pipeline import get_engine
from chatbi.scripts.seed_sqlite import seed_sqlite
from chatbi.config import DB_CONFIG
from pathlib import Path

colorama_init()


def run():
    if DB_CONFIG.get("dialect") == "sqlite":
        path = Path(DB_CONFIG["sqlite_path"])
        if not path.exists():
            seed_sqlite(str(path))

    engine = get_engine()
    session_id = str(uuid.uuid4())
    print(f"{Fore.CYAN}{'═' * 60}")
    print("  ChatBI 增强版 CLI（研发调试）")
    print("  输入问题开始问数，q 退出，new 新会话")
    print(f"{'═' * 60}{Style.RESET_ALL}")

    while True:
        try:
            question = input(f"\n{Fore.CYAN}🧑 请输入: {Style.RESET_ALL}").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见")
            break
        if not question:
            continue
        if question.lower() == "q":
            break
        if question.lower() == "new":
            session_id = str(uuid.uuid4())
            print(f"{Fore.CYAN}🔄 新会话 {session_id}{Style.RESET_ALL}")
            continue
        result = engine.query(question, session_id=session_id)
        status = "✅" if result.success else "❌"
        print(f"{Fore.GREEN}{status} SQL:{Style.RESET_ALL}\n{result.sql}")
        print(f"{Fore.BLUE}数据({len(result.data)}行): {result.data[:8]}{Style.RESET_ALL}")
        if result.warnings:
            print(f"{Fore.YELLOW}warnings: {result.warnings}{Style.RESET_ALL}")
        print(f"trace_id={result.trace_id} trace={result.trace}")
        if result.error:
            print(f"{Fore.RED}error: {result.error}{Style.RESET_ALL}")


if __name__ == "__main__":
    run()
