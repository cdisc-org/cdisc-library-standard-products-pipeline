"""Ports of the macros that read the page tree: ``qc_specheads``,
``pubs_document-checker``, ``excerpt-summary``, ``childcontent`` (+helper),
``pagenav``/``pagenav2``, ``detail-display``, plus ``progress``.

All take a :class:`~wiki_tools.confluence.PageSource` (REST client or in-memory)
instead of Velocity's ``$pageManager``/``$content``.
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field

from ..confluence import Page, PageSource, ancestors, descendants, walk
from ..storage import box, escape_xml, get_element


# ------------------------------------------------------------- qc_specheads

@dataclass
class SpecHeadsReport:
    source: Page
    structures: dict[str, list[Page]]      # normalised heading row -> pages using it
    notes: list[str] = field(default_factory=list)

    def to_text(self) -> str:
        n, m = len(self.structures), sum(len(v) for v in self.structures.values())
        lines = [f"{self.source.space_key}:{self.source.title}: {n} structure{'s' if n != 1 else ''} "
                 f"detected across {m} table{'s' if m != 1 else ''}."]
        lines += [f"Note: {x}" for x in self.notes]
        for heading, pages in self.structures.items():
            cols = [_html.unescape(c) for c in re.findall(r"<th>(.*?)</th>", heading)]
            lines.append("")
            lines.append(" | ".join(cols))
            lines.append("  used by: " + ", ".join(p.title for p in pages))
        return "\n".join(lines)

    def to_storage(self, output: str = "Simple", qc: bool = False) -> str:
        nonascii, nbsp, mark = r"([^\x00-\x7F]+)", r"((&nbsp;)+)", r"<mark>\1</mark>"
        data = ""
        for heading, pages in self.structures.items():
            plist = ", ".join(f'<a href="{p.url_path}">{p.display_title}</a>' for p in pages)
            h = re.sub(nbsp, mark, re.sub(nonascii, mark, heading)) if qc else heading
            if output == "Simple":
                data += f"<p>{plist}</p><table><tbody>{h}</tbody></table>"
            elif output == "Markup":
                data += f"<p>{plist}</p><pre>{escape_xml(h)}</pre>"
            else:
                data += f"<tr><td>{plist}</td>" + h.replace("<tr>", "")
        if output == "Markup":
            data = data.replace("&lt;mark&gt;", "<mark>").replace("&lt;/mark&gt;", "</mark>")
        notes = list(self.notes)
        if "<mark" in data:
            notes.append("Non-breaking spaces and other non-ASCII characters have been <mark>highlighted</mark> below.")
        note_html = ""
        if len(notes) > 1:
            note_html = "<p><b>Note</b>:</p><ul>" + "".join(f"<li>{x}</li>" for x in notes) + "</ul>"
        elif notes:
            note_html = f"<p><b>Note</b>: {notes[0]}</p>"
        n, m = len(self.structures), sum(len(v) for v in self.structures.values())
        head = (f'<p>Looking at the children of {self.source.space_key}:<a href="{self.source.url_path}">'
                f"{self.source.display_title}</a>: {n} structure{'s' if n != 1 else ''} detected across "
                f"{m} table{'s' if m != 1 else ''}.</p>")
        body = f"<table><tbody>{data}</tbody></table>" if output == "Unified" else data
        return head + note_html + body


def qc_specheads(src: PageSource, source: Page) -> SpecHeadsReport:
    """``{qc_specheads}``: group descendant pages by their table's heading row."""
    acparam = r"<(ac:parameter)([^<]*(?!</\1>)<)*[^<]*</\1>"
    structures: dict[str, list[Page]] = {}
    notes: list[str] = []
    for page in descendants(src, source):
        b = page.body
        if "<tr" not in b:
            continue
        el = get_element(b, "<tr", "</tr>")
        if not el:
            continue
        h = el[0]
        h = re.sub(r' [\w-]+="[^"]*"', "", re.sub(r"</?\w+:\w+[^>]*>", "", re.sub(acparam, "", h)))
        h = re.sub(r"</(div|h\d|p(re)?)>\s*<(div|h\d|p(re)?)>|<[bh]r */?>", " ", h)
        h = re.sub(r"</?(?!t[rdh]\b|sup)\w+[^>]*>", "", h)
        h = re.sub(r"<sup>\w*</sup>(?=[^<]*</th)", "", h)
        h = re.sub(r"</?sup>", "", h)
        h = re.sub(r"((?<=>) +| +(?=<))", "", h)
        h = re.sub(r"\s{2,}", " ", h).replace("td>", "th>")
        if b.find("<table", el[2]) > -1:
            msg = "Only the first table from each child page has been reported."
            if msg not in notes:
                notes.append(msg)
        structures.setdefault(h, []).append(page)
    return SpecHeadsReport(source, structures, notes)


