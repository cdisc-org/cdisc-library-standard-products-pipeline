"""Port of the "CRF Maker" macros: ``xformpusher`` (metadata table -> fields),
``xformrenderer`` (one field), with ``xformtableizer`` in :mod:`.simple`.

``xformpusher`` used to emit nested ``{xformrenderer}`` macro calls for
Confluence to render. Here it calls :func:`xformrenderer` directly (set
``emit_macros=True`` to get the old nested-macro output instead).
"""
from __future__ import annotations

import re

from ..storage import as_bool, box, code_box, de_entity, jira_macro
from .simple import xformtableizer

BLANK = r"(\xa0|&nbsp;)"
NA = r'(?i)\s*"?N/A"?\s*'
HELLIP = r"\.{3}|…|&hellip;?"
SEE_CT = r"(?i)see controlled terminology values\.?"


def _fm(p, s) -> bool:
    return isinstance(s, str) and re.fullmatch(p, s) is not None


def _setup(v):
    """``#setup``: normalise a parameter; N/A and blank count as absent."""
    if v is None or v == "" or v is False:
        return None
    v = re.sub(r"\s{2,}", " ", re.sub(BLANK, " ", str(v))).strip()
    v = de_entity(v)
    return v if v != "" and not _fm(NA, v) else None


def _splay(s: str, by: str) -> list[str]:
    parts = re.split(by, s)
    while parts and parts[-1] == "":
        parts.pop()
    return [p.strip() for p in parts]


def _to_list(items: list[str], by: str, y: str = "") -> str:
    """``#toList``: "a", "a or b", "a, b, or c"."""
    w = [f"{y}{i}{y}" for i in items]
    if len(w) == 1:
        return w[0]
    if len(w) == 2:
        return f"{w[0]} {by} {w[1]}"
    return ", ".join(w[:-1]) + f", {by} {w[-1]}"


# --------------------------------------------------------------- renderer

