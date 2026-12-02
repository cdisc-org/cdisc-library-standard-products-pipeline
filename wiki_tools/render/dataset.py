"""Ports of the example-dataset macros: ``dataset2``, ``definexmltable``,
``rowcaps`` and ``dataset-wrap``.

These macros communicate through HTML comments: ``dataset2`` and
``definexmltable`` emit ``<!-- Key: value ! -->`` notes (domain, variables
used, NSVs, parent dataset...) that ``dataset-wrap`` reads to cross-check the
dataset against its metadata. The ports keep that contract, so the same
wrapping works when ``bake`` renders inner macros first.
"""
from __future__ import annotations

import re

from ..storage import as_bool, box, get_element

BLANK = r"(\xa0|&nbsp;|<br ?/?>)"
ELLIPSIS = r"\.{3}|&hellip;|…"
ELEMS = r"</?\w+[^>]*>"
NONT_ELEMS = r"</?(?!t[dhr]|br\b)[\w:]+[^>]*>"
ATTRS = r' [\w:-]+="[^"]*"(?=[^<]*>)'
MERGED = r'(col|row)span="(?!1")\d+"'
COMMENTS = r"<!--([^-]*(?!-->)-)*[^-]*-->"
DASHDASH = r"(?<!<!)--(?!>)"
DDFIX = "&#45;&#45;"
JIRA_SF = r'<ac:structured-macro[^>]*ac:name="jira".*?</ac:structured-macro>'
NUMBERS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def _fm(p, s) -> bool:
    return isinstance(s, str) and re.fullmatch(p, s, re.S) is not None


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(BLANK, " ", re.sub(ELEMS, "", s))).strip()


def _rows_cells(table: str) -> list[list[str]]:
    t = re.sub(r"</?(col|t(able|body|foot|head))[^>]*>", "", table)
    t = re.sub(r"<tr[^>]*>", "", t)
    rows = re.split("</tr>", t)
    while rows and rows[-1].strip() == "":
        rows.pop()
    out = []
    for r in rows:
        cells = re.split(r"</t[dh]>", re.sub(r"<t[dh][^>]*>", "", r))
        while cells and cells[-1].strip() == "":
            cells.pop()
        out.append([c.strip() for c in cells])
    return out


def _warning(keys: list[str], messages: dict, title_one: str, title_many: str | None = None) -> str:
    if not keys:
        return ""
    if len(keys) > 1:
        inner = "<ul>" + "".join(f"<li>{messages[k]}</li>" for k in keys) + "</ul>"
    else:
        inner = f"<p>{messages[keys[0]]}</p>"
    return box(inner, "note", title_many if (title_many and len(keys) > 1) else title_one)


def _mark_merged(html: str) -> str:
    html = re.sub(r'(<t[dh][^>](row|col)span="[2-9]\d*"[^>]*class=")', r"\1mark ", html)
    html = re.sub(r'(<t[dh][^>]*class=")([^>]*(row|col)span="[2-9])', r"\1mark \2", html)
    return re.sub(r'(<t[dh](?![^>]*class=")[^>]*(row|col)span="[2-9]\d*")', r'\1 class="mark" ', html)


def _about_comments(about: dict) -> str:
    return "".join(f"<!-- {k}: {v} ! -->" for k, v in about.items())


def _plain_list(items) -> str:
    return ", ".join(str(i) for i in items)


# ------------------------------------------------------------------ dataset2

