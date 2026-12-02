"""Ports of the small formatting macros.

Each function takes the macro's parameters (and body, for macros with a
body) and returns the storage-format HTML the macro produced. ``bake`` uses
these to replace macro instances on a page with their static output; they are
equally usable for generating HTML outside Confluence.
"""
from __future__ import annotations

import re

from ..storage import as_bool, escape_xml


def noprint(body: str = "", **_) -> str:
    """``{noprint}``"""
    return f'<div class="NoPrint">{body}</div>'


def tooltip(body: str = "", tip: str = "Tooltip text", bordercolour: str = "#336699", **_) -> str:
    """``{tooltip}``"""
    return (f'<a style="text-decoration:none; border-bottom:2px dotted; border-bottom-color:{bordercolour or "#336699"}" '
            f'title="{tip or "Tooltip text"}">{body}</a>')


def xcss(body: str = "", **_) -> str:
    """``{xcss}``: inline a stylesheet."""
    return f"<style type='text/css'>/*<![CDATA[*/\n{body}\n/*]]>*/</style>"


def xfancy(body: str = "", **params) -> str:
    """``{xfancy:class=...}``"""
    return f'<div class="{params.get("class", "")}">{body}</div>'


def example(body: str = "", title: str = "", inline: bool | str = False, **_) -> str:
    """``{example}``: numbered example block (numbering is done in CSS)."""
    label = '<span class="example-label">Example</span>'
    if as_bool(inline):
        cls, data = "example no-marker", ""
    else:
        cls = "example"
        delim = ": " if title else ""
        data = f'<p class="example-title">{label}{delim}{title or ""}</p>'
    return f'<div class="{cls}">{data}{body}</div>'


def xxtest(**_) -> str:
    return "<p>{xxtest} is currently not in use.</p>"


def xxtest2(**_) -> str:
    return "<p>{xxtest2} is currently not in use.</p>"


def silent_table(body: str = "", all: bool | str = False, **_) -> str:  # noqa: A002 - macro param name
    """``{silent-table}``: add the "silent" class to the first (or every) table."""
    if not body or "<table" not in body:
        return body or ""
    count = 0 if as_bool(all) else 1
    if "<table class" in body:
        return re.sub(r'(?<=<table class=")', "silent ", body, count=count)
    return re.sub(r"(?<=<table)", ' class="silent"', body, count=count)


def crfextra(Instructions: str = "", **_) -> str:
    """``{crfextra}``: an instructions row, or a break when empty."""
    if not Instructions:
        cls, todo = "break", " "
    else:
        cls, todo = "instructions", Instructions
    return f'<div class="crf combo"><div class="extra {cls}">{todo}</div></div>'


def crfanno(Context: str = "", Variable: str = "", Standard: bool | str = True, **_) -> str:
    """``{crfanno}``: a coloured variable annotation."""
    context = re.sub(r" (and|only)", "", Context or "")
    context = re.sub(r"(?i)collection", "cdash", context)
    context = re.sub(r"(?i)submission", "sdtm", context)
    var = Variable
    if not var:
        if context == "cdash":
            var = "Not collected"
        if context == "sdtm":
            var = "Not submitted"
        context = f"no-{context}"
    nsv = " nsv" if str(Standard).lower() == "false" else ""
    return f'<span class="variable {context}{nsv}">{var}</span>' if var else ""


def nsvmeta(body: str = "", Domain: str = "", VLM: bool | str = False, **_) -> str:
    """``{nsvmeta}``: a shell around ``{definexmltable}``. Rendered by calling
    the definexmltable port directly with the parameters the shell set."""
    from .dataset import definexmltable
    if not body:
        return ""
    vlm = as_bool(VLM)
    return definexmltable(body, Dataset=Domain or "", Custom=True,
                          Level="Value" if vlm else "Variable", Purpose="Tabulation",
                          Multiple=not vlm)