def xformrenderer(QText=None, Prompt=None, CompInstr=None, ColVar=None, SubVar=None, CDList=None, VSet=None,
                  Presp=None, QDisp=None, Type=None, VSDisp=None, Hide=None, Extra=None, ID=None, JIRA=None,
                  troubleshoot=False, scrollify=False, **_) -> str:
    oops: list[str] = []
    isno: list[str] = []
    hide: list[str] = []
    report: dict = {}
    verbose = as_bool(troubleshoot)
    scroll = as_bool(scrollify)

    def add(lst, v, careful=False):
        if not careful or v not in lst:
            lst.append(v)

    jira = _setup(JIRA)
    jid = _splay(jira, ";") if jira else []
    q_text, prompt, comp = _setup(QText), _setup(Prompt), _setup(CompInstr)

    c_var = _setup(ColVar)
    not_collected = None if c_var else "Not Collected"
    col_vars = _splay(c_var, ";") if c_var else []
    if c_var and not col_vars:
        not_collected = "Not Collected"
    vref = col_vars[0] if not not_collected else None

    s_var = _setup(SubVar)
    not_submitted = None if s_var else "Not Submitted"
    sub_vars: list[str] = []
    if s_var:
        if _fm(r"[A-Z0-9_]{2,8}( [A-Z0-9_]{2,8})+", s_var):
            s_var = s_var.replace(" ", ";")
        sub_vars = _splay(s_var, ";")
        if not sub_vars:
            not_submitted = "Not Submitted"

    ct = _setup(CDList)
    cd_l: list[str] = []
    if ct:
        ct = re.sub(r"[()]", "", ct)
        cd_l = _splay(ct, r"[;, ]+")

    vd = _setup(VSet)
    if vd and _fm(SEE_CT, vd):
        vd = None
    vd_is_map = False
    v_list: list[str] = []
    if vd:
        def_list = r'\[?"[^"]+"(, ?"[^"]+")*\]?'
        def_map = r'\[?"[^"]+" ?= ?"[^"]+"(, ?"[^"]+" ?= ?"[^"]+")*\]?'
        semi_map = r"[^;=]+=[^;=]+(; ?[^;=]+=[^;=]+)*"
        vd_is_map = _fm(def_map, vd) or _fm(semi_map, vd)
        if _fm(def_list, vd) or _fm(def_map, vd):
            vd = re.sub(r'[\[\]"]', "", vd.replace('",', '";'))
        v_list = _splay(vd, ";")

    preset = _setup(Presp)
    if preset and _fm(SEE_CT, preset):
        preset = None
    predisp = None
    if preset:
        preset = preset.replace('"', "")
        if _fm(r"[^;=]+=[^;=]+", preset):
            preset, predisp = _splay(preset, "=")[:2]

    params = {"ID": ID, "Type": Type, "QDisp": QDisp, "VSDisp": VSDisp, "Hide": Hide}
    fancy_date = None
    extra = _setup(Extra)
    if extra:
        opts = _splay(extra, ";") if (";" in extra and "," in extra) else _splay(extra, "[;,]")
        opt_m: dict[str, str] = {}
        for o in opts:
            if ":" in o:
                k, v = _splay(o, ":")[:2]
            else:
                k, v = o, "true"
            opt_m[k] = v
        for k, v in opt_m.items():
            if _fm(r".*\b(ID|[Ii]dentifier)\b.*", k) and not params["ID"]:
                params["ID"] = v
            if _fm(r"(?i).*\b(format|type)\b.*", k) and not params["Type"]:
                params["Type"] = v
            if _fm(r"(?i).*(display(ed)? query|query.*display|qtext or prompt).*", k) and not params["QDisp"]:
                params["QDisp"] = v
            if _fm(r"(?i)(?!.*value).*(display.*\b(as|style)\b|list style).*", k) and not params["VSDisp"]:
                params["VSDisp"] = v
            if _fm(r"(?i).*\b(hide|hidden)\b.*", k) and not params["Hide"]:
                params["Hide"] = v
            if _fm(r"(?i)(en)?force\b.*\bdates?\b.*", k):
                if v == "true":
                    fancy_date = re.sub(r"(?i).*force\b(.*)\bdate.*", r"\1", k).strip()
                elif v != "false":
                    fancy_date = v

    fid = _setup(params["ID"])
    ftype = _setup(params["Type"])
    if ftype:
        report["type"] = ftype
    else:
        isno.append("type")
    query_disp = _setup(params["QDisp"])
    if query_disp:
        query_disp = query_disp.lower()
        if not _fm(r"q(uestion )?text|prompt|none", query_disp):
            query_disp = None
        elif query_disp == "question text":
            query_disp = "qtext"
    hidden = _setup(params["Hide"])
    if hidden is not None:
        hidden = _fm(r"(?i)y(es)?|true|hide|hidden|x|o", hidden)

    # ---- name
    name = fid or vref or (sub_vars[0] if not not_submitted and sub_vars else None) or "noname"

    # ---- type
    simpletype = tooltype = vartype = default_type = None
    if "type" not in isno:
        ftype = ftype.lower()
        if not _fm(r"(?i)(text|number|integer|float|boolean|date|time)", ftype):
            simpletype = {"char": "text", "num": "number"}.get(ftype)
            tooltype = {"yn": "boolean", "dat": "date", "tim": "time"}.get(ftype)
            if not simpletype and not tooltype:
                add(oops, "bad type")
    if vref:
        for k, p in {"text": ".*TXT", "number": ".*NUM", "boolean": ".*YN", "date": ".*DAT", "time": ".*TIM"}.items():
            if _fm(p, vref):
                vartype = k
        if not vartype and _fm(r".*(DAT|ST|EN)(DD|MO|YY)|(TIM|ST|EN)(HR|MI|SS)", vref):
            vartype = "text"
    if "type" in isno or "bad type" in oops:
        default_type = vartype or "text"
    if tooltype:
        default_type = tooltype
        if vartype and tooltype != vartype:
            add(oops, "vartype vs type")
    if simpletype:
        default_type = simpletype
        if vartype:
            if (simpletype == "number") == (vartype == "number"):
                default_type = vartype
            else:
                add(oops, "vartype vs type")
    if "type" not in isno and "bad type" not in oops and not simpletype and not tooltype and vartype:
        if not (ftype == vartype or (_fm("integer|float", ftype) and vartype == "number")):
            add(oops, "vartype vs type")
    if "vartype vs type" in oops and ftype == "text":
        oops.remove("vartype vs type")
    if vartype == "boolean":
        vartype = "yes/no"
    if "vartype vs type" not in oops and default_type:
        ftype = default_type
    if not ftype:
        ftype = "text"

    # ---- query
    query = None
    if q_text and (query_disp == "qtext" or not prompt):
        query = q_text
    if prompt and (query_disp == "prompt" or not q_text):
        query = prompt
    if q_text and prompt and not query_disp:
        query = prompt if (preset or _fm("date|time", ftype)) else q_text
    if not query or query_disp == "none":
        query = ""
    if not q_text and not prompt:
        isno.append("query")
    if query == "":
        hide.append("query")

    # ---- list style
    list_style = None
    if vd:
        vd_disp = _setup(params["VSDisp"])
        if vd_disp:
            if _fm(r"(?i)(drop-?down|option|select)", vd_disp):
                list_style = "option"
            elif _fm(r"(?i)radio( buttons?)?", vd_disp):
                list_style = "radio"
            elif _fm(r"(?i)(check|tick(y|ies)?)( ?box(es)?)?(list)?", vd_disp):
                list_style = "checkbox"
        if not list_style:
            list_style = "option" if len(v_list) > 6 else ("checkbox" if len(v_list) == 1 else "radio")

    # ---- state
    if preset and "query" in hide:
        state = "hiddenField"
        hide.append("field")
    elif preset and hidden is True:
        state = "hiddenField"
        hide.append("field")
    else:
        state = "visibleField"
    force_cdash_dat = force_iso_dat = False
    if ftype == "date" and fancy_date:
        force_cdash_dat = _fm(r"(?i)DD-MON-YYYY", fancy_date) or _fm(r"(?i)DD/MON/YYYY", fancy_date)
        force_iso_dat = _fm(r"(?i)yyyy-mm-dd", fancy_date)

    # ---- validation
    check_list: list[str] = []
    if vd:
        check_list = [x for v in v_list for x in _splay(v, "=")] if vd_is_map else list(v_list)
    if vd and preset and preset not in check_list:
        match = None
        for item in check_list:
            try:
                if re.fullmatch("(?i)" + preset, item):
                    match = item
            except re.error:
                if item.lower() == preset.lower():
                    match = item
        if match is None:
            add(oops, "preset vs vd")
            state = "visibleField"
        elif preset != match:
            preset = match

    invalid: list[str] = []

    def fail(v):
        add(oops, "invalid", True)
        add(invalid, v, True)

    if "vartype vs type" not in oops and (preset or vd):
        if _fm("integer|float|number", ftype):
            def check_num(w):
                is_num = _fm(r"-?\d*(\.\d+)?([eE][-+]?\d+)?(?<=\d)", w)
                is_int = False
                if is_num:
                    w = re.sub(r"(?<!\d)(?=\.)", "0", w)
                    if _fm(r"-?\d+", w):
                        is_int = True
                        w = re.sub(r"^(-?)0+(?=[^0])", r"\1", w)
                return w, is_num, is_int
            if preset:
                preset, n, i = check_num(preset)
                if not n or (ftype == "integer" and not i):
                    fail(preset)
            if vd:
                new = []
                for v in v_list:
                    v, n, i = check_num(v)
                    new.append(v)
                    if not n or (ftype == "integer" and not i):
                        fail(v)
                v_list = new
        if ftype == "boolean":
            if preset and not (_fm(r"(?i)(y(es)?|true|present|1)", preset) or _fm(r"(?i)(no?|false|absent|0)", preset)):
                fail(preset)
            if vd:
                pairs = {"y": "n", "yes": "no", "true": "false", "present": "absent", "1": "0"}
                ok = False
                if len(v_list) == 2:
                    v1 = "(?i)" + re.sub(r" ?= ?", "|", v_list[0])
                    v2 = "(?i)" + re.sub(r" ?= ?", "|", v_list[1])
                    for y, n in pairs.items():
                        if (_fm(v1, y) and _fm(v2, n)) or (_fm(v2, y) and _fm(v1, n)):
                            ok = True
                if len(v_list) == 1 and _fm(r"(?i)y(=.+)?", v_list[0]):
                    ok = True
                if not ok:
                    add(oops, "nonboolean vd")
        if ftype == "date":
            iso = r"\d{4}-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?|--(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])"
            cdash = r"(0[1-9]|[12][0-9]|3[01])(?P<dlm>[-/ ]?)(?i:[a-z]{3})(?P=dlm)\d{4}"
            en = r"([A-Z][a-z]+ ([1-9]|[12][0-9]|3[01])|([1-9]|[12][0-9]|3[01]) [A-Z][a-z]+),? \d{4}"

            def chk(v):
                if not (_fm(iso, v) or _fm(cdash, v) or _fm(en, v)):
                    fail(v)
                if force_iso_dat and not _fm(iso, v):
                    fail(v)
                if force_cdash_dat and not _fm(cdash, v):
                    fail(v)
            if preset:
                chk(preset)
            for v in v_list if vd else []:
                if not _fm(HELLIP, v):
                    chk(v)
        if ftype == "time":
            t24 = r"([01]\d|2[0-3]):[0-5]\d(:[0-5]\d(\.\d{1,3})?)?"
            mer = r"(0?[1-9]|1[0-2])(:[0-5]\d(:[0-5]\d)?)? ?(?i:[ap]m|[ap]\.m\.)"
            if preset and not (_fm(t24, preset) or _fm(mer, preset)):
                fail(preset)
            for v in v_list if vd else []:
                if not _fm(HELLIP, v) and not (_fm(t24, v) or _fm(mer, v)):
                    fail(v)

    # ---- variable annotations
    both: list[str] = []
    if not_collected and not_submitted:
        isno.append("variables")
    else:
        both = [v for v in col_vars if v in sub_vars]
        col_vars = [v for v in col_vars if v not in both]
        sub_vars = [v for v in sub_vars if v not in both]
    vars_m: dict[str, str] = {}
    vars_l: list[str] = []
    if not_collected:
        vars_m[not_collected] = "no-cdash"
        vars_l.append(not_collected)
    for v in col_vars:
        vars_m[v] = "cdash"
        vars_l.append(v)
    for v in both:
        vars_m[v] = "cdash-sdtm"
        vars_l.append(v)
    for v in sub_vars:
        vars_m[v] = "sdtm"
        vars_l.append(v)
    if not_submitted:
        vars_m[not_submitted] = "no-sdtm"
        vars_l.append(not_submitted)
    to_scroll = {"no-cdash": "notCollected", "cdash": "collectionOnly", "cdash-sdtm": "collectionSubmission",
                 "sdtm": "submissionOnly", "no-sdtm": "notSubmitted"}

    # ---- response display
    inline = ""
    if ftype == "boolean":
        if not vd:
            v_list, vd_is_map, list_style = ["Y=Yes", "N=No"], True, "radio"
        if v_list == ["Y=(null)"]:
            v_list = ["Y=&nbsp;"]
        if not list_style or list_style != "radio":
            inline = "inline"
    show_as = "list" if list_style else "field"
    codelist = _to_list(cd_l, "or") if ct and cd_l else ""

    backup = ph = ""
    if show_as == "field" and not preset:
        backup = {"text": "_________________", "date": "_ _ / _ _ _ / _ _ _ _", "time": "_ _ : _ _ : _ _"}.get(ftype, "")
        if _fm("float|integer|number", ftype):
            backup = "_______"
        if prompt and query != prompt and query != "":
            ph = f" {prompt}"
        if _fm("text|integer|number", ftype) and vref and _fm(r".*(DAT|ST|EN)(DD|MO|YY)", vref):
            if _fm(".*DD", vref):
                backup, ph = "_ _", "dd"
            elif _fm(".*MO", vref):
                backup, ph = "_ _ _", "mon"
            elif _fm(".*YY", vref):
                backup, ph = "_ _ _ _", "yyyy"
        if _fm("text|integer", ftype) and vref and _fm(r".*(TIM|ST|EN)(HR|MI|SS)", vref):
            backup = "_ _"
        if backup:
            backup = f'<span class="tiny">{backup}</span>'
        if ph:
            ph = f' placeholder="{ph}"'
    dtl = None
    if preset:
        dtl = "Hidden/pre-populated" if "field" in hide else "Pre-populated"

    v_map: dict[str, str] = {}
    v_keys: list[str] = []
    kdups: list[str] = []
    vdups: list[str] = []
    if vd or ftype == "boolean":
        for val in v_list:
            if vd_is_map:
                k, val = (_splay(val, "=") + [""])[:2]
            else:
                k = val
            if val in v_map.values():
                add(vdups, val, True)
            if k in v_map:
                add(oops, "dup vd val", True)
                add(kdups, k, True)
            else:
                v_map[k] = val
                v_keys.append(k)

    # ---- rendering
    notafield = (comp and "type" in isno and "query" in isno and "variables" in isno and not preset and not vd
                 and not ct and not query_disp and not hidden)
    if state == "hiddenField":
        state = "hiddenField anno"
    i_list = _to_list(invalid, "and", '"') if invalid else ""
    d_list = _to_list(kdups, "and", '"') if kdups else ""
    s = "s" if len(kdups) == 1 else ""
    oops_m = {
        "bad type": f"&quot;{Type}&quot; is not a recognized input type.",
        "vartype vs type": f"The input type has been specified as &quot;{ftype}&quot;, but {vref} is a {vartype} variable.",
        "dup vd val": f"{d_list} appear{s} more than once in the set of permissible values.",
        "preset vs vd": f"&quot;{preset}&quot; is not among the permissible values given.",
        "invalid": f"{i_list} failed the {ftype} validation check.",
        "nonboolean vd": "The permissible values given are not consistent with a boolean format.",
    }
    isno_m = {"query": "Neither question text nor prompt given.",
              "variables": "No variables associated with this field.",
              "type": "Input type defaulted to &quot;text&quot."}
    err = "<strong>Error!</strong>"
    warn = '<ac:emoticon ac:name="warning"/>'
    s_ignore = '<ac:structured-macro ac:name="scroll-office-ignore"><ac:rich-text-body>'
    s_only = '<ac:structured-macro ac:name="scroll-office-only"><ac:rich-text-body>'
    s_close = "</ac:rich-text-body></ac:structured-macro>"
    s_table = ('<p><ac:structured-macro ac:name="scroll-tablelayout"><ac:parameter ac:name="style">#'
               "</ac:parameter></p>")

    c0 = comp if (comp and not preset) else " "
    c12 = ""
    if notafield:
        c12 = f'<!--td--><div class="instructions" colspan="2">{c0}</div><!--/td-->'
        c0 = " "
    c0 = f'<!--th--><div class="fieldInstructions">{c0}</div><!--/th-->'

    if "query" in isno and state == "visibleField":
        query = f"{err} {isno_m['query']}"
    if query:
        query = re.sub(r"(?<=/)(?<!</)(?!/\s*>)", "<wbr/>", query)
        query = (f'<label for="{name}">{query}</label> ' if show_as == "field"
                 else f'<span class="label">{query}</span> ')
    if dtl:
        dtl = f'<div class="anno state"><em class="fieldDetails">{dtl}</em></div>'
        if state.startswith("hidden") and not oops:
            ok = bool(query)
            if ct and ftype != "boolean":
                ok = False
            if show_as == "list" and list_style != "option" and ftype != "boolean" and len(v_keys) > 1:
                ok = False
            if ok:
                dtl = re.sub(r"(</?)div\b", r"\1span", dtl)
    variables = " ".join(f'<span class="variable {vars_m[v]}">{v}</span>' for v in vars_l)
    c1 = f'<div class="anno variables">{variables}</div>{dtl or ""}'
    if scroll:
        alt = "".join(f'<td>{s_table.replace("#", to_scroll[vars_m[v]])}<table><tbody><tr><td>{v}</td></tr>'
                      "</tbody></table></td>" for v in vars_l)  # FIX: macro closed with </table></table>
        if dtl:
            alt += f"<td>{dtl}</td>"
        if not vars_l:
            alt = f"<td>{err} {isno_m['variables']}</td>{alt}"
        alt = f'{s_table.replace("#", "fieldAnnotation")}<table><tbody><tr>{alt}</tr></tbody></table>'
        c1 = f"{s_ignore}{c1}{s_close}{s_only}{alt}{s_close}"
    c1 = f'<!--td--><div class="fieldLabel">{query or ""}{c1}</div><!--/td-->'

    c2 = ""
    if oops:
        c2 = err + "".join(" " + de_entity(oops_m[o]) for o in oops)
    elif show_as == "field":
        c2 = (f'<strong class="input readonly">{preset}</strong>' if preset
              else f'<input name="{name}"{ph} />{backup}')
    else:
        disabled = " disabled" if preset else ""
        uncheck = 'style="color: rgb(102,102,102);"'
        fallback = "" if (list_style == "option" and scroll) else None
        for v in v_keys:
            val = v_map[v]
            checked = " checked" if preset and (v == preset or val == preset) else ""
            dup = f" <small>{warn} Duplicate</small>" if val in vdups else ""
            if list_style == "option":
                sel = " selected" if checked else ""
                c2 += f'<option value="{v}"{disabled}{sel}>{val}{dup.replace(warn, "!")}</option>'
                if fallback is not None:
                    fv = f"{v} = {val}" if vd_is_map else val
                    if checked:
                        fv = f"<strong>{fv}</strong>"
                    fallback += f"<li>{fv}{dup}</li>"
            else:
                if vd_is_map:
                    val = f'<span class="tiny">{v} = </span>{val}'
                if checked:
                    val = f"<strong>{val}</strong>"
                elif preset:
                    val = f"<span {uncheck}>{val}</span>"
                if _fm(HELLIP, val):
                    c2 += '<li style="padding-left:1.5em">...</li>'
                else:
                    c2 += (f'<li><label><input type="{list_style}" name="{name}" value="{v}"{disabled}{checked} />'
                           f"{val}</label>{dup}</li>")
        if list_style == "option":
            c2 = f'<select id="{name}" name="{name}"><option{disabled}>Select...</option>{c2}</select>'
        else:
            c2 = f'<ul class="radio {inline}">{c2}</ul>'
        if fallback:
            c2 = f"{s_ignore}{c2}{s_close}{s_only}<ul>{fallback}</ul>{s_close}"
    if not oops and ct and codelist:
        c2 += f'<div class="anno codelist"><em class="fieldDetails">&lt;{codelist} codelist&gt;</em></div>'
    c2 = f'<!--td--><div class="fieldInput">{c2}</div><!--/td-->'

    issues = "<br/>".join(jira_macro(k) for k in jid) if jira else ""
    if verbose:
        report.update(oops=oops, isno=isno, hide=hide, name=name, type=ftype, state=state, listStyle=list_style,
                      vars=vars_l)
        rep = " ".join(f"<b>{k}</b>: {v}" for k, v in sorted(report.items()))
        issues += (f'<details><div style="position:absolute; background-color:white;z-index:1;"><p>{rep}</p>'
                   "</div></details>")
    c3 = issues or " "
    if scroll:
        c3 = f"{s_ignore}{c3}{s_close}"
    c3 = f'<!--td--><div class="fieldIssues">{c3}</div><!--/td-->'
    if notafield:
        return f'<!--tr--><div class="crf instructions ">{c0}{c12}{c3}</div><!--/tr-->'
    return f'<!--tr--><div class="crf field {state}">{c0}{c1}{c2}{c3}</div><!--/tr-->'


