"""``bake``: remove user macros from pages by replacing each instance with the
static output of its Python port.

The page body is edited as a string: only the macro elements are replaced, so
everything else in the storage format is left byte-for-byte untouched.
Macros are rendered innermost-first, so e.g. a ``{dataset2}`` inside a
``{dataset-wrap}`` is rendered before the wrapper reads its notes.

What happens to each macro family
---------------------------------
* QC macros (``shareqc_*``, ``clibqc_*``): unwrapped; the table stays,
  the check moves to ``wiki_tools qc``.
* Display/CRF/dataset macros: replaced by their rendered output.
* Tree macros (childcontent, pagenav, excerpt-summary, detail-display): a
  static snapshot, re-run ``bake`` when the tree changes.
* Live reports (qc_specheads, pubs_document-checker, spec scraper): replaced
  with a snapshot by default; ``--reports remove`` drops them instead, since
  they now run from the CLI.
* ``progress`` needs a rendered JIRA chart; it is left in place unless a
  rendered-HTML fetcher is supplied.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Callable

from . import qc as qcmod
from .confluence import Page, PageSource, resolve_page_param
from .render import crf, crfmaker, dataset, simple
from .reports import tree
from .scraper import SpecScraper
from .storage import as_bool, code_box, get_element, macro_body_html, macro_params

from bs4 import BeautifulSoup


@dataclass
class BakeContext:
    src: PageSource
    page: Page
    reports: str = "snapshot"                       # "snapshot" | "remove"
    rendered_view: Callable[[Page], str] | None = None
    log: list[str] = field(default_factory=list)


Renderer = Callable[[BakeContext, dict, str], "str | None"]   # None => leave macro in place


def _p(params: dict, k: str, default=None):
    v = params.get(k, default)
    return default if v is None else v


def _page_param(ctx: BakeContext, params: dict, key: str = "page") -> Page | None:
    raw = params.get(key) or ""
    m = re.search(r'ri:content-title="([^"]*)"', raw)
    if m:
        sk = re.search(r'ri:space-key="([^"]*)"', raw)
        return ctx.src.find_page(sk.group(1) if sk else ctx.page.space_key, m.group(1).replace("&quot;", '"'))
    return resolve_page_param(ctx.src, re.sub(r"<[^>]+>", "", raw), ctx.page.space_key)


def _simple(fn) -> Renderer:
    return lambda ctx, p, body: fn(body=body, **p)


def _unwrap(ctx, p, body):
    return body


def _report(fn) -> Renderer:
    def r(ctx, p, body):
        if ctx.reports == "remove":
            return ""
        return fn(ctx, p, body)
    return r


def _scraper(ctx, p, body):
    root = _page_param(ctx, p) or ctx.page
    res = SpecScraper(ctx.src).scrape(root, p.get("for") or None, p.get("bonus") or None)
    out = (p.get("out") or "XML").upper()
    text = res.to_csv() if out == "CSV" else (res.to_table_html() if out == "TABLE" else res.to_xml())
    return text if out == "TABLE" else code_box(text)


def _specheads(ctx, p, body):
    src = _page_param(ctx, p) or ctx.page
    return tree.qc_specheads(ctx.src, src).to_storage(p.get("output") or "Simple", as_bool(p.get("qc", False)))


def _doccheck(ctx, p, body):
    src = _page_param(ctx, p) or ctx.page
    r = tree.pubs_document_checker(ctx.src, src, p.get("name", ""))
    return "<pre>" + r.to_text().replace("&", "&amp;").replace("<", "&lt;") + "</pre>"


def _progress(ctx, p, body):
    if ctx.rendered_view is None:
        ctx.log.append(f"{ctx.page.title}: left {{progress}} in place (needs the rendered JIRA chart)")
        return None
    return tree.progress(ctx.rendered_view(ctx.page), as_bool(p.get("Total", True)))


REGISTRY: dict[str, Renderer] = {
    # display
    "noprint": _simple(simple.noprint), "tooltip": _simple(simple.tooltip), "xcss": _simple(simple.xcss),
    "xfancy": _simple(simple.xfancy), "example": _simple(simple.example), "silent-table": _simple(simple.silent_table),
    "xxtest": _simple(simple.xxtest), "xxtest2": _simple(simple.xxtest2), "crfextra": _simple(simple.crfextra),
    "crfanno": _simple(simple.crfanno), "nsvmeta": _simple(simple.nsvmeta),
    "xformdisplay": _simple(simple.xformdisplay), "xformtableizer": _simple(simple.xformtableizer),
    "xcodecheck": _simple(simple.xcodecheck), "sidebar-outline": _simple(simple.sidebar_outline),
    "xchild-toc": _simple(simple.xchild_toc), "xformstyles": _simple(simple.xformstyles),
    "metadataspec": _simple(simple.metadataspec), "snipstitch": _simple(simple.snipstitch),
    # CRF
    "crfbody": _simple(crf.crfbody), "crffield": _simple(crf.crffield), "crfprompt1": _simple(crf.crfprompt1),
    "crfresp": _simple(crf.crfresp), "xformpusher": _simple(crfmaker.xformpusher),
    "xformrenderer": _simple(crfmaker.xformrenderer),
    # datasets
    "dataset2": lambda ctx, p, b: dataset.dataset2(b, page_title=ctx.page.title, **p),
    "definexmltable": lambda ctx, p, b: dataset.definexmltable(b, page_title=ctx.page.title, **p),
    "rowcaps": _simple(dataset.rowcaps), "dataset-wrap": _simple(dataset.dataset_wrap),
    # tree
    "childcontent": lambda ctx, p, b: tree.childcontent(
        ctx.src, ctx.page, _page_param(ctx, p), as_bool(p.get("showTitle", True)), as_bool(p.get("linkChild", True)),
        as_bool(p.get("outline", True)), as_bool(p.get("TOC", False))),
    "childcontent-helper": _unwrap,
    "pagenav": lambda ctx, p, b: tree.pagenav(ctx.src, ctx.page, as_bool(p.get("First", False)),
                                              as_bool(p.get("Last", False))),
    "pagenav2": lambda ctx, p, b: tree.pagenav(ctx.src, ctx.page),
    "excerpt-summary": lambda ctx, p, b: tree.excerpt_summary(
        ctx.src, _page_param(ctx, p) or ctx.page, as_bool(p.get("outline", False)), p.get("heading1"), p.get("heading2")),
    "detail-display": lambda ctx, p, b: tree.detail_display(
        ctx.src, ctx.page, _page_param(ctx, p), as_bool(p.get("cover", True)), p.get("key")),
    "progress": _progress,
    # live reports
    "qc_specheads": _report(_specheads), "pubs_document-checker": _report(_doccheck),
    "sharext_spec-scraper": _report(_scraper),
}
for _name in qcmod.CHECKERS:
    REGISTRY[_name] = _unwrap


# ------------------------------------------------------------------ engine

_START = re.compile(r'<ac:structured-macro\b[^>]*\bac:name="([^"]+)"[^>]*?(/?)>')


def _spans(body: str, names) -> list[tuple[int, int, str]]:
    out = []
    for m in _START.finditer(body):
        if m.group(1) not in names:
            continue
        if m.group(2) == "/":
            out.append((m.start(), m.end(), m.group(1)))
            continue
        el = get_element(body, "<ac:structured-macro", "</ac:structured-macro>", m.start())
        if el and el[1] == m.start():
            out.append((el[1], el[2], m.group(1)))
    return out


@dataclass
class BakeResult:
    page: Page
    new_body: str
    replaced: dict[str, int]
    skipped: list[str]

    @property
    def changed(self) -> bool:
        return self.new_body != self.page.body


def bake_body(ctx: BakeContext, body: str, only: set[str] | None = None) -> tuple[str, dict[str, int], list[str]]:
    names = set(REGISTRY) if only is None else (set(REGISTRY) & only)
    replaced: dict[str, int] = {}
    skipped: set[tuple[int, int]] = set()
    guard = 0
    while guard < 10000:
        guard += 1
        spans = [s for s in _spans(body, names) if (s[0], s[1]) not in skipped]
        if not spans:
            break
        inner = [s for s in spans if not any(o is not s and s[0] < o[0] and o[1] <= s[1] for o in spans)]
        a, b, name = inner[-1]                       # last-innermost keeps earlier offsets valid
        frag = body[a:b]
        soup = BeautifulSoup(frag, "html.parser")
        macro = soup.find("ac:structured-macro")
        params = {k: (v if k == "page" else html.unescape(re.sub(r"<[^>]+>", "", v)))
                  for k, v in macro_params(macro).items()}
        inner_body = macro_body_html(macro)
        out = REGISTRY[name](ctx, params, inner_body)
        if out is None:
            skipped.add((a, b))
            continue
        body = body[:a] + out + body[b:]
        delta = len(out) - (b - a)
        skipped = {(x + (delta if x >= b else 0), y + (delta if y >= b else 0)) for x, y in skipped}
        replaced[name] = replaced.get(name, 0) + 1
    return body, replaced, list(ctx.log)


def bake_page(src: PageSource, page: Page, reports: str = "snapshot", only: set[str] | None = None,
              rendered_view: Callable[[Page], str] | None = None) -> BakeResult:
    ctx = BakeContext(src, page, reports, rendered_view)
    new, replaced, log = bake_body(ctx, page.body, only)
    return BakeResult(page, new, replaced, log)


# Every macro start tag, including the older <ac:macro> form.
_ANY_MACRO = re.compile(r'<ac:(?:structured-)?macro\b[^>]*\bac:name="([^"]+)"')


def inventory(body: str, all_macros: bool = False) -> dict[str, int]:
    """Which user macros from the repo a page uses (and how many times).

    With ``all_macros``, every macro on the page is counted, including Confluence's
    own (info, expand, jira, ...) and any user macro this package doesn't know, so
    macros installed under an unexpected name can be found."""
    counts: dict[str, int] = {}
    for m in (_ANY_MACRO if all_macros else _START).finditer(body):
        if all_macros or m.group(1) in REGISTRY:
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    return counts