def xformdisplay(**_) -> str:
    """``{xformdisplay}``: show/hide annotation toggle (client-side script)."""
    return ("<script>\nfunction hideAnno(){\nvar variables = document.getElementsByClassName('variable'), i;\n"
            "for (var i = 0; i < variables.length; i ++) { variables[i].style.display = 'none'; }\n"
            "var codelists = document.getElementsByClassName('codelist'), i;\n"
            "for (var i = 0; i < codelists.length; i ++) { codelists[i].style.display = 'none'; }\n"
            "document.getElementById('showHide').innerHTML = '<button type=\"button\" onclick=\"showAnno()\">Show Annotations</button>' ; }\n"
            "function showAnno(){\nvar variables = document.getElementsByClassName('variable'), i;\n"
            "for (var i = 0; i < variables.length; i ++) { variables[i].style.display = 'inline'; }\n"
            "var codelists = document.getElementsByClassName('codelist'), i;\n"
            "for (var i = 0; i < codelists.length; i ++) { codelists[i].style.display = 'block'; }\n"
            "document.getElementById('showHide').innerHTML = '<button type=\"button\" onclick=\"hideAnno()\">Hide Annotations</button>' ; }\n"
            "</script>\n<div id=\"showHide\" style=\"margin:10px;text-align:right;\"><button type=\"button\" "
            "onclick=\"hideAnno()\">Hide Annotations</button></div>")


def xformtableizer(body: str = "", scrollify: bool | str = False, **_) -> str:
    """``{xformtableizer}``: turn CRF Maker div/comment markup into a table."""
    d = body or ""
    if "<article" in d:
        d = re.sub(r"(?<=<)(/?)article", r"\1tr", d)
        d = re.sub(r"(?<=<)(/?)section", r"\1td", d)
    elif "<!--tr-->" in d:
        d = re.sub(r"<!--tr-->\s*<div", "<tr", d)
        d = re.sub(r"</div>\s*<!--/tr-->", "</tr>", d)
        d = re.sub(r"<!--td-->\s*<div", "<td", d)
        d = re.sub(r"</div>\s*<!--/td-->", "</td>", d)
        d = re.sub(r"<!--th-->\s*<div", "<th", d)
        d = re.sub(r"</div>\s*<!--/th-->", "</th>", d)
    else:
        d = d.replace('<div class="crf field', '<tr class="crf field')
        d = re.sub(r'<div class="(fieldLabel|fieldInput|fieldIssues)">', r'<td class="\1">', d)
        d = re.sub(r'<div class="(fieldInstructions)">', r'<th class="\1">', d)
    pre = ('<ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">Scroll Table CRF'
           '</ac:parameter></ac:structured-macro>') if as_bool(scrollify) else ""
    return f'{pre}<table class="acrf"><tbody>{d}</tbody></table>'


def xcodecheck(body: str = "", showbody: bool | str = True, **_) -> str:
    """``{xcodecheck}``: show a fragment's source, sized by length."""
    body = body or ""
    out = f"<div>{body}</div>" if as_bool(showbody) else ""
    n, t = len(body), body.find("<tbody")
    lines = re.split(r"\r\n|\r|\n", body)
    has_nl = len(lines) > 1
    nL = [len(x) for x in lines] if has_nl else []
    l, m = (len(nL), max(nL)) if has_nl else (1, 0)
    s = "s" if has_nl else ""
    data = body.replace("&", "&amp;").replace("<", "&lt;")
    rstyle = "text-align:right;color:#999;margin:0 0 10px 0;"
    lstyle = "color:#999;margin:0 0 10px 0;"

    def notes(style):
        lens = f" [{', '.join(map(str, nL))}]" if l <= 50 and nL else ""
        return f'<div style="{style}">( {n} characters over {l} line{s}{lens} )</div>'

    def code(collapse):
        c = '<ac:parameter ac:name="collapse">true</ac:parameter>' if collapse else ""
        return (f'<ac:structured-macro ac:name="code"><ac:parameter ac:name="language">xml</ac:parameter>{c}'
                f"<ac:plain-text-body><![CDATA[{body}]]></ac:plain-text-body></ac:structured-macro>")

    def pre(d):
        if d.startswith("<br/>"):
            d = d.replace("<br/>", "", 1)
        return f'<pre style="overflow:auto;white-space:pre-wrap;">{d}</pre>'

    if n > 2000:
        out += code(True) + notes(rstyle)
    elif n <= 250:
        out += code(False) + notes(rstyle)
    elif t > -1:
        out += pre(data.replace("&lt;t", "<br/>&lt;t").replace("&lt;div", "<br/>&lt;div")) + notes(lstyle)
    elif not has_nl:
        d = data.replace("&lt;", "<br/>&lt;").replace("<br/>&lt;/", "&lt;/").replace(">&lt;/", "><br/>&lt;/")
        out += pre(d) + notes(lstyle)
    elif m > 250:
        d = data.replace("&lt;", "<br/>&lt;").replace("<br/>&lt;/", "&lt;/").replace(">&lt;/", "><br/>&lt;/")
        out += pre(d) + code(True) + notes(rstyle)
    else:
        out += code(False) + notes(rstyle)
    return out