# ---------------------------------------------------- pubs_document-checker

@dataclass
class DocCheckReport:
    name: str
    source: Page
    all_pages: list[Page]
    sibling_counts: list[tuple[Page, int, int, int]]
    outside: list[Page]
    pages_included: int
    include_count: int
    excerpt_count: int
    bad_links: dict[str, list[str]]           # page title -> problems
    anchors: dict[str, list[str]]             # anchor ref -> pages linking to it ([] if none)
    anchor_macros: list[str]
    layout_pages: list[Page]
    inline_pages: list[Page]
    junk: dict[str, str]
    source_descendants: int = 0

    def to_text(self) -> str:
        L = [f"{len(self.all_pages)} pages in {self.name}",
             f"  {self.source.title}: {self.source_descendants}"]
        for sib, n, total, m in self.sibling_counts:
            L.append(f"  {sib.title}: {n}" + (f" ({total} total, {m} not included)" if m else ""))
        if self.outside:
            L.append("  Other: " + ", ".join(f"{p.space_key}:{p.title}" for p in self.outside))
        if self.pages_included:
            L.append(f"{self.pages_included} pages included {self.include_count + self.excerpt_count} times "
                     f"({self.include_count} Include Page, {self.excerpt_count} Excerpt Include)")
        if self.bad_links:
            L.append("\nPages with unexpected or problematic links")
            for t, probs in self.bad_links.items():
                L.append(f"  {t}")
                L += [f"    - {p}" for p in probs]
        missing = [a for a in self.anchors if a not in self.anchor_macros]
        unused = [a for a in self.anchor_macros if a not in self.anchors]
        if missing:
            L.append("\nLinks to anchors that don't exist")
            L += [f"  {a} (from {', '.join(self.anchors[a])})" for a in missing]
        if unused:
            L.append("\nAnchor macros nothing links to")
            L += [f"  {a}" for a in unused]
        if self.layout_pages:
            L.append("\nPages with page layouts")
            L += [f"  {p.title}" for p in self.layout_pages]
        if self.inline_pages:
            L.append("\nPages with INLINE macro outputs")
            L += [f"  {p.title}" for p in self.inline_pages]
        if self.junk:
            L.append("\nPages with junk HTML")
            L += [f"  {t} contains {j}" for t, j in self.junk.items()]
        return "\n".join(L)


