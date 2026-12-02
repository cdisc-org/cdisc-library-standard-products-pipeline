"""Ports of the original CRF macros: ``crfbody``, ``crffield`` (CRF Field v2),
``crfprompt1`` (CRF Query) and ``crfresp`` (CRF Response)."""
from __future__ import annotations

import re

from ..storage import as_bool, de_entity

NA = r"(?i)\s*N/A\s*"
NULL = r"(?i)[\[\s]*NULL[\]\s]*"
NO_CDASH = r"(?i)[\[\s]*not collected[\]\s]*"
NO_SDTM = r"(?i)[\[\s]*not submitted[\]\s]*"


def _m(p, s) -> bool:
    return s is not None and re.fullmatch(p, s) is not None


def _split_vars(colvar: str | None, subvar: str | None, by: str = ";"):
    """Shared variable bookkeeping: collection-only, both, submission-only."""
    not_col = not colvar or _m(NA, colvar) or _m(NO_CDASH, colvar)
    not_sub = not subvar or _m(NA, subvar) or _m(NO_SDTM, subvar)
    col = [] if not_col else [v.strip() for v in de_entity(colvar).split(by)]
    sub = [] if not_sub else [v.strip() for v in de_entity(subvar).split(by)]
    both = []
    if not (not_col and not_sub):
        for c in list(col):
            for s in list(sub):
                if c == s and c in col and s in sub:
                    both.append(c)
                    col.remove(c)
                    sub.remove(s)
    return not_col, not_sub, col, both, sub


def _variables_html(not_col, not_sub, col, both, sub) -> str:
    out = ""
    if not_col:
        out += '<span class="variable no-cdash">Not collected</span> '
    out += "".join(f'<span class="variable cdash">{v}</span> ' for v in col)
    out += "".join(f'<span class="variable cdash-sdtm">{v}</span> ' for v in both)
    out += "".join(f'<span class="variable sdtm">{v}</span> ' for v in sub)
    if not_sub:
        out += '<span class="variable no-sdtm">Not submitted</span>'
    return out


def _scroll_var_cell(style: str, items: list[str]) -> str:
    cells = "".join(f"<td>{v}</td> " for v in items)
    return (f'<td><p><ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">{style}'
            f"</ac:parameter></p>\n<table><tr>\n{cells}\n</tr></table></td>")


# ------------------------------------------------------------------ crfresp

def crfresp(ID: str = "", Format: str = "Text", PrespVal: str = "", PermVals: str = "", BlankWidth: str = "",
            Unit: str = "", Other: bool | str = False, Input: bool | str = False, **_) -> str:
    fancy = as_bool(Input) and bool(ID)
    ulclass = "radio" if fancy else "circle"
    oops = None
    if Format == "Prespecified" and not PrespVal:
        oops = "presp"
    if Format == "Valueset" and not PermVals:
        oops = "permvals"
    vals = PermVals.split(";") if Format == "Valueset" and PermVals else []
    width = BlankWidth or ("4em" if Unit else "8em")
    blank = "________" if Unit else "________________"
    line = (f'<span style="display: inline-block; border-bottom: thin solid black; width:{width};">&nbsp;</span>'
            f'<span class="tiny">{blank}</span>')
    title = f' title="{ID}"' if ID else ""
    out = f'<div class="crf input"{title}>'
    if Format == "Text":
        out += f"<p>{line}" + (f'<span class="unit">{Unit}</span>' if Unit else "") + "</p>"
    if Format == "Date":
        out += '<p class="datetime">_ _ / _ _ _ / _ _ _ _</p>'
    if Format == "Time":
        out += '<p class="datetime">_ _ : _ _ : _ _</p>'
    if Format == "Datetime":
        out += '<p class="datetime">_ _ / _ _ _ / _ _ _ _ T _ _ : _ _ : _ _</p>'
    if oops == "presp":
        out += "<p><strong>Error!</strong> Please provide pre-specified value.</p>"
    elif Format == "Prespecified":
        out += f'<p class="presp"> {PrespVal}</p>'
    if oops == "permvals":
        out += "<p><strong>Error!</strong> Please provide permissible values.</p>"
    elif Format == "Valueset":
        out += f'<ul class="{ulclass}">'
        for v in vals:
            out += (f'<li><label><input type="radio" name="{ID}" value="{v}" />{v}</label></li>' if fancy
                    else f"<li>{v}</li>")
        if as_bool(Other):
            lab = (f'<label><input type="radio" name="{ID}" />Other, specify:</label>' if fancy else "Other, specify:")
            out += f"<li>{lab}\n{line}</li>"
        out += "</ul>"
    return out + "</div>"