def _counter_css(top: str, lvl: str, appendix: bool) -> str:
    rules = [f"{top}{{counter-reset:s1;}}", f"{top} a::before{{color:black;}}"]
    for i in range(1, 5):
        rules.append(f"{top}{lvl * i}{{counter-reset:s{i + 1};}}")
    for i in range(1, 6):
        content = " \".\" ".join(f"counter(s{j})" for j in range(1, i + 1))
        rules.append(f'{top}{lvl * i}>span>a::before{{content: {content} "\\00a0"; counter-increment: s{i};}}')
    if appendix:
        last = f"{top}>ul>li:last-child>div"
        rules.append(f"{last}>span>a::before{{content: none;}}")
        tails = ['counter(s2, upper-alpha)', 'counter(s2, upper-alpha) counter(s3)',
                 'counter(s2, upper-alpha) counter(s3) "." counter(s4)',
                 'counter(s2, upper-alpha) counter(s3) "." counter(s4) "." counter(s5)']
        for i, tail in enumerate(tails, 1):
            rules.append(f'{last}{lvl * i}>span>a::before{{content: {tail} "\\00a0";}}')
    return "\n".join(rules)


def sidebar_outline(topID: str = "", appendices: bool | str = False, **_) -> str:
    """``{sidebar-outline}``: section-number CSS for a page-tree sidebar."""
    if not topID:
        return ""
    css = _counter_css(f"#children{topID}-0", ">ul>li>div", as_bool(appendices))
    return f'<style type="text/css">\n/*<![CDATA[*/\n{css}\n/*]]>*/\n</style>'


def xchild_toc(body: str = "", prefix: str = "", appendices: bool | str = False,
               appendixList: bool | str = False, **_) -> str:
    """``{xchild-toc}``: section-number CSS around a child/TOC list."""
    sel = ".child-toc>.toc-macro" if 'data-macro-name="toc"' in (body or "") else ".child-toc"
    pre = f"{prefix}." if prefix else ""
    li = "li>ul>"
    r = [f"{sel} ul{{list-style:none;padding-left:2em;}}", f"{sel}>ul{{counter-reset:c1;}}",
         f"{sel}>ul>li{{counter-reset:c2;}}"]
    if as_bool(appendixList):
        lab = ['counter(c1, upper-alpha)', 'counter(c1, upper-alpha) counter(c2)',
               'counter(c1, upper-alpha) counter(c2) "." counter(c3)',
               'counter(c1, upper-alpha) counter(c2) "." counter(c3) "." counter(c4)',
               'counter(c1, upper-alpha) counter(c2) "." counter(c3) "." counter(c4) "." counter(c5)']
        r.append(f'{sel}>ul>li:before{{content: "Appendix " {lab[0]} ": ";counter-increment:c1;}}')
        for i in range(1, 5):
            if i < 4:
                r.append(f"{sel}>ul>{li * i}li{{counter-reset:c{i + 2};}}")
            r.append(f'{sel}>ul>{li * i}li:before{{content: "Appendix " {lab[i]} ": ";counter-increment:c{i + 1};}}')
    else:
        nums = ['counter(c1)', 'counter(c1) "." counter(c2)', 'counter(c1) "." counter(c2) "." counter(c3)',
                'counter(c1) "." counter(c2) "." counter(c3) "." counter(c4)',
                'counter(c1) "." counter(c2) "." counter(c3) "." counter(c4) "." counter(c5)']
        r.append(f'{sel}>ul>li:before{{content:"{pre}" {nums[0]} " ";counter-increment:c1;}}')
        for i in range(1, 5):
            if i < 4:
                r.append(f"{sel}>ul>{li * i}li{{counter-reset:c{i + 2};}}")
            r.append(f'{sel}>ul>{li * i}li:before{{content:"{pre}" {nums[i]} " ";counter-increment:c{i + 1};}}')
        if not pre:
            r += [f"{sel}>ul{{padding-left:0;}}", f"{sel}>ul>li{{font-variant:small-caps;margin-top:1em;font-size:125%;}}",
                  f"{sel}>ul>li>ul{{font-size:80%;}}", f"{sel}>ul ul{{font-variant:normal;}}"]
        if as_bool(appendices):
            r += [f"{sel}>ul>li:last-child:before{{content: none;}}", f"{sel}>ul>li:last-child ul{{padding-left:0;}}",
                  f'{sel}>ul>li:last-child>ul>li:before{{content: "Appendix " counter(c2, upper-alpha) ": ";}}',
                  f'{sel}>ul>li:last-child>ul>{li}li:before{{content: "Appendix " counter(c2, upper-alpha) counter(c3) ": "}}',
                  f'{sel}>ul>li:last-child>ul>{li * 2}li:before{{content: "Appendix " counter(c2, upper-alpha) counter(c3) "." counter(c4) ": "}}',
                  f'{sel}>ul>li:last-child>ul>{li * 3}li:before{{content: "Appendix " counter(c2, upper-alpha) counter(c3) "." counter(c4) "." counter(c5) ": "}}']
    css = "\n".join(r)
    return f"<style type='text/css'>\n/*<![CDATA[*/\n{css}\n/*]]>*/\n</style>\n<div class=\"child-toc\">\n{body or ''}\n</div>"


