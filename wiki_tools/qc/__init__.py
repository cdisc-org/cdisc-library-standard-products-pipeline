"""Metadata-check (QC) macro ports. See :mod:`wiki_tools.qc.engines`."""
from __future__ import annotations

from ..confluence import Page
from ..storage import as_bool, macro_bodies, macro_body_html, macro_params
from .common import QCResult
from .profiles import CHECKERS

__all__ = ["CHECKERS", "QCResult", "run_checker", "check_page", "find_checker_instances"]


def run_checker(name: str, body_html: str, **params) -> QCResult:
    """Run one QC check, by macro name, on a storage-format fragment that
    contains the specification table."""
    name = name.removesuffix(".vm")
    if name not in CHECKERS:
        raise KeyError(f"Unknown checker {name!r}. Known: {', '.join(sorted(CHECKERS))}")
    return CHECKERS[name].check(body_html, **params)


def find_checker_instances(page_body: str) -> list[tuple[str, dict, str]]:
    """Every QC macro placed on a page: ``(macro name, params, body html)``.

    The parameters a spec author set on the macro (Domain, Class, Purpose,
    Topic, Ig, ...) are read straight from storage, so a whole page tree can be
    checked without re-entering them."""
    out = []
    for name in CHECKERS:
        for m in macro_bodies(page_body, name):
            out.append((name, macro_params(m), macro_body_html(m)))
    return out


def check_page(page: Page, checker: str | None = None, **params) -> list[QCResult]:
    """QC a page. With ``checker``, run it on the page's first table; without,
    run every QC macro instance found on the page with its own parameters."""
    results = []
    if checker:
        r = run_checker(checker, page.body, **params)
        r.page_title = page.title
        return [r]
    for name, p, body in find_checker_instances(page.body):
        r = run_checker(name, body, **{**p, **params})
        r.page_title = page.title
        r.suppressed = as_bool(p.get("Suppress", False))
        results.append(r)
    return results
