import json
from types import SimpleNamespace

import pytest

from utilities import constants
from utilities.config import Config
from utilities.load_qc import derive_params, run_load_qc, select_checker
from utilities.spec_grabber import run_spec_grabber
from wiki_tools.confluence import InMemoryConfluence, Page
from wiki_tools.qc.common import load_data

IG34 = load_data("shareqc_sdtmig34_ds")["lists"]["columnsGeneric"]
GOOD = ["STUDYID", "Study Identifier", "Char", "", "Identifier", "Unique identifier for a study.", "Req"]
BAD = ["AETERM", "reported term", "Char", "", "Topic", "Verbatim term", "Req"]


def table(header, rows):
    h = "".join(f"<th>{c}</th>" for c in header)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tbody><tr>{h}</tr>{body}</tbody></table>"


def qc_macro(name, params, inner):
    p = "".join(f'<ac:parameter ac:name="{k}">{v}</ac:parameter>' for k, v in params.items())
    return f'<ac:structured-macro ac:name="{name}">{p}<ac:rich-text-body>{inner}</ac:rich-text-body></ac:structured-macro>'


def sdtmig_tree(ae_body):
    src = InMemoryConfluence()
    src.add(Page("1", "SDTMIG tables", "SDTMIG3DOT4"))
    src.add(Page("10", "Events", "SDTMIG3DOT4", parent_id="1"))
    src.add(Page("11", "AE - Adverse Events", "SDTMIG3DOT4", ae_body, parent_id="10", version=5))
    return src


def product(config, product_type="sdtmig", version="3-4", subtype=None):
    return SimpleNamespace(config=Config(config), product_type=product_type, version=version,
                           product_subtype=subtype, wiki_client=SimpleNamespace())


@pytest.mark.parametrize("product_type, version, subtype, expected", [
    ("sdtm", "2-0", None, "shareqc_sdtm20_ds"),
    ("sdtm", "3-0", None, "clibqc_sdtm30"),
    ("sdtmig", "3-4", None, "shareqc_sdtmig34_ds"),
    ("sdtmig", "4-0", None, "clibqc_ssig40"),
    ("sendig", "4-0", None, "clibqc_ssig40"),
    ("sendig", "3-1-1", None, "shareqc_sendig31x_ds"),
    ("sendig", "dart-1-2", None, "shareqc_sendigdart12_ds"),
    ("sendig-genetox", "1-0", None, "shareqc_sendiggenetox10_ds"),
    ("cdashig", "2-3", None, "shareqc_cdashig_ds"),
    ("cdash", "1-3", None, "shareqc_cdashmodel_ds"),
    ("adamig", "1-2", None, "shareqc_adamig12_ds"),
    ("integrated/tig", "1-0", "sdtm", "shareqc_sdtm4tig10_ds"),
    ("adamig", "1-3", None, None),
    ("sdtmig", "3-2", None, None),
])
def test_default_checker(product_type, version, subtype, expected):
    assert select_checker(product_type, version, subtype, Config({})) == expected


def test_config_chooses_or_disables_checker():
    assert select_checker("adamig", "1-3", None, Config({constants.QC_CHECKER: "shareqc_adamig12_ds"})) == "shareqc_adamig12_ds"
    assert select_checker("sdtmig", "3-4", None, Config({constants.QC_CHECKER: "none"})) is None
    with pytest.raises(ValueError):
        select_checker("sdtmig", "3-4", None, Config({constants.QC_CHECKER: "nope"}))


def test_params_worked_out_from_the_page():
    src = sdtmig_tree(table(IG34, [GOOD]))
    result = run_spec_grabber(src, "", None, "sdtmig", "3-4").result
    page = result.pages[0]
    assert derive_params("shareqc_sdtmig34_ds", page, result, "sdtmig") == {"Domain": "AE", "Class": "Events"}
    assert derive_params("clibqc_ssig40", page, result, "sendig")["Ig"] == "SEND"


def test_clean_page_passes_and_report_is_written(tmp_path):
    src = sdtmig_tree(table(IG34, [GOOD]))
    output = run_spec_grabber(src, "", None, "sdtmig", "3-4")
    report = run_load_qc(product({constants.QC_REPORT_DIR: str(tmp_path)}), output.result)
    assert report["summary"] == {"checks": 1, "passed": 1, "failed": 0, "suppressed": 0, "findings": 0}
    files = sorted(p.suffix for p in tmp_path.iterdir())
    assert files == [".json", ".md"]
    saved = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert saved["results"][0]["page_version"] == 5


def test_findings_do_not_stop_the_load_by_default(tmp_path):
    src = sdtmig_tree(table(IG34, [GOOD, BAD]))
    report = run_load_qc(product({}), run_spec_grabber(src, "", None, "sdtmig", "3-4").result)
    findings = report["results"][0]["findings"]
    assert any("variable label reported term is not in title case" in f for f in findings)
    assert any("CDISC Notes does not have an ending period" in f for f in findings)


def test_strict_stops_the_load_unless_ignoring_errors():
    src = sdtmig_tree(table(IG34, [GOOD, BAD]))
    result = run_spec_grabber(src, "", None, "sdtmig", "3-4").result
    with pytest.raises(SystemExit):
        run_load_qc(product({constants.QC_STRICT: True}), result)
    report = run_load_qc(product({constants.QC_STRICT: True, constants.IGNORE_ERRORS: True}), result)
    assert report["summary"]["failed"] == 1


def test_macro_on_the_page_wins():
    body = qc_macro("shareqc_sdtmig34_ds", {"Domain": "DM", "Class": "Special Purpose"}, table(IG34, [GOOD]))
    src = sdtmig_tree(body)
    report = run_load_qc(product({}), run_spec_grabber(src, "", None, "sdtmig", "3-4").result)
    assert report["results"][0]["params"] == {"Domain": "DM", "Class": "Special Purpose"}


def test_no_checker_skips_qc():
    src = sdtmig_tree(table(IG34, [GOOD]))
    result = run_spec_grabber(src, "", None, "sdtmig", "3-4").result
    assert run_load_qc(product({}, version="3-2"), result) is None


def test_unwritable_report_folder_only_warns(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    src = sdtmig_tree(table(IG34, [GOOD]))
    result = run_spec_grabber(src, "", None, "sdtmig", "3-4").result
    report = run_load_qc(product({constants.QC_REPORT_DIR: str(blocker / "sub")}), result)
    assert report["summary"]["checks"] == 1


def test_suppressed_findings_are_reported_but_not_failures(tmp_path):
    body = qc_macro("shareqc_sdtmig34_ds", {"Domain": "AE", "Class": "Events", "Suppress": "true"},
                    table(IG34, [GOOD, BAD]))
    src = sdtmig_tree(body)
    result = run_spec_grabber(src, "", None, "sdtmig", "3-4").result
    report = run_load_qc(product({constants.QC_STRICT: True, constants.QC_REPORT_DIR: str(tmp_path)}), result)
    assert report["summary"]["failed"] == 0 and report["summary"]["suppressed"] == 1
    assert report["summary"]["findings"] == 0
    md = next(tmp_path.glob("*.md")).read_text()
    assert "## Suppressed" in md and "not in title case" in md
