from wiki_tools.confluence import Page
from wiki_tools.qc import CHECKERS, check_page, run_checker
from wiki_tools.qc.common import has_extra_space, load_data, non_ascii, title_case_offenders

from .conftest import qc_macro, table

IG34 = load_data("shareqc_sdtmig34_ds")["lists"]["columnsGeneric"]


def ig34(rows):
    return table(IG34, rows)


# ---------------------------------------------------------------- primitives

def test_java_whitespace_semantics():
    assert has_extra_space(" AETERM")
    assert not has_extra_space("\xa0")             # NBSP is not Java whitespace
    assert non_ascii("Caf\xe9") == ["\xe9"]
    assert non_ascii("\xa0") is None               # a lone NBSP cell is fine
    assert non_ascii("a\tb") is None               # tabs and newlines are ASCII (fixed)
    assert non_ascii("line one\nline two") is None


def test_title_case():
    exc = r"^(a|an|and|and\/or|as|by|for|from|in|is|if|of|on|or|per|the|to|with|within)$"
    assert title_case_offenders("Start Date of adverse Event", exc) == ["adverse"]
    assert title_case_offenders("of Something", exc) == ["of"]            # first word must be capitalised
    assert title_case_offenders("lowercase First", exc) == ["lowercase"]  # fixed: first word is checked
    assert title_case_offenders("pH Indicator", exc) == []                # deliberate mixed case is allowed
    assert title_case_offenders("Unit of Unit of measure", exc) == ["measure"]  # each word judged in place


def test_all_checkers_registered():
    assert len(CHECKERS) == 21   # 19 macros + 2 installed-name aliases


# ------------------------------------------------------------------ IG family

def test_sdtmig34_findings():
    body = ig34([
        ["STUDYID", "Study Identifier", "Char", "", "Identifier", "Unique identifier for a study.", "Req"],
        ["AETERM", "Reported term for the Adverse Event", "Char", "", "Topic", "Verbatim.", "Req"],
        ["AESTDTC", "Start Date/Time of Adverse Event", "Num", "ISO 8601 datetime or interval", "Timing", "Start.", "Exp"],
        ["AEDECOD", "Dictionary-Derived Term", "Char", "MedDRA", "Synonym Qualifier", "Text.", "Req"],
        ["AEBADCL", "Bad", "Char", "(NOTACODELIST)", "Record Qualifier", "Bad.", "Optional"],
        ["AEFOO", "Foo", "Char", "Something odd", "Wrong Role", "No period", "Perm"],
        ["AETERM", "Reported Term", "Char", "", "Topic", "Dup.", "Req"],
    ])
    r = run_checker("shareqc_sdtmig34_ds", body, Domain="AE", Class="Events")
    f = "\n".join(r.findings)
    assert "variable label Reported term for the Adverse Event is not in title case; offending words list: [term]" in f
    assert "For variable AESTDTC, it is not a numeric variable in SDTM" in f
    assert "codelist NOTACODELIST is not a recognized SDTM CT short name" in f
    assert "For variable AEBADCL, Optional is not a valid core value" in f
    assert "For variable AEFOO, Something odd is not a recognized content for Controlled Terms, Codelist or Format1" in f
    assert "For variable AEFOO, Wrong Role is not a valid role value" in f
    assert "For variable AEFOO, CDISC Notes does not have an ending period" in f
    assert "Content: Variable AETERM appears more than once" in f
    assert any(x.endswith("is out of order") for x in r.findings)
    assert not r.ok


def test_structure_mismatch_suspends_content_checks():
    bad = table(["Variable Name", "Label"], [["X", "y"]])
    r = run_checker("shareqc_sdtmig34_ds", bad, Domain="AE", Class="Events")
    assert r.findings[0] == "Structure: Detected 2 table columns, expected 7"
    assert r.findings[-1].startswith("Notice: <strong>Checks for table content are suspended")


def test_sendig_only_variable_rejected_in_sdtmig():
    body = ig34([["AENOMDY", "Nominal Study Day", "Num", "", "Timing", "Day.", "Perm"]])
    r = run_checker("shareqc_sdtmig34_ds", body, Domain="AE", Class="Events")
    assert any("SENDIG-only variable must not be used in SDTMIG" in x for x in r.findings)


