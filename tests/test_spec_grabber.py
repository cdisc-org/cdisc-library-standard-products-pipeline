import csv

import pytest

from product_types.base_product import BaseProduct
from utilities import constants
from utilities.config import Config
from utilities.spec_grabber import (
    SpecGrabberOutput,
    find_spec_grabber_settings,
    run_spec_grabber,
    spec_grabber_targets,
)
from wiki_tools.confluence import InMemoryConfluence, Page
from utilities.wiki_client import WikiClient

SPEC_HEAD = ["Variable Name", "Variable Label", "Type", "Controlled Terms, Codelist or Format<sup>1</sup>",
             "Role", "CDISC Notes", "Core"]
AE_ROWS = [
    ["STUDYID", "Study Identifier", "Char", "", "Identifier", "Unique identifier for a study.", "Req"],
    ["AETERM", "Reported Term for the Adverse Event", "Char", "", "Topic",
     "Verbatim &quot;as reported&quot; term &amp; synonyms.", "Req"],
    ["AESEV", "Severity/Intensity", "Char", "(AESEV)", "Record Qualifier", "Severity.", "Perm"],
]


def table(header, rows):
    h = "".join(f"<th>{c}</th>" for c in header)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tbody><tr>{h}</tr>{body}</tbody></table>"


def spec_macro(page_param, destination="Library"):
    for_param = f'<ac:parameter ac:name="for">{destination}</ac:parameter>' if destination else ""
    return ('<p><ac:structured-macro ac:name="sharext_spec-scraper" ac:schema-version="1">'
            f'{for_param}<ac:parameter ac:name="page">{page_param}</ac:parameter>'
            '<ac:parameter ac:name="out">CSV</ac:parameter></ac:structured-macro></p>')


@pytest.fixture
def wiki():
    src = InMemoryConfluence()
    src.add(Page("1", "SDTM tables", "SDTM3DOT0"))
    src.add(Page("10", "Events", "SDTM3DOT0", parent_id="1"))
    src.add(Page("11", "AE - Adverse Events", "SDTM3DOT0", table(SPEC_HEAD, AE_ROWS), parent_id="10"))
    src.add(Page("12", "Broken page", "SDTM3DOT0",
                 table(SPEC_HEAD, AE_ROWS) + table(SPEC_HEAD, AE_ROWS), parent_id="10"))
    return src


def rows_of(output):
    lines = output.csv.splitlines()
    return list(csv.DictReader(lines[1:], next(csv.reader([lines[0]]))))


def test_reads_settings_from_load_page_macro(wiki):
    link = '<ac:link><ri:page ri:space-key="SDTM3DOT0" ri:content-title="SDTM tables" /></ac:link>'
    wiki.add(Page("500", "SDTM v3.0 load page", "LIBRARY", "<p>ConfiForms here</p>" + spec_macro(link)))
    out = run_spec_grabber(wiki, "https://wiki.cdisc.org", "500")
    rows = rows_of(out)
    assert [r["Variable Name"] for r in rows] == ["STUDYID", "AETERM", "AESEV"]
    # Library mode columns the pipeline relies on
    assert rows[2]["Seq. for Order"] == "3"
    assert rows[2]["Observation Class"] == "Events"
    assert "Broken page contains multiple tables." in out.errors


def test_entities_are_decoded_like_the_old_pre_block(wiki):
    link = '<ac:link><ri:page ri:space-key="SDTM3DOT0" ri:content-title="SDTM tables" /></ac:link>'
    wiki.add(Page("500", "load", "LIBRARY", spec_macro(link)))
    aeterm = next(r for r in rows_of(run_spec_grabber(wiki, "", "500")) if r["Variable Name"] == "AETERM")
    assert aeterm["CDISC Notes"] == 'Verbatim "as reported" term & synonyms.'


def test_page_link_without_space_uses_load_page_space():
    body = spec_macro('<ac:link><ri:page ri:content-title="SDTM tables" /></ac:link>')
    s = find_spec_grabber_settings(body, "SDTM3DOT0")
    assert (s.space, s.title, s.destination) == ("SDTM3DOT0", "SDTM tables", "Library")


