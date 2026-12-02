"""Engines for the metadata-check (QC) macros.

The 19 QC macros collapse into five algorithms:

=====================  ==========================================================
Engine                 Macros
=====================  ==========================================================
:class:`ModelQC`       shareqc_sdtm17_ds, shareqc_sdtm18_ds, shareqc_sdtm20_ds,
                       shareqc_sdtm21_ds, clibqc_sdtm30.vm
:class:`IGQC`          clibqc_ssig40.vm, shareqc_sdtmig33_ds, shareqc_sdtmig34_ds,
                       shareqc_sdtm4tig10_ds, shareqc_send4tig10_ds,
                       shareqc_sendig31x_ds, shareqc_sendigar10_ds,
                       shareqc_sendigdart12_ds, shareqc_sendiggenetox10_ds
:class:`AdamQC`        shareqc_adamig12_ds
:class:`CdashIGQC`     shareqc_cdashig_ds, shareqc_cdash4tig10_ds
:class:`CdashModelQC`  shareqc_cdashmodel_ds
:class:`DatasetTextQC` shareqc_sdtmig33_dsmt
=====================  ==========================================================

What differs between macros in the same family is data (column lists,
variable lists, CT short names, order maps) plus a handful of behaviour
switches; those live in :mod:`wiki_tools.qc.profiles`.

Every engine takes the macro *body* (storage-format HTML containing the
table) and the macro's parameters, and returns a :class:`QCResult` whose
``findings`` list matches the strings the macro printed.

Places where the port intentionally differs from the macro are marked
``FIX:``; each is explained where it is made.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..storage import Cell, first_table, has_wiki_macro, strip_tags, strip_wiki_macros
from .common import (JWS, QCResult, ends_with_period, fmt_list, has_extra_space, load_data, non_ascii,
                     title_case_offenders, too_long, trim_all, val_present)

STRUCT_NOTICE = ("Notice: <strong>Checks for table content are suspended due to structural issues reported "
                 "above. Content checks will resume after all structural issues are resolved</strong>")
WIKI_REMINDER = "Reminder: Remove Confluence WIKI macros e.g., JIRA, Status, prior to publication"
TITLE_EXC_BASE = r"(a|an|and|and\/or|as|by|for|from|in|is|if|of|on|or|per|the|to|with|within)"


# ------------------------------------------------------------- table helpers

@dataclass
class ParsedTable:
    header: list[str]                 # header labels, tags stripped
    rows: list[list[Cell]]            # data rows
    body_has_wiki_macro: bool


def parse_body(body_html: str) -> ParsedTable | None:
    t = first_table(body_html)
    if not t:
        return None
    header = [strip_tags(c.html) for c in t[0]]
    return ParsedTable(header, t[1:], has_wiki_macro(body_html))


def structure_findings(seen: list[str], expected: list[str]) -> list[str]:
    """Header row checks, common to every QC macro."""
    out = []
    if len(seen) != len(expected):
        out.append(f"Structure: Detected {len(seen)} table columns, expected {len(expected)}")
    for i in range(min(len(seen), len(expected))):
        if seen[i].strip() != expected[i].strip():
            out.append(f"Structure: Mismatch column {i + 1} label: {seen[i]} (seen) vs. {expected[i]} (expected)")
    if out:
        out.append(STRUCT_NOTICE)
    return out


def cell_text(cell: Cell) -> str:
    """Cell content as the macros saw it. When a JIRA/Status macro was inside
    the cell, whitespace it left behind is collapsed and trimmed (the ssig40 /
    TIG behaviour). FIX: some IG macros instead deleted *all* whitespace in such
    cells, mangling multi-word values; this port uses the collapse-and-trim
    behaviour everywhere."""
    txt = strip_tags(strip_wiki_macros(cell.html))
    if cell.has_wiki_macro:
        txt = re.sub(rf"[\xa0{JWS[1:-1]}]+", " ", txt).strip()
    return txt


def row_lead(row: list[Cell], var_col: int, rownum: int) -> tuple[str, str]:
    """The variable name for a row and the "For variable X" / "On row N" lead-in.

    FIX: the macros set the lead-in only when they reached the variable-name
    column, so findings in earlier columns (e.g. the "#" column) were reported
    against the *previous* row's variable, or the literal text
    "$findingLeadText" on the first row. It is computed up front here."""
    txt = cell_text(row[var_col - 1]) if len(row) >= var_col else ""
    current = trim_all(txt)
    return current, (f"For variable {current}" if val_present(txt) else f"On row {rownum}")


def duplicate_findings(names: list[str], once: bool, prefix: str = "Content: ") -> list[str]:
    out = []
    s = sorted(names)
    for a, b in zip(s, s[1:]):
        if a == b and a != "":
            out.append(f"{prefix}Variable {a} appears more than once")
            if once:
                break
    return out


def _title_exc(extra: str = "") -> str:
    return "^" + TITLE_EXC_BASE[:-1] + extra + ")$"


# ===================================================================== MODEL

@dataclass
class ModelProfile:
    name: str
    data: str
    app_name: str
    app_version: str
    legacy: bool                 # v1.7/1.8 layout (column sets by Purpose/Topic, Description column)
    wiki_reminder_finding: bool  # v1.7 put the reminder in the findings list
    title_exc: str = field(default_factory=_title_exc)
    format_values: str = r"^(ISO 8601 datetime or interval|ISO 8601 duration or interval|ISO 8601 duration|number-number|ISO 3166-1 Alpha-3)$"


class ModelQC:
    """SDTM Model class/dataset specification tables (v1.7 – v3.0)."""

    def __init__(self, profile: ModelProfile):
        self.p = profile
        self.d = load_data(profile.data)

    def columns(self, purpose: str, topic: bool) -> list[str]:
        L = self.d["lists"]
        if not self.p.legacy:
            return L["columnsGeneric"]
        if topic:
            return L["columnsTopic"]
        if re.fullmatch(r"(Timing)", purpose or ""):
            return L["columnsFormat"]
        if re.fullmatch(r"(Events|Findings|Interventions|POOLDEF|RELDEV|RELREC|RELSUB|APRELSUB|SUPP|DI|OI|PB|TA|TM|TI|TP|TX|TS|TV)", purpose or ""):
            return L["columnsRole"]
        if re.fullmatch(r"(CO|DM|SM|SE|SJ|SV|TD|TE|TT)", purpose or ""):
            return L["columnsFormatRole"]
        return L["columnsGeneric"]

    def role_values(self, purpose: str) -> list[str]:
        if self.p.legacy:
            base = ["Grouping Qualifier", "Identifier", "Record Qualifier", "Result Qualifier", "Rule",
                    "Synonym Qualifier", "Timing", "Topic", "Variable Qualifier"]
            if re.fullmatch(r"(CO|DM|SM|SE)", purpose or ""):
                return sorted(base + ["Qualifier"])
            return base
        return self.d["lists"]["roleValues"]

    def check(self, body_html: str, Purpose: str = "", Topic: Any = False, **_) -> QCResult:
        topic = str(Topic).lower() == "true" or Topic is True
        res = QCResult(self.p.name, self.p.app_name, self.p.app_version,
                       params={"Purpose": Purpose, "Topic": topic})
        t = parse_body(body_html)
        if t is None:
            return res
        columns = self.columns(Purpose, topic)
        res.findings += structure_findings(t.header, columns)
        if res.findings:
            return res
        if t.body_has_wiki_macro:
            if self.p.wiki_reminder_finding:
                res.findings.append(WIKI_REMINDER)
            else:
                res.has_wiki_macro = True

        numeric = set(self.d["lists"].get("numericVariables", []))
        roles = self.role_values(Purpose)
        var_col = 1 if topic else 2
        names: list[str] = []
        for rownum, row in enumerate(t.rows, 1):
            role_in_cell = ""
            expect_qualified = False
            current, lead = row_lead(row, var_col, rownum)
            names.append(current)
            for pos, cell in enumerate(row, 1):
                if pos > len(columns):
                    break
                col = columns[pos - 1]
                txt = cell_text(cell)
                present = val_present(txt)
                F = res.findings
                if has_extra_space(txt):
                    F.append(f"Content: {lead}, leading or trailing whitespace found in {col}")
                if not present:
                    if (self.p.legacy and col != "Format") or \
                       (not self.p.legacy and re.fullmatch(r"(Variable Name|Variable Label|Type|Role)", col)):
                        F.append(f"Content: {lead}, a value is missing in {col}")
                bad = non_ascii(txt)
                if bad:
                    F.append(f"Content: {lead}, non-ASCII characters (highlighted text in table), found in {col}; "
                             f"offending characters list: {fmt_list(bad)}")
                cell_v = trim_all(txt)
                if col == "Variable Name":
                    if too_long(cell_v, 8):
                        F.append(f"Content: Variable Name {cell_v} is longer than 8 characters")
                    if cell_v != cell_v.upper():
                        F.append(f"Content: Variable Name {cell_v} is not in all capital letters")
                elif col == "Variable Label":
                    if too_long(cell_v, 40):
                        F.append(f"Content: {lead}, variable label {cell_v} is longer than 40 characters")
                    off = title_case_offenders(cell_v, self.p.title_exc)
                    if off:
                        F.append(f"Content: {lead}, variable label {cell_v} is not in title case; "
                                 f"offending words list: {fmt_list(off)}")
                elif col == "Type":
                    is_num = current in numeric
                    if not is_num and cell_v == "Num":
                        F.append(f"Content: {lead}, it is not a numeric variable in SDTM")
                    elif is_num and cell_v == "Char":
                        F.append(f"Content: {lead}, it is not a character variable in SDTM")
                    elif not re.fullmatch(r"(Char|Num)", cell_v):
                        F.append(f"Content: {lead}, {cell_v} is not valid in the Type column")
                elif col == "Format":
                    if present and not re.fullmatch(self.p.format_values, cell_v):
                        F.append(f"Content: {lead}, {cell_v} is not a recognized content for {col}")
                elif col == "Role":
                    if self.p.legacy:
                        if present:
                            role_in_cell = re.sub(r"^(.*)(?: of .*)$", r"\1", cell_v)
                            if role_in_cell not in roles:
                                F.append(f"Content: {lead}, {cell_v} is not a valid role value")
                        if _needs_qualifying_var(cell_v):
                            F.append(f"Content: {lead}, at least one qualifying variable is needed for role {role_in_cell}")
                    else:
                        if present and cell_v not in roles:
                            F.append(f"Content: {lead}, {cell_v} is not a valid role value")
                        role_in_cell = cell_v
                        expect_qualified = re.fullmatch(r"(Synonym Qualifier|Variable Qualifier)", cell_v) is not None
                # FIX: the next three checks existed in the v2.0/v2.1/v3.0 macros but were
                # not carried into the first port. v3.0 renamed the columns to
                # "Root Variable C-code" and "Root Variable Definition", which the v3.0
                # macro never matched, so they now check the renamed columns too.
                # v3.0 has no "Variable(s) Qualified" column, so that check is v2.x only.
                elif col == "Variable(s) Qualified":
                    if not present and expect_qualified:
                        F.append(f"Content: {lead}, at least one qualifying variable is needed for role {role_in_cell}")
                elif col in ("Variable C-code", "Root Variable C-code"):
                    if present and not re.fullmatch(r"C\d{3,}", cell_v):
                        F.append(f"Content: {lead}, {col} is not in proper NCI EVS concept code format")
                elif col in ("Definition", "Root Variable Definition"):
                    if present and not ends_with_period(cell_v):
                        F.append(f"Content: {lead}, {col} does not have an ending period")
                elif col in ("Description", "Notes"):
                    if present and not ends_with_period(cell_v):
                        F.append(f"Content: {lead}, {col} does not have an ending period")
        res.findings += duplicate_findings(names, once=False)
        return res


def _needs_qualifying_var(content: str) -> bool:
    """``#testQualVar``: a Variable/Synonym Qualifier role must say "of <VAR>"."""
    if "Variable" in content or "Synonym" in content:
        i = content.find("of")
        return i < 0 or (i > 0 and content[i + 2:] == "")
    return False