def pubs_document_checker(src: PageSource, source: Page, name: str = "") -> DocCheckReport:
    """``{pubs_document-checker}``: links, anchors, includes, layouts and junk
    HTML across every page of a document (including transcluded pages)."""
    has_include = r'<ac:structured-macro [^>]*ac:name="(excerpt-)?include"'
    keep_title = r'.*<ri:page [^>]*\bri:content-title="([^"]*)".*'
    keep_space = r'.*<ri:page [^>]*\bri:space-key="([^"]*)".*'
    all_pages: list[Page] = []
    outside: list[Page] = []
    excerpted: list[str] = []
    counts = {"pages": 0, "include": 0, "excerpt": 0}

    def norm(b):
        return re.sub(r">\s+<", "><", re.sub(r"\s", " ", b))

    def get_includes(page: Page):
        data = norm(page.body)
        if page.id in excerpted:
            data = re.sub(r'^.*?(?=<ac:structured-macro [^>]* ac:name="excerpt")', "", data)
            el = get_element(data, "<ac:structured-macro", "</ac:structured-macro>")
            data = el[0] if el else data
        for m in re.finditer(has_include + r".*?</ac:structured-macro>", data):
            ref = m.group(0)
            if not re.fullmatch(keep_title, ref):
                continue
            title = re.sub(keep_title, r"\1", ref)
            space = re.sub(keep_space, r"\1", ref) if re.fullmatch(keep_space, ref) else page.space_key
            is_ex = 'ac:name="excerpt-include"' in ref
            counts["excerpt" if is_ex else "include"] += 1
            ip = src.find_page(space, _html.unescape(title))
            if ip is None:
                continue
            if re.fullmatch(keep_space, ref) and ip.id not in [p.id for p in outside]:
                outside.append(ip)
            if ip.id in excerpted and not is_ex:
                excerpted.remove(ip.id)
            if ip.id not in [p.id for p in all_pages]:
                counts["pages"] += 1
                all_pages.append(ip)
                if is_ex and ip.id not in excerpted:
                    excerpted.append(ip.id)
                if re.search(has_include, ip.body):
                    get_includes(ip)

    def get_all(page: Page):
        for kid in src.children(page):
            all_pages.append(kid)
            if re.search(has_include, kid.body):
                get_includes(kid)
            get_all(kid)
    get_all(source)
    ids = {p.id for p in all_pages}

    parent = src.parent(source)
    siblings = [s for s in (src.children(parent) if parent else []) if s.id != source.id]
    sib_counts = []
    for sib in siblings:
        ds = descendants(src, sib)
        n = sum(1 for d in ds if d.id in ids)
        if n:
            sib_counts.append((sib, n, len(ds), len(ds) - n))

    # anchors
    ac_anchor = r'<ac:structured-macro [^>]*ac:name="anchor"[^>]*>\s*<ac:parameter ac:name="">([^<]*)</ac:parameter>\s*</ac:structured-macro>'
    anchor_macros: list[str] = []
    for p in all_pages:
        title = f"{p.space_key}:{p.title}" if ":" in p.title else p.title
        for a in re.findall(ac_anchor, norm(p.body)):
            anchor_macros.append(f"{a} @ {title}")

    bad: dict[str, list[str]] = {}
    anchors: dict[str, list[str]] = {}
    for p in all_pages:
        data = norm(p.body)
        links = re.findall(r"<ac:link\b.*?(?:</ac:link>|/>)|<a\b.*?</a>", data)
        for link in links:
            probs = bad.setdefault(p.title, [])
            alt = re.search(r"<ac:plain-text-link-body><!\[CDATA\[(.*?)\]\]>", link)
            is_anchor = "ac:anchor=" in link
            if alt and not is_anchor:
                t = re.sub(keep_title, r"\1", link).replace("&quot;", '"') if re.fullmatch(keep_title, link) else None
                if alt.group(1) != t:
                    probs.append(f"{escape_xml(link)} has alternate text")
            if re.fullmatch(r".*<ac:link>\s*<ri:page\b[^>]*\bri:space-key.*", link):
                probs.append(f"{escape_xml(link)} is a link to a different space")
            if is_anchor:
                anchor = re.sub(r'.*ac:anchor="([^"]*)".*', r"\1", link)
                if re.fullmatch(keep_title, link):
                    ref_page = re.sub(keep_title, r"\1", link)
                    if re.fullmatch(r".*<ac:link[^>]*>\s*<ri:page\b[^>]*\bri:space-key.*", link):
                        ref_page = re.sub(keep_space, r"\1", link) + ":" + ref_page
                    elif ":" in ref_page:
                        ref_page = f"{source.space_key}:{ref_page}"
                else:
                    ref_page = p.title
                ref = f"{anchor} @ {ref_page}"
                anchors.setdefault(ref, []).append(p.title)
                if ref not in anchor_macros:
                    probs.append(f"link to an anchor that doesn't exist ({ref})")
            m = re.fullmatch(r'.*<a [^>]*\bhref="([^"]*)"[^>]*>\s*(.*?)</a>.*', link)
            if m and not m.group(2).startswith(m.group(1)):
                ok = False
                if "evs.nci.nih.gov/ftp1/CDISC/SDTM/SDTM%20Terminology" in link:
                    ct = re.sub(r'.*CL\.C\d+\.([^"]+)".*', r"\1", link)
                    txt = re.sub(r".*?<a\b[^>]*>([^<]*)</a>.*", r"\1", link)
                    ok = ct == txt or (ct == "DOMAIN" and txt == re.sub(r"^(\w+) .*$", r"\1", p.title))
                    if not ok:
                        probs.append(f"{ct} vs. {txt}")
                elif "/wiki.cdisc.org/" in link:
                    probs.append(f"{escape_xml(link)} is an external link")
                else:
                    probs.append(escape_xml(link))
            if not probs:
                bad.pop(p.title, None)

    layout = [p for p in all_pages if "<ac:layout" in p.body]
    inline = [p for p in all_pages
              if '<ac:parameter ac:name="atlassian-macro-output-type">INLINE</ac:parameter>' in p.body]
    junk: dict[str, str] = {}
    in_cell_p = r".*(<t[dh]\b[^>]*>\s*<p\b|</p>\s*</t[dh]>).*"
    in_cell_multi = r"<t[dh]\b[^>]*>(\s*<p\b([^<]*(?!</p>)<)*[^<]*</p>){2,}\s*</t[dh]>"
    has_style = r'.* style="(?!text-align: (center|right);")[^"]*".*'
    old_empty = r"<t[dh]\b[^>]*>\s*(\xa0|&nbsp;)\s*</t[dh]>"
    extra_sp = r".*(<t[dh]\b[^>]*>\s*(\xa0|&nbsp;)|(\xa0|&nbsp;)\s*</t[dh]>).*"
    for p in all_pages:
        b = p.body
        parts = []
        elems = [n for n, t in (("&lt;thead&gt;", "</thead>"), ("&lt;div&gt;", "</div>"), ("&lt;span&gt;", "</span>"))
                 if t in b]
        if elems:
            parts.append(" and ".join(elems) + " elements")
        if re.fullmatch(in_cell_p, re.sub(in_cell_multi, "", re.sub(r"(\xa0|&nbsp;)+", " ", b)), re.S):
            parts.append("&lt;p&gt; in table cells")
        if re.fullmatch(has_style, b, re.S):
            parts.append("style attributes")
        if re.fullmatch(extra_sp, re.sub(old_empty, "", b), re.S):
            parts.append("leading/trailing spaces in table cells")
        if parts:
            junk[p.title] = ", ".join(parts)
    return DocCheckReport(name, source, all_pages, sib_counts, outside, counts["pages"], counts["include"],
                          counts["excerpt"], bad, anchors, anchor_macros, layout, inline, junk,
                          len(descendants(src, source)))