def dataset2(body: str = "", tableid: str = "", hi1: str = "", hi1style: str = "", hi2: str = "",
             hi2style: str = "", hi3: str = "", hi3style: str = "", sup: bool | str = False,
             page_title: str = "", **_) -> str:
    """``{dataset2}``: format an example dataset table, validate it, and
    expose its domain/variables to ``{dataset-wrap}``."""
    body = re.sub(DASHDASH, DDFIX, re.sub(COMMENTS, "", body or ""))
    tid = ""
    if tableid:
        pt = re.sub(r"[^a-zA-Z0-9]", "", page_title)
        tid = (pt + "-" if pt else "") + re.sub(r"[^a-zA-Z0-9]", "", tableid)

    # ---- highlighting setup
    hl: list[dict] = []
    if tid:
        for n, (p1, p2) in enumerate(((hi1, hi1style), (hi2, hi2style), (hi3, hi3style)), 1):
            h = {"n": n, "rows": [], "vars": [], "cols": None, "style": None}
            if p1 and p2:
                for item in [x.strip() for x in re.split(r"[;,]", p1)]:
                    if _fm(r"(?i)(row )?\d+", item):
                        h["rows"].append(int(re.sub(r"(?i)row ", "", item)))
                    elif _fm(r"--\w+", item):
                        h["vars"].append(re.sub(DASHDASH, DDFIX, item))
                    elif _fm(r"\w+", item):
                        h["vars"].append(item)
                if h["vars"] or h["rows"]:
                    high = p2.lower().strip()
                    if high == "bold":
                        h["style"] = "{font-weight:bold;}"
                    elif high == "break" and not h["vars"]:
                        h["style"] = "{border-bottom-width:3px;}"
                    elif (_fm(r"[a-z]+", high) or _fm(r"#([0-9a-f]{3}){1,2}", high)
                          or _fm(r"(?i)(rgb|hsl)a?\( *\d{1,3}%?(, *\d{1,3}%?){2}(, *[01]?(\.\d+)?)? *\)", high)):
                        h["style"] = "{background-color:" + high + ";}"
                if h["style"]:
                    if h["vars"]:
                        h["cols"] = []
                    h["style"] = f"#{tid}.dataset .highlight-{n}{h['style']}"
            hl.append(h)
    has_highlight = any(h["style"] for h in hl)

    oops: list[str] = []
    notes: list[str] = []
    about: dict = {}
    warn: list[str] = []
    table_html = None
    el = get_element(body, "<table", "</table>")
    has_table = False
    if el:
        table_html, a, b = el
        untable = body[:a] + body[b:]
        if "<table" in untable:
            warn.append("multiple tables")
        elif re.sub(ELEMS, "", re.sub(BLANK, " ", untable)).strip():
            warn.append("extra content")
        if table_html.find("<table", 1) > -1:
            warn.append("nested tables")
        if re.search(MERGED, table_html):
            warn.append("merged cells")
        has_table = not warn
    if not warn and "<table" not in body:
        warn.append("no table in body")

    if not has_table:
        warn_m = {
            "multiple tables": "Please place only one table inside the macro.",
            "extra content": "This Dataset macro must contain only one Wiki table. Any extra content, like text before "
                             "or after the Wiki table, prevents it from working properly. Move the extra content outside "
                             "the Dataset macro.",
            "nested tables": "Please do not place tables inside the table.",
            "merged cells": "The table contains merged cells. Please unmerge them.",
            "no table in body": "This Dataset macro must contain only one Wiki table. Any extra content, like text "
                                "before or after the Wiki table, prevents it from working properly. Move the extra "
                                "content outside the Dataset macro.",
        }
        w = _warning(warn, warn_m, "Unable to render dataset table")
        return w + (_mark_merged(body) if "merged cells" in warn else body)

    if '<span class="jira-issue' in table_html or 'data-macro-name="jira"' in table_html or 'ac:name="jira"' in table_html:
        notes.append("has jira")
    table_l = _rows_cells(table_html)
    copy_src = re.sub(JIRA_SF, "", table_html)
    copy_src = re.sub(r"\s+", " ", re.sub(ATTRS, "", re.sub(NONT_ELEMS, "", copy_src)))
    copy = _rows_cells(copy_src)
    head_l, copy = copy[0], copy[1:]

    rowcheck = _clean(head_l[0]).lower() if head_l else ""
    has_row = rowcheck == "row" or rowcheck == "" or _fm(BLANK, rowcheck)
    about["Row column"] = "true" if has_row else "false"
    about["Row count"] = len(copy)
    is_template = has_row and not all(_fm(r"\d+", r[0] if r else "") for r in copy)
    a = 1 if has_row else 0
    b = len(head_l) - 1

    dups: dict[int, str] = {}
    empties: list[int] = []
    spacers: list[int] = []
    domain = None
    domain_column = None
    title = ""
    for n in range(a, b + 1):
        this = _clean(head_l[n])
        if not _fm(ELLIPSIS, this) and (this == "" or _fm(BLANK, this)):
            col_has = any(_clean(r[n]) if n < len(r) else "" for r in copy)
            (empties if col_has else spacers).append(n)
        if this and not _fm(BLANK, this):
            for m in range(n + 1, b + 1):
                that = _clean(head_l[m])
                if that and this == that:
                    dups[n] = this
                    break
            if not is_template and this == "DOMAIN" and copy:
                dom = copy[0][n] if n < len(copy[0]) else ""
                col = [r[n] if n < len(r) else "" for r in copy]
                if all(_fm(re.escape(dom), c) for c in col):
                    if not _fm(BLANK, dom) and dom:
                        about["Domain"] = dom
                        title = dom.lower() + ".xpt"
                else:
                    oops.append("multi domain")
                    domain_column, dcol = n, col
            for h in hl:
                if h["cols"] is not None and this in h["vars"]:
                    h["cols"].append(n)

    dups_list = ""
    if dups:
        oops.append("dup var")
        d_vals = list(dict.fromkeys(dups.values()))
        dups_list = _plain_list(d_vals)
    if empties:
        oops.append("missing var")
    spacer = spacers[0] if spacers else None
    if spacers and (len(spacers) > 1 or spacers[0] == len(head_l) - 1):
        oops.append("extra column")
    domain_list = ""
    if domain_column is not None:
        uniq = list(dict.fromkeys(dcol))
        counts = {d: dcol.count(d) for d in uniq}
        top = max(counts.values())
        winners = [d for d in uniq if counts[d] == top]
        domain = winners[0] if len(winners) == 1 else "(" + "|".join(map(re.escape, winners)) + ")"
        domain_list = _plain_list(uniq)

    var_list, nsv_list = [], []
    for n in range(a, b + 1):
        v = re.sub(ELLIPSIS + "|" + BLANK, "", re.sub(r"\s+", " ", re.sub(BLANK, " ", head_l[n]))).strip()
        v = re.sub(ELEMS, "", v).strip()
        if v:
            target = nsv_list if (spacer is not None and n > spacer) else var_list
            if v not in target:
                target.append(v)
    if var_list:
        about["Variables used"] = _plain_list(var_list)
    if nsv_list:
        about["NSVs used"] = _plain_list(nsv_list)
    comments = _about_comments(about)

    # ---- rebuild
    c, d = len(table_l) - 1, len(table_l[0]) - 1
    for h in hl:
        if h["style"]:
            if not h["rows"]:
                h["rows"] = list(range(1, c + 1))
            if not h["vars"]:
                h["cols"] = list(range(0, d + 1))
    iformat = r"([abisu]|strong|em|su[pb]|code)\b"
    if as_bool(sup):
        iformat = r"([abisu]|strong|em|code)\b"
    if1, if2 = f"(<{iformat}[^>]*>)", f"(?=</{iformat}>)"
    bformat = r"(li|h\d|pre|blockquote)\b"
    bf1, bf3 = f'(<{bformat}[^>]*class=")', f'(<{bformat}(?![^>]*class="))'
    x1 = r'(<\w+\b[^>]*style="[^"]+"[^>]* class=")'
    x2 = r'(<\w+\b[^>]* class=")([^>]*style="[^"]+")'
    x3 = r'(<\w+\b(?![^>]* class=")[^>]*style="[^"]+")'
    fcheck = r'.*<(\w+\b[^>]*style="[^"]+"|' + iformat.replace("abisu", "bisu") + "|" + bformat + r").*"
    nbsp_count = 0
    rows_html = ""
    for ai, cells in enumerate(table_l):
        row = ""
        for bi, cell in enumerate(cells):
            classes: list[str] = []
            tag = "th" if (ai == 0 or (has_row and bi == 0)) else "td"
            if ai == 0:
                if "missing var" in oops and bi in empties:
                    classes.append("mark")
                if "dup var" in oops and bi in dups:
                    cell = re.sub("(" + re.escape(_clean(cell)) + ")(?![^<]*>)", r"<mark>\1</mark>", cell)
            if has_row and bi == 0:
                classes.append("rowcol")
            if "extra column" in oops and bi in spacers:
                classes.append("mark")
            if "extra column" not in oops and "dup var" not in oops and spacer is not None:
                if bi == spacer:
                    classes.append("nsv-spacer")
                elif bi > spacer:
                    classes.append("nsv")
            if ai > 0 and "multi domain" in oops and bi == domain_column:
                val = _clean(cell)
                if not _fm(domain, val):
                    cell = re.sub("(" + re.escape(val) + ")(?![^<]*>)", r"<mark>\1</mark>", cell)
            text_only = re.sub(r"\s+", " ", re.sub(ELEMS, "", cell)).strip()
            if not is_template and not _fm(BLANK, re.sub(ELEMS, "", cell)):
                if text_only and _fm(r".*(</(p|div)>\s*<(p|div|)\b|<br ?/?>).*", cell):
                    classes.append("mark")
                    if "has break" not in oops:
                        oops.append("has break")
                if not _fm(BLANK, re.sub(NONT_ELEMS, "", cell)):
                    nbsp_count += len(re.findall(r"\xa0|&nbsp;", cell))
                    cell = re.sub(r"((\xa0|&nbsp;)+)", r"<mark>\1</mark>", cell)
                if _fm(fcheck, cell) and "has formatting" not in oops:
                    oops.append("has formatting")
                if _fm(r".*<a\b.*", cell) and "has link" not in oops:
                    oops.append("has link")
                cell = re.sub(bf3, r'\1 class="mark" ', re.sub(bf1, r"\1mark ",
                              re.sub(if2, "</mark>", re.sub(if1, r"\1<mark>", cell))))
                cell = re.sub(x3, r'\1 class="mark" ', re.sub(x2, r"\1mark \2", re.sub(x1, r"\1mark ", cell)))
            for h in hl:
                if h["style"] and ai in h["rows"] and h["cols"] is not None and bi in h["cols"]:
                    classes.append(f"highlight-{h['n']}")
            cls = f' class="{" ".join(classes)}"' if classes else ""
            style = ""
            if "nsv-spacer" in classes:
                style = ' style="background-color:transparent;min-width:0.5em"'
            elif "nsv" in classes and tag == "th":
                style = ' style="background-color:#000;color:#fff"'
                cell = f'<span style="color:#fff">{cell}</span>'
            row += f"<{tag}{cls}{style}>{cell}</{tag}>"
        rows_html += f"<tr>{row}</tr>"
    id_attr = f' id="{tid}"' if tid else ""
    table_out = f'<table class="dataset"{id_attr}><tbody>{rows_html}</tbody></table>'
    title_html = f'<p class="table-title"><em>{title}</em></p>' if title else ""

    note_m = {"has jira": "When the JIRA issue(s) present in the dataset have been resolved, and their resolution has "
                          "been confirmed by governance, please remove them.",
              "has nbsp": "There is a leading, trailing, or non-breaking space in the dataset.",
              "disable highlighting": "Could not apply highlighting."}
    oops_m = {"multi domain": f"There seem to be multiple domains ({domain_list}) present in the dataset.",
              "dup var": f"There is a duplicate variable ({dups_list}) in the dataset.",
              "missing var": "There seems to be a variable name missing in the heading row.",
              "extra column": "Please remove extraneous empty columns.",
              "has break": "Please remove all paragraph and/or line breaks.",
              "has formatting": 'Please remove all formatting (see <ac:link><ri:page ri:content-title="How to Clear '
                                'Formatting" ri:space-key="SUP"/></ac:link>).',
              "has link": "Please remove all hyperlinks from the dataset."}
    if "dup var" in oops and len(set(dups.values())) > 1:
        n = len(set(dups.values()))
        oops_m["dup var"] = oops_m["dup var"].replace("is a", f"are {NUMBERS.get(n, n)}").replace("variable", "variables")
    if "missing var" in oops and len(empties) > 1:
        oops_m["missing var"] = (oops_m["missing var"].replace("seems", "seem")
                                 .replace("a variable name", "some variable names"))
    if oops:
        msg = "</li><li>".join(oops_m[o] for o in oops)
        if has_highlight:
            notes.append("disable highlighting")
            table_out = re.sub(r' ?\bhighlight-[123]\b(?=[^<>"]*"[^<]*>)', "", table_out)
            note_m["disable highlighting"] = f"<p>{note_m['disable highlighting']}</p><ul><li>{msg}</li></ul>"
        else:
            notes.append("oops")
            note_m["oops"] = msg
    if nbsp_count:
        notes.append("has nbsp")
        if nbsp_count > 1:
            note_m["has nbsp"] = (note_m["has nbsp"].replace("space", "spaces")
                                  .replace("is a", f"are {NUMBERS.get(nbsp_count, nbsp_count)}"))
    for k in ("oops", "disable highlighting"):
        if len(notes) > 1 and k in notes:
            notes.remove(k)
            notes.append(k)
    warning = ""
    if notes:
        if len(notes) > 1:
            inner = "<ul>" + "".join(f"<li>{note_m[k]}</li>" for k in notes) + "</ul>"
        else:
            inner = note_m[notes[0]]
            inner = f"<ul><li>{inner}</li></ul>" if (notes == ["oops"] and len(oops) > 1) else f"<p>{inner}</p>"
        warning = box(inner, "note", "Dataset messages" if "<li>" in inner else "Dataset message")
    style = ""
    if has_highlight and "disable highlighting" not in notes:
        style = '<style type="text/css">/*<![CDATA[*/ ' + " ".join(h["style"] for h in hl if h["style"]) + " /*]]>*/</style>"
    return style + comments + title_html + table_out + warning


