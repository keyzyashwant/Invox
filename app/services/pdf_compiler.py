"""Compile LaTeX invoices to PDF in isolated temporary directories."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping

from app.config import get_settings
from app.domain.enums import InvoiceFormat
from app.services.latex_renderer import render_template

ASSETS_DIR = Path(__file__).resolve().parents[1] / "templates" / "assets"
LOG_TAIL_BYTES = 4000


class PdfCompileError(RuntimeError):
    """Raised when pdflatex cannot compile an invoice."""


def _log_tail(log_path: Path, completed: subprocess.CompletedProcess[str]) -> str:
    if log_path.exists():
        return log_path.read_text(encoding="utf-8", errors="replace")[-LOG_TAIL_BYTES:]
    output = completed.stdout + completed.stderr
    return output[-LOG_TAIL_BYTES:]


def _timeout_tail(log_path: Path, error: subprocess.TimeoutExpired) -> str:
    if log_path.exists():
        return log_path.read_text(encoding="utf-8", errors="replace")[-LOG_TAIL_BYTES:]
    output = error.stdout or error.stderr or ""
    if isinstance(output, bytes):
        output = output.decode("utf-8", errors="replace")
    return output[-LOG_TAIL_BYTES:]


def compile_pdf(format: InvoiceFormat | str, context: Mapping[str, Any]) -> bytes:
    """Render and compile an invoice, returning the generated PDF bytes."""
    temp_dir = Path(tempfile.mkdtemp(prefix="inv_"))
    try:
        for asset in ("company_logo.png", "signature.png"):
            shutil.copy2(ASSETS_DIR / asset, temp_dir / asset)

        (temp_dir / "invoice.tex").write_text(
            render_template(format, context),
            encoding="utf-8",
        )

        timeout = get_settings().pdflatex_timeout_seconds
        command = [
            "pdflatex",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-no-shell-escape",
            "invoice.tex",
        ]
        if sys.platform == "win32":
            command.insert(1, "-enable-installer")
        try:
            completed = subprocess.run(
                command,
                cwd=temp_dir,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError as error:
            raise PdfCompileError(
                "pdflatex is not installed or is not available on PATH"
            ) from error
        except subprocess.TimeoutExpired as error:
            raise PdfCompileError(
                f"pdflatex timed out after {timeout} seconds:\n"
                f"{_timeout_tail(temp_dir / 'invoice.log', error)}"
            ) from error

        if completed.returncode != 0:
            raise PdfCompileError(
                f"pdflatex failed:\n{_log_tail(temp_dir / 'invoice.log', completed)}"
            )

        pdf_path = temp_dir / "invoice.pdf"
        if not pdf_path.exists():
            raise PdfCompileError("pdflatex succeeded without producing invoice.pdf")
        return pdf_path.read_bytes()
    finally:
        shutil.rmtree(temp_dir)
