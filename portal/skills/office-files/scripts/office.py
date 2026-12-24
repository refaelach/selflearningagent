"""Office files that look right the first time, in English and in Hebrew. Runs on the employee's own computer."""
import csv as _csv
import datetime
import html
import re

INK, SOFT, LINE = "1C1C1C", "F1F1EF", "D9D9D6"


def _rtl(*texts) -> bool:
    text = " ".join(map(str, texts))
    return len(re.findall("[א-ת]", text)) > len(re.findall("[A-Za-z]", text)) / 2


def _value(cell):
    return cell[1] if isinstance(cell, tuple) else cell


def excel(path: str, sheets: dict, total: list = (), money: str = "") -> None:
    import xlsxwriter
    from xlsxwriter.utility import xl_col_to_name
    book = xlsxwriter.Workbook(path, {"default_date_format": "dd/mm/yyyy"})
    look = lambda **kw: book.add_format({"font_name": "Arial", "font_size": 11, "valign": "vcenter", **kw})
    number, whole = ("#,##0.00", "#,##0")
    for name, rows in sheets.items():
        head, rows = [str(c) for c in rows[0]], [list(r) for r in rows[1:]]
        wrong = [n for n, r in enumerate(rows, 2) if len(r) != len(head)]
        if wrong or [t for t in total if t not in head and len(sheets) == 1]:
            raise ValueError(f"rows {wrong} don't have {len(head)} cells, or a total column is not one of {head}")
        page = book.add_worksheet(re.sub(r"[\[\]:*?/\\]", " ", name)[:31])
        rtl = _rtl(name, *head, *[c for r in rows for c in r if isinstance(c, str)])
        if rtl:
            page.right_to_left()
        side = "right" if rtl else "left"
        page.set_row(0, 24)
        kinds = []
        for i, title in enumerate(head):
            column = [_value(r[i]) for r in rows if _value(r[i]) not in (None, "")]
            numbers = bool(column) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in column)
            form = number if numbers and any(float(v) != int(v) for v in column) else whole
            if numbers and money and title in total:
                form += f' "{money}"'
            kinds.append({"num_format": form} if numbers else {"align": side})
            shown = [f"{v:,.2f} {money}" if numbers else "00/00/0000" if isinstance(v, datetime.date) else str(v) for v in column]
            page.set_column(i, i, min(max(map(len, [title, *shown])) + 4, 50))
            page.write(0, i, title, look(bold=True, font_color="FFFFFF", bg_color=INK, align="right" if numbers else side))
        for n, r in enumerate(rows, 1):
            for i, cell in enumerate(r):
                form = look(bottom=1, bottom_color=LINE, text_wrap=len(str(_value(cell))) > 46, **kinds[i])
                if isinstance(cell, tuple):
                    page.write_formula(n, i, cell[0], form, cell[1])
                elif isinstance(cell, (datetime.date, datetime.datetime)):
                    page.write_datetime(n, i, cell, look(bottom=1, bottom_color=LINE, align=side, num_format="dd/mm/yyyy"))
                elif isinstance(cell, (int, float)) and not isinstance(cell, bool):
                    page.write_number(n, i, cell, form)
                else:
                    page.write_string(n, i, "" if cell is None else str(cell), form)
        sums = {i: sum(_value(r[i]) or 0 for r in rows) for i, t in enumerate(head) if t in total}
        if sums:
            for i in range(len(head)):
                form = look(bold=True, bg_color=SOFT, top=1, **kinds[i])
                if i in sums:
                    a = xl_col_to_name(i)
                    page.write_formula(len(rows) + 1, i, f"=SUM({a}2:{a}{len(rows) + 1})", form, sums[i])
                else:
                    page.write(len(rows) + 1, i, ("סה״כ" if rtl else "Total") if i == 0 else "", form)
        page.freeze_panes(1, 0)
        if rows:
            page.autofilter(0, 0, len(rows), len(head) - 1)
        page.set_landscape()
        page.set_paper(9)
        page.fit_to_pages(1, 0)
        print(f"{path} / {name}: {len(rows)} rows, columns {head}", *[f"total {head[i]} = {s:,}" for i, s in sums.items()], sep="; ")
    book.close()


def csv(path: str, rows: list) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        _csv.writer(f).writerows([[_value(c) if c is not None else "" for c in r] for r in rows])
    print(f"{path}: {len(rows) - 1} rows, columns {rows[0]}")


def _blocks(text: str) -> list:
    """[(kind, content)]: kind is h1, h2, h3, ul, ol, table or p."""
    out, lines, i = [], text.strip().split("\n"), 0
    cells = lambda x: [c.strip() for c in x.strip().strip("|").split("|")]
    while i < len(lines):
        x = lines[i].strip()
        i += 1
        if not x or re.fullmatch(r"[-*_]{3,}", x):
            continue
        if m := re.match(r"(#{1,3})\s+(.*)", x):
            out.append((f"h{len(m[1])}", m[2]))
        elif x.startswith("|"):
            rows = [x]
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(("table", [cells(r) for r in rows if not re.fullmatch(r"[\s|:-]+", r)]))
        elif m := re.match(r"([-*•]|\d+[.)])\s+(.*)", x):
            kind = "ol" if m[1][0].isdigit() else "ul"
            if out and out[-1][0] == kind and lines[i - 2].strip():
                out[-1][1].append(m[2])
            else:
                out.append((kind, [m[2]]))
        elif out and out[-1][0] == "p" and i > 1 and lines[i - 2].strip():
            out[-1] = ("p", out[-1][1] + "\n" + x)
        else:
            out.append(("p", x))
    return out