# ----------------------------------------------------------- excerpt-summary

def excerpt_summary(src: PageSource, source: Page, outline: bool = False, heading1: str | None = None,
                    heading2: str | None = None) -> str:
    """``{excerpt-summary}``: table of descendant pages that define an excerpt."""
    alpha = ["#"] + [chr(c) for c in range(ord("A"), ord("Z") + 1)]
    head = ""
    if heading1 or heading2:
        head = f"<tr><th>{heading1 or 'Page'}</th><th>{heading2 or 'Excerpt'}</th></tr>"
    kids = src.children(source)
    has_app = bool(kids) and kids[-1].title == "Appendices"
    c = [0] * 6
    use_alpha = False
    rows = ""
    for page, n in walk(src, source):
        out = ""
        if outline:
            if has_app and page.title == "Appendices":
                use_alpha = True
            c[n] += 1
            for k in range(n + 1, 6):
                c[k] = 0
            parts = []
            if n > 0 and not use_alpha:
                parts.append(f"Section {c[1]}")
            if n > 1:
                parts.append(f"Appendix {alpha[c[2]] if c[2] < len(alpha) else c[2]}" if use_alpha else f".{c[2]}")
            for k in range(3, 6):
                if n > k - 1:
                    parts.append(str(c[k]) if (use_alpha and k == 3) else f".{c[k]}")
            out = "".join(parts)
            if out:
                out += ", "
        if re.search(r'<ac:structured-macro ac:name="excerpt"', page.body):
            rows += (f'<tr><td>{out}<a href="{page.url_path}">{page.title}</a></td><td><ac:structured-macro '
                     'ac:name="excerpt-include"><ac:parameter ac:name="nopanel">true</ac:parameter><ac:parameter '
                     f'ac:name=""><ac:link><ri:page ri:content-title="{escape_xml(page.title)}" ri:space-key="'
                     f'{source.space_key}"/></ac:link></ac:parameter></ac:structured-macro></td></tr>')
    return "<p>None found.</p>" if not rows else f"<table><tbody>{head}{rows}</tbody></table>"


# ------------------------------------------------------------- childcontent

