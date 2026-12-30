import pytest
from product_types.data_tabulation.variable import Variable
from product_types.data_tabulation.sdtm import SDTM
from utilities.config import Config
from unittest.mock import patch
from utilities import constants
from tests.conftest import mock_library_client, mock_wiki_client, mock_sdtm_summary


class _Parent:
    """Stands in for the Class or Dataset object SDTM.get_variables() looks up for a row
    (by "Observation Class" / "Dataset Name") and passes to Variable."""

    def __init__(self, name, kind):
        self.name = name
        self.links = {"self": {"href": f"/mdr/sdtm/5-0/{kind}/{name}", "title": name}}
        self.variables = []

    def add_variable(self, variable):
        self.variables.append(variable)


def parents_for(row):
    parent_class = _Parent(row["Observation Class"], "classes")
    parent_dataset = _Parent(row["Dataset Name"], "datasets") if row.get("Dataset Name") else None
    return {"parent_class": parent_class, "parent_dataset": parent_dataset}

@pytest.fixture()
def mock_variable_data():
    return {
        "Variable Name": "cool_variable",
        "Variable Label": "cool_label",
        "Type": "number",
        "Seq. For Order": 1,
        "CDISC Notes": "This is the best variable",
        "Core": "Perm",
        "Observation Class": "cool_class",
        "Format": "wingdings",
        "Usage Restrictions": "plz do not use this variable",
        "Definition": "the coolest variable",
        "Examples": ":)",
        "Notes": "See cdisc notes",
    }

def test_class_variable_creation(mock_library_client, 
                            mock_wiki_client, 
                            mock_sdtm_summary, 
                            mock_variable_data):
    config = Config({
        constants.CLASSES: "12345"
    })
    version = "5-0"
    product_type = "sdtm"
    sdtm = SDTM(mock_wiki_client, mock_library_client,mock_sdtm_summary,product_type,version, None, config)
    variable = Variable(mock_variable_data, sdtm, **parents_for(mock_variable_data))
    assert variable.name == mock_variable_data.get("Variable Name")
    assert variable.examples == mock_variable_data.get("Examples")
    assert variable.label == mock_variable_data.get("Variable Label")
    assert variable.core == mock_variable_data.get("Core")
    assert variable.usage_restrictions == mock_variable_data.get("Usage Restrictions")
    assert variable.examples == mock_variable_data.get("Examples")
    assert variable.described_value_domain == mock_variable_data.get("Format")
    assert "self" in variable.links
    assert "rootItem" in variable.links
    self_link = variable.links.get("self")
    assert self_link.get("title") == mock_variable_data.get("Variable Label")
    assert self_link.get("href") == f"/mdr/sdtm/5-0/classes/{mock_variable_data.get('Observation Class')}/variables/{mock_variable_data.get('Variable Name')}"
    assert "parentProduct" in variable.links
    assert variable.links.get("parentProduct") == mock_sdtm_summary["_links"]["self"]
    root_link = variable.links.get("rootItem")
    assert root_link.get("title") == f"Version-agnostic anchor resource for SDTM variable {mock_variable_data.get('Observation Class')}.{mock_variable_data.get('Variable Name')}"
    assert root_link.get("href") == f"/mdr/root/sdtm/classes/{mock_variable_data.get('Observation Class')}/variables/{mock_variable_data.get('Variable Name')}"