# ---------------------------------------------------------------- crfprompt1

def crfprompt1(ID: str = "", Prompt: str = "", Detail: str = "", ColVar: str = "", SubVar: str = "",
               VarPos: bool | str = True, **_) -> str:
    inline = "" if as_bool(VarPos) else " inline"
    show = not (_m(NA, Prompt) or _m(NULL, Prompt))
    not_col, not_sub, col, both, sub = _split_vars(ColVar, SubVar)
    nullvars = not_col and not_sub
    vars_html = "<strong>Error!</strong> No variables associated with this field. " if nullvars \
        else _variables_html(not_col, not_sub, col, both, sub)
    detail = f'<span class="queryDetails">{Detail}</span> ' if Detail else ""
    anno = (f'<ac:structured-macro ac:name="scroll-ignore"><ac:rich-text-body><div class="anno{inline}">'
            f"{vars_html}{detail}</div></ac:rich-text-body></ac:structured-macro>")
    if nullvars:
        cells = "<td><strong>Error!</strong> No variables associated with this field.</td>"
    else:
        cells = ""
        if not_col:
            cells += _scroll_var_cell("notCollected", ["Not collected"])
        if col:
            cells += _scroll_var_cell("collectionOnly", col)
        if both:
            cells += _scroll_var_cell("collectionSubmission", both)
        if sub:
            cells += _scroll_var_cell("submissionOnly", sub)
        if not_sub:
            cells += _scroll_var_cell("notSubmitted", ["Not submitted"])
    if Detail:
        cells += f"<td>{Detail}</td>"
    scroll = ('<ac:structured-macro ac:name="scroll-only"><ac:rich-text-body>\n'
              '<p><ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">fieldAnnotation'
              f"</ac:parameter></p>\n<table><tr>\n{cells}\n</tr></table>\n</ac:rich-text-body></ac:structured-macro>")
    q = (f' <span class="query"{f" title={chr(34)}{ID}{chr(34)}" if ID else ""}>{Prompt}</span> ') if show else ""
    return q + anno + scroll


# ------------------------------------------------------------------ crffield