def test_plain_text_page_param():
    s = find_spec_grabber_settings(spec_macro("SENDIG:SENDIG domain tables", destination=None), "X")
    assert (s.space, s.title, s.destination) == ("SENDIG", "SENDIG domain tables", None)


def test_falls_back_to_default_target_without_macro(wiki):
    wiki.add(Page("600", "load page without macro", "LIBRARY", "<p>no macro</p>"))
    out = run_spec_grabber(wiki, "", "600", "sdtm", "3-0")
    assert len(rows_of(out)) == 3
    out = run_spec_grabber(wiki, "", None, "sdtm", "3-0")
    assert len(rows_of(out)) == 3


def test_missing_root_page_raises(wiki):
    with pytest.raises(Exception, match="root page not found"):
        run_spec_grabber(wiki, "", None, "sendig", "3-1")


@pytest.mark.parametrize("product_type, version, expected", [
    ("sdtm", "3-0", ("SDTM3DOT0", "SDTM tables")),
    ("sendig", "3-1", ("SENDIG", "SENDIG domain tables")),
    ("adamig", "1-3", ("ADAMIG1DOT3", "ADaMIG tables")),
    ("cdash", "1-3", ("CMIG2DOT3", "The CDASH Model")),
    ("cdashig", "2-3", ("CMIG2DOT3", "CDASHIG Metadata Tables")),
    ("sdtmig", "3-4", ("SDTMIG3DOT4", "SDTMIG tables")),
])
def test_default_targets_unchanged(product_type, version, expected):
    assert spec_grabber_targets(product_type, version) == expected


class _Product(BaseProduct):
    def __init__(self, config):
        self.config = config


def test_scrape_errors_stop_the_run_unless_ignored():
    output = SpecGrabberOutput("Variable Name,Core\nAETERM,Req", ["Broken page contains multiple tables."])
    with pytest.raises(SystemExit):
        _Product(Config({constants.IGNORE_ERRORS: False}))._parse_spec_grabber_output(output)
    rows = list(_Product(Config({constants.IGNORE_ERRORS: True}))._parse_spec_grabber_output(output))
    assert rows == [{"Variable Name": "AETERM", "Core": "Req"}]


def test_empty_output_gives_no_rows():
    assert list(_Product(Config({}))._parse_spec_grabber_output(SpecGrabberOutput("", []))) == []


def test_wiki_client_uses_token():
    confluence = WikiClient("tok").get_confluence()
    assert confluence.base == "https://wiki.cdisc.org"
    assert confluence.s.headers["Authorization"] == "Bearer tok"
    assert confluence.s.auth is None


def test_values_starting_with_a_quote_keep_their_quotes():
    # SDTM v3.0 Examples that lost their opening "..." when the CSV only quoted values with commas
    src = InMemoryConfluence()
    src.add(Page("1", "SDTM tables", "SDTM3DOT0"))
    src.add(Page("10", "Events", "SDTM3DOT0", parent_id="1"))
    head = ["Variable Name", "Variable Label", "Type", "Examples"]
    rows = [
        ["--LOC", "Location of Event", "Char", "&quot;ARM&quot; for skin rash"],
        ["--SPCCND", "Specimen Condition", "Char", "“CLOUDY”"],
        ["--LAT", "Laterality", "Char", "&quot;LEFT&quot;, &quot;RIGHT&quot;"],
    ]
    src.add(Page("11", "Events Variables", "SDTM3DOT0", table(head, rows), parent_id="10"))
    out = run_spec_grabber(src, "", None, "sdtm", "3-0")
    examples = {r["Variable Name"]: r["Examples"]
                for r in _Product(Config({}))._parse_spec_grabber_output(out)}
    assert examples == {
        "--LOC": '"ARM" for skin rash',
        "--SPCCND": '"CLOUDY"',
        "--LAT": '"LEFT", "RIGHT"',
    }
