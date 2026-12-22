"""Unit tests for LaTeX escaping."""

from app.services.latex_renderer import escape_latex, escape_latex_address


def test_escape_latex_handles_all_special_characters() -> None:
    assert (
        escape_latex("A&B_100%#1 {x}")
        == r"A\&B\_100\%\#1 \{x\}"
    )


def test_escape_latex_handles_backslash_tilde_and_caret() -> None:
    assert (
        escape_latex(r"$\~^")
        == r"\$\textbackslash{}\textasciitilde{}\textasciicircum{}"
    )


def test_escape_latex_address_joins_lines_with_latex_break() -> None:
    assert (
        escape_latex_address("A&B\nLine_2")
        == r"A\&B\\Line\_2"
    )
