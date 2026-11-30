"""Command-line interface.

Connection: ``--url``/``--token`` or ``CONFLUENCE_URL``/``CONFLUENCE_TOKEN``; without a token,
``CONFLUENCE_USERNAME``/``CONFLUENCE_PASSWORD`` (the pipeline's login). URL default: https://wiki.cdisc.org.
Offline: ``--tree export.json`` (a list of {id,title,space_key,parent_id,body}).
Pages are given as a numeric id or ``SPACE:Title``.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

from . import bake as bakemod
from .confluence import Confluence, InMemoryConfluence, Page, PageSource, descendants
from .qc import CHECKERS, check_page, run_checker
from .qc.profiles import CHECKER_ALIASES
from .qc.report import build_report, write_report
from .reports import tree
from .scraper import SpecScraper, raw_view


def _source(a) -> PageSource:
    if a.tree:
        return InMemoryConfluence.from_json(a.tree)
    return Confluence(a.url, a.token)


def _page(src: PageSource, ref: str) -> Page:
    if ref.isdigit():
        return src.get_page(ref)
    if ":" in ref:
        space, title = ref.split(":", 1)
        p = src.find_page(space, title)
        if p:
            return p
    sys.exit(f"Page not found: {ref}")


def _params(pairs: list[str] | None) -> dict:
    out = {}
    for kv in pairs or []:
        k, _, v = kv.partition("=")
        out[k] = v
    return out


def _write(text: str, out: str | None) -> None:
    if out:
        pathlib.Path(out).write_text(text, encoding="utf-8")
        print(f"wrote {out}", file=sys.stderr)
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


# ------------------------------------------------------------------ commands

def cmd_scrape(a):
    src = _source(a)
    root = _page(src, a.root)
    res = SpecScraper(src, a.url or "").scrape(root, a.dest or None, a.bonus)
    if a.raw:
        return _write(raw_view(res, a.raw), a.out)
    fmt = a.format
    text = {"csv": res.to_csv, "csv-std": res.to_csv_rfc4180, "xml": res.to_xml, "table": res.to_table_html,
            "json": lambda: json.dumps({"summary": res.summary(),
                                        "pages": [{"title": p.title, "rows": res.tables[p.id]} for p in res.pages]},
                                       indent=2, default=str)}[fmt]()
    for e in res.scrape_errors + res.render_errors:
        print(f"warning: {e}", file=sys.stderr)
    _write(text, a.out)


def cmd_qc(a):
    src = _source(a)
    root = _page(src, a.page)
    pages = [root] + (descendants(src, root) if a.tree_walk else [])
    results = [(p, r) for p in pages for r in check_page(p, a.checker, **_params(a.param))]
    failed = 0
    for p, r in results:
        failed += not r.ok and not r.suppressed
        if not a.json:
            print(r.to_text() + (" (suppressed on the page)" if r.suppressed and not r.ok else ""))
        if a.post_comment and not r.ok and not r.suppressed:
            src.add_comment(p, r.to_storage())
    report = build_report(src, root, results)
    if a.json:
        print(json.dumps(report, indent=2))
    if not results:
        print("No QC macro instances found (pass --checker to check the page's first table).", file=sys.stderr)
    if not a.no_report:
        json_path, md_path = write_report(report, a.report_dir)
        print(f"QC report written to {md_path} and {json_path}", file=sys.stderr)
    sys.exit(1 if failed and a.strict else 0)


def cmd_qc_file(a):
    body = pathlib.Path(a.file).read_text(encoding="utf-8")
    r = run_checker(a.checker, body, **_params(a.param))
    print(json.dumps(r.to_dict(), indent=2) if a.json else r.to_text())
    sys.exit(1 if (not r.ok and a.strict) else 0)


def cmd_report(a):
    src = _source(a)
    root = _page(src, a.root)
    if a.kind == "specheads":
        r = tree.qc_specheads(src, root)
        text = r.to_storage(a.output, a.mark) if a.html else r.to_text()
    elif a.kind == "doc-check":
        text = tree.pubs_document_checker(src, root, a.name or root.title).to_text()
    elif a.kind == "excerpts":
        text = tree.excerpt_summary(src, root, a.outline)
    else:
        sys.exit(f"unknown report {a.kind}")
    _write(text, a.out)


def cmd_inventory(a):
    src = _source(a)
    root = _page(src, a.root)
    total: dict[str, int] = {}
    def label(name):
        return name if not a.all or name in bakemod.REGISTRY else f"{name} [not handled]"

    for p in [root] + descendants(src, root):
        inv = bakemod.inventory(p.body, all_macros=a.all)
        if inv:
            print(f"{p.id}\t{p.title}\t" + ", ".join(f"{label(k)}×{v}" for k, v in sorted(inv.items())))
            for k, v in inv.items():
                total[k] = total.get(k, 0) + v
    print("\nTotals:", ", ".join(f"{label(k)}×{v}" for k, v in sorted(total.items())) or "none")
    if a.all:
        print("\n[not handled] means wiki_tools has no QC check or bake rule for that macro. That's expected for\n"
              "Confluence's own macros (info, note, expand, jira, status, ...). Any other one may be a user\n"
              "macro installed under a different name.")


def cmd_bake(a):
    src = _source(a)
    root = _page(src, a.page)
    pages = [root] + (descendants(src, root) if a.tree_walk else [])
    only = set(a.only.split(",")) if a.only else None
    outdir = pathlib.Path(a.out_dir) if a.out_dir else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
    for p in pages:
        res = bakemod.bake_page(src, p, a.reports, only)
        if not res.changed:
            continue
        summary = ", ".join(f"{k}×{v}" for k, v in sorted(res.replaced.items()))
        print(f"{p.id}\t{p.title}\t{summary}")
        for s in res.skipped:
            print(f"  note: {s}", file=sys.stderr)
        if outdir:
            (outdir / f"{p.id}.before.xml").write_text(p.body, encoding="utf-8")
            (outdir / f"{p.id}.after.xml").write_text(res.new_body, encoding="utf-8")
        if a.write:
            src.update_body(p, res.new_body, message="Replaced user macros with static output (wiki_tools bake)")
    if not a.write:
        print("dry run: nothing written to Confluence (use --write)", file=sys.stderr)


def cmd_list(a):
    for name in sorted(CHECKERS):
        c = CHECKERS[name]
        app = getattr(getattr(c, "p", None), "app_name", None) or type(c).__name__
        alias = f" (installed name for {CHECKER_ALIASES[name]})" if name in CHECKER_ALIASES else ""
        print(f"{name:30s} {app}{alias}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m wiki_tools.cli", description=__doc__.split("\n")[0])
    ap.add_argument("--url", help="Confluence base URL (or CONFLUENCE_URL; default https://wiki.cdisc.org)")
    ap.add_argument("--token", help="Personal access token (or CONFLUENCE_TOKEN). Without one, CONFLUENCE_USERNAME and CONFLUENCE_PASSWORD are used")
    ap.add_argument("--tree", help="Offline page-tree JSON instead of the REST API")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scrape", help="spec scraper (sharext_spec-scraper)")
    s.add_argument("root")
    s.add_argument("--for", dest="dest", default="Library", choices=["Library", "SHARE v1", ""])
    s.add_argument("--bonus", help='extra options, e.g. "Link diving;!Sequencing"')
    s.add_argument("--format", default="csv", choices=["csv", "csv-std", "xml", "table", "json"])
    s.add_argument("--raw", choices=["page", "string", "array", "map"])
    s.add_argument("--out")
    s.set_defaults(fn=cmd_scrape)

    s = sub.add_parser("qc", help="run QC checks on a page (and optionally its descendants)")
    s.add_argument("page")
    s.add_argument("--checker", help="force a checker on the first table (default: use the macros on the page)")
    s.add_argument("--param", action="append", help="checker parameter, e.g. Domain=AE (repeatable)")
    s.add_argument("--tree-walk", action="store_true", help="also check every descendant page")
    s.add_argument("--json", action="store_true")
    s.add_argument("--strict", action="store_true", help="exit 1 when any check fails")
    s.add_argument("--post-comment", action="store_true", help="post findings as a page comment")
    s.add_argument("--report-dir", default="qc-reports", help="folder for the .json and .md report files")
    s.add_argument("--no-report", action="store_true", help="print only; do not write report files")
    s.set_defaults(fn=cmd_qc)

    s = sub.add_parser("qc-file", help="run a QC check on a local storage-format/HTML file")
    s.add_argument("checker")
    s.add_argument("file")
    s.add_argument("--param", action="append")
    s.add_argument("--json", action="store_true")
    s.add_argument("--strict", action="store_true")
    s.set_defaults(fn=cmd_qc_file)

    s = sub.add_parser("report", help="tree reports: specheads | doc-check | excerpts")
    s.add_argument("kind", choices=["specheads", "doc-check", "excerpts"])
    s.add_argument("root")
    s.add_argument("--name")
    s.add_argument("--html", action="store_true", help="storage-format output instead of text")
    s.add_argument("--output", default="Simple", choices=["Simple", "Markup", "Unified"])
    s.add_argument("--mark", action="store_true", help="highlight NBSP/non-ASCII (specheads)")
    s.add_argument("--outline", action="store_true")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_report)

    s = sub.add_parser("inventory", help="which repo macros are used on which pages")
    s.add_argument("root")
    s.add_argument("--all", action="store_true", help="list every macro, flagging ones wiki_tools doesn't handle")
    s.set_defaults(fn=cmd_inventory)

    s = sub.add_parser("bake", help="replace macro instances with static output")
    s.add_argument("page")
    s.add_argument("--tree-walk", action="store_true")
    s.add_argument("--only", help="comma-separated macro names to bake")
    s.add_argument("--reports", default="snapshot", choices=["snapshot", "remove"])
    s.add_argument("--out-dir", help="write before/after storage XML here for review")
    s.add_argument("--write", action="store_true", help="update the pages in Confluence")
    s.set_defaults(fn=cmd_bake)

    s = sub.add_parser("list-checkers")
    s.set_defaults(fn=cmd_list)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