# ------------------------------------------------------------ definexmltable

def definexmltable(body: str = "", Name: str = "", Dataset: str = "", OID: str = "", Level: str = "",
                   Purpose: str = "", Multiple: bool | str = False, Custom: bool | str = False,
                   Example: bool | str = False, Extra: str = "", page_title: str = "", **_) -> str:
    """``{definexmltable}``: format a sample define.xml metadata table and title it."""
    level_p = Level or "Other"
    purpose_p = Purpose or "Other"
    dset = Dataset.strip() if Dataset else None
    name = Name.strip() if Name else None
    oid = OID.strip() if OID else None
    body = body or ""
    blind = "confiforms-table" in body
    warn: list[str] = []
    has_table = False
    table = pre = post = None
    head: list[str] = []
    first: list[str] = []
    columns: dict[str, list[str]] = {}
    check = ""
    ref = ""
    if not blind:
        bh = re.sub(COMMENTS, "", body)
        el = get_element(bh, "<table", "</table>")
        if el:
            table, a, b = el
            pre, post = bh[:a], bh[b:]
            if not re.search(MERGED, table) and table.find("<table", 1) == -1 and post.find("<table", 1) == -1:
                has_table = True
                cp = re.sub(JIRA_SF, "", table)
                cp = re.sub(r'<span class="jira-issue.*?</span>', "", cp)
                cp = re.sub(r"</p>\s*<p[^>]>|<br */?>", " ", cp)
                cp = re.sub(r"\s+", " ", cp)
                cp = re.sub(r"</(?!t[dhr]\b)[^>]*>|<\w+[^>]*>", "", cp)
                rows = [r for r in re.split("</tr>", cp)]
                while rows and rows[-1].strip() == "":
                    rows.pop()
                split = lambda r: [c.strip() for c in re.split(r"</t[dh]>", r) if True]
                head = [c for c in split(rows[0])]
                while head and head[-1] == "":
                    head.pop()
                main = []
                for r in rows[1:]:
                    cells = split(r)
                    first.append(cells[0] if cells else "")
                    main.append(cells)
                for i, h in enumerate(head):
                    columns[h] = [r[i] if i < len(r) else "" for r in main]
                check = "[" + ", ".join(re.sub(r"\s+", " ", re.sub(r"\xa0|&nbsp;", " ", h)) for h in head) + "]"
                ref = first[0].strip() if first else ""
    if table and not has_table:
        if "<table" in (post or ""):
            warn.append("multiple tables")
        if table.find("<table", 1) > -1:
            warn.append("nested tables")
        if re.search(MERGED, table):
            warn.append("merged cells")
    extra_cols: list[int] = []
    if Extra and has_table:
        for x in re.split(r"[,;]", Extra):
            x = x.strip()
            extra_cols += [i for i, h in enumerate(head) if re.fullmatch("(?i)" + re.escape(x), h)]

    level = None
    calc_lvl = None
    if has_table:
        if "Where" in head:
            level = "Value"
        elif _fm(r".*\bVariable\b.*\bLabel\b.*", check):
            level = "Variable"
        elif head and _fm(r"Dataset\b.*", head[0]):
            level = "Dataset"
        elif len(head) == 2 and "Metadata" in head:
            level = "Result"
        elif len(head) < 4 and _fm(r"(?i).*\b(code(?! ?list)|dictionary).*", check):
            level = "Codelist"
        elif head and head[0] == "Method":
            level = "Method"
        elif _fm(r".*\bComment.*", check):
            level = "Comment"
        if level_p == "Other":
            level_p = level or "Other"
        if not level and level_p == "Other":
            warn.append("whatis")
    if not level:
        level = level_p
    elif level != level_p:
        calc_lvl, level = level, level_p
        warn.append("level mismatch")

    def ttype(l):
        if l is None:
            return ""
        return {"Codelist": "controlled terminology", "Result": "results metadata",
                "Comment": "comments"}.get(l, l.lower() + "-level metadata")
    tabletype, calctt = ttype(level), ttype(calc_lvl)

    multiple = as_bool(Multiple)
    if has_table:
        if level in ("Dataset", "Variable") and len(first) > 1:
            multiple = True
        if level == "Value" and any(v != ref for v in first):
            multiple = True

    purpose = None
    inwhere = ""
    calcpurp = None
    if level == "Dataset" and has_table and "Purpose" in head:
        ps = list(dict.fromkeys(columns.get("Purpose", [])))
        if len(ps) > 1:
            warn.append("mixed purpose")
        elif len(ps) == 1:
            purpose = "Analysis" if _fm("(?i)analysis", ps[0]) else ("Tabulation" if _fm("(?i)tabulation", ps[0]) else None)
        if purpose and purpose_p == "Other":
            purpose_p = purpose
        if purpose:
            inwhere = "given in the table"
    if multiple or level != "Dataset":
        if not purpose or purpose != purpose_p:
            inwhere = "specified in the Purpose parameter"
        if not purpose:
            purpose = purpose_p
        elif purpose != purpose_p:
            calcpurp, purpose = purpose, purpose_p
            warn.append("purpose mismatch")
    if purpose == "Other" and level in ("Variable", "Value") and dset:
        purpose = "Analysis" if dset.startswith("AD") else "Tabulation"
    if not purpose and level == "Dataset" and not multiple:
        purpose = ("Analysis" if ref.startswith("AD") else "Tabulation") if has_table else "Analysis"
    if level == "Result" and purpose_p == "Other":
        purpose = "Analysis"
    custom = as_bool(Custom) and purpose == "Tabulation"
    defaulted: list[str] = []
    if not dset:
        defaulted.append("dset")
        dset = "ADXX" if purpose == "Analysis" else "XX"
    nameof = ""
    if level in ("Dataset", "Variable", "Value") and not multiple and has_table:
        if not name:
            name = ref
        elif name != ref:
            warn.append("name mismatch")
            nameof = re.sub(r" .*", "", head[0]).lower()
    if not name or _fm(r"(\xa0|&nbsp;)", name):
        defaulted.append("name")
        if level in ("Codelist", "Result"):
            name = "Untitled"
        elif level in ("Variable", "Value"):
            name = dset + "VAR"
        else:
            name = "ADXX" if purpose == "Analysis" else "XX"
    if not oid and level == "Codelist":
        oid = name.upper() if " " not in name else "".join(w[:1] for w in name.split(" ") if w)

    purple = d_name = isnot = None
    if purpose != "Other":
        if level == "Dataset" and has_table:
            aset = [v for v in first if v.startswith("AD")]
            tset = [v for v in first if not v.startswith("AD") and not _fm(r"(\xa0|&nbsp;)", v)]
            if aset and tset:
                if "mixed purpose" not in warn:
                    warn.append("mixed purpose")
            else:
                if aset:
                    purple, d_name = "Analysis", aset[0]
                if tset:
                    purple, d_name = "Tabulation", tset[0]
        if level == "Dataset" and not multiple and name:
            d_name, purple = name, ("Analysis" if name.startswith("AD") else "Tabulation")
        if level in ("Variable", "Value") and dset:
            d_name, purple = dset, ("Analysis" if dset.startswith("AD") else "Tabulation")
        if purple:
            if not multiple or level in ("Variable", "Value"):
                if purpose != purple:
                    warn.append("purple")
                isnot = "is" if purple == "Analysis" else "isn&apos;t"
            if level == "Dataset" and multiple and has_table:
                if purpose != purple:
                    warn.append("purples")
                isnot = "have" if purple == "Analysis" else "don&apos;t have"

    about: dict = {}
    if level in ("Variable", "Value") and has_table:
        lst = _plain_list(dict.fromkeys(first))
        if level == "Variable":
            about["NSVs" if custom else "Variables"] = lst
        else:
            about["VLM for"] = lst
    if level in ("Variable", "Value"):
        about["Parent Dataset"] = dset.lower() if "dset" in defaulted else dset
    if level == "Dataset" and not multiple:
        about["Dataset"] = name.lower() if ("name" in defaulted and _fm(r"(AD)?XX", name)) else name
    comments = _about_comments(about)

    title = None
    if level == "Dataset":
        if multiple:
            title = f"{'Custom ' if custom else ''}{purpose} Datasets"
        else:
            title = f"{name} Custom Dataset Metadata" if custom else f"{name} Dataset Metadata"
    if level == "Variable":
        title = f"{dset} NSV Metadata" if custom else f"{dset} Variable Metadata"
        if not multiple:
            title += f" [{name}]"
    if level == "Value":
        title = ("Parameter Value List" if purpose == "Analysis" else "Value Level Metadata") + f" - {dset}"
        if not multiple:
            title += f" [{name}]"
    if level == "Codelist":
        title = "External Dictionaries" if _fm(r".*\b(Dictionary)\b.*", check) else f"{name} [CL.{oid}]"
    if level == "Method":
        title = {"Analysis": "Analysis Derivations", "Tabulation": "Computational Algorithms"}.get(purpose, "Methods")
    if level == "Result":
        title = f"{name} {purpose} Results Metadata"
    if level == "Comment":
        title = "Comments"
    if level == "Variable" and "dset" in defaulted and purpose != "Analysis" and \
            _fm(r"(?i).*\bSpec(ification)?\b.*", page_title):
        title = None
    title_html = ""
    if title:
        if as_bool(Example):
            title = "Example " + title
        title_html = f'<p class="table-title"><strong>{title}</strong></p>'

    out_body = body
    if has_table:
        if not re.sub(ELEMS, "", re.sub(r"\xa0|&nbsp;", " ", pre)).strip():
            pre = ""
        if not re.sub(ELEMS, "", re.sub(r"\xa0|&nbsp;", " ", post)).strip():
            post = ""
        rows = _rows_cells(table)
        header = rows[0]
        hnorm = [_clean(h) for h in header]
        data = "<tr>" + "".join(f'<th class="nonmeta">{h}</th>' if i in extra_cols else f"<th>{h}</th>"
                                for i, h in enumerate(header)) + "</tr>"
        for cells in rows[1:]:
            if [_clean(c) for c in cells] == hnorm:
                continue
            data += "<tr>" + "".join(f'<td class="nonmeta">{c}</td>' if i in extra_cols else f"<td>{c}</td>"
                                     for i, c in enumerate(cells)) + "</tr>"
        out_body = pre + f'<table class="defineMetadata"><tbody>{data}</tbody></table>' + post

    warn_m = {
        "multiple tables": "Please place only one table inside the macro.",
        "nested tables": "Please do not place tables inside the table.",
        "merged cells": "There are merged cells in the table. Please unmerge them.",
        "whatis": 'What kind of metadata is this? Please specify or adjust the heading row to something the macro can '
                  'recognize (see <ac:link><ri:page ri:content-title="Define-XML Metadata Table" ri:space-key="SUP"/>'
                  "</ac:link>).",
        "level mismatch": f"Are you sure this is a {tabletype} table? It looks like a {calctt} table.",
        "mixed purpose": "There appear to be both analysis and tabulation datasets in this table.",
        "purpose mismatch": f"The purpose specified in the Purpose parameter is &quot;{purpose}&quot;, but the purpose "
                            f"given in the table is &quot;{calcpurp}&quot;.",
        "purple": f"The purpose {inwhere} is &quot;{purpose}&quot;, but &quot;{d_name}&quot; {isnot} an analysis "
                  "dataset name.",
        "purples": f"The purpose {inwhere} is &quot;{purpose}&quot;, but the datasets listed in the table {isnot} "
                   "analysis dataset names.",
        "name mismatch": f"The name specified in the Name parameter doesn&apos;t match the name of the {nameof} given "
                         "in the table.",
    }
    if not has_table:
        title_one = title_many = "Unable to render metadata table"
    else:
        title_one, title_many = "Metadata Table Debug Message", "Metadata Table Debug Messages"
    warning = _warning(warn, warn_m, title_one, title_many)
    if "merged cells" in warn:
        out_body = _mark_merged(out_body)
    return (comments + title_html + out_body + warning) if has_table else (warning + out_body)


