RUN := uv run --locked

.PHONY: install lint format format-check types test test-cov mutation check

install:
	uv sync --locked

lint:
	$(RUN) ruff check .
	$(RUN) dlen src tests

format:
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

format-check:
	$(RUN) ruff format --check .

types:
	$(RUN) mypy

test:
	$(RUN) pytest -q

test-cov:
	$(RUN) pytest --cov --cov-report=term-missing
	rm -rf dist
	uv build
	uv run --isolated --no-project --with dist/*.whl dlen --help >/dev/null

# MUTANTS narrows the run to some mutmut name globs; the mutants left out are "not checked".
# A timeout counts as caught, as in mutmut's own score.
mutation:
	$(RUN) mutmut run $(MUTANTS)
	test -z "$$($(RUN) mutmut results | grep -v -e ': not checked$$' -e ': timeout$$')"

check: lint format-check types test
