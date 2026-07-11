PYTHON ?= python3

.PHONY: help test integration lint check dist clean

help:
	@printf '%s\n' \
	  'make test         Run unit tests' \
	  'make integration  Run isolated tmux smoke test' \
	  'make lint         Compile and validate shell syntax; run optional linters' \
	  'make check        Run the complete local verification script' \
	  'make dist         Verify and build the release ZIP plus SHA-256 file' \
	  'make clean        Remove generated files and caches'

test:
	PYTHONPATH=src:tests $(PYTHON) -m unittest discover -s tests -v

integration:
	./tests/integration/smoke_tmux.sh

lint:
	$(PYTHON) -m compileall -q src tests scripts/build_release.py scripts/set_repository_owner.py
	bash -n bin/tmux-deep-history tmux-deep-history.tmux scripts/*.sh tests/integration/*.sh
	@if command -v ruff >/dev/null 2>&1; then ruff check src tests scripts/build_release.py scripts/set_repository_owner.py && ruff format --check src tests scripts/build_release.py scripts/set_repository_owner.py; else echo 'ruff not installed; skipped'; fi
	@if command -v shellcheck >/dev/null 2>&1; then shellcheck bin/tmux-deep-history tmux-deep-history.tmux scripts/*.sh tests/integration/*.sh; else echo 'shellcheck not installed; skipped'; fi

check:
	./scripts/check.sh

dist: check
	$(PYTHON) scripts/build_release.py

clean:
	rm -rf build dist .coverage .pytest_cache .ruff_cache .mypy_cache *.egg-info src/*.egg-info
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type f -name '*.py[co]' -delete
