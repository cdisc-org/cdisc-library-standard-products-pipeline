"""Port of ``sharext_spec-scraper`` (Spec Grabber v3.0.8).

Walks the descendants of a root page, pulls the single specification table
from each, and emits CSV / XML / an HTML table, optionally enriched with
"page diving" (dataset name, observation class, role from the page tree),
"sequencing" (row order per observation class) and "table walking"
(domain-prefix stripping).

Fidelity notes
--------------
* The macro already operated on storage format (``$page.BodyAsString``), so
  its regex pipeline is reproduced verbatim, including its quirks, so output
  can be diffed byte-for-byte against the macro's for the SDTM 3.0 cut-over.
* Velocity treats ``""`` as *true* in ``#if``; only null/false are falsy.
  :func:`vt` reproduces that where it changes behaviour.
* Known macro bugs are reproduced unless marked ``FIX:``.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any

from .confluence import Page, PageSource, descendants
from .storage import get_element, java_list

# ----------------------------------------------------------------- utilities

def vt(x: Any) -> bool:
    """Velocity truthiness: everything except None/False is true (even '')."""
    return x is not None and x is not False


def jsub(pattern: str, repl: str, s: str, count: int = 0) -> str:
    """Java ``replaceAll`` / ``replaceFirst`` with ``$1`` group references."""
    py_repl = re.sub(r"\$(\d)", r"\\g<\1>", repl.replace("\\", "\\\\"))
    return re.sub(pattern, py_repl, s, count=count)


def jmatches(pattern: str, s: Any) -> bool:
    """Java ``String.matches`` (anchored at both ends). Non-strings never match."""
    return isinstance(s, str) and re.fullmatch(pattern, s) is not None


def jsplit(s: str, by: str) -> list[str]:
    parts = re.split(by, s)
    while parts and parts[-1] == "":
        parts.pop()
    return parts


# ---------------------------------------------------------------- constants

OPTION_DESCRIPTIONS = {
    "Link diving": "Getting information from the href attribute of hyperlinks",
    "Page diving": "Getting information from page titles and hierarchy",
    "Sequencing": "Getting information from the order of the table rows",
    "Table walking": "Getting information from table columns/cells",
    "Exclude symbolic columns": "Table columns' headings must contain at least one alphanumerc character",
    "Exclude symbolic values": "Cell values must contain at least one alphanumerc character",
    "CLI-friendly": "Pushes the XML-like output format to the page source instead of the page as displayed",
    "Show line breaks": "New lines are indicated with the metacharacter string '\\n'",
}

NOSTRIP = ["ACTARM", "ACTARMCD", "ACTARMUD", "AGE", "AGERHI", "AGERLO", "AGEU", "APID", "ARM", "ARMNRS",
           "ARMCD", "BRTHDTC", "CETHNIC", "COUNTRY", "CRACE", "DOMAIN", "DTHDTC", "DTHFL", "ELEMENT", "EPOCH",
           "ETCD", "ETHNIC", "FOCID", "IDVAR", "IDVARVAL", "INVID", "INVNAM", "LEVEL", "MIDS", "MIDSDTC",
           "MIDSTYPE", "NHOID", "PARENT", "POOLID", "QEVAL", "QLABEL", "QNAM", "QORIG", "QVAL", "RACE",
           "RELMIDS", "RDEVID", "RDOMAIN", "RELID", "RELTYPE", "RFCENDTC", "RFCSTDTC", "RFENDTC", "RFICDTC",
           "RFPENDTC", "RFSTDTC", "RFXENDTC", "RFXSTDTC", "RSUBJID", "SET", "SETCD", "SEX", "SITEID", "SPDEVID",
           "SREL", "STUDYID", "SUBJID", "TAETORD", "TDANCVAR", "TDMAXPAI", "TDMINPAI", "TDNUMRPT", "TDORDER",
           "TDSTOFF", "TDTGTPAI", "USUBJID", "VISIT", "VISITDY", "VISITNUM"]

KEEP = "$1"
ANY = ".*"
BLANK = r"(\xA0|&nbsp;)"
UNWORD = r"[\W_]+"
ELEMS = r"</?\w+[^>]*>"
NONAME = "noname"
NONAMECHECK = "<" + NONAME + r"\d+>"

# page diving
FIRSTWORD_ALL = r"^(\w+)\b" + ANY
LASTWORD = r"\b(\w+)$"
KEEPLAST = ANY + LASTWORD
KEEPLAST2 = r".*?\b((\w+ )?\w+)$"
HAS_FOR = r"(.+) [Ff]or\b.*"
HAS_SPACE = r".* .*"
SAS_OK = r".*\b([A-Z][A-Z0-9_]{1,7})\b.*"
DOMAINSPEC = r"(?i)(Domain|Dataset|Structure|Specification)s?"
# ADaM
ADAM_SAS = r".*\b(AD[A-Z][A-Z0-9_]{1,5})\b.*"
ADAM_CLASS = r".*\b((?=AD)[A-Z]{3,}|[A-Z]{3,}(?<=DS))\b.*"
TABLE_NUMBER = r"^(Table )?\d+(\.\d+)* "
TABLE_NONUMBER = r"^Table\.? "
# SDTM
AP = r"A(ssociated )?P(ersons)?\b.*"
AP_SAS = r".*\bAP([A-Z][A-Z0-9_]{1,5})\b.*"
DOMAIN_SPECIFIC = r".*\bDomain[ -]Specific\b.*"
TWOCHARA = r".*\(?([A-Z]{2})\)?.*"
HAS_OBS = r"(.+) Observation\b.*"
VARIABLE_ROLE = r"(Identifier|Topic|Qualifier|Timing)s?"

# scraping
KEEP_RILINK = r'<ac:link>\s*<ri:page ri:content-title="([^"]+)"[^>]*></ac:link>'
KEEP_CDATA = r"<!\[CDATA\[(.*?)\]\]>"
AC_PARAMETER = r"<ac:parameter[^>]*/>|<(ac:parameter)([^<]*(?!</\1>)<)*[^<]*</\1>"
NAMESPACE_ELEMS = r"</?\w+:\w+[^>]*>"
NONHREF_ATTRS = r' (?!href)[\w-]+="[^"]*"'
ATTRS = r' [\w-]+="[^"]*"'
PBREAK = r"</(div|h\d|p(re)?)>\s*<(div|h\d|p(re)?)>|<[bh]r */?>"
OLI_EXTRA = r"</?ol>|<li>"
ULI_EXTRA = r"</?ul>|</li>"
DQUO = r"[“”]|&quot;|&[rl]dquo;"
SQUO = r"[‘’]|&apos;|&[rl]squo;"
FOOTNOTE = r"<sup>\w*</sup>(?=[^<]*</th)"
SUP = r"</?sup>"
KEEPBLANK = r"(?<=>)\s*" + BLANK + r"\s*(?=</)"
EXTRABLANK = r"(?<!>)" + BLANK + "|" + BLANK + r"(?!<)"
MULTISPACE = r"\s{2,}"
SLASHSPACE = r"(?<=/) | (?=/)"

# link diving
KEEPLINK = r'.*?<a href="([^"]*)".*'
KEEPLINKTEXT = r".*?<a\b[^>]*>([^<]*)</a>.*"
AELEMS = r"</?a\b[^>]*>"
PARENLINK1 = r"(<a\b[^>]*>)(\()|(\))(</a>)"
PARENLINK2 = "$2$1$4$3"
CCODE = ANY + r"#CL\.(C\d+)\.[A-Z0-9]+"
NCILIST = r"^\((.*)\)$"
CODELIST_COL = r"(?i).*\bcodelist\b.*"


def de_entity(s: str) -> str:
    return (jsub(r"&(lt|#60);", "<", s).replace("&gt;", ">").replace("&#62;", ">")
            .replace("&quot;", '"').replace("&#34;", '"').replace("&apos;", "'").replace("&#39;", "'")
            .replace("&amp;", "&").replace("&#38;", "&"))


def _trim_for(what: str) -> str:
    if jmatches(HAS_FOR, what):
        return jsub(KEEPLAST2, KEEP, jsub(HAS_FOR, KEEP, what))
    return jsub(KEEPLAST, KEEP, what)


def _trim_obs(what: str) -> str:
    if jmatches(HAS_OBS, what):
        return jsub(HAS_OBS, KEEP, what)
    if " " in what:
        return jsub(LASTWORD, "", what).strip()
    return what


# ------------------------------------------------------------------ results

@dataclass
class ScrapeResult:
    root: Page
    destination: str | None
    options: list[str]
    pages: list[Page]                          # pages with a valid table, in order
    tables: dict[str, list[dict[str, Any]]]    # page id -> rows (array of maps)
    heading_rows: list[list[str]]              # distinct heading rows seen
    sets: list[str] = field(default_factory=list)
    set_map: dict[str, list[Page]] = field(default_factory=dict)
    scrape_errors: list[str] = field(default_factory=list)
    render_errors: list[str] = field(default_factory=list)
    descendant_count: int = 0

    # --- the macro's #getallheads
    def all_heads(self, pages: list[Page] | None = None) -> list[str]:
        heads: list[str] = []
        for p in pages if pages is not None else self.pages:
            for row in self.tables[p.id]:
                for h in row:
                    if h not in heads:
                        heads.append(h)
        if len(self.heading_rows) == 1:
            ordered = [h for h in self.heading_rows[0] if h in heads]
            ordered += [h for h in heads if h not in ordered]
            heads = ordered
        return heads

    def rows(self) -> list[dict[str, Any]]:
        return [r for p in self.pages for r in self.tables[p.id]]

    # --- output formats -------------------------------------------------
    def to_csv(self) -> str:
        """``out=CSV``. Same quoting rule as the macro: only values containing a
        comma are quoted (with embedded quotes doubled)."""
        def q(v):
            v = "" if v is None else str(v)
            return '"' + v.replace('"', '""') + '"' if "," in v else v
        heads = self.all_heads()
        lines = [",".join(q(h) for h in heads)]
        for row in self.rows():
            lines.append(",".join(q(row.get(h)) for h in heads))
        return "\n".join(lines).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")

    def to_csv_rfc4180(self) -> str:
        """Standard CSV (csv module quoting). Not what the macro produced, but
        safer for downstream tools; use :meth:`to_csv` when diffing."""
        heads = self.all_heads()
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(heads)
        for row in self.rows():
            w.writerow([row.get(h, "") for h in heads])
        return buf.getvalue()

    def to_table_html(self) -> str:
        heads = self.all_heads()
        th = "".join(f"<th>{h}</th>" for h in heads)
        body = "".join("<tr>" + "".join(f"<td>{'' if r.get(h) is None else r.get(h)}</td>" for h in heads) + "</tr>"
                       for r in self.rows())
        return f'<table class="specgrabber-output metaspec smaller"><tbody><tr>{th}</tr>{body}</tbody></table>'

    def to_xml(self) -> str:
        """``out=XML``: the macro's simple element-only, attribute-free XML."""
        chunks = []
        if self.sets:
            for set_name in self.sets:
                default = re.sub(UNWORD, "", set_name)
                elem = re.sub(r"(?<![is])s$", "", default)
                for page in self.set_map.get(set_name, []):
                    t = self.tables[page.id]
                    fancy = _compile_xml(t, elem, 1, self.render_errors, page)
                    chunks.append(f'<{default} source="{page.title}" size="{len(t)}">\n{fancy}\n</{default}>')
        else:
            for page in self.pages:
                t = self.tables[page.id]
                fancy = _compile_xml(t, NONAME, 1, self.render_errors, page)
                chunks.append(f'<{NONAME}s source="{page.title}" size="{len(t)}">\n{fancy}\n</{NONAME}s>')
        return "<output>\n" + "\n".join(chunks) + "\n</output>"

    def summary(self) -> dict[str, Any]:
        return {
            "source_page": f"{self.root.space_key}:{self.root.title}",
            "valid_tables": len(self.pages),
            "destination": self.destination,
            "options": self.options,
            "scrape_errors": self.scrape_errors,
            "render_errors": self.render_errors,
            "rows": sum(len(v) for v in self.tables.values()),
        }