def crffield(ID: str = "", Prompt: str = "", Format: str = "Text", ColVar: str = "", SubVar: str = "",
             PermVals: str = "", Other: bool | str = False, Presp: str = "", Unit: str = "",
             Hide: bool | str = False, verbose: bool | str = False, **_) -> str:
    show = not (_m(NA, Prompt) or _m(NULL, Prompt))
    oops = None
    if Format == "Valueset" and not PermVals:
        oops = "permvals"
    if Format == "Boolean" and Presp and Presp not in ("Yes", "No"):
        oops = "ynplus"
    if Prompt == "N/A" and not Presp:
        oops = "noval"
    other = as_bool(Other) and Format == "Valueset"
    psize = len(Presp or "") + 2
    not_col, not_sub, col, both, sub = _split_vars(ColVar, SubVar)
    nullvars = not_col and not_sub
    vals = [v.strip() for v in PermVals.split(";")] if Format == "Valueset" and PermVals else []
    if Format == "Valueset" and Presp and Presp not in vals:
        oops = "nomatch"
    dtl = more = None
    dt_ph = dt_type = dt_val = ""
    if Format == "Date":
        dt_ph, dt_type, dt_val = "dd/mmm/yyyy", "date", "_ _ / _ _ _ / _ _ _ _"
    if Format == "Time":
        dt_ph, dt_type, dt_val = " hh:mm:ss", "time", "_ _ : _ _ : _ _"
    if Presp:
        if as_bool(Hide):
            dtl, more = " Hidden/pre-populated", "disabled"
        else:
            dtl, more = " Pre-populated", "readonly"
    radio = Format in ("Valueset", "Boolean")
    unit = f'<span class="unit"> {Unit}</span>' if Unit else ""

    def textfield():
        b = Presp or ("________" if Unit else "________________")
        size = 'size="5" ' if Unit else ""
        dis = "disabled " if Presp else ""
        return f'<input type="text" {size}{dis}/><span class="tiny">{b}</span>{unit}'

    vars_html = ("<strong>Error!</strong> No variables associated with this field. " if nullvars
                 else _variables_html(not_col, not_sub, col, both, sub))
    anno = f'<div class="anno">{vars_html}' + (f'<span class="queryDetails">{dtl}</span> ' if dtl else "") + "</div>"
    label = ""
    if show:
        label = (f'<label for="{ID}">{Prompt}</label>' if not radio else f'<span class="query">{Prompt}</span>')
    title = f'title="{ID}"' if ID else ""
    out = f'<div class="crf field" {title}><div class="fieldLabel">{label}{anno}</div><div class="fieldInput">'
    if not oops:
        if Format == "Valueset":
            out += '<ul class="radio">'
            for v in vals:
                if Presp == v:
                    item = (f'<input type="radio" name="{ID}" id="{v}" value="{v}" disabled checked /> '
                            f'<label for="{v}" class="presp">{v}</label>')
                else:
                    dis = "disabled " if Presp else ""
                    item = f'<input type="radio" name="{ID}" id="{v}" value="{v}" {dis}/> <label for="{v}">{v}</label>'
                out += f"<li> {item}{unit}</li>"
            if other:
                dis = "disabled " if Presp else ""
                out += (f'<li><input type="radio" name="{ID}" id="Other" value="Other" {dis}/>'
                        f'<label for="Other"> Other, specify: </label>{textfield()}</li>')
            out += "</ul>"
        if Format == "Boolean":
            def yn(v):
                dis = ("disabled " + ("checked " if Presp == v else "")) if Presp else ""
                return f'<li><input type="radio" name="{ID}" id="{v}" value="" {dis}/>\n<label for="{v}">{v}</label></li>'
            out += f'<ul class="radio">{yn("Yes")}{yn("No")}</ul>'
        if Format == "Text":
            if Presp:
                out += f'<input type="text" size="{psize}" value="{Presp}" {more} /><span class="tiny">{Presp}</span>{unit}'
            else:
                out += textfield()
        if Format in ("Date", "Time"):
            out += f'<input type="{dt_type}" placeholder="{dt_ph}" /><span class="tiny">{dt_val}</span>'
    else:
        msg = {"permvals": "Please provide permissible values. ",
               "ynplus": 'A boolean format cannot take a pre-specified value other than "Yes" or "No". ',
               "nomatch": "The pre-specified value given does not match any of the permissible values. ",
               "noval": "Please supply either a prompt/question text or a pre-specified value. "}[oops]
        out += f"<p><p><strong>Error!</strong>{msg}</p>"
    out += "</div></div>"

    if as_bool(verbose):
        cl = col + both
        sl = sub + both
        cdash = "N/A" if not_col else "; ".join(cl)
        sdtm = "N/A" if not_sub else "; ".join(sl)
        qtext = Prompt if re.fullmatch(r".*[?!.,].*", Prompt or "") else None
        prompt = None if qtext else Prompt
        if not show:
            qtext = prompt = "N/A"
        typ = "text" if Format == "Valueset" else (Format or "").lower()
        hid = "true" if as_bool(Hide) else ""
        pv = (PermVals or "") + ("; Other" if other else "")
        rows = (f"<tr><td>{ID}</td><td>{qtext or ''}</td><td>{prompt or ''}</td><td>{typ}</td><td>{cdash}</td>"
                f"<td>{sdtm}</td><td>{pv}</td><td>{Presp or ''}</td><td>{hid}</td></tr>")
        if other:
            oid = f"OTHER_{ID}" if ID else ""
            oq = f"{qtext} (Other)" if qtext and not _m(NA, qtext) else (qtext or "")
            op = f"Other {prompt}" if prompt and not _m(NA, prompt) else (prompt or "")
            oc = cdash if not_col else "; ".join(f"OTHER_{v}" for v in cl)
            rows += (f"<tr><td>{oid}</td><td>{oq}</td><td>{op}</td><td>text</td><td>{oc}</td><td>{sdtm}</td>"
                     "<td></td><td></td><td></td></tr>")
        out += ("<table><tbody><tr><th>ID</th><th>Question Text</th><th>Prompt</th><th>Type</th><th>CDASH Variable</th>"
                "<th>SDTMIG Target</th><th>Permissible Values</th><th>Pre-populated Value</th><th>Hidden</th></tr>"
                f"{rows}</tbody></table>")
    return out


# ------------------------------------------------------------------- crfbody