def test_ssig40_uses_ig_parameter_and_hash_column():
    cols = load_data("clibqc_ssig40")["lists"]["columnsGeneric"]
    row = ["1", "AETERM", "Reported Term", "Char", "(NOTACL)", "", "", "Topic", "", "C1", "Def.", "Note.", "", "Req"]
    r_sdtm = run_checker("clibqc_ssig40", table(cols, [row]), Domain="AE", Class="Events", Ig="SDTM")
    assert any("is not a recognized SDTM CT short name" in x for x in r_sdtm.findings)
    r_send = run_checker("clibqc_ssig40", table(cols, [row]), Domain="AE", Class="Events", Ig="SEND")
    assert any("is not a recognized SEND CT short name" in x for x in r_send.findings)


def test_wiki_macro_in_cell_is_ignored_but_reported():
    jira = ('<ac:structured-macro ac:name="jira"><ac:parameter ac:name="key">SDTM-1</ac:parameter>'
            "</ac:structured-macro>")
    body = ig34([["STUDYID", f"Study Identifier {jira}", "Char", "", "Identifier", "Study.", "Req"]])
    r = run_checker("shareqc_sdtmig34_ds", body, Domain="AE", Class="Events")
    assert r.ok and r.has_wiki_macro
    r33 = run_checker("shareqc_sdtmig33_ds", table(load_data("shareqc_sdtmig33_ds")["lists"]["columnsGeneric"],
                      [["STUDYID", f"Study Identifier {jira}", "Char", "", "Identifier", "Study.", "Req"]]),
                      Domain="AE", Class="Events")
    assert r33.findings[0].startswith("Reminder: Remove Confluence WIKI macros")


# ---------------------------------------------------------------- model family

def test_sdtm30_model_checks():
    cols = load_data("clibqc_sdtm30")["lists"]["columnsGeneric"]
    rows = [["1", "--TERM", "Reported Term", "Char", "", "Topic", "", "", "", "", "Verbatim.", ""],
            ["2", "--seq", "Sequence Number", "Char", "", "Identifier", "", "", "", "", "no period", ""],
            ["3", "--STDTC", "Start Date", "Char", "ISO 8601", "Timing", "", "", "", "", "Start.", ""]]
    r = run_checker("clibqc_sdtm30", table(cols, rows), Purpose="Events")
    f = "\n".join(r.findings)
    assert "Variable Name --seq is not in all capital letters" in f
    assert "For variable --seq, Notes does not have an ending period" in f
    assert "For variable --STDTC, ISO 8601 is not a recognized content for Format" in f


def test_sdtm17_column_set_depends_on_purpose():
    cols = load_data("shareqc_sdtm17_ds")["lists"]["columnsFormatRole"]
    rows = [["1", "DOMAIN", "Domain Abbreviation", "Char", "", "Identifier", "Two-character code."]]
    assert run_checker("shareqc_sdtm17_ds", table(cols, rows), Purpose="DM").ok
    r = run_checker("shareqc_sdtm17_ds", table(cols, rows), Purpose="Events")
    assert r.findings[0].startswith("Structure: Detected 7 table columns, expected 6")


# ------------------------------------------------------------- ADaM / CDASH

def test_adam_checks():
    cols = load_data("shareqc_adamig12_ds")["lists"]["columnsGeneric"]
    r = run_checker("shareqc_adamig12_ds", table(cols, [["adsl1", "Subject Level", "Char", "", "Must", "Notes"]]))
    f = "\n".join(r.findings)
    assert "Variable Name adsl1 is not a valid variable name" in f
    assert "Must is not a valid core value" in f
    assert "CDISC Notes does not have an ending period" in f


