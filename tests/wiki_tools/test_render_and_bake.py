import json

from wiki_tools import cli
from wiki_tools.bake import bake_page, inventory
from wiki_tools.confluence import InMemoryConfluence, Page
from wiki_tools.render import crf, crfmaker, dataset, simple
from wiki_tools.reports import tree

from .conftest import qc_macro, table


def m(name, params=None, body=None):
    p = "".join(f'<ac:parameter ac:name="{k}">{v}</ac:parameter>' for k, v in (params or {}).items())
    b = f"<ac:rich-text-body>{body}</ac:rich-text-body>" if body is not None else ""
    return f'<ac:structured-macro ac:name="{name}" ac:schema-version="1">{p}{b}</ac:structured-macro>'


# ------------------------------------------------------------------ simple

def test_simple_macros():
    assert simple.tooltip("x", tip="hello") .endswith('title="hello">x</a>')
    assert simple.silent_table("<table><tr/></table><table></table>") == '<table class="silent"><tr/></table><table></table>'
    assert simple.crfanno(Context="Collection only") == '<span class="variable no-cdash">Not collected</span>'
    assert 'class="example"' in simple.example("<p>b</p>", title="T")
    assert "counter-reset:s1" in simple.sidebar_outline(topID="123")


def test_xformtableizer_comment_markup():
    out = simple.xformtableizer("<!--tr--><div class=\"crf field\"><!--td--><div>x</div><!--/td--></div><!--/tr-->")
    assert out == '<table class="acrf"><tbody><tr class="crf field"><td>x</td></tr></tbody></table>'


# --------------------------------------------------------------------- CRF

def test_crffield_valueset_with_presp_mismatch():
    out = crf.crffield(ID="SEX", Prompt="Sex", Format="Valueset", ColVar="SEX", SubVar="SEX",
                       PermVals="M;F", Presp="X")
    assert "does not match any of the permissible values" in out
    assert '<span class="variable cdash-sdtm">SEX</span>' in out


def test_xformrenderer_boolean_and_type_mismatch():
    out = crfmaker.xformrenderer(QText="Any adverse events?", ColVar="AEYN", SubVar="", Type="yn")
    assert 'type="radio"' in out and "Yes" in out and "No" in out
    bad = crfmaker.xformrenderer(QText="Start date", ColVar="AESTDAT", Type="integer")
    assert "but AESTDAT is a date variable" in bad


def test_xformpusher_orders_rows_and_renders_fields():
    t = table(["Order", "Question Text", "CDASHIG Variable", "SDTMIG Target", "Permissible Values"],
              [["2", "Severity", "AESEV", "AESEV", "MILD;MODERATE;SEVERE"],
               ["1", "What was the adverse event?", "AETERM", "AETERM", "&nbsp;"]])
    out = crfmaker.xformpusher(t)
    assert out.index("adverse event?") < out.index("Severity")
    assert '<table class="acrf">' in out and "View CRF Metadata" in out
    assert 'value="MODERATE"' in out


# ----------------------------------------------------------------- datasets

def dm_dataset():
    return table(["Row", "STUDYID", "DOMAIN", "USUBJID", "", "RACEOTH"],
                 [["1", "ABC", "DM", "ABC-001", "", "x"], ["2", "ABC", "DM", "ABC-002", "", "y"]])


def test_dataset2_notes_and_nsvs():
    out = dataset.dataset2(dm_dataset())
    assert "<!-- Domain: DM ! -->" in out
    assert "<!-- Variables used: STUDYID, DOMAIN, USUBJID ! -->" in out
    assert "<!-- NSVs used: RACEOTH ! -->" in out
    assert '<p class="table-title"><em>dm.xpt</em></p>' in out
    assert 'class="nsv-spacer"' in out


def test_dataset2_flags_duplicates_and_multiple_domains():
    t = table(["Row", "DOMAIN", "X", "X"], [["1", "AE", "a", "b"], ["2", "CM", "c", "d"]])
    out = dataset.dataset2(t)
    assert "multiple domains (AE, CM)" in out and "duplicate variable (X)" in out


def test_rowcaps():
    ok = dataset.rowcaps(table(["Row 1:", "Row 2:"], [["Row 2:", "shows a second record."]], th=False))
    assert "Please capitalize the first letter" in ok
    assert '<div class="rowcaps">' in ok