def xformstyles(scheme: str = "3-color scheme", legend: bool | str = False,
                notsubmitted: bool | str = False, **_) -> str:
    """``{xformstyles}``: CRF annotation colour scheme + optional legend."""
    out = ""
    ns = ('<li> &nbsp; <span class="no-sdtm variable">Not submitted</span> Data-cleaning field, not included in '
          'submission</li>') if as_bool(notsubmitted) else ""
    if as_bool(legend):
        if scheme == "3-color scheme":
            out += ('<div><ul class="inline">\n<li>Legend:</li>\n'
                    '<li> &nbsp; <span class="cdash-sdtm variable">RED</span> Variable used both by CDASH and in the SDTM-based submission dataset</li>\n'
                    '<li> &nbsp; <span class="cdash variable">BLUE</span> CDASH-only variable</li>\n'
                    '<li> &nbsp; <span class="sdtm variable">GRAY</span> SDTM-only variable</li>\n'
                    f"{ns}</ul></div>")
        if scheme == "2-color scheme":
            out += ('<div><ul class="inline">\n<li>Legend:</li>\n'
                    '<li> &nbsp; <span class="sdtm variable">RED</span> Variable in the SDTM-based submission dataset</li>\n'
                    '<li> &nbsp; <span class="cdash variable">GRAY</span> CDASH variable that differs from the SDTM variable</li>\n'
                    f"{ns}</ul></div>")
    css = ("span.variable {background: #FFF none repeat scroll 0% 0%; border: 1px solid #FFF; border-radius: 3px; "
           "display: inline-block; font-size: 11px; font-weight: bold; line-height: 99%; padding: 3px 5px 2px;}\n")
    if scheme == "3-color scheme":
        css += ("span.variable.no-cdash {background-color: #FFF; border-color: #ccd5df; color: #003062;}\n"
                "span.variable.cdash {background-color: #003062; border-color: #003062; color: #fff;}\n"
                "span.variable.cdash-sdtm,\nspan.variable.cdash.sdtm {background-color: #d83e2f; border-color: #d83e2f; color: #FFF;}\n"
                "span.variable.sdtm {background-color: #ccc; border-color: #ccc; color: #333;}\n"
                "span.variable.no-sdtm {background-color: #FFF; border-color: #ccc; color: #808080;}\n")
    if scheme == "2-color scheme":
        css += ("span.variable.cdash {background-color: #CCC; border-color: #CCC; color: #333;}\n"
                "span.variable.sdtm {background-color: #D04437; border-color: #D04437; color: #FFF;}\n"
                "span.variable.cdash-sdtm,\nspan.variable.cdash.sdtm {background-color: #D04437; border-color: #D04437; color: #FFF;}\n"
                "span.variable.no-cdash {background-color: #FFF; border-color: #d1d3f8; color: #3744D0;}\n"
                "span.variable.no-sdtm {background-color: #FFF; border-color: #f8d3d1; color: #D04437;}\n")
    return out + f"<style type='text/css'>/*<![CDATA[*/\n{css}/*]]>*/</style>"