def test_cdashig_target_and_codelist():
    cols = load_data("shareqc_cdashig_ds")["lists"]["columnsGenericHtml"]
    row = ["Events", "AE", "Collected", "N/A", "1", "AETERM", "Reported Term", "The term.", "What?", "Term",
           "Char", "HR", "Record it.", "AE.AETERM; ZZ.NOPE", "Maps directly to the SDTM variable.", "AESEV",
           "N/A", "None."]
    r = run_checker("shareqc_cdashig_ds", table(cols, [row]))
    f = "\n".join(r.findings)
    assert "ZZ in SDTMIG Target is not a recognized SDTMIG domain abbreviation" in f
    assert "NOPE is not a recognized SDTM variable in SDTMIG Target" in f
    assert "AESEV is not a recognized content for Controlled Terminology Codelist Name; perhaps it is missing proper parentheses" in f


def test_cdash_model_order_numbers_and_title_case_reset():
    cols = load_data("shareqc_cdashmodel_ds")["lists"]["columnsGenericHtml"]
    def row(n, var, label):
        return ["Events", "AE", str(n), var, label, "Definition.", "What was it?", "Term", "Char", "AETERM",
                "Maps directly to the SDTM variable.", "N/A", "Note."]
    r = run_checker("shareqc_cdashmodel_ds", table(cols, [row(1, "AETERM", "Reported term"),
                                                           row(3, "AETERM2", "Other Term")]), Purpose="Events")
    f = "\n".join(r.findings)
    assert "3 is not the sequential number expected in Order Number; expecting 2, seen 3" in f
    # FIX: offending words no longer leak from row 1 into row 2
    assert sum("offending words list: [term]" in x for x in r.findings) == 1


def test_dataset_metadata_text():
    ok = "ae.xpt, Adverse Events — Events, Version 3.3. One record per adverse event per subject, Tabulation."
    assert run_checker("shareqc_sdtmig33_dsmt", f"<p>{ok}</p>").ok
    r = run_checker("shareqc_sdtmig33_dsmt", "<p>Adverse events, version three</p>")
    assert "Unable to detect domain dataset name, was scanning for text followed by .xpt" in r.findings


# ------------------------------------------------------------- page-level

def test_check_page_reads_params_from_macro_instances():
    body = qc_macro("shareqc_sdtmig34_ds", {"Domain": "AE", "Class": "Events"},
                    ig34([["AETERM", "Reported Term", "Char", "", "Topic", "Verbatim.", "Req"]]))
    results = check_page(Page("9", "AE", "SDTMIG", body))
    assert len(results) == 1 and results[0].ok
    assert results[0].params["Domain"] == "AE"


def test_result_storage_rendering():
    r = run_checker("shareqc_sdtmig34_ds", ig34([["AETERM", "Reported term", "Char", "", "Topic", "y.", "Req"]]),
                    Domain="AE", Class="Events")
    html = r.to_storage("<table/>")
    assert 'ac:name="warning"' in html and "Metadata Checks Findings" in html


# ---------------------------------------------------------------- quirks fixed for the load

def test_sdtm20_qualifier_ccode_and_definition_checks():
    cols = load_data("shareqc_sdtm20_ds")["lists"]["columnsGeneric"]
    rows = [["1", "--TERM", "Reported Term", "Char", "", "Topic", "", "", "C12345", "A term.", "Note.", ""],
            ["2", "--MODIFY", "Modified Term", "Char", "", "Synonym Qualifier", "", "", "12345", "No period", "Note.", ""]]
    f = "\n".join(run_checker("shareqc_sdtm20_ds", table(cols, rows), Purpose="Events").findings)
    assert "For variable --MODIFY, at least one qualifying variable is needed for role Synonym Qualifier" in f
    assert "For variable --MODIFY, Variable C-code is not in proper NCI EVS concept code format" in f
    assert "For variable --MODIFY, Definition does not have an ending period" in f
    assert "--TERM" not in f


def test_sdtm30_root_ccode_and_definition_checks():
    cols = load_data("clibqc_sdtm30")["lists"]["columnsGeneric"]
    rows = [["1", "--TERM", "Reported Term", "Char", "", "Topic", "", "", "CX1", "No period", "Verbatim.", ""]]
    f = "\n".join(run_checker("clibqc_sdtm30", table(cols, rows), Purpose="Events").findings)
    assert "Root Variable C-code is not in proper NCI EVS concept code format" in f
    assert "Root Variable Definition does not have an ending period" in f