def test_definexmltable_title_and_notes():
    t = table(["Variable", "Label", "Type"], [["RACEOTH", "Race, Other", "text"]])
    out = dataset.definexmltable(t, Dataset="DM", Custom="true", Level="Variable")
    assert '<p class="table-title"><strong>DM NSV Metadata [RACEOTH]</strong></p>' in out
    assert "<!-- NSVs: RACEOTH ! -->" in out and "<!-- Parent Dataset: DM ! -->" in out


def test_bake_dataset_wrap_cross_checks_inner_macros():
    body = m("dataset-wrap", {"Name": "DM"}, m("dataset2", {}, dm_dataset())
                                              + m("nsvmeta", {"Domain": "DM"},
                                                  table(["Variable", "Label", "Type"], [["RACEOTH", "Race, Other", "text"]])))
    src = InMemoryConfluence()
    page = src.add(Page("1", "DM Examples", "SDTMIG", body))
    res = bake_page(src, page)
    assert res.replaced == {"dataset2": 1, "nsvmeta": 1, "dataset-wrap": 1}
    assert "ac:name=\"dataset" not in res.new_body       # no user macros left
    assert 'ac:name="expand"' in res.new_body and "dm.xpt" in res.new_body
    assert "Dataset Wrapper Message" not in res.new_body   # dataset and NSV metadata agree
    # regression: the <!-- Key: value ! --> notes survive extraction of the wrapper body,
    # so the wrapper sees the domain and does not add a second title
    assert "<!-- Domain: DM ! -->" in res.new_body
    assert res.new_body.count("<em>dm.xpt</em>") == 1


def test_bake_preserves_entities_inside_macro_bodies():
    src = InMemoryConfluence()
    page = src.add(Page("1", "P", "X", m("noprint", body="<p>A &amp; B &lt;tag&gt;</p>")))
    assert bake_page(src, page).new_body == '<div class="NoPrint"><p>A &amp; B &lt;tag&gt;</p></div>'


def test_bake_unwraps_qc_and_keeps_surroundings():
    inner = table(["Variable Name"], [["AETERM"]])
    body = "<p>before</p>" + qc_macro("shareqc_sdtmig34_ds", {"Domain": "AE"}, inner) + "<p>after &amp; more</p>"
    src = InMemoryConfluence()
    page = src.add(Page("1", "AE", "SDTMIG", body))
    res = bake_page(src, page)
    assert res.new_body == "<p>before</p>" + inner + "<p>after &amp; more</p>"
    assert inventory(body) == {"shareqc_sdtmig34_ds": 1}


# -------------------------------------------------------------- tree macros

def doc_tree():
    src = InMemoryConfluence()
    src.add(Page("1", "Guide", "PUB"))
    src.add(Page("2", "Introduction", "PUB", '<ac:structured-macro ac:name="excerpt"><ac:rich-text-body>Intro.'
                                               "</ac:rich-text-body></ac:structured-macro>", parent_id="1"))
    src.add(Page("3", "Body", "PUB", m("pagenav"), parent_id="1"))
    src.add(Page("4", "Detail", "PUB", "<p>x</p>", parent_id="3"))
    src.add(Page("5", "Appendices", "PUB", "", parent_id="1"))
    return src


def test_pagenav_prev_next():
    src = doc_tree()
    out = tree.pagenav(src, src.get_page("3"))
    assert "&laquo; Introduction" in out and "Detail &raquo;" in out


def test_childcontent_and_excerpts():
    src = doc_tree()
    cc = tree.childcontent(src, src.get_page("1"), TOC=True)
    assert cc.index("Introduction") < cc.index("Detail") and '<h2 class="childTitle">Detail' in cc
    assert 'class="CCtoc"' in cc
    ex = tree.excerpt_summary(src, src.get_page("1"), outline=True)
    assert "Section 1, " in ex and 'excerpt-include' in ex


def test_specheads_groups_identical_headers(ig_tree):
    r = tree.qc_specheads(ig_tree, ig_tree.get_page("1"))
    assert len(r.structures) == 1
    assert "Only the first table from each child page has been reported." in r.notes


def test_detail_display_cover():
    src = InMemoryConfluence()
    meta = table(["Title", "Version", "Status", "Date", "Team"],
                 [["SDTM Implementation Guide", "4.0", "Draft", "2026-11-18", "SDTM Team"]])
    src.add(Page("1", "Meta", "PUB", meta))
    cur = src.add(Page("2", "Cover", "PUB", ""))
    out = tree.detail_display(src, cur, src.get_page("1"))
    assert "Version 4.0 (Draft)" in out and "&copy; 2026" in out and "Prepared by the" in out