# ======================================================================== IG

@dataclass
class IGProfile:
    name: str
    data: str
    app_name: str
    app_version: str
    var_col: int                         # 1-based column holding the variable name
    first_data_rownum: int               # ssig40 counted the header as row 1
    non_blank: tuple[int, ...] | None    # explicit positions, or None => all except position 4
    codelist_column: str
    ct_lists: tuple[str, ...]            # data list names checked for codelists
    codelist_msg: str                    # format string with {lead} and {codelist}
    format_values: str                   # whitelist regex for external formats
    combined_ct_format_column: bool      # True for "Controlled Terms, Codelist or Format" layouts
    ig_only: str | None                  # None | "SDTM" | "SEND" | "param"
    dispatch: tuple[str, ...]            # domains with their own variable map
    direct_domains: str                  # regex: domains tested on full var name
    order_domains: str                   # regex: domains whose variable order is checked
    order_msg: str                       # "{var}" placeholder
    report_once: bool                    # ssig40 reported out-of-order/dupes once
    type_must_be_char_num: bool
    wiki_reminder_finding: bool

    title_exc: str = field(default_factory=_title_exc)
    faq_label: str = "SDTM & Related IG Metadata Check User Macros FAQ"


class IGQC:
    """SDTMIG / SENDIG / TIG domain specification tables."""

    def __init__(self, profile: IGProfile):
        self.p = profile
        self.d = load_data(profile.data)
        L = self.d["lists"]
        self.columns: list[str] = L["columnsGeneric"]
        self.static = L.get("staticVariables", [])
        self.domain_specific = L.get("domainSpecificVariables", [])
        self.numeric = set(L.get("numericVariables", []))
        self.sendig_only = set(L.get("sendigOnlyVariables", []))
        self.sdtmig_only = set(L.get("sdtmigOnlyVariables", []))
        self.new_sdtm = set(L.get("newSdtmVariables", []))
        self.core_values = L.get("coreValues", [])
        self.role_values = L.get("roleValues", [])
        ct: list[str] = []
        for name in profile.ct_lists:
            ct += L.get(name, [])
        self.ct = set(ct)

    # #setRootVariable
    def root_variable(self, var: str) -> str:
        if var in self.static:
            return var
        if var in self.domain_specific:
            return var
        if len(var) > 2:
            return "--" + var[2:]
        return ""

    # #testValidClassVariable
    def class_variable(self, var: str, domain: str, klass: str) -> tuple[bool, int]:
        M = self.d["maps"]
        if var == "--STDTC" and klass == "Findings":
            return False, 0
        if domain in self.p.dispatch:
            m = M.get(domain.lower() + "Variables", {})
            return (True, m[var]) if var in m else (False, 0)
        for group in ("identifierVariables", "timingVariables"):
            m = M.get(group, {})
            if var in m:
                return True, m[var]
        cls_map = {"Events": "eventsVariables", "Findings": "findingsVariables",
                   "Interventions": "interventionsVariables"}.get(klass)
        if cls_map is None:
            return True, 0   # SDTMIG further specialises the other classes
        m = M.get(cls_map, {})
        return (True, m[var]) if var in m else (False, 0)

    def ct_label(self, ig: str) -> str:
        return ig

    def check(self, body_html: str, Domain: str = "", Class: str = "", Ig: str = "", **_) -> QCResult:
        p = self.p
        res = QCResult(p.name, p.app_name, p.app_version, faq_label=p.faq_label,
                       params={"Domain": Domain, "Class": Class, **({"Ig": Ig} if p.ig_only == "param" else {})})
        t = parse_body(body_html)
        if t is None:
            return res
        res.findings += structure_findings(t.header, self.columns)
        if res.findings:
            return res
        if t.body_has_wiki_macro:
            if p.wiki_reminder_finding:
                res.findings.append(WIKI_REMINDER)
            else:
                res.has_wiki_macro = True

        ig = Ig if p.ig_only == "param" else (p.ig_only or "")
        ct = self.ct
        if p.ig_only == "param":
            L = self.d["lists"]
            ct = set(L.get("sendCtShortNames" if Ig == "SEND" else "sdtmCtShortNames", []))

        F = res.findings
        names: list[str] = []
        orders: list[int] = []
        for i, row in enumerate(t.rows):
            rownum = i + p.first_data_rownum
            current, lead = row_lead(row, p.var_col, rownum)
            names.append(current)
            for pos, cell in enumerate(row, 1):
                if pos > len(self.columns):
                    break
                col = self.columns[pos - 1]
                txt = cell_text(cell)
                present = val_present(txt)
                if has_extra_space(txt):
                    F.append(f"Content: {lead}, leading or trailing whitespace found in {col}")
                must = (pos in p.non_blank) if p.non_blank is not None else (pos != 4)
                if not present and must:
                    F.append(f"Content: {lead}, a value is missing in {col}")
                bad = non_ascii(txt)
                if bad:
                    F.append(f"Content: {lead}, non-ASCII characters (highlighted text in table), found in {col}; "
                             f"offending characters list: {fmt_list(bad)}")
                v = trim_all(txt)

                if col == "Variable Name":
                    root = self.root_variable(current)
                    if ig == "SDTM" and root in self.sendig_only:
                        F.append(f"Content: {lead}, this SENDIG-only variable must not be used in SDTMIG")
                    if ig == "SEND" and root in self.sdtmig_only:
                        F.append(f"Content: {lead}, this SDTMIG-only variable must not be used in SENDIG")
                    probe = current if re.fullmatch(p.direct_domains, Domain or "") else root
                    valid, order = self.class_variable(probe, Domain, Class)
                    orders.append(order)
                    if current in self.domain_specific:
                        pass
                    elif not valid:
                        msg = (f"Content: {lead}, it is either invalid in the {Class} class domain "
                               "or not a recognized domain-specific variable")
                        if current in self.new_sdtm or root in self.new_sdtm:
                            msg += " (Note: Variable obtained governance approval, but has not been incorporated into the SDTM)"
                        F.append(msg)
                    if too_long(v, 8):
                        F.append(f"Content: Variable Name {v} is longer than 8 characters")

                elif col == "Variable Label":
                    if too_long(v, 40):
                        F.append(f"Content: {lead}, variable label {v} is longer than 40 characters")
                    off = title_case_offenders(v, p.title_exc)
                    if off:
                        F.append(f"Content: {lead}, variable label {v} is not in title case; "
                                 f"offending words list: {fmt_list(off)}")

                elif col == "Type":
                    if p.type_must_be_char_num and v not in ("Num", "Char"):
                        F.append(f"Content: {lead}, Type must be either Num or Char")
                    is_num = self.root_variable(current) in self.numeric
                    if not is_num and v == "Num":
                        F.append(f"Content: {lead}, it is not a numeric variable in SDTM")
                    elif is_num and v == "Char":
                        F.append(f"Content: {lead}, it is not a character variable in SDTM")

                elif col == p.codelist_column:
                    if present:
                        if re.fullmatch(r"\(.*\)", v):
                            parts = re.split(r"\(", v)[1:]
                            for cl in parts:
                                cl = re.sub(r"\(|\)", "", cl)
                                if cl == "" or cl not in ct:
                                    F.append(p.codelist_msg.format(lead=lead, codelist=cl, ig=ig))
                        elif p.combined_ct_format_column:
                            if re.fullmatch(p.format_values, v) or re.fullmatch(r"\*{1,2}", v) or v == Domain:
                                pass
                            else:
                                F.append(f"Content: {lead}, {v} is not a recognized content for {col}")

                elif col == "Format" and not p.combined_ct_format_column:
                    if present and not re.fullmatch(p.format_values, v):
                        F.append(f"Content: {lead}, {v} is not a recognized format")

                elif col == "Role":
                    # FIX: an empty Role is reported once, as "a value is missing".
                    # Several macros also reported it as an invalid role, and ssig40
                    # reused a stale result for it.
                    if present and v not in self.role_values:
                        F.append(f"Content: {lead}, {v} is not a valid role value")

                # FIX: ssig40 names this column "Notes"; the macro only checked
                # "CDISC Notes", so its notes were never period-checked.
                elif col in ("CDISC Notes", "Notes"):
                    if present and not ends_with_period(v):
                        F.append(f"Content: {lead}, {col} does not have an ending period")

                elif col == "Core":
                    if present and v not in self.core_values:
                        F.append(f"Content: {lead}, {v} is not a valid core value")

        if re.fullmatch(r"(Events|Findings|Interventions)", Class or "") or re.fullmatch(p.order_domains, Domain or ""):
            for k in range(len(orders) - 1):
                if orders[k] > orders[k + 1] and orders[k + 1] != 0:
                    # FIX (ssig40): it named the *last* variable in the table rather
                    # than the one out of order.
                    F.append(p.order_msg.format(var=names[k]))
                    if p.report_once:
                        break
        F += duplicate_findings(names, once=p.report_once)
        return res


