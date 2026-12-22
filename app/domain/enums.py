"""Invoice layout identifiers and their LaTeX template filenames."""

from enum import StrEnum


class InvoiceFormat(StrEnum):
    """Supported invoice layouts."""

    STANDARD = "format_1"
    DETAILED = "format_2"
    COMPACT = "format_3"


TEMPLATE_FILENAMES: dict[InvoiceFormat, str] = {
    InvoiceFormat.STANDARD: "format_1_standard.tex",
    InvoiceFormat.DETAILED: "format_2_detailed.tex",
    InvoiceFormat.COMPACT: "format_3_compact.tex",
}
