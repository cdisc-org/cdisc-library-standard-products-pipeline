"""Shared helpers for Confluence storage-format HTML.

These replace the utility velocimacros that were copy-pasted across nearly
every file in the repo: ``#getElement``/``#updown`` (balanced tag extraction),
``#splay`` (split into a list), ``#deEntity``, ``#box`` (wrap in an
info/note/warning macro), ``#codebox``, ``#aclink``, and the regexes used to
strip rendered JIRA/Status macros out of table cells.

One important difference from the Velocity originals: the macros ran on
*rendered* HTML (``Body processing: Rendered``), where a JIRA macro appears as
``<span class="jira-issue">``. These ports run on *storage format* fetched over
the REST API, where it appears as ``<ac:structured-macro ac:name="jira">``.
Both forms are handled.
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass
from typing import Iterable

from bs4 import BeautifulSoup, NavigableString, Tag

NBSP = "\xa0"

# --------------------------------------------------------------------- regexes
# Copied verbatim from the macros (Java regex -> Python re is compatible here).
JIRA_RESOLVABLE = re.compile(
    r'<span class="jira-issue[^<]*(<a href="[^"]*" class="jira-issue-key">[^<]*((?!</a>)<[^<]*)*</a>)'
    r'([^<]*(<span[^<]*((?!</span>)<[^<]*)*</span>[^<]*))*</span>')
JIRA_UNRESOLVABLE = re.compile(
    r'<span class="aui-message[^<]*([^<]*(<span[^<]*((?!</span>)<[^<]*)*</span>[^<]*))*</span>')
STATUS_MACRO = re.compile(r'<span class="status-macro .*?</span>')
TAGS = re.compile(r"<[^>]*>")
COMMENTS = re.compile(r"<!--([^-]*(?!-->)-)*[^-]*-->")
MERGED_CELLS = re.compile(r'(col|row)span="(?!1")\d+"')

# Storage-format equivalents of the rendered JIRA/Status spans.
_SF_MACROS_TO_DROP = ("jira", "status")


def has_wiki_macro(html: str) -> bool:
    """The macros' ``$hasWIKIMacro`` test, extended to storage format."""
    if any(s in html for s in ('class="jira-issue', 'class="status-macro', 'class="aui-message')):
        return True
    # Older pages still store some macros as <ac:macro> instead of <ac:structured-macro>.
    return bool(re.search(r'<ac:(?:structured-)?macro[^>]*ac:name="(jira|status)"', html))


def strip_wiki_macros(html: str) -> str:
    """Remove JIRA/Status macro output from a fragment (rendered or storage)."""
    html = JIRA_RESOLVABLE.sub("", html)
    html = JIRA_UNRESOLVABLE.sub("", html)
    html = STATUS_MACRO.sub("", html)
    if "<ac:structured-macro" in html or "<ac:macro" in html:
        soup = BeautifulSoup(html, "html.parser")
        for m in soup.find_all("ac:structured-macro"):
            if m.get("ac:name") in _SF_MACROS_TO_DROP:
                m.decompose()
        # FIX: older pages store the macro as <ac:macro>. Its settings (server, key, ...)
        # are dropped. Any other text inside it is kept, because it shows on the page
        # and the spec grabber keeps it too (e.g. a stray quote typed into the macro).
        for m in soup.find_all("ac:macro"):
            if m.get("ac:name") in _SF_MACROS_TO_DROP:
                for p in m.find_all("ac:parameter"):
                    p.decompose()
                m.unwrap()
        html = str(soup)
    return html


def strip_tags(html: str) -> str:
    """``$cell.replaceAll('<[^>]*>', '')`` followed by entity decoding."""
    return _html.unescape(TAGS.sub("", html))


def de_entity(s: str) -> str:
    """The ``#deEntity`` velocimacro."""
    return (re.sub(r"&(lt|#60);", "<", s)
            .replace("&gt;", ">").replace("&#62;", ">")
            .replace("&quot;", '"').replace("&#34;", '"')
            .replace("&apos;", "'").replace("&#39;", "'")
            .replace("&amp;", "&").replace("&#38;", "&"))


def splay(value: str | None, by: str = ";", strip: bool = True) -> list[str]:
    """The ``#splay`` velocimacro: regex split into a list.

    Like Java's ``String.split``, trailing empty strings are dropped.
    """
    if value is None:
        return []
    parts = re.split(by, value)
    while parts and parts[-1] == "":
        parts.pop()
    return [p.strip() for p in parts] if strip else parts


def java_list(items: Iterable) -> str:
    """Render a list the way Velocity printed a Java ArrayList: ``[a, b]``."""
    return "[" + ", ".join(str(i) for i in items) + "]"


