.PHONY: setup quick check format review-diff

setup: ## Install everything, add the pre-commit hook and start a .env if there isn't one
	uv sync --locked
	uv run lefthook install
	@test -f .env || (cp .env.example .env && chmod 600 .env && echo 'Created .env')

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
