"""Diagnostics with source locations."""

from __future__ import annotations

import ast
from dataclasses import dataclass


@dataclass(frozen=True)
class SourceLoc:
    filename: str
    line: int
    col: int = 0

    def __str__(self) -> str:
        return f"{self.filename}:{self.line}:{self.col + 1}"


class CompileError(Exception):
    """A user-facing error in the input script."""

    def __init__(self, message: str, loc: SourceLoc | None = None, hint: str | None = None):
        super().__init__(message)
        self.message = message
        self.loc = loc
        self.hint = hint
        self.source_line: str | None = None

    def format(self) -> str:
        head = f"{self.loc}: error: {self.message}" if self.loc else f"error: {self.message}"
        parts = [head]
        if self.loc and self.source_line is not None:
            parts.append(f"    {self.source_line.rstrip()}")
            parts.append("    " + " " * self.loc.col + "^")
        if self.hint:
            parts.append(f"  hint: {self.hint}")
        return "\n".join(parts)

    def __str__(self) -> str:
        return self.format()


@dataclass(frozen=True)
class Warning_:
    message: str
    loc: SourceLoc | None = None

    def format(self) -> str:
        return f"{self.loc}: warning: {self.message}" if self.loc else f"warning: {self.message}"


class Diagnostics:
    """Carries the file name and source text so errors can be located."""

    def __init__(self, filename: str, source: str) -> None:
        self.filename = filename
        self.lines = source.splitlines()
        self.warnings: list[Warning_] = []

    def loc(self, node: ast.AST | None) -> SourceLoc | None:
        if node is None or not hasattr(node, "lineno"):
            return None
        return SourceLoc(self.filename, node.lineno, getattr(node, "col_offset", 0))

    def error(
        self, message: str, node: ast.AST | None = None, hint: str | None = None
    ) -> CompileError:
        err = CompileError(message, self.loc(node), hint)
        self.attach_source(err)
        return err

    def attach_source(self, err: CompileError) -> CompileError:
        if err.loc and err.source_line is None and 0 < err.loc.line <= len(self.lines):
            err.source_line = self.lines[err.loc.line - 1]
        return err

    def warn(self, message: str, node: ast.AST | None = None) -> None:
        self.warnings.append(Warning_(message, self.loc(node)))
