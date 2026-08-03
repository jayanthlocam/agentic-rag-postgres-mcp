.PHONY: lint format-check typecheck test validate

lint:
	uv run ruff check .

format-check:
	uv run ruff format --check .

typecheck:
	uv run mypy backend

test:
	uv run pytest -v

validate: lint format-check typecheck test