# ====================================================================== ADaM

class AdamQC:
    """ADaMIG dataset specification tables (shareqc_adamig12_ds)."""

    name = "shareqc_adamig12_ds"

    def __init__(self):
        self.d = load_data("shareqc_adamig12_ds")
        self.columns = self.d["lists"]["columnsGeneric"]
        self.core = self.d["lists"]["coreValues"]
        self.title_exc = "^" + TITLE_EXC_BASE[:-1] + "|xx|y|w)$"

    def check(self, body_html: str, **params) -> QCResult:
        res = QCResult(self.name, "ADaMIG Metadata Check for Dataset Specification Table", "0.1",
                       release_notes_url="https://wiki.cdisc.org/x/m37dAg", params=params)
        t = parse_body(body_html)
        if t is None:
            return res
        res.findings += structure_findings(t.header, self.columns)
        if res.findings:
            return res
        if t.body_has_wiki_macro:
            res.findings.append(WIKI_REMINDER)
        F, names = res.findings, []
        for rownum, row in enumerate(t.rows, 1):
            cur, lead = row_lead(row, 1, rownum)
            names.append(cur)
            for pos, cell in enumerate(row, 1):
                if pos > len(self.columns):
                    break
                col = self.columns[pos - 1]
                txt = cell_text(cell)
                present = val_present(txt)
                if has_extra_space(txt):
                    F.append(f"Content: {lead}, leading or trailing whitespace found in {col}")
                if not present and col != "Codelist/ Controlled Terms":
                    F.append(f"Content: {lead}, a value is missing in {col}")
                bad = non_ascii(txt)
                if bad:
                    F.append(f"Content: {lead}, non-ASCII characters (highlighted text in table), found in {col}; "
                             f"offending characters list: {fmt_list(bad)}")
                v = trim_all(txt)
                if col == "Variable Name":
                    if too_long(v, 8):
                        F.append(f"Content: Variable Name {v} is longer than 8 characters")
                    if not re.fullmatch(r"[A-Z][A-Z0-9xyzw]*", v):
                        F.append(f"Content: Variable Name {v} is not a valid variable name")
                elif col == "Variable Label":
                    if too_long(v, 40):
                        F.append(f"Content: {lead}, variable label {v} is longer than 40 characters")
                    off = title_case_offenders(v, self.title_exc)
                    if off:
                        F.append(f"Content: {lead}, variable label {v} is not in title case; "
                                 f"offending words list: {fmt_list(off)}")
                elif col == "Type":
                    if not re.fullmatch(r"(Char|Num)", v):
                        F.append(f"Content: {lead}, {v} is not valid in the Type column")
                elif col == "Core":
                    if present and v not in self.core:
                        F.append(f"Content: {lead}, {v} is not a valid core value")
                elif col == "CDISC Notes":
                    if present and not ends_with_period(v):
                        F.append(f"Content: {lead}, CDISC Notes does not have an ending period")
        F += duplicate_findings(names, once=False)
        return res


