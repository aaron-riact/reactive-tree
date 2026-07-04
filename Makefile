.PHONY: check typecheck test

check: typecheck test

typecheck:
	uv run pyright src/ tests/ examples/
	uv run ty check src/ tests/ examples/

test:
	uv run pytest