def childcontent(src: PageSource, current: Page, source: Page | None = None, showTitle: bool = True,
                 linkChild: bool = True, outline: bool = True, TOC: bool = False, inline: bool = False) -> str:
    """``{childcontent}`` + ``{childcontent-helper}``: every descendant's title
    and content on one page, optionally with a table of contents.

    By default children are pulled in with the built-in Include Page macro (as
    the original did). The helper used to rewrite links between children into
    in-page anchors at render time; that needs rendered HTML, so it is done
    when ``inline=True``, which copies each child's storage body in directly."""
    source = source or current
    if not showTitle:
        linkChild = outline = TOC = False
    lst = "ol" if outline else "ul"
    no = "" if outline else "-plain"
    data, toc, a = '<div class="childInclude">', "", ""
    if TOC:
        toc = f'<nav class="contentList"><hr/><p class="CCtocTitle">Contents</p><{lst} class="CCtoc">'
    kids = list(walk(src, source))
    this = current.title.replace(" ", "")
    for kid, depth in kids:
        h = f"h{depth}"
        if kid.title == "Appendices":
            a = " apdx"
        if TOC:
            t = kid.title.replace('"', "&quot;")
            toc += (f'<li class="{h}{a}"><span class="secno"> </span><span class="sectitle">'
                    f'<ac:link ac:anchor="{t}" /></span></li>')
        title_html = ""
        if showTitle:
            link = (f'<span class="childLink"><a title="View the section\'s source page" href="{kid.url_path}" '
                    'target="_blank"> </a></span>') if linkChild else ""
            title_html = f'<{h} class="childTitle{no}{a}">{kid.title}{link}</{h}>'
        content = ""
        if kid.body:
            if inline:
                body = kid.body
                for other, _ in kids:
                    that = other.title.replace(" ", "")
                    body = re.sub(r'<ac:link>\s*<ri:page ri:content-title="' + re.escape(escape_xml(other.title))
                                  + r'"[^>]*/>(.*?)</ac:link>', f'<ac:link ac:anchor="{this}-{that}">\\1</ac:link>', body)
                content = f'<div class="childContent">{body}</div>'
            else:
                content = ('<div class="childContent"><ac:structured-macro ac:name="include"><ac:parameter ac:name="">'
                           f'<ac:link><ri:page ri:content-title="{escape_xml(kid.title)}" ri:space-key="'
                           f'{source.space_key}"/></ac:link></ac:parameter></ac:structured-macro></div>')
        data += title_html + content
    data += "</div>"
    if TOC:
        toc += f"</{lst}><hr/></nav>"
    return toc + data


# ------------------------------------------------------------------ pagenav

def pagenav(src: PageSource, page: Page, First: bool = False, Last: bool = False) -> str:
    """``{pagenav}`` / ``{pagenav2}``: previous / next links across a document
    tree, treating it as flat. The root is found the way the macro did it: the
    ancestor 1-4 levels up, depending on depth."""
    anc = ancestors(src, page)
    if not anc:
        return ""
    root = anc[min(len(anc), 4) - 1]
    flat = [p for p, _ in walk(src, root)]
    ids = [p.id for p in flat]
    prev_html = next_html = ""
    if page.id in ids:
        i = ids.index(page.id)
        if i - 1 >= 0 and not First:
            p = flat[i - 1]
            prev_html = f'<a href="{p.url_path}">&laquo; {p.display_title}</a>'
        if i + 1 < len(flat) and not Last:
            p = flat[i + 1]
            next_html = f'<a href="{p.url_path}">{p.display_title} &raquo;</a>'
    return ('<ac:structured-macro ac:name="scroll-ignore"><ac:rich-text-body>\n'
            '<div class="pagenav noprint columnLayout" style="background-color:white;">\n'
            f'<div class="cell"><p>{prev_html}</p></div>\n'
            f'<div class="cell" style="text-align: right;"><p>{next_html}</p></div>\n'
            "</div>\n</ac:rich-text-body></ac:structured-macro>")


# ------------------------------------------------------------ detail-display

