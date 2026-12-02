.PHONY: test lint fmt extension

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff format .
	uv run ruff check --fix .

extension:
	uv run python scripts/build_extension.py