# --------------------------------------------------------------- XML writer

def _xml_bits(obj: Any, elem: str, out: list[str], lvl: list[int], notes: list[str]) -> None:
    """#toXML / #xmlArray / #mapWrap / #xmlMap."""
    if isinstance(obj, (str, int, float)):
        out.append(str(obj))
    elif isinstance(obj, dict):
        lvl[0] += 1
        for key, val in obj.items():
            k = re.sub(UNWORD, "", str(key))
            if isinstance(val, list):
                # The macro dropped nested arrays here (it called #toXML without
                # the $where argument), so their content never reached output.
                _xml_bits(val, k, [], lvl, notes)
            else:
                out.append(f"<{k}>")
                _xml_bits(val, k, out, lvl, notes)
                out.append(f"</{k}>")
        lvl[0] -= 1
    elif isinstance(obj, list):
        for item in obj:
            out.append(f"<{elem}>")
            _xml_bits(item, elem, out, lvl, notes)
            out.append(f"</{elem}>")
    else:
        msg = f'"{obj}" is an unexpected class: {type(obj).__name__}'
        if msg not in notes:
            notes.append(msg)


def _compile_xml(table: list[dict], default: str, ilvl: int, notes: list[str], page: Page) -> str:
    bits: list[str] = []
    _xml_bits(table, default, bits, [0], notes)
    indent = lambda i: "   " * max(i, 0)
    fancy, prev = indent(ilvl), ""
    for bit in bits:
        passthrough = False
        if re.fullmatch(r"<[^/].*", bit, re.S):
            curr = "open"
            if prev == "open":
                ilvl += 1
                fancy += "\n" + indent(ilvl)
            elif prev == "close":
                fancy += "\n" + indent(ilvl)
        elif re.fullmatch(r"</.*", bit, re.S):
            curr = "close"
            if prev == "close":
                ilvl -= 1
                fancy += "\n" + indent(ilvl)
        else:
            passthrough = True
        fancy += bit.strip()
        if not passthrough:
            prev = curr
    return re.sub(r"(</?)(?=>)", r"\g<1>" + NONAME, fancy)