# ===================================================================== CDASH

def _target_findings(lead: str, col: str, cell: str, domains: set, variables: set, word: str) -> list[str]:
    """The SDTMIG/Tabulation Target column check shared by the CDASH macros."""
    out = []
    if not cell or cell == "N/A":
        return out
    for target in re.split("; ", cell):
        dom = ""
        if "." in target:
            dom = re.sub(r"\..*$", "", target)
            target = re.sub(r"^.*\.", "", target)
        if dom not in ("", "SUPP--"):
            if re.sub(r"^SUPP", "", dom) not in domains:
                out.append(f"{lead}, {dom} in {col} is not a recognized {word[0]} domain abbreviation")
        if target not in variables:
            out.append(f"{lead}, {target} is not a recognized {word[1]} variable in {col}")
    return out


def _codelist_findings(lead: str, col: str, cell: str, ct: set) -> list[str]:
    if not cell or cell == "N/A":
        return []
    if not re.fullmatch(r"\(.*\)", cell):
        return [f"{lead}, {cell} is not a recognized content for {col}; perhaps it is missing proper parentheses"]
    out = []
    for cl in re.split(r"\(", cell)[1:]:
        cl = re.sub(r"\(|\)", "", cl)
        if cl not in ct:
            out.append(f"{lead}, codelist {cl} is not a recognized CDASH or SDTM CT short name")
    return out


