# Tech stack

Versions are pinned in `pyproject.toml`, `uv.lock` and `ci.yml`.

- Python 3.12 and uv
- Pydantic for settings, python-dotenv for `.env`
- Ruff for formatting, linting and complexity
- ty for types
- pytest and pytest-cov
- gitleaks for secrets, installed separately
- lefthook for the pre-commit hook
- Make, for `make quick` and `make check`
- GitHub Actions for CI, on Linux

Tools for later phases are chosen when each phase starts. Likely ones are the Claude Code and Codex command-line tools, the Google Drive and Gmail APIs, the Gemini and Grok APIs, FFmpeg, Remotion (which would bring in Node) and Buffer.