def crfbody(body: str = "", Title: str = "", disclaimer: bool | str = True, **_) -> str:
    """``{crfbody}``: wraps CRF fields; builds a wiki table version and a
    Scroll-exporter (Word) table version of the same form."""
    body = body or ""
    thead = f"<thead><tr><th colspan=2>{Title}</th></tr></thead>" if Title else ""
    data = body
    scroll = ignore = scrollonly = close = scrollstyle = ""
    if '<div class="crf combo' in body or '<div class="crf field' in body:
        # --- tableify
        data = data.replace("<!--", "").replace("-->", "")
        data = re.sub(r'<div(?= class="crf combo-)', "<td", data)
        data = re.sub(r'<div(?= class="field(Instructions|Label|Input|Issues))', "<td", data)
        data = re.sub(r'<div(?= class="crf (combo|field))', "<tr", data)
        data = re.sub(r'<div class="extra (break|instructions)', r'<td colspan="2" class="\1', data)
        data = data.replace(" conf-macro output-inline", "")
        data = re.sub(r' data-hasbody="false" data-macro-name="crf-?field"', "", data)
        data = re.sub(r"</div></div>(?=<tr)", "</td></tr>", data)
        data = f"<table>{thead}<tbody>{data}</tbody></table>"
        if "<input" in body:
            data = f"<form>{data}</form>"
        # --- scrollify
        s = re.sub(r"\s+", " ", body)
        s = re.sub(r"<ul[^>]*>", "<ul>", s)
        s = re.sub(r'( (?=<)|="")', "", s)
        s = re.sub(r'<div class="anno">(([^<]*(?!</div>)<)*[^<]*)</div>', r"<anno>\1</anno>", s)
        s = re.sub(r'<div class="field(Label|Input)">(([^<]*(?!</div>)<)*[^<]*)</div>', r"<td>\2</td>", s)
        s = re.sub(r'<div class="crf combo-(prompt|field)">(([^<]*(?!</div>)<)*[^<]*)</div>', r"<td>\2</td>", s)
        s = re.sub(r'<div class="extra instructions">(([^<]*(?!</div>)<)*[^<]*)</div>', r'<td colspan="2">\1</td>', s)
        s = re.sub(r"(</?)div[^>]*", r"\1tr", s)
        s = re.sub(r'<span class="variable([^"]*)">([^<]*)</span>', r"<var\1>\2</var>", s)
        s = re.sub(r'<span class="presp">([^<]*)</span>', r"<u>\1</u>", s)
        s = re.sub(r"</?(label|span)[^>]*> ?", "", s)
        s = re.sub(r'<input( [a-z]*="[^"]*")*', "<input", s)
        s = s.replace("<input />", "")
        s = re.sub(r"<li><input disabled />([^<]*)", r'<li><span style="color: rgb(102,102,102);">\1</span>', s)
        s = re.sub(r"<input [^>]*>([^<]*)", r"<u>\1</u>", s)
        s = re.sub(r"(<td[^>]*>)([^<]+)", r"\1<p>\2</p>", s)
        s = s.replace("<anno>", '<p><ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">'
                                'fieldAnnotation</ac:parameter></ac:structured-macro></p><table><tr>')
        s = s.replace("</anno>", "</tr></table>")
        for a, b in zip(["<var no-cdash", "<var no-sdtm", "<var cdash-sdtm", "<var cdash", "<var sdtm"],
                        ["<var notCollected", "<var notSubmitted", "<var collectionSubmission",
                         "<var collectionOnly", "<var submissionOnly"]):
            s = s.replace(a, b)
        s = re.sub(r"<var ([^>]*)>", r'<td><p><ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter '
                                     r'ac:name="style">\1</ac:parameter></p><table><tr><td>', s)
        s = s.replace("</var>", "</td></tr></table></td>")
        s = re.sub(r"</td>([^<]+)</tr>", r"</td><td>\1</td></tr>", s)
        scroll = f"<table><tbody>{s}</tbody></table>"
        scrollstyle = ('<p><ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">'
                       "Scroll Table CRF</ac:parameter></ac:structured-macro></p>")
        ignore = '<ac:structured-macro ac:name="scroll-office-ignore"><ac:rich-text-body>'
        scrollonly = '<ac:structured-macro ac:name="scroll-only"><ac:rich-text-body>'
        close = "</ac:rich-text-body></ac:structured-macro>"

    def include(title):
        return (f'<ac:structured-macro ac:name="include"><ac:parameter ac:name=""><ac:link><ri:page '
                f'ri:content-title="{title}" ri:space-key="PUB" /></ac:link></ac:parameter></ac:structured-macro>')
    notes = f'<div class="crf-notes">{include("CRF Notice")}</div>' if as_bool(disclaimer) else ""
    foot = f'<div class="crf-footnotes">{include("CRF Footnote")}</div>' if as_bool(disclaimer) else ""
    return (f'<div class="crf">{notes}<div class="crf-body">{ignore}{data}{close}'
            f"{scrollonly}{scrollstyle}{scroll}{close}</div>{foot}</div>")