# ----------------------------------------------------------------- pusher

PARM_PATTERNS = {
    "ID": r".*ID.*",
    "QText": r"(?i)q(uestion )?text",
    "Prompt": r"(?i)prompt",
    "QDisp": r"(?i).*(display(ed)? query|query.*display|qtext or prompt).*",
    "ColVar": r".*\bCDASH(IG)? [Vv]ariable(?! Label)\b.*",
    "SubVar": r"(?!.*\b[Ii]nstructions\b)(?!.*\bSDTM.*[Tt]arget\s+[Mm]apping).*\bSDTM(\(?IG\)?)?\s+([Vv]ariable|[Tt]arget)\b.*",
    "Type": r"(?i).*\b(format|type)\b.*",
    "CDList": r"(?i).*\bcode ?list\b.*",
    "VSet": r"(?i)(?=.*value)(?!.*display).*(defined|permissible|value ?set).*",
    "VSDisp": r"(?i)(?!.*value).*(display.*\b(as|style)\b|list style).*",
    "Presp": r"(?i)(?=.*value).*(not entered|specified|populated|print|default|fixed).*",
    "Hide": r"(?i).*\bhidd?en?\b.*",
    "CompInstr": r".*(Case Report Form|CRF|Form) [Cc]ompletion.*",
    "JIRA": r"JIRA",
}


