.PHONY: install ingest ingest-pymupdf ask ask-multi serve test lint ui ui-dev

MINERU_TIER ?= flash

install:
	python -m pip install -e ".[dev]"

# 表格由 MinerU 解析，页码与正文由 PDF 文本层提供。
# 需要先装好 MinerU：pip install mineru && mineru server start
ingest:
	ledgerlens ingest data/raw/catl_2023_annual_report.pdf --doc-id catl_2023 --tier $(MINERU_TIER)
	ledgerlens ingest data/raw/byd_2023_annual_report.pdf --doc-id byd_2023 --tier $(MINERU_TIER)
	ledgerlens ingest data/raw/eve_2023_annual_report.pdf --doc-id eve_2023 --tier $(MINERU_TIER)

# 基线：只用 PyMuPDF find_tables，用于第 4 章的对照实验
ingest-pymupdf:
	ledgerlens ingest data/raw/catl_2023_annual_report.pdf --doc-id catl_2023 --tables pymupdf

ask:
	ledgerlens ask "$(Q)" --doc-id catl_2023

ask-multi:
	ledgerlens ask-multi "$(Q)"

serve:
	ledgerlens serve --reload

ui:
	cd frontend && npm install && npm run build

ui-dev:
	cd frontend && npm run dev

test:
	pytest

lint:
	ruff check src tests
