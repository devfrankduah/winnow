"""
Winnow: a lightweight MCP server that shrinks what you feed a chat model.

Two jobs, both dependency-free (pure standard library):
  1. Compact documents (HTML, DOCX, JSON, text) into lean Markdown, so they
     cost far fewer context tokens than uploading the raw file. CSV is already
     compact and passes through unchanged, cut after 200 rows.
  2. Scan them for prompt injection, hidden instructions that try to hijack the
     assistant reading them, and put a warning above the text.

It speaks the Model Context Protocol over stdio (JSON-RPC 2.0), implemented from
scratch, so you connect it to Claude and call it as a tool.

    python -m winnow.server        # run the MCP server (stdio)
    python -m winnow.demo FILE     # try it on a file from the command line

Inspired by Microsoft's MarkItDown, but with no heavy dependencies and an added
security scan.
"""

from .convert import (convert_file, convert_text, html_to_markdown,
                      docx_to_markdown, csv_to_markdown, json_to_markdown)
from .estimate import estimate_tokens, savings
from .scan import scan_text, format_report

__version__ = "0.1.0"
__all__ = [
    "convert_file", "convert_text", "html_to_markdown", "docx_to_markdown",
    "csv_to_markdown", "json_to_markdown",
    "estimate_tokens", "savings",
    "scan_text", "format_report",
    "WinnowServer", "TOOLS",
]


def __getattr__(name: str):
    # The server's names load on first use. Importing them above would load
    # winnow.server before `python -m winnow.server` runs it, and Python warns
    # about that every time the server starts.
    if name in ("server", "WinnowServer", "TOOLS"):
        # `from . import server` would look the name up here again, and recurse
        from importlib import import_module
        server = import_module(".server", __name__)
        return server if name == "server" else getattr(server, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__, "server"})