# --------------------------------------------------------------------- CLI

def _export(src, tmp_path):
    p = tmp_path / "tree.json"
    p.write_text(json.dumps([{"id": x.id, "title": x.title, "space_key": x.space_key, "parent_id": x.parent_id,
                              "body": x.body} for x in src.pages.values()]))
    return str(p)


def test_cli_scrape_and_qc_offline(ig_tree, tmp_path, capsys):
    tree_json = _export(ig_tree, tmp_path)
    out = tmp_path / "out.csv"
    cli.main(["--tree", tree_json, "scrape", "1", "--out", str(out)])
    assert out.read_text().startswith("Variable Name,Variable Label")
    try:
        cli.main(["--tree", tree_json, "qc", "11", "--checker", "shareqc_sdtmig34_ds",
                  "--param", "Domain=AE", "--param", "Class=Events",
                  "--report-dir", str(tmp_path / "qc-reports")])
    except SystemExit:
        pass
    assert "SDTMIG v3.4 Metadata Check" in capsys.readouterr().out
    # the run is also kept as files
    md = list((tmp_path / "qc-reports").glob("qc-11-*.md"))
    js = list((tmp_path / "qc-reports").glob("qc-11-*.json"))
    assert len(md) == 1 and len(js) == 1
    report = json.loads(js[0].read_text())
    assert report["root"]["id"] == "11"
    assert report["summary"]["checks"] == 1
    entry = report["results"][0]
    assert entry["checker"] == "shareqc_sdtmig34_ds" and entry["page_id"] == "11"
    assert all("<" not in f for f in entry["findings"])
    assert md[0].read_text().startswith("# QC report:")


def test_cli_qc_no_report_writes_nothing(ig_tree, tmp_path, monkeypatch):
    tree_json = _export(ig_tree, tmp_path)
    monkeypatch.chdir(tmp_path)
    try:
        cli.main(["--tree", tree_json, "qc", "11", "--checker", "shareqc_sdtmig34_ds",
                  "--param", "Domain=AE", "--param", "Class=Events", "--no-report"])
    except SystemExit:
        pass
    assert not (tmp_path / "qc-reports").exists()


def test_qc_report_goes_to_github_job_summary(ig_tree, tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    tree_json = _export(ig_tree, tmp_path)
    try:
        cli.main(["--tree", tree_json, "qc", "11", "--checker", "shareqc_sdtmig34_ds",
                  "--param", "Domain=AE", "--param", "Class=Events",
                  "--report-dir", str(tmp_path / "r")])
    except SystemExit:
        pass
    assert summary.read_text().startswith("# QC report:")


def test_cli_bake_dry_run(tmp_path, capsys):
    src = InMemoryConfluence()
    src.add(Page("1", "P", "X", m("noprint", body="<p>hi</p>")))
    cli.main(["--tree", _export(src, tmp_path), "bake", "1", "--out-dir", str(tmp_path / "bk")])
    assert (tmp_path / "bk" / "1.after.xml").read_text() == '<div class="NoPrint"><p>hi</p></div>'


def test_bake_unwraps_installed_qc_macro_name():
    inner = "<table><tbody><tr><th>A</th></tr></tbody></table>"
    body = qc_macro("clibqc_sdtm30_ds", {"Purpose": "CO"}, inner)
    assert inventory(body) == {"clibqc_sdtm30_ds": 1}
    res = bake_page(InMemoryConfluence(), Page("1", "P", "X", body))
    assert "clibqc_sdtm30_ds" not in res.new_body and inner in res.new_body


def test_inventory_all_lists_unknown_and_old_style_macros():
    body = (qc_macro("clibqc_sdtm30_ds", {}, "<p>x</p>")
            + '<ac:structured-macro ac:name="info"><ac:rich-text-body><p>i</p></ac:rich-text-body></ac:structured-macro>'
            + '<ac:structured-macro ac:name="mystery_qc_v9"><ac:rich-text-body><p>y</p></ac:rich-text-body></ac:structured-macro>'
            + '<ac:macro ac:name="jira"><ac:parameter ac:name="key">SDTM-1</ac:parameter></ac:macro>')
    assert inventory(body) == {"clibqc_sdtm30_ds": 1}
    assert inventory(body, all_macros=True) == {"clibqc_sdtm30_ds": 1, "info": 1, "mystery_qc_v9": 1, "jira": 1}
