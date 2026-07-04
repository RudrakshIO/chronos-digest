.PHONY: install playground run test

install:
	uv sync

playground:
	uv run adk web chronos_digest --host 127.0.0.1 --port 18081 --reload_agents

run:
	uv run uvicorn chronos_digest.fast_api_app:app --host 0.0.0.0 --port 8000

test:
	uv run pytest