def detail_display(src: PageSource, current: Page, target: Page | None, cover: bool = True,
                   key: str | None = None, logo_html: str | None = None) -> str:
    """``{detail-display}``: build a document cover page (or pull one value)
    from a product-metadata table on another page."""
    err = '<div class="error"><span class="error">Unable to render {details-display}</span>'
    if cover:
        key = None
    if not key and not cover:
        return f"{err} Incomplete macro parameters.</div>"
    if target is None:
        return f"{err} The target page could not be found.</div>"
    if target.id == current.id:
        return f"{err} The target page cannot be the current page.</div>"
    data = target.body
    macro_body = None
    for name in ("details", "excerpt"):
        i = data.find(f'<ac:structured-macro ac:name="{name}"')
        if i > -1:
            el = get_element(data[i:], "<ac:rich-text-body>", "</ac:rich-text-body>")
            macro_body = el[0] if el else None
            break
    src_html = macro_body if macro_body and "<table" in macro_body else data
    el = get_element(src_html, "<table", "</table>")
    if not el:
        return f"{err} No table found.</div>"
    table = el[0]
    nested: list[str] = []
    inner = table[1:]
    while True:
        e = get_element(inner, "<table", "</table>")
        if not e:
            break
        nested.append(e[0])
        inner = inner[:e[1]] + f"<!--table{len(nested) - 1}-->" + inner[e[2]:]
    t = "<" + inner
    t = re.sub(r"(<(t[dh])\b[^>]*>)\s*<br\s*/?>\s*(?=</\2>)", r"\1&nbsp;", t)
    copy = re.sub(r"(?!<!--)<(\w|/(?!t[dhr]\b))[^>]*>", "", t)
    rows = [r for r in re.split("</tr>", copy)]
    while rows and rows[-1].strip() == "":
        rows.pop()
    cols = [c for c in re.split(r"</t[dh]>", rows[0]) if True]
    while cols and cols[-1].strip() == "":
        cols.pop()
    nr, nc = len(rows), len(cols)
    direction = None
    if nr == 2 and nc == 2:
        if re.fullmatch(r".*</th>.*</th>", rows[0], re.S) and re.fullmatch(r".*</td>.*</td>", rows[1], re.S):
            direction = "horiz"
        if re.fullmatch(r".*</th>.*</td>", rows[0], re.S) and re.fullmatch(r".*</th>.*</td>", rows[1], re.S):
            direction = "vert"
    elif nr == 2:
        direction = "horiz"
    elif nc == 2:
        direction = "vert"
    if not direction:
        return f"{err} A valid table of details could not be found.</div>"
    if direction == "vert":
        heads = [re.split(r"</t[dh]>", r)[0].strip() for r in rows]
    else:
        heads = [c.strip() for c in cols]
    heads = [re.sub(r"^(.*):$", r"\1", re.sub(r"\s{2,}", " ", re.sub(r"\xa0|&nbsp;", " ", h)).strip())
             if not re.fullmatch(r"\xa0|&nbsp;", h) else h for h in heads]
    full = re.sub(r"<tr[^>]*>", "", re.sub(r"</?(col|thead|tbody|tfoot)[^>]*>", "", t))
    data_l = []
    for r in [x for x in re.split("</tr>", full) if x.strip()]:
        cells = [c.strip() for c in re.split(r"</t[dh]>", re.sub(r"<t[dh]\b[^>]*>", "", r))]
        while cells and cells[-1] == "":
            cells.pop()
        cells = [re.sub(r"<!--table(\d+)-->", lambda m: nested[int(m.group(1))], c) for c in cells]
        data_l.append(cells)
    if direction == "horiz":
        data_l = [[data_l[0][y], data_l[1][y]] for y in range(len(data_l[0]))]

    def value(pattern: str, inline: bool):
        for i, h in enumerate(heads):
            if re.fullmatch(pattern, h) and i < len(data_l) and len(data_l[i]) > 1:
                v = data_l[i][1]
                if inline:
                    v = re.sub(r"</?(div|p)[^>]*>", "", v)
                return None if re.fullmatch(r"(\xa0|&nbsp;|\s+)", v) else v
        return None

    if key:
        key = re.sub(r"^(.*):$", r"\1", key)
        v = value(re.escape(key), False)
        return v if v is not None else f"{err} The key '{key}' could not be found.</div>"

    title = value(r"(?i)title|(full|long) name", True)
    version = value(r"(?i)version\b.*", True)
    status = value(r"(?i).*\bstatus", True)
    date = value(r"(?i).*\b(released?|review|date)\b.*", True)
    team = value(r"(?i)team|prepared by", True)
    synonym = value(r"(?i)synonym(s|\(s\))?|(short|common|file) name", True)
    basedon = value(r"(?i)related standard(s|\(s\))?|based on", True)
    notes = value(r"(?i)notes( to readers)?", False)
    history = value(r"(?i)(revision )?history", True)
    earlier = value(r"(?i)(earlier|prior|previous) versions", True)
    logo = logo_html if logo_html is not None else (
        '<ac:structured-macro ac:name="include"><ac:parameter ac:name=""><ac:link><ri:page '
        'ri:content-title="CDISC Logo" ri:space-key="PUB"/></ac:link></ac:parameter></ac:structured-macro>')
    title_h = f'<h1 style="text-align:center;font-weight:bold;">{title}</h1>' if title else ""
    subtitle = ""
    if version:
        subtitle = f'<h2 style="text-align:center;">Version {version}' + (f" ({status})" if status else "") + "</h2>"
    notice = ""
    if date:
        year = None
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            year = date[:4]
        m = re.fullmatch(r'<time datetime="([^"]*)"([^<]*(?!</time>)<)*[^<]*</time>', date)
        if m:
            year = m.group(1)[:4]
        if date == "yyyy-mm-dd":
            year = "yyyy"
        if year:
            notice = (f"<p><i>&copy; {year} Clinical Data Interchange Standards Consortium, Inc. All rights reserved."
                      "</i></p>")
    byline = ""
    if team:
        the = "" if re.fullmatch(r"(?i)the\b.*|.*\band the\b.*", team) else " the"
        byline = f'<p style="text-align:center">Prepared by{the}<br/><strong>{team}</strong></p>'
    if notes is None:
        note1 = note2 = None
        if title:
            note1 = "This is"
            if version:
                if status and not re.fullmatch(r"(?i).*\bfinal\b.*", status):
                    note1 += f" the {status.lower()}"
                note1 += f" version {version}"
            note1 += f" of the {title}"
            if synonym and not re.search(r"[,;]", synonym):
                note1 += f" ({synonym})"
            note1 += "."
        if basedon:
            basedon = re.sub(r"</?(div|p)[^>]*>", "", basedon)
            note2 = ("This document is based on:" + basedon) if ("<ul" in basedon or "<li" in basedon) \
                else f"This document is based on {basedon}."
        if note1 and note2:
            notes = f"<ul><li>{note1}</li><li>{note2}</li></ul>"
        elif note1 or note2:
            notes = (note1 or "") + (note2 or "")
    notes_box = box(f"<p>{notes}</p>", "info", "Notes to Readers") if notes else ""
    if history is None and earlier and "<table" in earlier:
        e = get_element(earlier, "<table", "</table>")[0]
        ncols = len([c for c in re.split(r"</t[dh]>", re.split("</tr>", re.sub(r"<(?!/t[dhr])[^>]*>", "", e))[0]) if c.strip()])
        new_row = (f"<tr><td>{date}</td><td>{version} {status or ''}</td></tr>" if ncols == 2 else
                   f"<tr><td>{date}</td><td>{version} {status or ''}</td><td>&nbsp;</td></tr>" if ncols == 3 else "")
        a = e.find("</tr>") + 5
        history = e[:a] + new_row + e[a:]
    if history is None and earlier is None and (date or version):
        history = (f"<table><tbody><tr><th>Date</th><th>Version</th></tr><tr><td>{date or ''}</td>"
                   f"<td>{version or ''} {status or ''}</td></tr></tbody></table>")
    hist = f"<p><strong>Revision History</strong></p>{history}" if history else ""
    if not (title_h or subtitle or byline or notes_box or hist or notice):
        return f"{err} The metadata could not be found.</div>"
    return (f'<div class="coverPage">{logo}{title_h}{subtitle}{byline}<p>&nbsp;</p><hr class="bar"/><p>&nbsp;</p>'
            f"{notes_box}{hist}{notice}</div>")