@dataclass
class CdashIGProfile:
    name: str
    data: str
    app_name: str
    app_version: str
    var_column: str
    label_column: str
    core_column: str
    target_column: str
    target_words: tuple[str, str]         # ("SDTMIG", "SDTM") or ("tabulation", "tabulation")
    tig: bool                             # cdash4tig10 extras: class-variable + numeric checks


class CdashIGQC:
    """CDASHIG dataset specification tables (CDASHIG v2.x and TIG v1.0 CDASH)."""

    def __init__(self, profile: CdashIGProfile):
        self.p = profile
        self.d = load_data(profile.data)
        L = self.d["lists"]
        self.columns = L["columnsGenericHtml"]
        self.core = L["coreValuesHtml"]
        self.domains = set(L["sdtmigDomainsHtml"])
        self.sdtm_vars = set(L["sdtmVariablesHtml"])
        self.ct = set(L["cdiscCtShortNamesHtml"])
        self.static = L.get("staticVariables", [])
        self.numeric = set(L.get("numericVariables", []))
        self.domain_specific = L.get("domainSpecificVariables", [])
        self.title_exc = "^(a|an|and|and\\/or|as|at|by|for|from|in|is|if|of|on|or|per|the|to|with|within|xx|y|w)$"

    def _root(self, var: str) -> str:
        if var in self.static:
            return var
        return "--" + var[2:] if len(var) > 2 else ""

    def _class_variable(self, var: str, domain: str, klass: str) -> bool:
        M = self.d["maps"]
        if domain == "DM":
            return var in M.get("dmVariables", {})
        if var in M.get("identifierVariables", {}) or var in M.get("timingVariables", {}):
            return True
        m = {"Events": "eventsVariables", "Findings": "findingsVariables",
             "Interventions": "interventionsVariables"}.get(klass)
        return True if m is None else var in M.get(m, {})

    def check(self, body_html: str, Domain: str = "", Class: str = "", **_) -> QCResult:
        p = self.p
        res = QCResult(p.name, p.app_name, p.app_version, release_notes_url="https://wiki.cdisc.org/x/CnHFBg",
                       params={"Domain": Domain, "Class": Class} if p.tig else {})
        t = parse_body(body_html)
        if t is None:
            return res
        res.findings += structure_findings(t.header, self.columns)
        if res.findings:
            return res
        res.has_wiki_macro = t.body_has_wiki_macro
        F, keys = res.findings, []
        for rownum, row in enumerate(t.rows, 1):
            # FIX: the macro assigned scenario/option from an undefined variable,
            # so they kept their untrimmed value; trimmed here.
            scenario = trim_all(cell_text(row[2])) if len(row) > 2 else ""
            option = trim_all(cell_text(row[3])) if len(row) > 3 else ""
            var, lead = row_lead(row, 6, rownum)
            if p.tig:
                lead = f"For variable {scenario} / {option} / {var}"
            keys.append(f"{scenario} / {option} / {var}")
            root = ""
            for pos, cell in enumerate(row, 1):
                if pos > len(self.columns):
                    break
                col = self.columns[pos - 1]
                txt = cell_text(cell)
                present = val_present(txt)
                if has_extra_space(txt):
                    F.append(f"Content: {lead}, leading or trailing whitespace found in {col}")
                if not present:
                    F.append(f"Content: {lead}, a value is missing in {col}")
                bad = non_ascii(txt)
                if bad:
                    F.append(f"Content: {lead}, non-ASCII characters (highlighted text in table), found in {col}; "
                             f"offending characters list: {fmt_list(bad)}")
                v = trim_all(txt)
                if col == p.var_column:
                    if p.tig:
                        root = self._root(re.sub(r"^.+_", "", v))
                    if too_long(re.sub(r"^.*_", "", v), 8):
                        F.append(f"Content: Variable Name {v} is longer than 8 characters")
                    if not re.fullmatch(r"([A-Z][A-Z0-9]{1,}_|\[[A-Z][A-Z0-9]{1,}\]_)*[A-Z][A-Z0-9]{1,}", v):
                        F.append(f"Content: Variable Name {v} is not a valid variable name")
                    if v != v.upper():
                        F.append(f"Content: Variable Name {v} is not in all capital letters")
                    if p.tig:
                        probe = var if Domain == "DM" else root
                        if var not in self.domain_specific and not self._class_variable(probe, Domain, Class):
                            F.append(f"Content: {lead}, it is either invalid in the {Class} class domain "
                                     "or not a recognized domain-specific variable")
                elif col == p.label_column:
                    if not p.tig and too_long(v, 40):
                        F.append(f"Content: {lead}, variable label {v} is longer than 40 characters")
                    off = title_case_offenders(v, self.title_exc)
                    if off:
                        F.append(f"Content: {lead}, variable label {v} is not in title case; "
                                 f"offending words list: {fmt_list(off)}")
                elif col == "Data Type":
                    if not re.fullmatch(r"(Char|Num)", v):
                        F.append(f"Content: {lead}, {v} is not valid in the Type column")
                    if p.tig:
                        is_num = root in self.numeric
                        if not is_num and v == "Num":
                            F.append(f"Content: {lead}, it is not a numeric variable in CDASH Model")
                        elif is_num and v == "Char":
                            F.append(f"Content: {lead}, it is not a character variable in CDASH Model")
                elif col == p.core_column:
                    if present and v not in self.core:
                        F.append(f"Content: {lead}, {v} is not a valid core value")
                elif col == p.target_column:
                    if present:
                        F += _target_findings(lead, col, v, self.domains, self.sdtm_vars, p.target_words)
                elif col == "Controlled Terminology Codelist Name":
                    if present:
                        F += _codelist_findings(lead, col, v, self.ct)
                elif col == "Mapping Instructions":
                    if present and not ends_with_period(v):
                        F.append(f"Content: {lead}, Mapping Instructions does not have an ending period")
        F += duplicate_findings(keys, once=False)
        return res


