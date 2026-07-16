# Reproducible install targets for AI-Tutor.
# Use the committed lockfiles so the environment is pinned and offline-friendly.

.PHONY: install install-dev lock

install:
	python3 -m venv .venv && . .venv/bin/activate && \
		pip install --upgrade pip && \
		pip install -r requirements.lock.txt && \
		pip install -e .

install-dev: install
	. .venv/bin/activate && pip install -r requirements-dev.lock.txt

# Regenerate lockfiles from the current venv (run after editing pyproject deps).
lock:
	. .venv/bin/activate && pip freeze | grep -v '^-e ' > requirements.lock.txt && \
		pip freeze | grep -iE 'ruff|mypy|pytest|pre-commit|types-requests' > requirements-dev.lock.txt

test:
	. .venv/bin/activate && pytest

lint:
	. .venv/bin/activate && ruff check ai_tutor tests && mypy ai_tutor
