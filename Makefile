.PHONY: setup quick check format review-diff

setup: ## Install everything and the pre-commit hook
	uv sync --locked
	uv run lefthook install

quick: ## Fast checks, for while you work
	@uv run --locked python tools/check.py --quick

check: ## Every check, before a merge
	@uv run --locked python tools/check.py

format: ## Fix formatting and simple lint findings
	@uv run --locked ruff format .
	@uv run --locked ruff check --fix .

review-diff: ## Write what this branch changes, for the reviewer
	@mkdir -p .review
	@git add --intent-to-add .
	@git diff main > .review/diff.patch
	@wc -l .review/diff.patch