def word(path: str, text: str) -> None:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    doc, rtl = Document(), _rtl(text)
    for s in doc.sections:
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Cm(2.3)
    for name, size in (("Normal", 11), ("Heading 1", 20), ("Heading 2", 14), ("Heading 3", 12)):
        style = doc.styles[name]
        style.font.name, style.font.size, style.font.color.rgb = "Arial", Pt(size), RGBColor.from_string(INK)
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for at in list(fonts.attrib):
            if "Theme" in at:
                del fonts.attrib[at]
        for at in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(at), "Arial")
        style.paragraph_format.space_after = Pt(8)

    def flag(parent, tag, **at):
        el = OxmlElement(tag)
        for a, v in at.items():
            el.set(qn(f"w:{a}"), v)
        parent.append(el)

    def fill(p, content, size, bold=False, color=""):
        for part in re.split(r"(\*\*.+?\*\*)", content):
            if part:
                strong = part.startswith("**") and part.endswith("**") and len(part) > 4
                run = p.add_run(part[2:-2] if strong else part)
                run.bold = strong or bold or None
                if color:
                    run.font.color.rgb = RGBColor.from_string(color)
                props = run._r.get_or_add_rPr()
                if strong or bold:                 # Hebrew has its own bold and its own size in Word
                    flag(props, "w:bCs")
                flag(props, "w:szCs", val=str(size * 2))
                if rtl:
                    flag(props, "w:rtl")
        if rtl:
            props = p._p.get_or_add_pPr()
            el = OxmlElement("w:bidi")
            props.insert_element_before(el, "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing",
                                        "w:jc", "w:rPr", "w:sectPr")

    for kind, content in _blocks(text):
        if kind[0] == "h":
            level = int(kind[1])
            fill(doc.add_heading(level=level), content, {1: 20, 2: 14, 3: 12}[level], True)
        elif kind in ("ul", "ol"):
            for n, x in enumerate(content, 1):     # numbers typed, so that every list starts at 1
                p = doc.add_paragraph(style="List Bullet" if kind == "ul" else None)
                p.paragraph_format.space_after = Pt(4)
                fill(p, x if kind == "ul" else f"{n}. {x}", 11)
        elif kind == "table":
            wide = max(map(len, content))
            table = doc.add_table(rows=0, cols=wide, style="Table Grid")
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            if rtl:
                props = table._tbl.tblPr
                el = OxmlElement("w:bidiVisual")
                props.insert(1, el)
            for n, r in enumerate(content):
                row = table.add_row()
                for cell, x in zip(row.cells, r + [""] * wide):
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(4)
                    fill(p, x, 10, n == 0, "FFFFFF" if n == 0 else "")
                    if n == 0:
                        flag(cell._tc.get_or_add_tcPr(), "w:shd", val="clear", color="auto", fill=INK)
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
        else:
            fill(doc.add_paragraph(), content, 11)
    doc.save(path)
    _told(path, text)


def pdf(path: str, text: str) -> None:
    from weasyprint import HTML
    say = lambda x: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(x)).replace("\n", "<br>")
    body = []
    for kind, content in _blocks(text):
        if kind in ("ul", "ol"):
            body.append(f"<{kind}>" + "".join(f"<li>{say(x)}</li>" for x in content) + f"</{kind}>")
        elif kind == "table":
            rows = ["".join(f"<{t}>{say(x)}</{t}>" for x in r) for r, t in zip(content, ["th"] + ["td"] * len(content))]
            body.append("<table><thead><tr>" + rows[0] + "</tr></thead><tbody>" + "".join(f"<tr>{r}</tr>" for r in rows[1:]) + "</tbody></table>")
        else:
            body.append(f"<{kind}>{say(content)}</{kind}>")
    side = "rtl" if _rtl(text) else "ltr"
    page = HTML(string=f"""<html lang="{'he' if side == 'rtl' else 'en'}" dir="{side}"><meta charset="utf-8"><style>
@page {{ size: A4; margin: 2.2cm }} body {{ font: 11pt/1.55 "Noto Sans", "Noto Sans Hebrew", "DejaVu Sans", sans-serif; color: #{INK} }}
h1 {{ font-size: 21pt; line-height: 1.25; margin: 0 0 14pt }} h2 {{ font-size: 14pt; margin: 18pt 0 6pt }} h3 {{ font-size: 12pt; margin: 14pt 0 4pt }}
h1, h2, h3 {{ break-after: avoid }} p, ul, ol {{ margin: 0 0 9pt }} ul, ol {{ padding-inline-start: 18pt }}
table {{ width: 100%; border-collapse: collapse; margin: 4pt 0 14pt; font-size: 10pt }} tr {{ break-inside: avoid }}
th {{ background: #{INK}; color: #fff; text-align: start; padding: 6pt 8pt }} td {{ border-bottom: 1px solid #{LINE}; padding: 6pt 8pt; vertical-align: top }}
</style><body>{''.join(body)}</body></html>""").render()
    page.write_pdf(path)
    _told(path, text, f"{len(page.pages)} page(s)")


def _told(path: str, text: str, more: str = "") -> None:
    kinds = [k for k, _ in _blocks(text)]
    print(f"{path}: {len(text.split())} words, {kinds.count('table')} table(s)", more, sep="; " if more else "")