class CdashModelQC:
    """CDASH Model metadata specification tables (shareqc_cdashmodel_ds)."""

    name = "shareqc_cdashmodel_ds"

    def __init__(self):
        self.d = load_data(self.name)
        L = self.d["lists"]
        self.columns = L["columnsGenericHtml"]
        self.classes = L["observationClassesHtml"]
        self.domains = set(L["sdtmigDomainsHtml"])
        self.sdtm_vars = set(L["sdtmVariablesHtml"])
        self.ct = set(L["cdiscCtShortNamesHtml"])
        self.title_exc = "^(a|an|and|and\\/or|as|at|by|for|from|in|is|if|of|on|or|per|the|to|with|within|xx|y|w)$"

    def _title_case(self, s: str) -> list[str]:
        """``#testTitleCase`` (CDASH Model variant: every word, no first-word rule).
        FIX: the macro never reset its offending-words list, so words piled up
        across cells and rows; reset per cell here."""
        out = []
        for w in s.split(" "):
            w = trim_all(w)
            if w and w[0] != w[0].upper() and not re.fullmatch(self.title_exc, w):
                out.append(w)
        return sorted(out)

    @staticmethod
    def _unbalanced(s: str) -> list[str]:
        detected = ""
        for o, c in ("()", "[]", "{}"):
            t = re.sub(rf"[^{re.escape(o + c)}]", "", s)
            for _ in range(len(t) // 2 + 1):
                t2 = t.replace(o + c, "")
                if t2 == t:
                    break
                t = t2
            detected += t
        return list(detected)

    def check(self, body_html: str, Purpose: str = "", **_) -> QCResult:
        res = QCResult(self.name, "CDASH Metadata Check for Metadata Specification Table", "1.0",
                       release_notes_url="https://wiki.cdisc.org/x/BHHFBg", params={"Purpose": Purpose})
        t = parse_body(body_html)
        if t is None:
            return res
        res.findings += structure_findings(t.header, self.columns)
        if res.findings:
            return res
        res.has_wiki_macro = t.body_has_wiki_macro
        F, names = res.findings, []
        current_domain = previous_domain = ""
        offset = 0
        for rownum, row in enumerate(t.rows, 1):
            current_target = ""
            var = trim_all(cell_text(row[3])) if len(row) > 3 else ""
            lead = f"For variable {var}"
            non_ascii_cols: list[str] = []
            for pos, cell in enumerate(row, 1):
                if pos > len(self.columns):
                    break
                col = self.columns[pos - 1]
                txt = cell_text(cell)
                present = val_present(txt)
                if pos == 3:
                    names.append(var)
                if has_extra_space(txt):
                    F.append(f"{lead}, leading or trailing whitespace is found in {col}")
                if not present:
                    F.append(f"{lead}, a value is missing in {col}")
                if non_ascii(txt):
                    non_ascii_cols.append(col)
                # FIX: the macro only fired when the whole cell ended with "<space>/"
                # or started with "/<space>"; this finds whitespace next to a slash
                # anywhere in the cell, e.g. "a / b".
                if re.search(rf"{JWS}/|/{JWS}", trim_all(txt)):
                    F.append(f"{lead}, whitespace is detected before or after a forward slash character in {col}")
                ub = self._unbalanced(txt)
                if ub:
                    F.append(f"{lead}, unbalanced bracket is detected in {col}: {fmt_list(ub)}")
                if re.fullmatch(rf".*{JWS}{{2,}}.*", txt):
                    F.append(f"{lead}, consecutive (i.e., two or more) whitespaces are detected in {col}")
                if re.sub(r"\w\[|\]\w", "", txt) != txt:
                    F.append(f"{lead}, in {col}, not all square brackets are properly spaced")
                v = trim_all(txt)
                if col == "Observation Class":
                    try:
                        purpose_ok = re.fullmatch(Purpose, v) is not None
                    except re.error:
                        purpose_ok = v == Purpose
                    if not purpose_ok:
                        F.append(f"{lead}, {v} does not match the Purpose macro parameter's value of {Purpose}")
                    if v not in self.classes and v != "Domain Specific":
                        F.append(f"{lead}, {v} is not a recognized observation class")
                elif col == "Domain":
                    if v not in self.domains and v != "N/A":
                        F.append(f"{lead}, {v} is not a recognized SDTMIG domain abbreviation")
                    current_domain = v
                elif col == "Order Number":
                    if previous_domain != current_domain:
                        offset = rownum - 1
                        previous_domain = current_domain
                    expected = rownum - offset
                    if v != str(expected):
                        F.append(f"{lead}, {v} is not the sequential number expected in {col}; "
                                 f"expecting {expected}, seen {v}")
                elif col == "CDASH Variable":
                    if v == "N/A":
                        F.append(f"{lead}, N/A is not allowed in {col}")
                    if too_long(v, 8):
                        F.append(f"Variable Name {v} is longer than 8 characters")
                    if v != "N/A" and not re.fullmatch(r"(--|[A-Z])[A-Z0-9]{1,}(_(--|[A-Z])[A-Z0-9]{1,})*", v):
                        F.append(f"Variable Name {v} does not follow CDASH variable naming convention; "
                                 "only A to Z and a dash are allowed")
                elif col == "CDASH Variable Label":
                    if v == "N/A":
                        F.append(f"{lead}, N/A is not allowed in {col}")
                    off = self._title_case(re.sub(r"\[.*?\]", "", v))
                    if off:
                        F.append(f"{lead}, text in {col} is not in title case; offending words list: {fmt_list(off)}")
                elif col == "DRAFT CDASH Definition":
                    if v == "N/A":
                        F.append(f"{lead}, N/A is not allowed in {col}")
                    elif not ends_with_period(v):
                        F.append(f"{lead}, text in {col} does not have an ending period")
                elif col == "Question Text":
                    if v != "N/A":
                        if not re.fullmatch(r"(\s|\S)*[.?\])]", v):
                            F.append(f"{lead}, text in {col} does not end with one of these characters: ., ?, ], )")
                        if len(v) < 8:
                            F.append(f"text in {col} has fewer than 8 characters and is too short; counted {len(v)} characters")
                elif col == "Prompt":
                    if v != "N/A":
                        off = self._title_case(re.sub(r"[()]", "", re.sub(r"\[.*?\]", "", v)))
                        if off:
                            F.append(f"{lead}, text in {col} is not in title case; offending words list: {fmt_list(off)}")
                        if re.fullmatch(r"(\s|\S)*\?", v):
                            F.append(f"{lead}, a prompt may not end with a question mark")
                elif col == "Data Type":
                    if not re.fullmatch(r"(Char|Num)", v):
                        F.append(f"{lead}, {v} is not valid in the Type column")
                elif col == "SDTM Target":
                    current_target = v
                    if present:
                        F += _target_findings(lead, col, v, self.domains, self.sdtm_vars, ("SDTMIG", "SDTM"))
                elif col == "Mapping Instructions":
                    if present:
                        if not ends_with_period(v):
                            F.append(f"{lead}, Mapping Instructions does not have an ending period")
                        if current_target != "N/A" and v.startswith("Does not map to an SDTM variable"):
                            F.append(f"{lead}, when {col} begins with 'Does not map to an SDTM variable,' "
                                     "SDTM Target needs to be 'N/A'")
                        if "does not map to an sdtm variable" in v.lower() and not v.startswith("Does not map to an SDTM variable"):
                            F.append(f"{lead}, in {col}, the phrase 'Does not map to an SDTM variable' is detected, "
                                     "but not at the beginning of the text or not in exact text case")
                        if v.startswith("Maps directly to the SDTM variable") and var != current_target:
                            F.append(f"{lead}, it mismatches what's in SDTM Target ({current_target}) when {col} "
                                     "begins with the phrase 'Maps directly to the SDTM variable'")
                        if "SUPP" in current_target:
                            supp = re.sub(r"^(.*)(SUPP[A-Z0-9\-]{1,4}\.[A-Z0-9]{1,8})(.*)$", r"\2", current_target)
                            if supp not in v:
                                F.append(f"{lead}, the supplemental qualifier mentioned in SDTM Target ({supp}) "
                                         f"is not found in {col}")
                elif col == "Controlled Terminology Codelist Name":
                    if present:
                        F += _codelist_findings(lead, col, v, self.ct)
            if non_ascii_cols:
                F.append(f"{lead}, a list of columns where non-ASCII characters (highlighted text in table) "
                         f"are found: {fmt_list(non_ascii_cols)}")
        F += duplicate_findings(names, once=False, prefix="")
        return res


# ======================================================== dataset meta text

class DatasetTextQC:
    """SDTMIG v3.3 dataset metadata text line (shareqc_sdtmig33_dsmt), e.g.
    ``ae.xpt, Adverse Events — Events, Version 3.3. One record per ..., Tabulation.``"""

    name = "shareqc_sdtmig33_dsmt"
    title_exc = "^(a|an|and|as|by|for|from|in|is|if|of|on|or|per|the|to|with|within)$"

    def check(self, body_html: str, **params) -> QCResult:
        res = QCResult(self.name, "SDTMIG v3.3 Metadata Check for Dataset Metadata Text", "",
                       faq_label="SDTMIG v3.3 Metadata Check User Macros FAQ", params=params)
        F = res.findings
        if has_wiki_macro(body_html):
            F.append("Detected Confluence WIKI macro, such as JIRA, Status, etc.")
        s = strip_tags(body_html).replace("\xa0", " ").strip()
        if not re.fullmatch(r"^([a-z]*?)\.xpt,.*", s):
            F.append("Unable to detect domain dataset name, was scanning for text followed by .xpt")
        m = re.fullmatch(r".*?,(.*) [—|-] .*", s)
        if m:
            label = m.group(1)
            words = label.split(" ")
            off = []
            for w in words:
                if w.strip() == "":
                    continue
                idx = words.index(w)
                exc = re.fullmatch(self.title_exc, w) is not None
                if ((idx != 0 and not exc) or (idx == 0 and exc)) and w[0] != w[0].upper():
                    off.append(w)
            if off:
                F.append(f"Dataset label {label} is not in title case; offending words list: {fmt_list(sorted(off))}")
        else:
            F.append("Unable to detect domain label, was scanning for text between first comma and last dash")
        if not re.fullmatch(r".*(Special Purpose|Interventions|Events|Findings|Trial Design|Relationships|Study Reference).*", s):
            F.append("Unable to detect domain class, was scanning for a valid SDTM class name")
        if not re.fullmatch(r".*(Version \d\.\d).*", s):
            F.append("Unable to detect domain version, was scanning for Version N.N")
        if not re.fullmatch(r".*(One record per.*),.*", s):
            F.append("Unable to detect domain structure, was looking for text beginning with One record per")
        if not re.fullmatch(r"^[a-z]*?\.xpt, .* [—|-] (Special Purpose|Interventions|Events|Findings|Trial Design|"
                            r"Relationships), Version \d\.\d. .*, Tabulation.$", s):
            F.append("Domain metadata text is malformed, has missing components, or is not in the proper order")
        return res
