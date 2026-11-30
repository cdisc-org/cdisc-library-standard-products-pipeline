from types import SimpleNamespace

import pytest

from product_types.base_product import BaseProduct


@pytest.mark.parametrize("cell, expected", [
    ("(NY)", ["NY"]),
    ("(NCOMPLT)(PROTMLST)(OTHEVENT)", ["NCOMPLT", "PROTMLST", "OTHEVENT"]),   # DS.DSDECOD
    ("(PKUNIT) \\n (PKUWG) \\n (PKUWKG)", ["PKUNIT", "PKUWG", "PKUWKG"]),     # PP.PPORRESU
    ("(PROTMLST);(OTHEVENT)", ["PROTMLST", "OTHEVENT"]),
    ("(UNIT) or (PKUNIT)", ["UNIT", "PKUNIT"]),
    ("( NY )", ["NY"]),
    ("NY; ND", ["NY", "ND"]),
    ("NORMABNM", ["NORMABNM"]),
    ("normal or range", ["normal", "range"]),  # the old pattern split this on every "n", "o" and "r"
    ("", []),
    (None, []),
])
def test_parse_codelist_submission_values(cell, expected):
    assert BaseProduct.parse_codelist_submission_values(None, cell) == expected


class _Library:
    def __init__(self, packages):
        self.packages = packages
        self.calls = []

    def get_api_json(self, href):
        self.calls.append(href)
        if href == "/mdr/ct/packages":
            return {"_links": {"packages": [{"href": h, "title": h.rsplit("/", 1)[-1]} for h in self.packages]}}
        return {"codelists": [{"submissionValue": v, "conceptId": c} for v, c in self.packages[href].items()]}


class _Product(BaseProduct):
    def __init__(self, library):
        self.library_client = library
        self.codelist_types = ["sdtmct"]


def test_retired_codelist_is_found_in_an_older_package():
    library = _Library({
        "/mdr/ct/packages/sdtmct-2021-12-17": {"RACE": "C74457", "NY": "C66742"},
        "/mdr/ct/packages/sdtmct-2024-03-29": {"RACE": "C74457", "NY": "C66742"},
        "/mdr/ct/packages/sdtmct-2026-09-25": {"NY": "C66742"},
    })
    product = _Product(library)
    product.codelist_mapping = product._get_codelist_mapping()
    assert product._get_concept_data("NY") == ("sdtmct", "C66742")
    assert "/mdr/ct/packages/sdtmct-2024-03-29" not in library.calls      # latest is enough
    assert product._get_concept_data("RACE") == ("sdtmct", "C74457")
    assert "/mdr/ct/packages/sdtmct-2021-12-17" not in library.calls      # newest older package matched first
    links = product._get_codelist_links(["RACE"])
    assert links[0]["href"] == "/mdr/root/ct/sdtmct/codelists/C74457"


def test_unknown_codelist_loads_each_older_package_once():
    library = _Library({
        "/mdr/ct/packages/sdtmct-2021-12-17": {},
        "/mdr/ct/packages/sdtmct-2024-03-29": {},
        "/mdr/ct/packages/sdtmct-2026-09-25": {},
    })
    product = _Product(library)
    product.codelist_mapping = product._get_codelist_mapping()
    assert product._get_concept_data("NOPE") == (None, None)
    assert product._get_concept_data("NOPE2") == (None, None)
    assert library.calls.count("/mdr/ct/packages/sdtmct-2021-12-17") == 1


def test_no_older_packages_known():
    product = _Product(SimpleNamespace())
    product.codelist_mapping = {"sdtmct": {"NY": "C66742"}}
    assert product._get_concept_data("RACE") == (None, None)