def get_element(html: str, open_: str, close: str, start: int = 0) -> tuple[str, int, int] | None:
    """Balanced-tag extraction: the ``#getElement``/``#updown`` pair.

    Returns ``(element, a, b)`` where ``html[a:b] == element``, or ``None``.
    """
    a = html.find(open_, start)
    if a < 0:
        return None
    depth, pos = 0, a
    while True:
        nxt_open = html.find(open_, pos + 1)
        nxt_close = html.find(close, pos + 1)
        if nxt_close < 0:
            return None
        if 0 <= nxt_open < nxt_close:
            depth += 1
            pos = nxt_open
        else:
            if depth == 0:
                b = nxt_close + len(close)
                return html[a:b], a, b
            depth -= 1
            pos = nxt_close


# ----------------------------------------------------------------- table model

@dataclass
class Cell:
    html: str          # inner HTML (storage format)
    is_header: bool

    @property
    def text(self) -> str:
        """Cell text the way the QC macros saw it: wiki macros removed, tags
        stripped, entities decoded, non-breaking spaces preserved."""
        return strip_tags(strip_wiki_macros(self.html))

    @property
    def has_wiki_macro(self) -> bool:
        return has_wiki_macro(self.html)


def _inner_html(tag: Tag) -> str:
    # decode_contents (not str(child)) keeps <!-- comments -->, CDATA and
    # entity escaping such as &amp; intact.
    return tag.decode_contents()


def parse_tables(html: str) -> list[list[list[Cell]]]:
    """Every top-level table in ``html`` as rows of :class:`Cell`."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for table in soup.find_all("table"):
        if table.find_parent("table"):
            continue
        rows = []
        for tr in table.find_all("tr"):
            if tr.find_parent("table") is not table:
                continue
            rows.append([Cell(_inner_html(td), td.name == "th")
                         for td in tr.find_all(["td", "th"], recursive=False)])
        out.append(rows)
    return out


def first_table(html: str) -> list[list[Cell]] | None:
    tables = parse_tables(html)
    return tables[0] if tables else None


def count_tables(html: str) -> int:
    return len(parse_tables(html))


def has_merged_cells(html: str) -> bool:
    return bool(MERGED_CELLS.search(html))


# -------------------------------------------------------------- storage macros

def macro_bodies(html: str, name: str) -> list[Tag]:
    """All ``<ac:structured-macro ac:name="name">`` elements in a page body."""
    soup = BeautifulSoup(html, "html.parser")
    return [m for m in soup.find_all("ac:structured-macro") if m.get("ac:name") == name]


def macro_params(macro: Tag) -> dict[str, str]:
    params = {}
    for p in macro.find_all("ac:parameter", recursive=False):
        params[p.get("ac:name", "")] = _inner_html(p)
    return params


def macro_body_html(macro: Tag) -> str:
    rt = macro.find("ac:rich-text-body", recursive=False)
    if rt is not None:
        return _inner_html(rt)
    pt = macro.find("ac:plain-text-body", recursive=False)
    return pt.get_text() if pt is not None else ""


# ----------------------------------------------------------- output builders

def box(content_html: str, kind: str = "note", title: str | None = None) -> str:
    """The ``#box`` velocimacro: wrap in an info/note/warning/expand/panel macro."""
    t = f'<ac:parameter ac:name="title">{title}</ac:parameter>' if title else ""
    return (f'<ac:structured-macro ac:name="{kind}">{t}'
            f'<ac:rich-text-body>{content_html}</ac:rich-text-body></ac:structured-macro>')


def code_box(text: str, title: str | None = None, language: str = "text", collapse: bool = False) -> str:
    """The ``#codebox`` velocimacro."""
    parts = [f'<ac:parameter ac:name="language">{language}</ac:parameter>']
    if collapse:
        parts.append('<ac:parameter ac:name="collapse">true</ac:parameter>')
    if title:
        parts.append(f'<ac:parameter ac:name="title">{title}</ac:parameter>')
    return ('<ac:structured-macro ac:name="code">' + "".join(parts)
            + f"<ac:plain-text-body><![CDATA[{text}]]></ac:plain-text-body></ac:structured-macro>")


def ac_link(title: str, space_key: str) -> str:
    """The ``#aclink`` velocimacro."""
    t = title.replace('"', "&quot;")
    return f'<ac:link><ri:page ri:content-title="{t}" ri:space-key="{space_key}"/></ac:link>'


def jira_macro(key: str) -> str:
    return ('<ac:structured-macro ac:name="jira"><ac:parameter ac:name="showSummary">false</ac:parameter>'
            f'<ac:parameter ac:name="key">{key}</ac:parameter></ac:structured-macro>')


def escape_xml(s: str) -> str:
    """``$generalUtil.escapeXml``."""
    return _html.escape(s, quote=True).replace("&#x27;", "&#39;")


def as_bool(v) -> bool:
    """Macro boolean parameters arrive as strings from storage format."""
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "yes", "1")


def text_of(node) -> str:
    if isinstance(node, NavigableString):
        return str(node)
    return node.get_text()
