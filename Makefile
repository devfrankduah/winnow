# Winnow -- MCP server for token-shrinking + prompt-injection scanning.
# Pure standard library, no dependencies.
PY ?= python3

.PHONY: serve demo test clean
serve:
	$(PY) -m winnow.server        # runs the MCP server on stdio

demo:
	$(PY) -m winnow.demo          # try it on a built-in sample (or pass a file)

test:
	$(PY) tests/test_winnow.py

clean:
	find . -name __pycache__ -type d -exec rm -rf {} +
