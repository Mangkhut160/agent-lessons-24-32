"""Unified command-line entry point for the clinical project."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def _serve(host: str, port: int, reload: bool) -> None:
    import uvicorn

    uvicorn.run(
        "clinical_agent.api.main:app",
        host=host,
        port=port,
        reload=reload,
    )


def _web(port: int) -> None:
    app_path = Path(__file__).resolve().parent / "web" / "app.py"
    raise SystemExit(
        subprocess.call(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(app_path),
                "--server.address",
                "0.0.0.0",
                "--server.port",
                str(port),
                "--server.headless",
                "true",
            ]
        )
    )


def _smoke() -> None:
    from clinical_agent.config.settings import get_settings
    from clinical_agent.orchestration.pipeline import build_clinical_pipeline
    from clinical_agent.resources import load_sample_cases

    if not get_settings().openai_api_key:
        raise SystemExit(
            "OPENAI_API_KEY is required. Mock mode has been removed from this project."
        )

    case = load_sample_cases()[0]
    result = build_clinical_pipeline().invoke(
        {"raw_input": case["description"]},
        config={"configurable": {"thread_id": "cli-smoke"}},
    )
    diagnosis = result.get("diagnosis") or {}
    coding = result.get("coding_result") or {}
    summary = {
        "case": case["id"],
        "diagnosis": diagnosis.get("primary_diagnosis", {}).get("disease_name"),
        "icd10": coding.get("primary_icd10", {}).get("code"),
        "errors": result.get("errors", []),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["diagnosis"] is None:
        raise SystemExit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clinical-agent",
        description="L29 clinical multi-agent project",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    serve = subparsers.add_parser("serve", help="Start the FastAPI service")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")

    web = subparsers.add_parser("web", help="Start the Streamlit demo")
    web.add_argument("--port", type=int, default=8501)

    subparsers.add_parser("smoke", help="Run the bundled sample case end to end")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "serve":
        _serve(args.host, args.port, args.reload)
    elif args.command == "web":
        _web(args.port)
    elif args.command == "smoke":
        _smoke()


if __name__ == "__main__":
    main()