def test_dataset_variable_creation(mock_library_client, 
                            mock_wiki_client, 
                            mock_sdtm_summary, 
                            mock_variable_data):
    config = Config({
        constants.CLASSES: "12345"
    })
    version = "5-0"
    product_type = "sdtm"
    sdtm = SDTM(mock_wiki_client, mock_library_client,mock_sdtm_summary,product_type,version, None, config)
    mock_variable_data["Dataset Name"] = "DM"
    variable = Variable(mock_variable_data, sdtm, **parents_for(mock_variable_data))
    assert variable.name == mock_variable_data.get("Variable Name")
    assert variable.examples == mock_variable_data.get("Examples")
    assert variable.label == mock_variable_data.get("Variable Label")
    assert variable.core == mock_variable_data.get("Core")
    assert variable.usage_restrictions == mock_variable_data.get("Usage Restrictions")
    assert variable.examples == mock_variable_data.get("Examples")
    assert variable.described_value_domain == mock_variable_data.get("Format")
    assert "self" in variable.links
    assert "rootItem" in variable.links
    self_link = variable.links.get("self")
    assert self_link.get("title") == mock_variable_data.get("Variable Label")
    assert self_link.get("href") == f"/mdr/sdtm/5-0/datasets/{mock_variable_data.get('Dataset Name')}/variables/{mock_variable_data.get('Variable Name')}"
    assert "parentProduct" in variable.links
    assert variable.links.get("parentProduct") == mock_sdtm_summary["_links"]["self"]
    root_link = variable.links.get("rootItem")
    assert root_link.get("title") == f"Version-agnostic anchor resource for SDTM variable {mock_variable_data.get('Dataset Name')}.{mock_variable_data.get('Variable Name')}"
    assert root_link.get("href") == f"/mdr/root/sdtm/datasets/{mock_variable_data.get('Dataset Name')}/variables/{mock_variable_data.get('Variable Name')}"

def test_variable_creation_invalid_link_characters(mock_library_client, 
                            mock_wiki_client, 
                            mock_sdtm_summary, 
                            mock_variable_data):
    config = Config({
        constants.CLASSES: "12345"
    })
    version = "5-0"
    product_type = "sdtm"
    sdtm = SDTM(mock_wiki_client, mock_library_client,mock_sdtm_summary,product_type,version, None, config)
    mock_variable_data["Variable Name"] = "cool variable"
    mock_variable_data["Observation Class"] = "cool class"
    variable = Variable(mock_variable_data, sdtm, **parents_for(mock_variable_data))
    assert variable.name == mock_variable_data.get("Variable Name")
    assert variable.examples == mock_variable_data.get("Examples")
    assert variable.label == mock_variable_data.get("Variable Label")
    assert variable.core == mock_variable_data.get("Core")
    assert variable.usage_restrictions == mock_variable_data.get("Usage Restrictions")
    assert variable.examples == mock_variable_data.get("Examples")
    assert variable.described_value_domain == mock_variable_data.get("Format")
    assert "self" in variable.links
    assert "rootItem" in variable.links
    self_link = variable.links.get("self")
    assert self_link.get("title") == mock_variable_data.get("Variable Label")
    variable_link_name = variable.transformer.format_name_for_link(mock_variable_data.get('Variable Name'))
    class_name = variable.transformer.format_name_for_link(mock_variable_data.get("Observation Class"))
    assert self_link.get("href") == f"/mdr/sdtm/5-0/classes/{class_name}/variables/{variable_link_name}"
    assert "parentProduct" in variable.links
    assert variable.links.get("parentProduct") == mock_sdtm_summary["_links"]["self"]

def test_to_json(mock_library_client, 
                            mock_wiki_client, 
                            mock_sdtm_summary, 
                            mock_variable_data):
    config = Config({
        constants.CLASSES: "12345"
    })
    version = "5-0"
    product_type = "sdtm"
    sdtm = SDTM(mock_wiki_client, mock_library_client,mock_sdtm_summary,product_type,version, None, config)
    variable = Variable(mock_variable_data, sdtm, **parents_for(mock_variable_data))
    json_data = variable.to_json()
    assert "_links" in json_data
    assert json_data.get("name") == variable.name
    assert json_data.get("ordinal") == variable.ordinal
    assert json_data.get("label") == variable.label
    assert json_data.get("description") == variable.description 
    assert json_data.get("notes") == variable.notes
    assert json_data.get("core") == variable.core
    assert json_data.get("definition") == variable.definition
    assert json_data.get("describedValueDomain") == variable.described_value_domain
    assert json_data.get("usageRestrictions") == variable.usage_restrictions