def test_ssig40_checks_notes_for_period():
    cols = load_data("clibqc_ssig40")["lists"]["columnsGeneric"]
    row = ["1", "STUDYID", "Study Identifier", "Char", "", "", "", "Identifier", "", "C1", "Def.", "no period", "", "Req"]
    f = "\n".join(run_checker("clibqc_ssig40", table(cols, [row]), Domain="AE", Class="Events", Ig="SDTM").findings)
    assert "Notes does not have an ending period" in f


def test_empty_role_reported_once():
    r = run_checker("shareqc_sdtmig34_ds", ig34([["STUDYID", "Study Identifier", "Char", "", "", "Study.", "Req"]]),
                    Domain="AE", Class="Events")
    roles = [x for x in r.findings if "Role" in x or "role" in x]
    assert roles == ["Content: For variable STUDYID, a value is missing in Role"]


def test_cdash_model_slash_anywhere_in_cell():
    cols = load_data("shareqc_cdashmodel_ds")["lists"]["columnsGenericHtml"]
    row = ["Events", "AE", "1", "AETERM", "Reported Term", "Definition.", "What was it?", "Term", "Char", "AETERM",
           "Maps directly / to the SDTM variable.", "N/A", "Note."]
    f = "\n".join(run_checker("shareqc_cdashmodel_ds", table(cols, [row]), Purpose="Events").findings)
    assert "whitespace is detected before or after a forward slash character" in f


def test_finding_text_typos_fixed():
    r = run_checker("shareqc_sdtmig34_ds", ig34([["AEX", "Thing", "Char", "", "Bad Role", "Note.", "Req"]]),
                    Domain="AE", Class="Events")
    text = "\n".join(r.findings)
    for typo in ("is a not a", "csodelist", "confirm to", "varaible", "goverannce"):
        assert typo not in text


def test_old_style_jira_macro_is_dropped_but_stray_text_kept():
    jira = ('<ac:macro ac:name="jira"><ac:parameter ac:name="showSummary">false</ac:parameter>'
            '<ac:parameter ac:name="server">Issue Tracker (JIRA)</ac:parameter>'
            '<ac:parameter ac:name="key">SDTM-1407</ac:parameter>&quot;</ac:macro>')
    cols = load_data("clibqc_sdtm30")["lists"]["columnsGeneric"]
    rows = [["1", "--CONC", f"Agent Concentration{jira}", "Num", "", "Qualifier", "", "", "C1234", "Amount.", "Note.", ""]]
    r = run_checker("clibqc_sdtm30", table(cols, rows), Purpose="Findings")
    text = "\n".join(r.findings)
    assert "Issue Tracker" not in text and "SDTM-1407" not in text
    assert r.has_wiki_macro


def test_suppressed_macro_is_marked():
    body = qc_macro("shareqc_sdtmig34_ds", {"Domain": "AE", "Class": "Events", "Suppress": "true"},
                    ig34([["AETERM", "reported term", "Char", "", "Topic", "Verbatim.", "Req"]]))
    [r] = check_page(Page("1", "AE", "X", body))
    assert r.findings and r.suppressed


def test_installed_macro_name_is_recognised_with_its_settings():
    cols = load_data("clibqc_sdtm30")["lists"]["columnsGeneric"]
    rows = [["1", "DOMAIN", "Domain Abbreviation", "Char", "", "Identifier", "", "Domain", "C49558",
             "An abbreviation.", "<p>May not be null.</p><p>Allowed value: CO</p>", ""]]
    body = qc_macro("clibqc_sdtm30_ds", {"Purpose": "CO", "Suppress": "true"}, table(cols, rows))
    [r] = check_page(Page("1", "Comments (CO)", "X", body))
    assert r.checker == "clibqc_sdtm30" and r.params["Purpose"] == "CO" and r.suppressed
    assert any("Notes does not have an ending period" in f for f in r.findings)