# ----------------------------------------------------------------- progress

def progress(rendered_html: str, Total: bool = True) -> str:
    """``{progress}``: turn a rendered JIRA two-dimensional statistics table
    into stacked status bars.

    Needs the *rendered* JIRA chart (``body.view`` from the REST API, or the
    page HTML): storage format only holds the jira-chart macro call."""
    b = rendered_html
    if "Showing <strong>0</strong> of <strong>0</strong> statistics." in b:
        return "No issues to track yet."
    colors = {"done": "#14892c", "wip": "#f6c342", "open": "#4a6785", "closed": "grey"}
    x = b.find('<th class="') - 5
    st = b.find("<td") - 5
    en = b.find("</tbody>")
    data = re.sub(r"\s+", " ", b[st:en])
    columns = re.sub(r"\s+", " ", b[x:st])
    la = columns.replace("<tr>", "").replace("</tr>", "")
    la = re.sub(r'(<[^\s]*)((class|style|data-tooltip)="[^"]*")*', r"\1", la).replace("</th>", "!!")
    la = re.sub(r"</?(th|span)>", "", la)
    axis = la.split("!!")[:-1]
    idx: dict[str, int] = {}
    for i, stat in enumerate(axis, 1):
        for key, pat in (("open", ".*Open.*"), ("reopened", ".*Reopened.*"), ("wip", ".*In Progress.*"),
                         ("done", ".*Done.*"), ("resolved", ".*Resolved.*"), ("closed", ".*Closed.*"),
                         ("todo", ".*To Do.*")):
            if re.fullmatch(pat, stat):
                idx[key] = i
                break
    xmax = len(axis)
    rows = data.replace("<tr", "!!<tr").split("!!")
    cols: dict[str, list[str]] = {k: [] for k in ("sort", "total", *idx)}
    for row in rows:
        cells = re.sub(r"</?tr>", "", row).replace("<td", "!!<td").split("!!")[1:]
        for inc, cell in enumerate(cells):
            content = cell[cell.find(">") + 1:cell.find("</td>")].strip()
            if inc == 0:
                cols["sort"].append(content)
            elif inc == xmax:
                cols["total"].append(content)
            else:
                for k, i in idx.items():
                    if inc == i:
                        cols[k].append(content)
    n_rows = len(rows) - 1

    def unlink(la):
        url = la[la.find("href") + 6:la.find(">") - 1]
        val = la[la.find(">") + 1:la.find("</a>")]
        return url, val
    unit = "ch"
    for bc, la in enumerate(cols["total"]):
        if Total or bc < n_rows:
            _, val = unlink(la)
            num = int(re.sub(r"\D", "", val) or 0)
            unit = "pt" if num > 300 else ("mm" if num > 125 else "ch")

    def legend(colour, label):
        return f'<span class="legend" style="background-color:{colour};">&nbsp;</span>{label} '
    leg = "<p>Legend: "
    if "closed" in idx:
        leg += legend(colors["closed"], "Closed")
    if "done" in idx or "resolved" in idx:
        lab = ", ".join(x for x, k in (("Done", "done"), ("Resolved", "resolved")) if k in idx)
        leg += legend(colors["done"], lab)
    if "wip" in idx:
        leg += legend(colors["wip"], "In Progress")
    opens = [x for x, k in (("Open", "open"), ("Reopened", "reopened"), ("To Do", "todo")) if k in idx]
    if opens:
        leg += legend(colors["open"], ", ".join(opens))
    leg += "</p>"
    out = "<table><tbody>"
    order = [("closed", "closed"), ("resolved", "done"), ("done", "done"), ("wip", "wip"),
             ("reopened", "open"), ("open", "open"), ("todo", "open")]
    for n in range(n_rows + 1):
        if not Total and n >= n_rows:
            continue
        bars = ""
        for k, colour in order:
            if k in idx and n < len(cols[k]):
                url, val = unlink(cols[k][n])
                if val not in ("0", ""):
                    bars += (f'<a href="{url}" style="display:inline-block;white-space:nowrap;background-color:'
                             f'{colors[colour]};color:transparent;width:{val}{unit};">{val}</a>')
        sort = cols["sort"][n] if n < len(cols["sort"]) else ""
        total = cols["total"][n] if n < len(cols["total"]) else ""
        out += f"<tr><td>{sort} ({total} total)</td><td>{bars}</td></tr>"
    out += "</tbody></table>"
    css = ("<style type='text/css'>/*<![CDATA[*/\nspan.legend {display:inline-block;margin:0 4px;"
           "width:1.42857142857143em; border-radius:50%;}\n/*]]>*/</style>")
    return leg + out + css