@pytest.fixture()
def mock_sdtmig_4_0_variable_data():
    # SDTMIG/SENDIG v4.0 column layout (clibqc_ssig40)
    return {
        "Variable Name": "AESEV",
        "Variable Label": "Severity/Intensity",
        "Type": "Char",
        "Seq. for Order": 25,
        "Codelist": "(AESEV)",
        "Allowed Controlled Terms": "MILD\nMODERATE; SEVERE or NOT DONE",
        "Format": "",
        "Role": "Qualifier",
        "Variable Group": "Record Qualifier",
        "Root Variable C-code": "C41338",
        "Root Variable Definition": "The severity of the event.",
        "Notes": "The severity or intensity of the event.",
        "Examples": "MILD",
        "Core": "Perm",
        "Observation Class": "Events",
        "Dataset Name": "AE",
    }


def _sdtmig_4_0(mock_wiki_client, mock_library_client, mock_sdtm_summary):
    from product_types.data_tabulation.sdtmig import SDTMIG
    return SDTMIG(mock_wiki_client, mock_library_client, mock_sdtm_summary, "sdtmig", "4-0", None,
                  Config({constants.CLASSES: "393316456"}))


def test_sdtmig_4_0_columns(mock_library_client, mock_wiki_client, mock_sdtm_summary, mock_sdtmig_4_0_variable_data):
    ig = _sdtmig_4_0(mock_wiki_client, mock_library_client, mock_sdtm_summary)
    with patch.object(ig, "_get_codelist_links", return_value=[{"href": "/mdr/root/ct/sdtmct/codelists/C66769"}]):
        variable = Variable(mock_sdtmig_4_0_variable_data, ig, **parents_for(mock_sdtmig_4_0_variable_data))
    data = variable.to_json()
    assert data["codelistSubmissionValues"] == ["AESEV"]
    assert data["_links"]["codelist"] == [{"href": "/mdr/root/ct/sdtmct/codelists/C66769"}]
    assert data["valueList"] == ["MILD", "MODERATE", "SEVERE", "NOT DONE"]
    # "Notes" in a 4.0 IG is published as notes, as in the SDTM 3.0 model
    assert data["notes"] == "The severity or intensity of the event."
    assert "description" not in data
    assert data["rootVariableDefinition"] == "The severity of the event."
    assert data["variableGroup"] == "Record Qualifier"
    assert data["rootVariableCcode"] == "C41338"
    assert data["_links"]["self"]["href"] == "/mdr/sdtmig/4-0/datasets/AE/variables/AESEV"


def test_sdtmig_4_0_format_column(mock_library_client, mock_wiki_client, mock_sdtm_summary, mock_sdtmig_4_0_variable_data):
    row = dict(mock_sdtmig_4_0_variable_data, **{"Variable Name": "AESTDTC", "Codelist": "",
               "Allowed Controlled Terms": "", "Format": "ISO 8601 datetime or interval"})
    ig = _sdtmig_4_0(mock_wiki_client, mock_library_client, mock_sdtm_summary)
    data = Variable(row, ig, **parents_for(row)).to_json()
    assert data["describedValueDomain"] == "ISO 8601 datetime or interval"
    assert "codelistSubmissionValues" not in data and "valueList" not in data


def test_sdtm_model_keeps_notes(mock_library_client, mock_wiki_client, mock_sdtm_summary, mock_variable_data):
    sdtm = SDTM(mock_wiki_client, mock_library_client, mock_sdtm_summary, "sdtm", "3-0", None,
                Config({constants.CLASSES: "12345"}))
    variable = Variable(mock_variable_data, sdtm, **parents_for(mock_variable_data))
    assert variable.notes == "See cdisc notes"
    assert variable.description == "This is the best variable"