# ------------------------------------------------------------------- scraper

class SpecScraper:
    """``{sharext_spec-scraper:page=...|for=...|out=...|raw=...|bonus=...}``"""

    def __init__(self, src: PageSource, wiki_base_url: str = ""):
        self.src = src
        self.wiki_base_url = wiki_base_url

    # ---- options
    @staticmethod
    def resolve_options(destination: str | None, bonus: str | None) -> list[str]:
        option_l: list[str] = []
        bonus_l = jsplit(bonus, "[,;]") if bonus else []

        def add(o):
            if o not in option_l:
                option_l.append(o)
        for b in bonus_l:
            if b in OPTION_DESCRIPTIONS:
                add(b)
        if destination == "SHARE v1":
            if "Link diving" in option_l:
                option_l.remove("Link diving")
            for o in ("Page diving", "Table walking", "Sequencing", "Exclude symbolic columns", "Exclude symbolic values"):
                add(o)
        if destination == "Library":
            for o in ("Page diving", "Table walking", "Sequencing", "Exclude symbolic columns",
                      "Exclude symbolic values", "Show line breaks"):
                add(o)
        for b in bonus_l:
            if b.startswith("!") and b[1:] in option_l:
                option_l.remove(b[1:])
        return option_l

    # ---- main entry
    def scrape(self, root: Page, destination: str | None = "Library", bonus: str | None = None) -> ScrapeResult:
        options = self.resolve_options(destination, bonus)
        page_diving = "Page diving" in options
        oops: list[str] = []

        # child pages (#getKids is a pre-order walk of SortedChildren)
        pages = descendants(self.src, root)
        all_desc = len(pages)

        # initial groupings: first-level "folder" pages
        folders = self.src.children(root)
        if [p.id for p in folders] != [p.id for p in pages]:
            if any(_has_table(p.body) for p in folders):
                folders = []
        if [p.id for p in folders] == [p.id for p in pages]:
            folders = []
        if not folders and page_diving:
            oops.append("Page diving limited due to lack of page hierarchy in the source.")
        folder_ids = {p.id for p in folders}

        # throw out pages without tables; then invalid / multiple tables
        valid: list[Page] = []
        for p in pages:
            if not _has_table(p.body):
                continue
            b = p.body
            ok = True
            first_close = b.find("</table")
            if b.find("<table", first_close) > -1:
                oops.append(f"{p.title} contains multiple tables.")
                ok = False
            if re.fullmatch(r".*(col|row)span=\"(?!1\")\d+\".*", b, re.S):
                oops.append(f"{p.title}'s table has merged cells.")
                ok = False
            if ok:
                valid.append(p)
        pages = valid

        # ---- page diving: categorise pages into sets
        doc = jsub(FIRSTWORD_ALL, KEEP, root.title) if page_diving else ""
        sets: list[str] = []
        set_map: dict[str, list[Page]] = {}
        setref: dict[str, str] = {}
        if page_diving and folders:
            for page in pages:
                look = page
                lp = self.src.parent(look)
                if (not jmatches(HAS_SPACE, look.title) and jmatches(SAS_OK, look.title)
                        and (lp is None or lp.id not in folder_ids)):
                    look = lp or look
                title = _trim_for(look.title)
                lp = self.src.parent(look)
                parent = _trim_for(lp.title) if lp else ""
                # #lookUp: climb while the candidate categories keep matching
                while title == parent and lp is not None and lp.id not in folder_ids:
                    title = parent
                    look = lp
                    lp = self.src.parent(look)
                    parent = _trim_for(lp.title) if lp else ""
                lp = self.src.parent(look)
                setname = title if (title == parent or lp is None or lp.id not in folder_ids) else parent
                if setname not in sets:
                    sets.append(setname)
                    set_map[setname] = [page]
                else:
                    set_map[setname].append(page)
                setref[page.id] = setname
            if (jmatches(r"(SDTM|SEND|CDASH)IG", doc) and len(sets) == 1
                    and jmatches(DOMAINSPEC, sets[0])):
                sets = ["variables"]
                set_map = {"variables": list(pages)}
                setref = {p.id: "variables" for p in pages}

        # ---- scraping: page content -> normalised table string
        show_breaks = "Show line breaks" in options
        link_diving = "Link diving" in options
        br_plain = " \\n " if show_breaks else " "
        except_ = r"(?!a\b|t[rdh]\b|sup)" if link_diving else r"(?!t[rdh]\b|sup)"
        elems_except = r"</?" + except_ + r"\w+[^>]*>"
        extra_br = r"(?<=<t[dh]>)" + re.escape(br_plain) + "|" + re.escape(br_plain) + r"(?=</t[dh]>)"

        table_strings: dict[str, str] = {}
        for page in pages:
            el = get_element(page.body, "<table", "</table>")
            t = el[0] if el else ""
            t = jsub(KEEP_RILINK, KEEP, jsub(KEEP_CDATA, KEEP, t))
            t = jsub(NAMESPACE_ELEMS, "", jsub(AC_PARAMETER, "", t))
            t = jsub(NONHREF_ATTRS if link_diving else ATTRS, "", t)
            t = re.sub(PBREAK, br_plain.replace("\\", "\\\\"), t)
            t = _ol_to_string(t, br_plain)
            t = _ul_to_string(t, br_plain)
            t = re.sub(SQUO, "'", re.sub(DQUO, '"', t))
            if "<" not in t:
                t = de_entity(t)
            t = re.sub(elems_except, "", t)
            t = re.sub(SUP, "", re.sub(FOOTNOTE, "", t))
            t = jsub(KEEPBLANK, KEEP, t)
            t = re.sub(MULTISPACE, " ", re.sub(EXTRABLANK, " ", t))
            t = re.sub(extra_br, "", t)
            if "<" not in t:
                t = de_entity(t)
            table_strings[page.id] = t

        # ---- table rows -> array of arrays
        arrays: dict[str, list[list[str]]] = {}
        for page in pages:
            rows = jsplit(table_strings[page.id].replace("<tr>", ""), "</tr>")
            arrays[page.id] = [jsplit(re.sub(r"<t[dh]>", "", r), r"</t[dh]>") for r in rows]

        # ---- array of arrays -> array of maps
        exclude_sym_cols = "Exclude symbolic columns" in options
        exclude_sym_vals = "Exclude symbolic values" in options
        heading_rows: list[list[str]] = []
        tables: dict[str, list[dict[str, Any]]] = {}
        for page in pages:
            table_l = arrays[page.id]
            if not table_l:
                tables[page.id] = []
                continue
            head, body_rows = table_l[0], table_l[1:]
            heading: list[str] = []
            for n, cell in enumerate(head):
                c = jsub(SLASHSPACE, "", re.sub(MULTISPACE, " ", re.sub(ELEMS, "", cell))).strip()
                ok = not (jmatches(BLANK, c) or c == "")
                if exclude_sym_cols and re.sub(UNWORD, "", c) == "":
                    ok = False
                if not ok:
                    c = NONAME + str(n)
                    if exclude_sym_cols:
                        c = f"<{c}>"
                heading.append(c)
            if heading not in heading_rows:
                heading_rows.append(heading)

            out_rows: list[dict[str, Any]] = []
            for row in body_rows:
                # skip header rows repeated in the body
                norm = []
                for nn, cell in enumerate(row):
                    c = jsub(SLASHSPACE, "", re.sub(MULTISPACE, " ", re.sub(ELEMS, "", cell))).strip()
                    # Velocity: `!$c` is false for "" (empty strings are truthy)
                    if jmatches(BLANK, c):
                        c = f"<{NONAME}{nn}>" if exclude_sym_cols else f"{NONAME}{nn}"
                    if c != "" and exclude_sym_cols and re.sub(UNWORD, "", c) == "":
                        c = f"<{NONAME}{nn}>"
                    norm.append(c)
                if len(norm) == len(heading) and norm == heading:
                    continue
                row_m: dict[str, Any] = {}
                for n, cell in enumerate(row):
                    if n >= len(heading):
                        break
                    ok = not (jmatches(BLANK, cell) or cell == "")  # $null was bound to ''
                    if exclude_sym_vals and re.sub(UNWORD, "", cell) == "":
                        ok = False
                    if exclude_sym_cols and jmatches(NONAMECHECK, heading[n]):
                        ok = False
                    if ok:
                        val: Any = cell
                        if link_diving:
                            val = self._link_dive(cell, heading[n])
                        row_m[heading[n]] = val
                out_rows.append(row_m)
            tables[page.id] = out_rows

        result = ScrapeResult(root, destination, options, pages, tables, heading_rows, sets, set_map,
                              oops, [], all_desc)
        if options:
            self._adjust_for_destination(result, doc, setref, folders)
        return result

    # ---- link diving -------------------------------------------------------
    def _a_to_string(self, what: str) -> str:
        wikiurl = re.escape(self.wiki_base_url) + ".*" if self.wiki_base_url else None
        while "<a href" in what:
            link = jsub(KEEPLINK, KEEP, what)
            text = jsub(KEEPLINKTEXT, KEEP, what)
            if link == text or (wikiurl and jmatches(wikiurl, link)):
                what = re.sub(AELEMS, "", what).strip()
            else:
                pre = re.sub(r"<a href.*$", "", what, count=1)
                post = re.sub(r"^.*?</a>", "", what, count=1)
                what = f"{pre}{text} ({link}){post}"
        return what

    @staticmethod
    def _a_to_ct(what: str) -> dict[str, str]:
        code_m: dict[str, str] = {}
        if "<a href" in what:
            what = jsub(PARENLINK1, PARENLINK2, what)
            link = jsub(KEEPLINK, KEEP, what)
            what = re.sub(AELEMS, "", what).strip()
            if jmatches(CCODE, link):
                code_m["NCI Code"] = jsub(CCODE, KEEP, link)
            code_m["URL"] = link
        if jmatches(UNWORD, what):
            code_m["symbol"] = what
            if jmatches(r"\*", what):
                code_m["symbol meaning"] = "May be subject to controlled terminology"
        elif jmatches(NCILIST, what):
            code_m["CDISC/NCI Short Name"] = jsub(NCILIST, KEEP, what).strip()
        else:
            code_m["value"] = what
        return code_m

    def _link_dive(self, cell: str, heading: str) -> Any:
        return self._a_to_ct(cell) if jmatches(CODELIST_COL, heading) else self._a_to_string(cell)

    # ---- page diving / sequencing / table walking ---------------------------
    def _adjust_for_destination(self, res: ScrapeResult, doc: str, setref: dict[str, str],
                                folders: list[Page]) -> None:
        opts = res.options
        root = res.root
        class_count: dict[str, int] = {}
        reset: list[Page] = []
        renamesets: list[str] = []
        # Velocity variables that leak between iterations of the page loop
        state: dict[str, Any] = {"dataset": None, "obsclass": None, "prematch": None,
                                 "domainpre": None, "domainpre_display": None}

        for page in res.pages:
            table = res.tables[page.id]
            more: dict[str, Any] | None = None
            if "Page diving" in opts:
                more = {}
                if jmatches("ADaM.*", doc):
                    self._setup_adam(page, root, setref, more, state)
                elif jmatches("(SDTM|SEND).*", doc):
                    self._setup_sdtm(page, root, doc, res.destination, more, state)
                # CDASH: nothing to add ("Doesn't exist yet" in the macro)

            o = 0
            if "Sequencing" in opts:
                ds, oc = state["dataset"], state["obsclass"]
                # FIX: a page named after a variable role (Identifiers, Timing, Qualifiers,
                # Topic) starts its own numbering. The repo macro carried one count across
                # all such pages of a class (so SDTM v3.0 Timing continued at 22 after the
                # Identifiers); the macro installed on the wiki restarted each one at 1,
                # which is what the published standards use.
                role_page = jmatches(VARIABLE_ROLE, _trim_obs(page.title))
                if vt(ds) or not vt(oc) or oc not in class_count or role_page:
                    o = 0
                else:
                    o = class_count[oc]

            for row in table:
                if "Sequencing" in opts:
                    o += 1
                    row["Seq. for Order"] = o
                if "Table walking" in opts:
                    key = None
                    for k in list(row.keys()):
                        if jmatches(r"Variable(\s*Name)?", k):
                            key = k
                    if key is not None:
                        var = row[key]
                        added = False
                        prematch, domainpre = state["prematch"], state["domainpre"]
                        if vt(prematch) and jmatches(prematch, var):
                            if var not in NOSTRIP:
                                var = var[2:]
                            if vt(domainpre):
                                row["Domain Prefix"] = state["domainpre_display"]
                                added = True
                        if not added and var in NOSTRIP and vt(domainpre):
                            row["Domain Prefix"] = state["domainpre_display"]
                        row["Variable Name (no prefix)"] = var
                if more:
                    for k, v in more.items():
                        row.setdefault(k, v)

            if "Sequencing" in opts and vt(state["obsclass"]):
                class_count[state["obsclass"]] = o

            if vt(state["dataset"]) and res.sets:
                setname = setref.get(page.id, "")
                if not jmatches(r"(?i)variables?", setname):
                    if setname not in renamesets:
                        renamesets.append(setname)
                    reset.append(page)

        # page recategorisation: dataset specs are "variables"
        if reset:
            reset_ids = {p.id for p in reset}
            for s in renamesets:
                lst = list(res.set_map.get(s, []))
                if all(p.id in reset_ids for p in lst):
                    if s in res.sets:
                        res.sets.remove(s)
                    res.set_map.pop(s, None)
                    newlist = lst
                else:
                    newlist = [p for p in reset if p in lst]
                    res.set_map[s] = [p for p in lst if p.id not in reset_ids]
                res.set_map.setdefault("variables", [])
                if res.set_map["variables"] is not newlist:
                    res.set_map["variables"] = res.set_map["variables"] + [p for p in newlist]
            if "variables" not in res.sets:
                res.sets.append("variables")

    def _setup_adam(self, page: Page, root: Page, setref: dict[str, str], more: dict, state: dict) -> None:
        dataset: Any = False
        if jmatches(ADAM_SAS, page.title):
            dataset = jsub(ADAM_SAS, KEEP, page.title)
            more["Dataset Name"] = dataset
        state["dataset"] = dataset
        if setref:
            setname = setref.get(page.id)
        elif vt(dataset) and dataset and jmatches(r"(?i).*\bdataset metadata\b.*", page.title):
            setname = ""
        else:
            setname = "variables"
        if setname is not None and jmatches(r"(?i)variables?", setname):
            classname = ""
            parent = self.src.parent(page)
            if jmatches(ADAM_CLASS, page.title):
                classname = jsub(ADAM_CLASS, KEEP, page.title)
            if classname == "" and parent is not None and parent.id != root.id and jmatches(ADAM_CLASS, parent.title):
                classname = jsub(ADAM_CLASS, KEEP, parent.title)
            if classname == "" and jmatches(ADAM_CLASS, root.title):
                classname = jsub(ADAM_CLASS, KEEP, root.title)
            if classname != "":
                more["Class"] = classname
            agroup = re.sub(TABLE_NONUMBER, "", re.sub(TABLE_NUMBER, "", page.title))
            agroup = re.sub(setname, "", agroup)  # the macro used setname as a regex
            if classname:
                agroup = re.sub(classname, "", agroup)
            if agroup != "":
                more["Variable Grouping"] = agroup

    def _setup_sdtm(self, page: Page, root: Page, doc: str, destination: str | None,
                    more: dict, state: dict) -> None:
        dataset: Any = False
        look = page
        if jmatches(SAS_OK, look.title) and not jmatches(AP, look.title):
            dataset = jsub(SAS_OK, KEEP, look.title)
        display = "NS--" if dataset == "NS" else dataset
        if vt(dataset) and dataset is not False:
            more["Dataset Name"] = display

        domainpre: Any = False
        if dataset is not False:
            domainpre = dataset
            if jmatches(AP_SAS, domainpre):
                domainpre = jsub(AP_SAS, KEEP, domainpre)
            if not jmatches(TWOCHARA, domainpre):
                domainpre = ""  # Velocity: "" is still truthy
        prematch = (domainpre + ANY) if (domainpre is not False and vt(domainpre)) else ("--" + ANY)
        domainpre_display = "NS--" if domainpre == "NS" else domainpre

        def up(p: Page) -> Page:
            par = self.src.parent(p)
            return par if par is not None else p

        def parent_is_root(p: Page) -> bool:
            par = self.src.parent(p)
            return par is None or par.id == root.id

        if dataset is not False and not parent_is_root(look):
            look = up(look)
        if jmatches(r"(SDTM|SEND)IG", doc) and dataset is False and not parent_is_root(look):
            look = up(look)
        obspre = ""
        if jmatches(AP, look.title) or (isinstance(dataset, str) and jmatches(AP_SAS, dataset)):
            obspre = "Associated Persons "
        if obspre != "":
            if not parent_is_root(look):
                look = up(look)
            if jmatches(SAS_OK, look.title) and not parent_is_root(look):
                look = up(look)
        obsmid = _trim_obs(look.title)
        obssuf = ""
        if obsmid != "" and not parent_is_root(look):
            obssuf = "-" + _trim_obs(up(look).title)
        obsclass = "All Classes" if jmatches(VARIABLE_ROLE, obsmid) else obsmid
        if destination:
            if dataset is False:
                obsclass = obsclass + obssuf
            if obspre != "":
                obsclass = obspre.strip()
        if jmatches(DOMAIN_SPECIFIC, obsclass):
            obsclass = ""
        if vt(obsclass):
            more["Observation Class"] = obsclass
        if jmatches(VARIABLE_ROLE, obsmid):
            more["Role"] = jsub(VARIABLE_ROLE, KEEP, obsmid)

        state.update(dataset=dataset, obsclass=obsclass, prematch=prematch,
                     domainpre=domainpre, domainpre_display=domainpre_display)


