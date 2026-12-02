"""Per-macro settings for the QC engines, taken from each Velocity file.

The key of :data:`CHECKERS` is the user-macro name as it appears in page
storage (``<ac:structured-macro ac:name="...">``), which is the repo file name
without ``.vm``.
"""
from __future__ import annotations

import re

from .engines import (AdamQC, CdashIGProfile, CdashIGQC, CdashModelQC, DatasetTextQC, IGProfile, IGQC,
                      ModelProfile, ModelQC, _title_exc)

LEGACY_FORMATS = r"(MedDRA|ISO 8601|number-number|ISO 3166-1 Alpha-3)"
ORDER_STD = r"(CO|DM|SM|SE|SV|TA|TM|TE|TI|TS|TV|RELREC|RELSUB|SUPPQUAL|OI)"
MSG_CL_SDTM = ("Content: {lead}, codelist {codelist} is not a recognized SDTM CT short name; "
               "or, does not conform to the convention for specifying codelist")
MSG_CSL_SDTM = MSG_CL_SDTM
MSG_CSL_SEND = MSG_CSL_SDTM.replace("SDTM CT", "SEND CT")
ORDER_PLAIN = "Content: {var} is out of order"
ORDER_SEND = "Content: {var}, or the variable after it, is out of order"
SEND_DISPATCH = ("DM", "CO", "SE", "SV", "SM", "SJ", "TE", "TA", "TV", "TX", "TT", "TP", "TI", "TS", "TD", "TM",
                 "RELREC", "SUPPQUAL", "POOLDEF", "RELSUB", "APRELSUB")
SEND_DIRECT = r"(DM|CO|SE|SV|SM|SJ|TE|TA|TV|TX|TT|TP|TI|TS|TD|TM|RELREC|SUPPQUAL|POOLDEF|RELSUB|APRELSUB)"
SEND_FORMATS = r"(MedDRA|ISO 8601|ISO 3166-1 Alpha-3|ISO 21090 NullFlavor Enumeration|number-number)"

_IG_DEFAULTS = dict(var_col=1, first_data_rownum=1, non_blank=None, combined_ct_format_column=True,
                    report_once=False, type_must_be_char_num=False, wiki_reminder_finding=False,
                    order_domains=ORDER_STD, order_msg=ORDER_PLAIN)


def _ig(**kw) -> IGQC:
    return IGQC(IGProfile(**{**_IG_DEFAULTS, **kw}))


def _model(name, version, legacy, reminder=False, title_exc=None) -> ModelQC:
    v = re.search(r"sdtm(\d)(\d)", name)
    app = f"SDTM v{v.group(1)}.{v.group(2)} Metadata Check for Class and Dataset Specification Table"
    kw = {}
    if title_exc:
        kw["title_exc"] = title_exc
    if legacy:
        kw["format_values"] = LEGACY_FORMATS
    return ModelQC(ModelProfile(name=name, data=name, app_name=app, app_version=version, legacy=legacy,
                                wiki_reminder_finding=reminder, **kw))


