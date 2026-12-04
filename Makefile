PYTHON ?= python3

.PHONY: install test lint fmt demo clean
install:
	$(PYTHON) -m pip install -r requirements-dev.txt

test:
	$(PYTHON) -m pytest

lint:
	ruff check .
	ruff format --check .

fmt:
	ruff format .

# exits 2 on purpose: Marcus's move is blocked by the SoD check
demo:
	-$(PYTHON) -m iam_mover run --reset --as-of 2026-12-04

clean:
	rm -rf out .pytest_cache .ruff_cache
