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