def metadataspec(body: str = "", highlight: bool | str = False, keys: str = "", color: str = "",
                 uid: str | None = None, **_) -> str:
    """``{metadataspec}``: wide-table wrapper with keyword column highlighting.

    The macro made a pseudo-random CSS id from a timestamp; ``uid`` lets
    callers make output deterministic (defaults to a hash of the body)."""
    import hashlib
    style = ""
    if as_bool(highlight):
        color = color or "#ddd"
        pats = [f"(?i).*{k}.*" for k in (keys or "").split(";") if k != ""]
        cols = []
        a, b = body.find("<tr"), body.find("</tr>")
        if a > -1 and b > -1:
            head = re.sub(r"</?tr[^>]*>|<t[hd][^>]*>", "", body[a:b]).replace("</th>", "</td>")
            for i, h in enumerate([x for x in head.split("</td>")], 1):
                if any(re.fullmatch(p, h, re.S) for p in pats):
                    cols.append(i)
        uid = uid or "ms-" + hashlib.sha1(body.encode()).hexdigest()[:10]
        rules = "".join(
            f".metaspec.{uid} table.confluenceTable th.confluenceTh:nth-child({n}),\n"
            f".metaspec.{uid} table.tablesorter>thead>tr>th:nth-child({n}), "
            f".metaspec.{uid} table tbody>tr>td:nth-child({n}) {{background-color: {color} !important;}}\n"
            for n in cols)
        style = f"<style type='text/css'>/*<![CDATA[*/\n{rules}/*]]>*/</style>"
    else:
        uid = uid or ""
    return (style + '<ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">'
            'Scroll Table Metadata</ac:parameter></ac:structured-macro>'
            f'<div class="metaspec {uid}">\n{body}\n</div>')


def snipstitch(body: str = "", element: str = "", inline: bool | str = False, qc: bool | str = False, **_) -> str:
    """``{snipstitch}``: glue together elements (tables/pre) split by page breaks.

    Removes the close-tag/open-tag seam between consecutive ``element``s (e.g.
    two halves of a table broken across Confluence edits) when nothing but
    empty structural markup sits between them."""
    if not body:
        return ""
    b = re.sub(r'( ([\w-]+) ?="[^"]*)("[^<]*)\2 ?="([^"]*)"', r"\1 \4\3", body)
    if element:
        e = re.sub(r"[^a-z]", "", element.lower())
    elif "<pre" in body:
        e = "pre"
    elif "<table" in body:
        e = "table"
    else:
        return body
    p = f"</{e}>([^<]*(?!</?{e})<)*[^<]*<{e}[^>]*>"
    before = ""
    if "ConfiForms" in b:
        b = re.sub(r'<sub>\s*<(em) style="color: #c0c0c0;">([^<]*(?!</\1>)<)*[^<]*</\1>\s*</sub>', "", b)
    if '<form action="/ajax/confiforms/' in b:
        x = b.find('<form action="/ajax/confiforms/')
        x = b.find("</form>", x) + 7
        before, b = b[:x], b[x:]
    a = re.sub(p, "", b)
    if before:
        a = before + a
    c = re.sub(r"<(style|script)([^<]*(?!</\1>)<)*[^<]*</\1>", "", a)
    c = re.sub(r"<!--([^-]*(?!-->)-)*[^-]*-->", "", c).replace("<![CDATA[", "").replace("]]>", "")
    c = re.sub(r"\s+", " ", c)
    c = re.sub(r"^[^<]*|(?<=>)[^<]*| [^>]*(?<!/)|[^>]*$", "", c)
    c = re.sub(r"<[^>]*(?<=/)>", "", c)
    r = r"<([^>]*)></\1>"
    while c and re.search(r, c):
        c = re.sub(r, "", c)
    if as_bool(qc):
        return f'<p><b>reduced</b>: "{escape_xml(c)}"</p>' + (f"<p>{escape_xml(b)}</p>")
    if c == "":
        if not as_bool(inline):
            # Java's split() never returns captured groups; use a non-capturing copy.
            parts = re.split(re.sub(r"\((?!\?)", "(?:", p), b)
            while parts and parts[-1] == "":
                parts.pop()
            return before + "\n".join(parts)
        return a
    return before + b