def _has_table(body: str) -> bool:
    return "<table" in body and "</table>" in body


def _ol_to_string(what: str, br_plain: str) -> str:
    guard = 0
    while "<ol" in what and guard < 1000:
        guard += 1
        el = get_element(what, "<ol>", "</ol>")
        if el is None:
            break
        ol, a, b = el
        items = jsplit(re.sub(OLI_EXTRA, "", ol), "</li>")
        s = "".join(f"{i}. {item}{br_plain}" for i, item in enumerate(items, 1))
        what = what[:a] + br_plain + s + what[b:]
    return what


def _ul_to_string(what: str, br_plain: str) -> str:
    guard = 0
    while "<ul" in what and guard < 1000:
        guard += 1
        el = get_element(what, "<ul>", "</ul>")
        if el is None:
            break
        ul, a, b = el
        ul = re.sub(ULI_EXTRA, "", ul).replace("<li>", br_plain + "* ")
        what = what[:a] + ul + br_plain + what[b:]
    return what


def raw_view(res: ScrapeResult, level: str) -> str:
    """``raw=page|string|array|map`` troubleshooting views (plain text)."""
    if level == "page":
        if res.sets:
            return "\n".join(f"{s} ({len(res.set_map.get(s, []))}): " + ", ".join(p.title for p in res.set_map.get(s, []))
                             for s in res.sets)
        return "\n".join(p.title for p in res.pages)
    return "\n".join(f"{p.title}: {java_list(res.tables[p.id])}" for p in res.pages)
