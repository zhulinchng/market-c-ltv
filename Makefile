.PHONY: help sync pipeline charts prompt-log notebook reproduce verify-repro test lint format all

help: ## List available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-14s %s\n", $$1, $$2}'

sync: ## Install all dependency groups (uv sync --all-groups)
	uv sync --all-groups

pipeline: ## Write recommended curves and segment summary CSVs to outputs/
	uv run python -m market_c_ltv.pipeline

charts: ## Write the three figures to outputs/charts/
	uv run python -m market_c_ltv.charts

prompt-log: ## Regenerate the prompt log JSONL and HTML from the Markdown source
	uv run python -m market_c_ltv.prompt_log

notebook: ## Re-execute the analysis notebook in place and normalize stream chunks
	uv run jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.record_timing=False notebooks/market_c_ltv_analysis.ipynb && uv run --no-sync python scripts/normalize_notebook.py notebooks/market_c_ltv_analysis.ipynb

reproduce: ## Regenerate every output in order: pipeline, charts, prompt log, notebook
	$(MAKE) pipeline charts prompt-log notebook

verify-repro: ## Run the reproducibility tests (byte-identical outputs and inputs)
	uv run --no-sync python -m pytest tests/test_reproducibility.py -q

test: ## Run the full test suite
	uv run pytest

lint: ## Check code with ruff (no fixes)
	uv run ruff check .

format: ## Format code with ruff
	uv run ruff format .

all: pipeline charts prompt-log test ## Pipeline, charts, prompt log, then tests