def _storage_jira_to_comments(html: str) -> tuple[str, bool]:
    """Replace JIRA macros (storage or rendered) with ``<!--KEY-->`` holders."""
    found = False

    def sf(m):
        nonlocal found
        found = True
        k = re.search(r'<ac:parameter ac:name="key">([^<]*)</ac:parameter>', m.group(0))
        return f"<!--{k.group(1)}-->" if k else ""
    html = re.sub(r'<ac:structured-macro[^>]*ac:name="jira".*?</ac:structured-macro>', sf, html, flags=re.S)

    def rendered(m):
        nonlocal found
        found = True
        k = re.search(r'data-jira-key="([A-Z]{1,10}-\d+)"', m.group(0)) or \
            re.search(r"<a[^>]*>([A-Z]{1,10}-\d+)</a>", m.group(0))
        return f"<!--{k.group(1)}-->" if k else ""
    html = re.sub(r'<span class="jira-issue.*?</span>(\s*</span>)?', rendered, html, flags=re.S)
    return html, found


def xformpusher(body: str = "", troubleshoot: bool | str = False, emit_macros: bool = False, **_) -> str:
    """``{xformpusher}``: build an annotated CRF from a CDASH metadata table."""
    from ..storage import get_element
    data = body or ""
    stop: list[str] = []
    notes: list[str] = []
    table = None
    el = get_element(data, "<table", "</table>")
    if el:
        table = el[0]
        if data.find("<table", data.find("</table")) > -1:
            stop.append("multiple tables")
        if re.search(r'(col|row)span="(?!1")\d+"', table):
            stop.append("merged cells")
        if stop:
            table = None

    out = ""
    head: list[str] = []
    order = None
    has_order = False
    table_p: list[dict] = []
    if table:
        t = re.sub(r"<!--([^-]*(?!-->)-)*[^-]*-->", "", table)
        t = re.sub(r"(<(t[dh])\b[^>]*>)\s*(<br\s*/?>|<p[^>]*>\s*<br\s*/?>\s*</p>)\s*(?=</\2>)", r"\1&nbsp;", t)
        t = re.sub(r'<time datetime="([^"]*)"([^<]*(?!</time>)<)*[^<]*</time>', r"\1", t)
        t = re.sub(r"</(div|h\d|p(re)?)>\s*<(div|h\d|p(re)?)>|<br */?>", " ", t)
        t = re.sub(r"\s+", " ", t)
        t = re.sub(r"[“”]|[rl]dquo", "&quot;", t)
        t = re.sub(r"[‘’]|[rl]squo", "&apos;", t)
        t = re.sub(r"−|&minus;", "-", t)
        t, has_jira = _storage_jira_to_comments(t)
        t = re.sub(r"<(?!/t[dhr])/?[\w:]+[^>]*>", "", t)
        t = re.sub(r"(?<!>)" + BLANK + "|" + BLANK + r"(?!<)", " ", t)
        t = re.sub(r"\s+", " ", t)
        rows = [r.strip() for r in re.split("</tr>", t)]
        while rows and rows[-1] == "":
            rows.pop()
        table_l = []
        for i, row in enumerate(rows):
            if has_jira:
                keys = re.findall(r"<!--([A-Z]{1,10}-\d+)-->", row)
                if keys:
                    row = re.sub(r"<!--.*?-->", "", row) + ";".join(keys) + "</td>"
                else:
                    row += "JIRA</td>" if i == 0 else "&nbsp;</td>"
            cells = [c.strip() for c in re.split(r"</t[dh]>", row)]
            while cells and cells[-1] == "":
                cells.pop()
            table_l.append(cells)
        head, table_l = (table_l[0], table_l[1:]) if table_l else ([], [])
        col_m: dict[int, str] = {}
        unknown: dict[int, str] = {}
        for c, column in enumerate(head):
            if re.fullmatch(r"(?i).*\border.*", column):
                order = c
            for key, pat in PARM_PATTERNS.items():
                if re.fullmatch(pat, column):
                    col_m[c] = key
            if c not in col_m:
                unknown[c] = column
        if order is not None:
            unknown.pop(order, None)
        nums: list[str] = []
        for cells in table_l:
            parms: dict = {}
            for c, key in col_m.items():
                if c < len(cells) and not re.fullmatch(BLANK, cells[c]):
                    if not re.fullmatch(NA, cells[c]) or re.fullmatch("QText|Prompt", key):
                        if key in parms and key in ("ColVar", "SubVar", "VSet", "CDList"):
                            vals = [p.strip() for p in parms[key].split(";") if p.strip()]
                            nv = cells[c].strip()
                            if nv and nv not in vals:
                                vals.append(nv)
                            parms[key] = "; ".join(vals)
                        else:
                            parms[key] = cells[c]
            parms["troubleshoot"] = as_bool(troubleshoot)
            parms["scrollify"] = "true"
            table_p.append(parms)
            if order is not None:
                nums.append(cells[order] if order < len(cells) else "")
        if order is not None:
            has_order = all(re.fullmatch(r"-?\d+", n) for n in nums) and len(set(nums)) == len(nums)
            if any(not re.fullmatch(r"-?\d+", n) and not re.fullmatch(BLANK, n) for n in nums):
                notes.append("nan order")
        keyed = [(int(nums[r]) if has_order else r, table_p[r]) for r in range(len(table_p))]
        if has_order:
            keyed.sort(key=lambda x: x[0])
        fields = []
        for _, row in keyed:
            # "Restored prod behaviour": AEYN is forced to a boolean radio list.
            if (row.get("ColVar") or "").strip() == "AEYN":
                row["Type"] = "boolean"
                row.setdefault("VSDisp", "radio")
            if emit_macros:
                p = "".join(f'<ac:parameter ac:name="{k}">{v}</ac:parameter>' for k, v in row.items())
                fields.append(f'<ac:structured-macro ac:name="xformrenderer">{p}</ac:structured-macro>')
            else:
                fields.append(xformrenderer(**row))
        out = "".join(fields)

    warn_m = {"multiple tables": "Please place only one table inside the macro.",
              "merged cells": "The metadata table contains merged cells. Please unmerge them.",
              "unknown jira": "Maintenance needed: Unable to retrieve issue key for JIRA issue(s).",
              "nan order": f"There are missing and/or non-integer values in the &quot;{head[order] if order is not None and head else ''}&quot; column."}
    warning = ""
    if stop or notes:
        keys = stop or notes
        title = "Unable to render aCRF" if stop else ("CRF Maker Debug Message" + ("s" if len(notes) > 1 else ""))
        inner = ("<ul>" + "".join(f"<li>{warn_m[k]}</li>" for k in keys) + "</ul>") if len(keys) > 1 \
            else f"<p>{warn_m[keys[0]]}</p>"
        warning = box(inner, "note", title)
    result = ""
    if table:
        crf = (('<ac:structured-macro ac:name="xformtableizer"><ac:parameter ac:name="scrollify">true</ac:parameter>'
                f"<ac:rich-text-body>{out}</ac:rich-text-body></ac:structured-macro>") if emit_macros
               else xformtableizer(out, scrollify=True))
        result = crf + box(f'<div class="metaspec">{body}</div>', "expand", "View CRF Metadata")
        if as_bool(troubleshoot):
            rep = (f"<p><b>Rows</b>: {len(table_p)} <b>Columns</b>: {len(head)} <b>Unrecognized</b>: "
                   f"{list(unknown.values())} <b>Ordered</b>: {has_order}</p>"
                   + code_box(table, "Clean Copy", "xml") + code_box("\n".join(map(str, table_p)),
                                                                     "Array of Parameterized Hashmaps", "xml"))
            result += box(rep, "panel", "Troubleshooting")
    return warning + result
