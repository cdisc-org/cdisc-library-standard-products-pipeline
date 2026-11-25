import pytest

from wiki_tools.confluence import InMemoryConfluence, Page
from wiki_tools.qc.common import load_data


def table(header, rows, th=True):
    h = "".join(f"<th>{c}</th>" if th else f"<td>{c}</td>" for c in header)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tbody><tr>{h}</tr>{body}</tbody></table>"


def qc_macro(name, params, inner):
    p = "".join(f'<ac:parameter ac:name="{k}">{v}</ac:parameter>' for k, v in params.items())
    return (f'<ac:structured-macro ac:name="{name}" ac:schema-version="1">{p}'
            f"<ac:rich-text-body>{inner}</ac:rich-text-body></ac:structured-macro>")


IG_HEAD_34 = load_data("shareqc_sdtmig34_ds")["lists"]["columnsGeneric"]
SPEC_HEAD = ["Variable Name", "Variable Label", "Type", "Controlled Terms, Codelist or Format<sup>1</sup>",
             "Role", "CDISC Notes", "Core"]

AE_ROWS = [
    ["STUDYID", "Study Identifier", "Char", "", "Identifier", "Unique identifier for a study.", "Req"],
    ["DOMAIN", "Domain Abbreviation", "Char", "(DOMAIN)", "Identifier", "Two-character abbreviation.", "Req"],
    ["AETERM", "Reported Term for the Adverse Event", "Char", "", "Topic",
     "<ul><li>Verbatim name.</li><li>Second point.</li></ul>", "Req"],
    ["AESEV", "Severity/Intensity", "Char", "(AESEV)", "Record Qualifier", "Severity.", "Perm"],
]
LB_ROWS = [
    ["STUDYID", "Study Identifier", "Char", "", "Identifier", "Unique identifier for a study.", "Req"],
    ["LBTESTCD", "Lab Test or Examination Short Name", "Char", "(LBTESTCD)", "Topic", "Short name.", "Req"],
]


@pytest.fixture
def ig_tree():
    """SDTMIG-style document: root -> class folders -> domain pages with one spec table each."""
    src = InMemoryConfluence()
    src.add(Page("1", "SDTMIG v3.4 Domains", "SDTMIG"))
    src.add(Page("10", "Events", "SDTMIG", parent_id="1"))
    src.add(Page("11", "AE - Adverse Events", "SDTMIG", table(SPEC_HEAD, AE_ROWS), parent_id="10"))
    src.add(Page("20", "Findings", "SDTMIG", parent_id="1"))
    src.add(Page("21", "LB - Laboratory Test Results", "SDTMIG", table(SPEC_HEAD, LB_ROWS), parent_id="20"))
    src.add(Page("22", "Broken page", "SDTMIG", table(SPEC_HEAD, LB_ROWS) + table(SPEC_HEAD, LB_ROWS), parent_id="20"))
    return src