# ------------------------------------------------------------------- rowcaps

def rowcaps(body: str = "", **_) -> str:
    """``{rowcaps}``: format and lint "Row N: ..." captions under a dataset."""
    body = body or ""
    label_pat = r"(Row( [1-9]\d*|s [1-9]\d*((, |-)[1-9]\d*)+):)"
    has_label = ".*" + label_pat + ".*"
    single_lab, multi_lab = r"Row [1-9]\d*:", r"Rows [1-9]\d*((, |-)[1-9]\d*)+:"
    single_cap = r"^((<[^>]*>)*)(?i:(is|has|does|shows))\b(.*)"
    multi_cap = r"^((<[^>]*>)*)(?i:(are|have|do|show))\b(.*)"
    uncap = r"^((<[^>]*>)*)([a-z])(.*)"
    unpunc1 = r".*[^.!?>](?<!-->)(</\w+>)*($|</(p|div|li)>).*"
    unpunc2 = r"(?<=[^.!?>])(?=(</\w+>)*($|</(p|div|li)>))"
    help_link = '<ac:link><ri:page ri:content-title="Constructing labels for row captions" ri:space-key="TTD"/></ac:link>'
    warn_m = {
        "multiple tables": "Please place only one table inside the macro.",
        "extra content": "Please move all content other than the row captions outside of the macro.",
        "merged cells": "The table contains merged cells. Please unmerge them.",
        "misshapen table": "A table of row captions should be two columns wide: one to identify the applicable rows, "
                           "and one for the caption itself.",
        "narrative": "There seems to be only one row caption. Please rephrase as narrative.",
        "missing label": "Please provide a label for every row caption.",
        "extra label": "Please provide only one label for each caption.",
        "label plus": "Please move all content other than the row caption labels out of the first column of the table.",
        "malformed label": f"Please construct row caption labels as instructed in {help_link}.",
        "number agreement": "Remember to keep number agreement between labels and captions.",
        "missing caption": "Please provide a caption for every row caption label.",
        "capitalize": "Please capitalize the first letter of each row caption.",
        "punctuation": "There seems to be some missing final punctuation.",
        "inline newcall": "Please move all row caption labels into the first column of the table.",
    }
    warn: list[str] = []

    def addw(k):
        if k not in warn:
            warn.append(k)
    has_table = False
    table_l: list[list[str]] = []
    if "Row" not in body:
        return body
    el = get_element(body, "<table", "</table>")
    untable_warn = False
    if el:
        table, a, b = el
        untable = body[:a] + body[b:]
        if "Row" not in table:
            untable_warn = True
            body = body.replace(table, "<!--table-->")
        elif "<table" in untable or table.find("<table", 1) > -1:
            addw("multiple tables")
        elif re.sub(ELEMS, "", re.sub(r"\xa0|&nbsp;", " ", untable)).strip():
            addw("extra content")
        elif re.search(MERGED, table):
            addw("merged cells")
        else:
            t = re.sub(r"</?(col|t(able|body|foot|head))[^>]*>|<t[rdh]\b[^>]*>", "", table)
            rows = re.split("</tr>", t)
            while rows and rows[-1].strip() == "":
                rows.pop()
            for r in rows:
                cells = [c.strip() for c in re.split(r"</t[dh]>", r)]
                while cells and cells[-1] == "":
                    cells.pop()
                table_l.append(cells)
            if not table_l or len(table_l[0]) != 2:
                addw("misshapen table")
            else:
                has_table = True
    if not el or untable_warn:
        t = re.sub(r"<(p|div)\b[^>]*>", "", re.sub(r"<br */?>", "</p><p>", body))
        lines = [x.strip() for x in re.split(r"</(?:p|div)>", t) if x.strip()]
        body = "".join(f"<p>{x}</p>" for x in lines)
        if untable_warn:
            body = body.replace("<!--table-->", table)

    if not has_table:
        return _warning(warn, warn_m, "Unable to render row captions") + body

    if len(table_l) == 1:
        addw("narrative")
    out = ""
    for row in table_l:
        label = re.sub(ELEMS, "", re.sub(r"\xa0|&nbsp;", " ", row[0])).strip()
        cap = row[1] if len(row) > 1 else ""
        if cap.startswith("<p") and cap.find("</p>") + 4 == len(cap):
            cap = re.sub(r"</?p\b[^>]*>", "", cap)
        cap = re.sub(r" (?=</(p|div)>)", "", re.sub(r"\s+", " ", re.sub(r"\xa0|&nbsp;", " ", cap))).strip()
        if label == "":
            addw("missing label")
            lab = '<th class="mark">&nbsp;</th>'
        elif not _fm(label_pat, label):
            if _fm(has_label, label):
                addw("extra label" if re.sub(label_pat, "", label).strip() == "" else "label plus")
                m = "<mark>" + label + "</mark>"
                m = re.sub(label_pat, r"</mark>\1<mark>", m, count=1).replace("<mark></mark>", "")
                lab = f"<th>{m}</th>"
            else:
                addw("malformed label")
                lab = f"<th><mark>{label}</mark></th>"
        else:
            if _fm(single_lab, label) and _fm(multi_cap, cap):
                addw("number agreement")
                label = re.sub(r"(Rows?)", r"<mark>\1</mark>", label)
                cap = re.sub(multi_cap, r"\1<mark>\3</mark>\4", cap)
            if _fm(multi_lab, label) and _fm(single_cap, cap):
                label = re.sub(r"(Rows?)", r"<mark>\1</mark>", label)
                cap = re.sub(single_cap, r"\1<mark>\3</mark>\4", cap)
                addw("number agreement")
            lab = f"<th>{label}</th>"
        if re.sub(ELEMS, "", cap).strip() == "":
            addw("missing caption")
            cel = '<td class="mark">&nbsp;</td>'
        else:
            if _fm(uncap, cap):
                addw("capitalize")
                cap = re.sub(uncap, r"\1<mark>\3</mark>\4", cap)
            if not re.search(r"[一-鿿]", cap) and _fm(unpunc1, cap):
                addw("punctuation")
                cap = re.sub(unpunc2, "<mark>&nbsp;</mark>", cap)
            if _fm(has_label, cap):
                addw("inline newcall")
                cap = re.sub(label_pat, r"<mark>\1</mark>", cap)
            cel = f"<td>{cap}</td>"
        out += f"<tr>{lab}{cel}</tr>"
    data = f'<div class="rowcaps"><table><tbody>{out}</tbody></table></div>'
    return data + _warning(warn, warn_m, "Row Captions Debug Message", "Row Captions Debug Messages")