def build_checkers() -> dict:
    c = {}
    # ---- SDTM Model
    c["shareqc_sdtm17_ds"] = _model("shareqc_sdtm17_ds", "1.0.1", legacy=True, reminder=True)
    c["shareqc_sdtm18_ds"] = _model("shareqc_sdtm18_ds", "1.0.0", legacy=True)
    c["shareqc_sdtm20_ds"] = _model("shareqc_sdtm20_ds", "1.4.0", legacy=False)
    c["shareqc_sdtm21_ds"] = _model("shareqc_sdtm21_ds", "Beta 1", legacy=False)
    m30 = ModelQC(ModelProfile(name="clibqc_sdtm30", data="clibqc_sdtm30",
                               app_name="SDTM v3.0 Metadata Check for Class and Dataset Specification Table",
                               app_version="Beta 1", legacy=False, wiki_reminder_finding=False,
                               title_exc=_title_exc("|w\\/")))
    c["clibqc_sdtm30"] = m30

    # ---- SDTMIG / SENDIG / TIG
    c["clibqc_ssig40"] = _ig(
        name="clibqc_ssig40", data="clibqc_ssig40",
        app_name="Metadata Check for SDTMIG SENDIG Domain Specification Table", app_version="Beta 1",
        var_col=2, first_data_rownum=2, non_blank=(2, 3, 4, 8, 11, 14), codelist_column="Codelist",
        ct_lists=("sdtmCtShortNames",),
        codelist_msg=("Content: {lead}, codelist {codelist} is not a recognized {ig} CT short name; "
                      "or, does not conform to the convention for specifying codelist"),
        format_values=r"(ISO 21090 NullFlavor|ISO 3166-1 Alpha-3|ISO 8601 datetime or interval|ISO 8601 duration|"
                      r"ISO 8601 duration or interval|LOINC|MedDRA|UNII)",
        combined_ct_format_column=False, ig_only="param",
        dispatch=("CO", "DC", "DM", "SM", "SE", "TA", "TD", "TM", "TE", "TI", "TS", "TV", "RELREC", "RELSUB",
                  "SUPPQUAL", "DI", "OI", "SX", "RELSPEC", "RELREF"),
        direct_domains=r"(CO|DC|DM|SM|SE|TA|TD|TM|TE|TI|TS|TV|RELREC|RELREF|RELSPEC|RELSUB|SUPPQUAL|OI)",
        order_domains=r"(CO|DC|DM|SM|SE|SV|TA|TM|TE|TI|TS|TV|RELREC|RELSUB|SUPPQUAL|SX|OI)",
        report_once=True, type_must_be_char_num=True,
        faq_label="Metadata Check User Macros FAQ")
    c["shareqc_sdtmig33_ds"] = _ig(
        name="shareqc_sdtmig33_ds", data="shareqc_sdtmig33_ds",
        app_name="SDTMIG v3.3 Metadata Check for Domain Specification Table", app_version="1.3.1",
        codelist_column="Controlled Terms, Codelist or Format1", ct_lists=("sdtmCtShortNames",),
        codelist_msg=MSG_CSL_SDTM,
        format_values=r"(MedDRA|ISO 8601|ISO 3166-1 Alpha-3|ISO 21090 NullFlavor enumeration)", ig_only="SDTM",
        dispatch=("CO", "DM", "SM", "SE", "SV", "TA", "TD", "TM", "TE", "TI", "TS", "TV", "RELREC", "RELSUB",
                  "SUPPQUAL", "OI"),
        direct_domains=ORDER_STD, wiki_reminder_finding=True,
        faq_label="SDTMIG v3.3 Metadata Check User Macros FAQ")
    c["shareqc_sdtmig34_ds"] = _ig(
        name="shareqc_sdtmig34_ds", data="shareqc_sdtmig34_ds",
        app_name="SDTMIG v3.4 Metadata Check for Domain Specification Table", app_version="1.4.1",
        codelist_column="Controlled Terms, Codelist or Format1", ct_lists=("sdtmCtShortNames",),
        codelist_msg=MSG_CL_SDTM,
        format_values=r"(MedDRA|ISO 8601 datetime or interval|ISO 8601 duration or interval|ISO 8601 duration|"
                      r"ISO 3166-1 Alpha-3|ISO 21090 NullFlavor|LOINC)", ig_only="SDTM",
        dispatch=("CO", "DM", "SM", "SE", "TA", "TD", "TM", "TE", "TI", "TS", "TV", "RELREC", "RELSUB",
                  "SUPPQUAL", "OI", "RELSPEC"),
        direct_domains=r"(CO|DM|SM|SE|TA|TD|TM|TE|TI|TS|TV|RELREC|RELSPEC|RELSUB|SUPPQUAL|OI)",
        faq_label="SDTMIG v3.3 Metadata Check User Macros FAQ")
    c["shareqc_sdtm4tig10_ds"] = _ig(
        name="shareqc_sdtm4tig10_ds", data="shareqc_sdtm4tig10_ds",
        app_name="TIG v1.0 Metadata Check for SDTM Domain Specification Table", app_version="Beta 3.2",
        codelist_column="Controlled Terms, Codelist, or Format", ct_lists=("sdtmCtShortNames",),
        codelist_msg=MSG_CL_SDTM,
        format_values=r"(CAS|ISO 21090 NullFlavor|ISO 3166-1 Alpha-3|ISO 8601 datetime or interval|ISO 8601 duration|"
                      r"ISO 8601 duration or interval|IUPAC Nomenclature|LOINC|MedDRA|UNII)", ig_only="SDTM",
        dispatch=("CO", "DM", "SM", "SE", "TA", "TD", "TM", "TE", "TI", "TS", "TV", "RELREC", "RELSUB",
                  "SUPPQUAL", "DI", "OI", "RELSPEC", "RELREF", "IN", "IQ", "IT", "PD", "TO", "ES"),
        direct_domains=r"(CO|DM|SM|SE|TA|TD|TM|TE|TI|TS|TV|RELREC|RELREF|RELSPEC|RELSUB|SUPPQUAL|OI)")
    c["shareqc_send4tig10_ds"] = _ig(
        name="shareqc_send4tig10_ds", data="shareqc_send4tig10_ds",
        app_name="TIG v1.0 Metadata Check for SEND Domain Specification Table", app_version="Beta 2.1",
        codelist_column="Controlled Terms, Codelist, or Format", ct_lists=("sendCtShortNames",),
        codelist_msg=MSG_CSL_SEND,
        format_values=r"(MedDRA|ISO 8601 datetime or interval|ISO 8601 duration or interval|ISO 8601 duration|"
                      r"ISO 3166-1 Alpha-3|ISO 21090 NullFlavor|number-number)", ig_only=None,
        dispatch=SEND_DISPATCH + ("SUPPQUAL", "DI", "OI", "RELSPEC", "RELREF"),
        direct_domains=SEND_DIRECT, order_msg=ORDER_SEND)
    c["shareqc_sendig31x_ds"] = _ig(
        name="shareqc_sendig31x_ds", data="shareqc_sendig31x_ds",
        app_name="SENDIG v3.1.x Metadata Check for Domain Specification Table", app_version="Beta 1",
        codelist_column="Controlled Terms, Codelist or Format1", ct_lists=("sendCtShortNames", "sdtmCtShortNames"),
        codelist_msg=MSG_CL_SDTM.replace("SDTM CT", "SDTM or SEND CT"),
        format_values=r"(MedDRA|ISO 8601|ISO 3166-1 Alpha-3|ISO 21090 NullFlavor enumeration)", ig_only="SEND",
        dispatch=("CO", "DM", "SM", "SE", "SV", "TA", "TD", "TM", "TE", "TI", "TS", "TV", "RELREC", "RELSUB",
                  "SUPPQUAL"),
        direct_domains=r"(CO|DM|SM|SE|SV|TA|TM|TE|TI|TS|TV|RELREC|RELSUB|SUPPQUAL)", wiki_reminder_finding=True)
    c["shareqc_sendigar10_ds"] = _ig(
        name="shareqc_sendigar10_ds", data="shareqc_sendigar10_ds",
        app_name="SENDIG-AR v1.0 Metadata Check for Domain Specification Table", app_version="1.0.0",
        codelist_column="Controlled Terms, Codelist or Format1", ct_lists=("sdtmCtShortNames",),
        codelist_msg=MSG_CSL_SDTM, format_values=SEND_FORMATS, ig_only=None,
        dispatch=("CO", "DM", "SM", "SE", "SV", "TA", "TD", "TM", "TE", "TI", "TS", "TV", "RELREC", "RELSUB",
                  "SUPPQUAL", "OI", "AC"),
        direct_domains=r"(CO|DM|SM|SE|SV|TA|TM|TE|TI|TS|TV|RELREC|RELSUB|SUPPQUAL|DI|OI|AC)", order_msg=ORDER_SEND)
    c["shareqc_sendigdart12_ds"] = _ig(
        name="shareqc_sendigdart12_ds", data="shareqc_sendigdart12_ds",
        app_name="SENDIG-DART v1.2 Metadata Check for Domain Specification Table", app_version="1.0.3",
        codelist_column="Controlled Terms, Codelist or Format", ct_lists=("sendCtShortNames",),
        codelist_msg=MSG_CSL_SEND, format_values=SEND_FORMATS, ig_only=None,
        dispatch=SEND_DISPATCH, direct_domains=SEND_DIRECT, order_msg=ORDER_SEND)
    c["shareqc_sendiggenetox10_ds"] = _ig(
        name="shareqc_sendiggenetox10_ds", data="shareqc_sendiggenetox10_ds",
        app_name="SENDIG-GeneTox v1.0 Metadata Check for Domain Specification Table", app_version="1.0.0",
        codelist_column="Controlled Terms, Codelist or Format1", ct_lists=("sendCtShortNames",),
        codelist_msg=MSG_CSL_SEND, format_values=SEND_FORMATS, ig_only=None,
        dispatch=tuple(d for d in SEND_DISPATCH if d not in ("TT", "TP")),
        direct_domains=r"(DM|CO|SE|SV|SM|SJ|TE|TA|TV|TX|TI|TS|TD|TM|RELREC|SUPPQUAL|POOLDEF|RELSUB|APRELSUB)",
        order_msg=ORDER_SEND)

    # ---- ADaM, CDASH, dataset metadata text
    c["shareqc_adamig12_ds"] = AdamQC()
    c["shareqc_cdashig_ds"] = CdashIGQC(CdashIGProfile(
        name="shareqc_cdashig_ds", data="shareqc_cdashig_ds",
        app_name="CDASHIG Metadata Check for Dataset Specification Table", app_version="1.0",
        var_column="CDASHIG Variable", label_column="CDASHIG Variable Label", core_column="CDASHIG Core",
        target_column="SDTMIG Target", target_words=("SDTMIG", "SDTM"), tig=False))
    c["shareqc_cdash4tig10_ds"] = CdashIGQC(CdashIGProfile(
        name="shareqc_cdash4tig10_ds", data="shareqc_cdash4tig10_ds",
        app_name="TIG v1.0 Metadata Check for CDASH Domain Specification Table", app_version="Beta 2",
        var_column="Collection Variable", label_column="Collection Variable Label", core_column="Collection Core",
        target_column="Tabulation Target", target_words=("tabulation", "tabulation"), tig=True))
    c["shareqc_cdashmodel_ds"] = CdashModelQC()
    c["shareqc_sdtmig33_dsmt"] = DatasetTextQC()
    for alias, name in CHECKER_ALIASES.items():
        c[alias] = c[name]
    return c


# The name a macro was installed under in Confluence can differ from its file name in the
# confluence-macros repo. The page stores the installed name, so both must be recognised.
CHECKER_ALIASES = {
    "clibqc_sdtm30_ds": "clibqc_sdtm30",    # seen on the SDTM v3.0 pages
    "clibqc_ssig40_ds": "clibqc_ssig40",    # assumed to follow the same pattern
}

CHECKERS = build_checkers()
