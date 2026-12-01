from wiki_tools.confluence import InMemoryConfluence, Page
from wiki_tools.scraper import SpecScraper


def test_library_mode_page_diving_and_table_walking(ig_tree):
    root = ig_tree.get_page("1")
    res = SpecScraper(ig_tree).scrape(root, "Library")

    # the two-table page is rejected exactly like the macro did
    assert "Broken page contains multiple tables." in res.scrape_errors
    assert [p.title for p in res.pages] == ["AE - Adverse Events", "LB - Laboratory Test Results"]

    # dataset pages are recategorised into the "variables" set
    assert res.sets == ["variables"]

    ae = res.tables["11"]
    aeterm = next(r for r in ae if r["Variable Name"] == "AETERM")
    assert aeterm["Dataset Name"] == "AE"
    assert aeterm["Observation Class"] == "Events"
    assert aeterm["Domain Prefix"] == "AE"
    assert aeterm["Variable Name (no prefix)"] == "TERM"
    assert aeterm["Seq. for Order"] == 3
    # <ul> becomes the macro's ascii list with literal "\n" line-break markers
    # (markers touching the cell edge are dropped by the macro's extrabrHtml rule)
    assert aeterm["CDISC Notes"] == "* Verbatim name. \\n * Second point."

    studyid = ae[0]
    assert studyid["Variable Name (no prefix)"] == "STUDYID"   # NOSTRIP list
    assert studyid["Domain Prefix"] == "AE"
    # empty cells are left out of the row map
    assert "Controlled Terms, Codelist or Format" not in studyid

    lb = res.tables["21"]
    assert lb[0]["Observation Class"] == "Findings"
    assert lb[1]["Seq. for Order"] == 2


def test_footnote_stripped_from_heading(ig_tree):
    res = SpecScraper(ig_tree).scrape(ig_tree.get_page("1"), "Library")
    assert res.heading_rows[0][3] == "Controlled Terms, Codelist or Format"


def test_csv_quotes_only_values_with_commas(ig_tree):
    res = SpecScraper(ig_tree).scrape(ig_tree.get_page("1"), "Library")
    csv = res.to_csv().splitlines()
    assert csv[0].startswith('Variable Name,Variable Label,Type,"Controlled Terms, Codelist or Format",Role')
    assert any(line.startswith("AESEV,Severity/Intensity,Char,(AESEV),Record Qualifier") for line in csv)


def test_xml_output_shape(ig_tree):
    xml = SpecScraper(ig_tree).scrape(ig_tree.get_page("1"), "Library").to_xml()
    assert xml.startswith("<output>\n<variables source=\"AE - Adverse Events\" size=\"4\">")
    assert "<variable>" in xml and "<VariableName>AETERM</VariableName>" in xml
    assert "<SeqforOrder>3</SeqforOrder>" in xml


def test_no_destination_is_a_plain_scrape(ig_tree):
    res = SpecScraper(ig_tree).scrape(ig_tree.get_page("1"), destination=None)
    row = res.tables["11"][2]
    assert "Seq. for Order" not in row and "Dataset Name" not in row
    assert res.options == []


def test_bonus_options_and_negation():
    opts = SpecScraper.resolve_options("Library", "Link diving;!Sequencing")
    assert "Link diving" in opts and "Sequencing" not in opts and "Page diving" in opts


def test_rest_client_login_order(monkeypatch):
    import requests
    from wiki_tools.confluence import Confluence
    for k in ("CONFLUENCE_URL", "CONFLUENCE_TOKEN", "CONFLUENCE_USERNAME", "CONFLUENCE_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CONFLUENCE_USERNAME", "sam")
    monkeypatch.setenv("CONFLUENCE_PASSWORD", "pw")
    c = Confluence()
    assert c.base == "https://wiki.cdisc.org"
    assert c.s.auth == ("sam", "pw") and "Authorization" not in c.s.headers
    monkeypatch.setenv("CONFLUENCE_TOKEN", "tok")
    c = Confluence("https://wiki-test.example/")
    assert c.base == "https://wiki-test.example"
    assert c.s.headers["Authorization"] == "Bearer tok" and c.s.auth is None
    s = requests.Session()
    s.auth = ("pipeline", "login")
    monkeypatch.delenv("CONFLUENCE_TOKEN")
    assert Confluence(session=s).s.auth == ("pipeline", "login")


def _model_table(names, role="Identifier"):
    head = ["Variable Name", "Variable Label", "Type", "Role", "Notes"]
    rows = "".join(f"<tr><td>{n}</td><td>Label {n}</td><td>Char</td><td>{role}</td><td>Note.</td></tr>" for n in names)
    return "<table><tbody><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>" + rows + "</tbody></table>"


def test_identifiers_and_timing_pages_are_numbered_separately():
    # SDTM v3.0 layout: Identifiers, with AP Identifiers under it, then Timing, all under the root
    src = InMemoryConfluence()
    src.add(Page("1", "SDTM Tables", "SDTM3DOT0"))
    src.add(Page("2", "Identifiers", "SDTM3DOT0", _model_table(["STUDYID", "DOMAIN", "USUBJID"]), parent_id="1"))
    src.add(Page("3", "AP Identifiers", "SDTM3DOT0", _model_table(["APID", "SREL"]), parent_id="2"))
    src.add(Page("4", "Timing", "SDTM3DOT0", _model_table(["VISITNUM", "VISIT", "--DTC"], "Timing"), parent_id="1"))
    res = SpecScraper(src, "").scrape(src.get_page("1"), "Library")
    seq = {pid: [(r["Variable Name"], r["Seq. for Order"]) for r in res.tables[pid]] for pid in ("2", "3", "4")}
    assert seq["2"] == [("STUDYID", 1), ("DOMAIN", 2), ("USUBJID", 3)]
    assert seq["3"] == [("APID", 1), ("SREL", 2)]
    assert seq["4"] == [("VISITNUM", 1), ("VISIT", 2), ("--DTC", 3)]      # not 4, 5, 6
    assert res.tables["4"][0]["Observation Class"] == res.tables["2"][0]["Observation Class"]


def test_class_numbering_still_continues_across_pages_of_one_class():
    src = InMemoryConfluence()
    src.add(Page("1", "SDTM Tables", "SDTM3DOT0"))
    src.add(Page("2", "Findings Observation Class", "SDTM3DOT0", parent_id="1"))
    src.add(Page("3", "Findings Variables", "SDTM3DOT0", _model_table(["--TESTCD", "--TEST"], "Topic"), parent_id="2"))
    src.add(Page("4", "Findings Results", "SDTM3DOT0", _model_table(["--ORRES", "--STRESC"], "Result Qualifier"), parent_id="2"))
    res = SpecScraper(src, "").scrape(src.get_page("1"), "Library")
    assert {r["Observation Class"] for p in ("3", "4") for r in res.tables[p]} == {"Findings-Findings"}
    assert [r["Seq. for Order"] for p in ("3", "4") for r in res.tables[p]] == [1, 2, 3, 4]
