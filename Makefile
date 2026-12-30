.PHONY: local demo openai test check stop
local:
	docker compose --profile local up --build -d

demo:
	LLM_PROVIDER=demo docker compose up --build -d app

openai:
	LLM_PROVIDER=openai docker compose up --build -d app

test:
	python -m pytest -q

check:
	python -m ruff check app tests
	python -m ruff format --check app tests

stop:
	docker compose --profile local down
