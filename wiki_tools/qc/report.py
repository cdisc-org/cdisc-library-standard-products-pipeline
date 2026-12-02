"""Write QC results to files so each run is kept, not just printed.

Every ``qc`` run writes two files to the report folder:

* ``qc-<root page id>-<UTC timestamp>.json``: everything, for scripts and for
  comparing runs.
* ``qc-<root page id>-<UTC timestamp>.md``: the same findings for people to read.
  It renders on GitHub, and it is also appended to the GitHub Actions job summary
  when the command runs inside Actions.

Each result records the page version that was checked, so a finding can be tied
to a specific save of the page.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import pathlib
import re

from ..confluence import Page
from .common import QCResult


def _page_url(src, page: Page) -> str | None:
    base = getattr(src, "base", "") or ""
    if not base:
        return None
    return f"{base}/pages/viewpage.action?pageId={page.id}"


def _plain(finding: str) -> str:
    return re.sub(r"<[^>]+>", "", finding)


def build_report(src, root: Page, results: list[tuple[Page, QCResult]], now: _dt.datetime | None = None) -> dict:
    now = now or _dt.datetime.now(_dt.timezone.utc)
    entries = []
    for page, r in results:
        d = r.to_dict()
        d.update({
            "page_id": page.id,
            "page": page.title,
            "space": page.space_key,
            "page_version": page.version,
            "page_url": _page_url(src, page),
            "findings": [_plain(f) for f in r.findings],
        })
        entries.append(d)
    # Findings on a page whose QC macro has Suppress Output = true are listed, but the
    # author chose to hide them, so they don't count as failures.
    failed = sum(1 for e in entries if not e["ok"] and not e["suppressed"])
    suppressed = sum(1 for e in entries if not e["ok"] and e["suppressed"])
    return {
        "run_at": now.isoformat(timespec="seconds"),
        "root": {"id": root.id, "title": root.title, "space": root.space_key, "url": _page_url(src, root)},
        "summary": {
            "checks": len(entries),
            "passed": len(entries) - failed - suppressed,
            "failed": failed,
            "suppressed": suppressed,
            "findings": sum(len(e["findings"]) for e in entries if not e["suppressed"]),
        },
        "results": entries,
    }


def to_markdown(report: dict) -> str:
    root, s = report["root"], report["summary"]
    title = f"[{root['title']}]({root['url']})" if root.get("url") else root["title"]
    lines = [
        f"# QC report: {title}",
        "",
        f"Run at {report['run_at']} (UTC). "
        f"{s['checks']} checks: {s['passed']} passed, {s['failed']} failed, "
        f"{s['suppressed']} suppressed, {s['findings']} findings.",
        "",
    ]
    if not report["results"]:
        lines.append("No QC checks found on these pages.")
    failed = [e for e in report["results"] if not e["ok"] and not e["suppressed"]]
    suppressed = [e for e in report["results"] if not e["ok"] and e["suppressed"]]
    passed = [e for e in report["results"] if e["ok"]]

    def page_section(e, level="##"):
        name = f"[{e['page']}]({e['page_url']})" if e.get("page_url") else e["page"]
        out = [f"{level} {name}", "", f"Checker `{e['checker']}`, page version {e['page_version']}: "
               f"{len(e['findings'])} finding(s)", ""]
        out += [f"- {f}" for f in e["findings"]]
        out.append("")
        return out

    for e in failed:
        lines += page_section(e)
    if suppressed:
        lines += ["## Suppressed", "",
                  "These pages' QC macros have Suppress Output set, so the author chose to hide the findings. "
                  "They don't count as failures.", ""]
        for e in suppressed:
            lines += page_section(e, "###")
    if passed:
        lines += ["## Passed", ""]
        for e in passed:
            note = " (remove JIRA/Status macros before publication)" if e["has_wiki_macro"] else ""
            lines.append(f"- {e['page']} (`{e['checker']}`, version {e['page_version']}){note}")
        lines.append("")
    return "\n".join(lines)


def write_report(report: dict, out_dir: str | os.PathLike) -> tuple[pathlib.Path, pathlib.Path]:
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = report["run_at"].replace(":", "").replace("-", "").replace("+0000", "Z")
    stem = f"qc-{report['root']['id']}-{stamp}"
    json_path, md_path = out / f"{stem}.json", out / f"{stem}.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md = to_markdown(report)
    md_path.write_text(md, encoding="utf-8")
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as fh:
            fh.write(md + "\n")
    return json_path, md_path
