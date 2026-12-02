"""Primitives shared by every metadata-check (QC) macro port.

Each function corresponds to a velocimacro that was duplicated in all 19 QC
files (``#trimAll``, ``#testValPresent``, ``#testExtraSpace``,
``#testNonAscii``, ``#testContentLen``, the title-case loop, ...).

Java vs. Python regex: Java's ``\\s`` does *not* match U+00A0 but Python's does,
so ``JWS`` spells out Java's whitespace class explicitly. That distinction is
what lets the checks tell a non-breaking space from ordinary whitespace.
"""
from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..storage import box, java_list

JWS = r"[ \t\n\x0b\f\r]"          # Java \s
NBSP = "\xa0"
FAQ_URL = "https://wiki.cdisc.org/x/-zSWAg"
DATA_DIR = pathlib.Path(__file__).parent / "data"


@lru_cache(maxsize=None)
def load_data(name: str) -> dict:
    """Lists and maps extracted verbatim from the Velocity source."""
    return json.loads((DATA_DIR / f"{name}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ checks

def trim_all(s: str) -> str:
    """``#trimAll``: strip NBSP + whitespace at both ends, then Java ``trim()``."""
    s = re.sub(rf"^[{NBSP}\s]+|[{NBSP}\s]+$", "", s)
    return s.strip("".join(chr(c) for c in range(0x21)))


def val_present(s: str) -> bool:
    """``#testValPresent``."""
    return re.sub(rf"^[{NBSP}\s]+|[{NBSP}\s]+$", "", s) != ""


def has_extra_space(s: str) -> bool:
    """``#testExtraSpace``: leading/trailing Java-whitespace on a non-blank value."""
    t = re.sub(rf"^{JWS}+|{JWS}+$", "", s)
    return t != s and t != ""


def non_ascii(s: str) -> list[str] | None:
    """``#testNonAscii``. Returns the sorted offending characters, or None.

    Anything outside U+0020..U+007F counts, including NBSP (unless the cell is
    only NBSPs). FIX: the macro also counted tabs and newlines, which are ASCII
    and appear between paragraphs in a cell; they are no longer reported."""
    if s.replace(NBSP, "") == "":
        return None
    rem = re.sub(r"[\x20-\x7f\t\n\r]", "", s)
    return sorted(rem) if rem else None


def too_long(s: str, n: int) -> bool:
    return len(s) > n


def java_split_space(s: str) -> list[str]:
    parts = s.split(" ")
    while parts and parts[-1] == "":
        parts.pop()
    return parts


def title_case_offenders(cell: str, exception_re: str) -> list[str]:
    """Words that break title case in a label.

    Words after the first must start with a capital unless they are exception
    words (of, and, the, ...). FIX: the first word must always start with a
    capital; the macro only checked it when it was an exception word, so
    "lowercase Label" passed. A first word with a capital later on (pH, eGFR)
    is treated as a deliberate spelling and not flagged. FIX: each word is judged
    by its own position; the macro used the position of the first occurrence, so
    a repeated word took the first one's result.
    """
    words = [trim_all(w) for w in java_split_space(cell)]
    out = []
    first_seen = False
    for word in words:
        if word == "":
            continue
        is_first = not first_seen
        first_seen = True
        lower_start = word[0] != word[0].upper()
        if not lower_start:
            continue
        if is_first:
            if word == word.lower():
                out.append(word)
        elif re.fullmatch(exception_re, word) is None:
            out.append(word)
    return sorted(out)


def ends_with_period(s: str) -> bool:
    return re.fullmatch(r"(\s|\S)*\.", s) is not None


# ----------------------------------------------------------------- results

@dataclass
class QCResult:
    """What a QC macro printed: banner + findings (+ debug)."""

    checker: str
    app_name: str
    app_version: str
    findings: list[str] = field(default_factory=list)
    has_wiki_macro: bool = False
    debug: list[str] = field(default_factory=list)
    release_notes_url: str = FAQ_URL
    faq_label: str = "Metadata Check User Macros FAQ"
    page_title: str | None = None
    params: dict = field(default_factory=dict)
    suppressed: bool = False     # the page's QC macro has Suppress Output = true

    @property
    def ok(self) -> bool:
        return not self.findings

    def to_text(self) -> str:
        head = f"{self.app_name} {self.app_version}".strip()
        where = f" — {self.page_title}" if self.page_title else ""
        if self.ok:
            note = " (reminder: remove JIRA/Status macros before publication)" if self.has_wiki_macro else ""
            return f"[PASS] {head}{where}{note}"
        lines = [f"[FAIL] {head}{where}: {len(self.findings)} finding(s)"]
        lines += [f"  - {re.sub(r'<[^>]+>', '', f)}" for f in self.findings]
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {"checker": self.checker, "page": self.page_title, "params": self.params,
                "ok": self.ok, "suppressed": self.suppressed, "has_wiki_macro": self.has_wiki_macro,
                "findings": self.findings}

    def to_storage(self, body_html: str = "", suppress: bool = False) -> str:
        """Re-create the macro's on-page output (banner, body, findings).

        Useful as a page comment, or to see exactly what the macro would have
        shown."""
        notes = f'<a href="{self.release_notes_url}" target="_blank">Release Notes</a>'
        title = f"{self.app_name} {self.app_version}".strip()
        if self.findings and suppress:
            return box(f"<p>Metadata check macro detected issue(s) but output is suppressed in the setting. "
                       f"Reset the Suppress Output parameter to false to display findings. {notes}</p>",
                       "warning", title) + body_html
        if not self.findings and not self.has_wiki_macro:
            return box("<p>Metadata check macro is applied and detected no issues. This notice is provided as a "
                       f"visual reminder. It will be removed during final publication. {notes}</p>",
                       "info", title) + body_html
        if not self.findings:
            return box("<p>Metadata check macro is applied. Make sure all Confluence WIKI macros e.g., JIRA, Status, "
                       "are removed prior to publication. This notice is provided as a visual reminder. It will be "
                       f"removed during final publication. {notes}</p>", "note", title) + body_html
        items = "".join(f"<li>{f}</li>" for f in self.findings)
        return (box("<p>Metadata check macro is applied and detected issue(s). Please address finding(s) listed "
                    f"below the specification table. An FAQ is available to aid troubleshooting. {notes}</p>",
                    "warning", title)
                + body_html
                + box(f'<a href="{FAQ_URL}" target="_blank">{self.faq_label}</a><ul>{items}</ul>',
                      "note", "Metadata Checks Findings"))


def fmt_list(items) -> str:
    return java_list(items)


def mark_non_ascii(body_html: str) -> str:
    """The macros wrapped non-ASCII runs in ``<mark>`` (except lone NBSP cells)."""
    out = re.sub(r"([^\x00-\x7f]+)", r"<mark>\1</mark>", body_html)
    return re.sub(r"(<td([^>]*)>)(<p>)?<mark>\xa0</mark>(</p>)?</td>", r"\1&nbsp;</td>", out)