# --------------------------------------------------------------- dataset-wrap

def dataset_wrap(body: str = "", Name: str = "", Exten: str = ".xpt", Show: bool | str = False, **_) -> str:
    """``{dataset-wrap}``: bundle a dataset with its row captions / metadata
    tables, cross-check names, domains, variables and NSVs, and title it."""
    body = body or ""
    exten = Exten or ".xpt"

    def grab(key, split=None):
        m = re.search(re.escape("<!-- " + key) + r"(.*?)" + re.escape(" ! -->"), body)
        if not m:
            return None
        v = m.group(1)
        return [x.strip() for x in v.split(split)] if split else v

    def grab_all(key, split=None):
        vals = []
        for v in re.findall(re.escape("<!-- " + key) + r"(.*?)" + re.escape(" ! -->"), body):
            for x in ([y.strip() for y in v.split(split)] if split else [v]):
                if x not in vals:
                    vals.append(x)
        return vals

    warn_m = {
        "extra dataset": "Please move additional datasets to separate Dataset Wrapper macros.",
        "missing dataset": "Row captions have been provided, but there doesn&apos;t seem to be a dataset to which the "
                           "row captions would apply.",
        "dataset not in body": "The Data Wrapper macro should be used with a Dataset macro plus at least one of: Row "
                               "Captions, NSV Metadata, or Define-XML Metadata Table. If you only have a dataset and "
                               "want an expandable/collapsible content, use the Expand macro instead.",
        "missing rowcol": "Please add a row column to your dataset.",
        "name vs domain": "",
        "name vs meta": "The value specified in the Name parameter doesn&apos;t match the dataset name(s) specified in "
                        "the metadata.",
        "domain vs meta": "The domain code in the dataset doesn&apos;t match the dataset name specified in the "
                          "datset-level metadata.",
        "dataset mismatch": "The metadata provided aren&apos;t for this dataset.",
        "dataset partial mismatch": "Some of the metadata provided aren&apos;t for this dataset.",
        "multiple datasets": "Metadata have been provided for more than one dataset.",
        "NSV mismatch": "There is a discrepancy between the NSVs used in the dataset and the NSVs listed in the NSV "
                        "metadata table.",
        "missing metadata": "There don&apos;t seem to be any NSV metadata for the NSVs used in the dataset.",
        "missing NSVs": "NSV metadata have been provided, but the dataset doesn&apos;t seem to use any NSVs.",
        "extra vars": "Variable level metadata have been provided for variables that do not appear in the dataset.",
        "extra VLM": "Value level metadata have been provided for variables that do not appear in the dataset.",
    }
    warn: list[str] = []

    def addw(k):
        if k not in warn:
            warn.append(k)

    def rm(k):
        if k in warn:
            warn.remove(k)
    rowcol = (grab("Row column: ") or "") == "true"
    domain = grab("Domain: ")
    domain = domain.upper() if domain else None
    d_vars = grab("Variables used: ", ",")
    d_nsv = grab("NSVs used: ", ",")
    m_name = grab("Dataset: ")
    m_vars = grab("Variables: ", ",")
    m_nsv = grab("NSVs: ", ",")
    m_sets = grab_all("Parent Dataset: ")
    v_vars = grab_all("VLM for: ", ",") or None
    rowcaps_ = ' class="rowcaps' in body
    dataset = ' class="dataset"' in body or ' class="dataset ' in body
    metadata = ' class="defineMetadata' in body
    if ' class="rowcol' in body or " class='rowcol" in body:
        rowcol = True
    if not dataset and not rowcaps_:
        addw("dataset not in body")
    if dataset and len(re.findall(r' class="dataset[" ]', body)) > 1:
        addw("extra dataset")
    show = as_bool(Show)
    name = Name.upper() if Name else None
    rename: list[str] = []
    var_to_nsv = False
    title = ""
    if "extra dataset" in warn:
        show = True
    else:
        if rowcaps_ and not dataset:
            addw("missing dataset")
        if rowcaps_ and dataset and not rowcol:
            addw("missing rowcol")
        xx = r"(ad)?xx"
        if name:
            if domain and domain != name:
                if re.fullmatch(".*" + re.escape(domain) + ".*", name):
                    rename.append(domain)
                else:
                    addw("name vs domain")
                    warn_m["name vs domain"] = (f"The value specified in the Name parameter ({name}) doesn&apos;t match "
                                                f"or contain the domain code in the dataset ({domain}).")
            if m_name and m_name != name and not _fm(xx, m_name):
                addw("name vs meta")
            if not domain and m_sets:
                for v in m_sets:
                    if v != name and not _fm(xx, v):
                        addw("name vs meta")
        if domain:
            if domain not in rename:
                if m_name and not _fm("xx", m_name) and m_name != domain:
                    addw("domain vs meta")
                for v in m_sets:
                    if v != domain and v != "xx":
                        addw("dataset mismatch")
                if "dataset mismatch" in warn and (domain in m_sets or "xx" in m_sets):
                    rm("dataset mismatch")
                    addw("dataset partial mismatch")
            else:
                for v in m_sets:
                    if v not in (name, domain, "xx"):
                        addw("dataset mismatch")
                if "dataset mismatch" in warn and (name in m_sets or domain in m_sets or "xx" in m_sets):
                    rm("dataset mismatch")
                    addw("dataset partial mismatch")
        if len(m_sets) > 1:
            n = len(m_sets) - (1 if ("xx" in m_sets or "adxx" in m_sets) else 0)
            if n > 1:
                addw("multiple datasets")
        if m_name and not _fm(xx, m_name):
            if not domain:
                for v in m_sets:
                    if not _fm(xx, v) and v != m_name:
                        addw("dataset mismatch")
                if m_name in m_sets and "dataset mismatch" in warn:
                    rm("dataset mismatch")
                    addw("dataset partial mismatch")
            if domain:
                for v in m_sets:
                    if v != m_name and not _fm(xx, v):
                        addw("multiple datasets")
        chk = list(m_sets) + ([m_name] if m_name and _fm(xx, m_name) and m_name not in m_sets else [])
        if "xx" in chk and "adxx" in chk:
            addw("multiple datasets")
        elif "xx" in chk:
            rename.append("XX")
        elif "adxx" in chk:
            rename.append("ADXX")
        if "domain vs meta" in warn:
            rm("dataset partial mismatch")
        if "dataset partial mismatch" in warn:
            rm("multiple datasets")
        v_name = None
        if len(m_sets) == 1:
            v_name = m_sets[0]
        if len(m_sets) > 1 and not warn:
            v_name = m_sets[1] if _fm(xx, m_sets[0]) else m_sets[0]
        if not name:
            name = domain or m_name or v_name
            if not name:
                name, rename = "XX", []
            if not domain and _fm(xx, name):
                rename = []
        if dataset or metadata:
            title = name.lower() + exten
            if not dataset:
                title = "Metadata for " + title
        if d_nsv and m_nsv:
            only_d = [d for d in d_nsv if d not in m_nsv]
            only_m = [m for m in m_nsv if m not in d_nsv]
            if only_d or only_m:
                w = "<p>" + warn_m["NSV mismatch"] + "</p><ul>"
                if only_d:
                    w += "<li>NSVs only found in the dataset: " + _plain_list(only_d) + "</li>"
                if only_m:
                    w += "<li>NSVs only found in the NSV metadata table: " + _plain_list(only_m) + "</li>"
                warn_m["NSV mismatch"] = w + "</ul>"
                addw("NSV mismatch")
        elif d_nsv and not m_nsv:
            addw("missing metadata")
        elif m_nsv and dataset:
            addw("missing NSVs")
        extra_v: list[str] = []
        if m_vars and d_vars:
            extra_v = [v for v in m_vars if v not in d_vars]
            if extra_v:
                addw("extra vars")
                warn_m["extra vars"] = warn_m["extra vars"].replace(".", "") + f" ({_plain_list(extra_v)})."
        if "missing metadata" in warn and "extra vars" in warn:
            dl = [d for d in d_nsv if d not in extra_v]
            ml = [m for m in extra_v if m not in d_nsv]
            if not dl and not ml:
                rm("missing metadata")
                rm("extra vars")
                var_to_nsv = True
            else:
                if not dl:
                    rm("missing metadata")
                if not ml:
                    rm("extra vars")
                if ml and ml != extra_v:
                    warn_m["extra vars"] = (warn_m["extra vars"].split(" (")[0] + f" ({_plain_list(ml)}).")
        if v_vars and d_vars:
            pool = d_vars + (d_nsv or [])
            ev = [v for v in v_vars if v not in pool]
            if ev:
                addw("extra VLM")
                warn_m["extra VLM"] = warn_m["extra VLM"].replace(".", "") + f" ({_plain_list(ev)})."

    warning = ""
    if warn:
        if len(warn) > 1:
            inner = "<ul>" + "".join(f"<li>{warn_m[k]}</li>" for k in warn) + "</ul>"
        else:
            inner = warn_m[warn[0]] if warn[0] == "NSV mismatch" else f"<p>{warn_m[warn[0]]}</p>"
        one = len(warn) == 1 and "NSV mismatch" not in warn
        warning = box(inner, "note", "Dataset Wrapper Message" if one else "Dataset Wrapper Messages")

    data = body
    if "extra dataset" not in warn:
        if "name vs domain" not in warn:
            for t in rename:
                data = re.sub(r'(<p class="table-title"><em>)' + re.escape(t.lower()) + r'(\.xpt</em></p>)',
                              r"\g<1>" + name.lower() + r"\g<2>", data)
                data = re.sub(r'(<p class="table-title"><strong>.*?\b)' + re.escape(t) + r'(\b.*?</strong></p>)',
                              r"\g<1>" + name + r"\g<2>", data)
        if var_to_nsv:
            data = re.sub(r'(?<=<p class="table-title"><strong>\w\w )Variable Metadata( \[[^\]]*\])?(?=</strong></p>)',
                          "NSV Metadata", data)
        markup = [v for v in m_sets if v != (domain if "name vs domain" in warn else name) and v not in rename]
        for v in markup:
            data = re.sub(r'(<p class="table-title"><strong>.*?\b)(' + re.escape(v) + r')(\b.*?</strong></p>)',
                          r"\1<mark>\2</mark>\3", data)
    if exten == ".xml":
        data = re.sub(r'(<p class="table-title"><em>\w+\.)xpt(</em></p>)', r"\1xml\2", data)
    put_title = f'<p class="table-title"><em>{title}</em></p>' if not domain else ""
    scroll = lambda s: ('<ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">Scroll Table '
                        f"{s}</ac:parameter></ac:structured-macro>")
    data = re.sub(r'((<div class="table-wrap\b[^>]*>\s*)*<table class="dataset[" ])',
                  lambda m: put_title + scroll("Dataset") + m.group(1), data)
    data = re.sub(r'((<div class="table-wrap\b[^>]*>\s*)*<\w+ class="defineMetadata[" ])',
                  lambda m: scroll("Metadata") + m.group(1), data)
    data = re.sub(r'((<div class="table-wrap\b[^>]*>\s*)*<\w+ class="rowcaps[" ])',
                  lambda m: scroll("Rowcaps") + m.group(1), data)
    if not title:
        show = True
    if not show and data:
        return f'<div class="dataset-wrap">{box(data, "expand", title)}{warning}</div>'
    return f'<div class="dataset-wrap">{warning}{data}</div>'
