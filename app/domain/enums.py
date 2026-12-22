"""Invoice layout identifiers and their LaTeX template filenames."""

from enum import StrEnum


class InvoiceFormat(StrEnum):
    """Supported invoice layouts."""

    STANDARD = "format_1_standard"
    DETAILED = "format_2_detailed"
    COMPACT = "format_3_compact"


TEMPLATE_FILENAMES: dict[InvoiceFormat, str] = {
    InvoiceFormat.STANDARD: "format_1_standard.tex",
    InvoiceFormat.DETAILED: "format_2_detailed.tex",
    InvoiceFormat.COMPACT: "format_3_compact.tex",
}
