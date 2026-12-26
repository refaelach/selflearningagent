"""Finds where to sign in a PDF, and puts signatures, dates and words on it. Runs only on a locked computer of its own, without a
network and thrown away after each document (portal/signing.py starts it): what is in a PDF may come from anyone.

One JSON comes in, one goes out. Every place is in percent of the page as people see it: x from the left, y from the top."""
import base64
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile

LONG, DRAWN = 200, 40                       # pages in a document; pages that are looked at for lines
SIGN = re.compile(r"חתימ|חותמת|חתום|signature|signed|sign here|signatory", re.I)
FILL = re.compile(r"חתימ|חותמת|חתום|תאריך|^שם|ת\.?\s?ז|ח\.?\s?פ|תפקיד|signature|signed|sign here|date|name|title|stamp|\bID\b", re.I)
RATIO = {"signature": .075, "stamp": .13}    # how high it gets at most, of the page
CODES = {"locked": "The PDF is locked with a password, or its sender closed it for changes. It can't be signed here: ask for an open copy.",
         "sealed": "Somebody already signed this file with a digital certificate, and any change would break their signature. It can't be signed here.",
         "broken": "This file is not a PDF that can be opened.", "long": f"This document is too long: up to {LONG} pages."}


class No(Exception):
    """Something the employee has to hear."""


def run(*args) -> str:
    return subprocess.run(args, capture_output=True, text=True, timeout=50, check=True).stdout


def opened(path: str):
    from pypdf import PdfReader
    from pypdf.constants import UserAccessPermissions as May
    try:
        r = PdfReader(path)
        if r.is_encrypted:
            if not r.decrypt(""):
                raise No(CODES["locked"])
            may = r.user_access_permissions
            if may is not None and not may & (May.MODIFY | May.ADD_OR_MODIFY | May.FILL_FORM_FIELDS):
                raise No(CODES["locked"])
        n = len(r.pages)
    except No:
        raise
    except Exception as e:
        raise No(CODES["broken"]) from e
    if not n:
        raise No(CODES["broken"])
    if n > LONG:
        raise No(CODES["long"])
    if any(str(f.get("/FT")) == "/Sig" and f.get("/V") for f in fields(r)):
        raise No(CODES["sealed"])
    return r


def fields(r) -> list:
    out = []
    try:
        todo = list((r.trailer["/Root"].get("/AcroForm") or {}).get("/Fields") or [])
        while todo and len(out) < 2000:
            f = todo.pop(0).get_object()
            out.append(f)
            todo += list(f.get("/Kids") or [])
    except Exception:
        pass
    return out


def turned(page) -> int:
    return int(page.rotation or 0) % 360


def seen(page) -> tuple:
    """How wide and high people see it, in points."""
    w, h = float(page.cropbox.width), float(page.cropbox.height)
    return (h, w) if turned(page) in (90, 270) else (w, h)


def back(page) -> tuple:
    """From what people see (points, from the bottom left) to how the page is written."""
    w, h, x, y = float(page.cropbox.width), float(page.cropbox.height), float(page.cropbox.left), float(page.cropbox.bottom)
    return {0: (1, 0, 0, 1, x, y), 90: (0, 1, -1, 0, x + w, y), 180: (-1, 0, 0, -1, x + w, y + h), 270: (0, -1, 1, 0, x, y + h)}[turned(page)]


def words(path: str, n: int) -> list:
    """[(x0, y0, x1, y1, word)] in points, from the top left."""
    out = []
    for m in re.finditer(r'<word xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="([-\d.]+)">(.*?)</word>',
                         run("pdftotext", "-bbox", "-cropbox", "-f", str(n), "-l", str(n), path, "-")):
        out.append((*map(float, m.groups()[:4]), forward(html.unescape(m[5]))))
    return out


def forward(word: str) -> str:
    """Hebrew comes out in the order of the eye, from the left."""
    return word[::-1].translate(str.maketrans("()[]", ")(][")) if re.search("[א-ת]", word) else word


def lines(some: list) -> list:
    """Words that stand next to each other on one line. -> [(x0, y0, x1, y1, text)]"""
    out = []
    for w in sorted(some, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        mid = (w[1] + w[3]) / 2
        row = next((r for r in out[-6:] if abs((r[0][1] + r[0][3]) / 2 - mid) < 4), None)
        row.append(w) if row else out.append([w])
    return [(min(w[0] for w in r), min(w[1] for w in r), max(w[2] for w in r), max(w[3] for w in r), said(r)) for r in out]


def said(row: list) -> str:
    he = sum(bool(re.search("[א-ת]", w[4])) for w in row)
    return " ".join(w[4] for w in sorted(row, key=lambda w: w[0], reverse=he * 2 > len(row) or he and len(row) < 4))


def rules(path: str, n: int) -> list:
    """The lines people write on: drawn, dotted or typed, also in a scan. Found in the picture of the page. -> [(x0, y, x1)] in points"""
    import numpy as np
    from PIL import Image
    dpi = 108
    with tempfile.TemporaryDirectory() as d:
        run("pdftoppm", "-gray", "-cropbox", "-r", str(dpi), "-f", str(n), "-l", str(n), path, d + "/p")
        a = np.asarray(Image.open(os.path.join(d, os.listdir(d)[0]))) < 150
    h, w = a.shape
    px, out = dpi / 72, []
    gap, least = int(4 * px), max(int(w * .07), 20)
    for y in range(int(12 * px), h):
        at = np.flatnonzero(a[y])
        if len(at) < least * .25:
            continue
        for part in np.split(at, np.flatnonzero(np.diff(at) > gap) + 1):
            x0, x1 = int(part[0]), int(part[-1]) + 1
            if x1 - x0 < least or len(part) < (x1 - x0) * .25:
                continue
            clear = a[max(0, y - int(11 * px)):y - int(1.5 * px), x0:x1]            # there has to be room to write on it
            under = a[min(h - 1, y + int(2 * px)):y + int(3.5 * px), x0:x1]
            if clear.any(axis=0).mean() > .15 or (under.size and under.any(axis=0).mean() > .12):
                continue
            if out and any(y - r[1] <= 4 and r[0] < x1 and x0 < r[2] for r in out[-8:]):
                continue
            out.append([x0, y, x1])
    return [(x0 / px, y / px, x1 / px) for x0, y, x1 in out if x1 - x0 < w * .8][:60]


def near(rule: tuple, some: list) -> str:
    x0, y, x1 = rule
    some = [w for w in some if not re.fullmatch(r"[_.…\-–:\s]+", w[4])]
    row = [w for w in some if y - 14 < (w[1] + w[3]) / 2 < y + 5]
    left, right = [w for w in row if 0 <= x0 - w[2] + 4 < 90], [w for w in row if 0 <= w[0] - x1 + 4 < 90]
    side = [w for w in right if re.search("[א-ת]", w[4])] or [w for w in left if not re.search("[א-ת]", w[4])] or left or right       # what is asked for stands before the line
    below = [w for w in some if 0 <= w[1] - y + 4 < 16 and w[2] > x0 and w[0] < x1]
    above = [] if side or below else [w for w in some if 0 <= y - w[3] < 30 and w[2] > x0 and w[0] < x1]
    return " / ".join(said(x)[:80] for x in (side, below, above) if x)


def places(path: str) -> dict:
    r = opened(path)
    out, scans = [], []
    for n, page in enumerate(r.pages, 1):
        if n > DRAWN:
            break
        w, h = seen(page)
        some, on = words(path, n), rules(path, n)
        if not some:
            scans.append(n)
        put = lambda x0, y, x1, what, text: out.append({"page": n, "what": what, "near": text, "x": round(x0 / w * 100, 1), "y": round(y / h * 100, 1), "width": round((x1 - x0) / w * 100, 1)})
        for x0, y, x1 in on:
            put(x0, y, x1, "line", near((x0, y, x1), some))
        for x0, y0, x1, y1, text in lines(some):
            if SIGN.search(text) and len(text) < 60 and not any(abs(y - y1) < 24 for _, y, _ in on):
                put(x0, y0 - 2, x1, "words, no line", text)
    keep = lambda p: bool(FILL.search(p["near"]))
    first = [p for p in out if keep(p)]
    return {"pages": len(r.pages), "scans": scans, "places": sorted((first + [p for p in out if not keep(p)])[:60], key=lambda p: (p["page"], p["y"], p["x"])),
            "looked": min(len(r.pages), DRAWN)}


def pictures(raw: dict) -> dict:
    """The person's signature and the company's stamp, cleaned of everything but the picture. -> {what: (address, height for width)}"""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 8_000_000
    out = {}
    for what, data in raw.items():
        im = Image.open(io.BytesIO(base64.b64decode(data)), formats=["PNG"]).convert("RGBA")
        b = io.BytesIO()
        im.save(b, "PNG")
        out[what] = ("data:image/png;base64," + base64.b64encode(b.getvalue()).decode(), im.height / im.width)
    return out


def boxed(m: dict, w: float, h: float, art: dict) -> tuple:
    """-> (left, top, width, height in points, how it is written)"""
    x, y = m["x"] / 100 * w, m["y"] / 100 * h
    room = m["width"] / 100 * w if m.get("width") else 0
    if m["what"] in art:
        src, ratio = art[m["what"]]
        wide = min(room or w * .2, w * .4)
        high = min(wide * ratio, h * RATIO[m["what"]])
        real = high / ratio
        left, top = x + (max(room, real) - real) / 2, y - high * (.86 if m["what"] == "signature" else 1)        # a signature reaches a little under the line
        return left, top, real, high, f'<img src="{src}" style="width:{real:.1f}pt;height:{high:.1f}pt">'
    text = "✓" if m["what"] == "check" else m["text"]
    size = float(m.get("size") or 11)
    wide = len(text) * size * .58
    if room and wide > room:
        size = max(size * room / wide, 0)
        if size < 6:
            raise No(f"“{text}” is too long for the place on page {m['page']}: it needs more width, or fewer words.")
        wide = len(text) * size * .58
    wide, high = max(room, wide), size * 1.35
    way = "rtl" if re.search("[א-ת]", text) else "ltr"
    return x, y - high - 2, wide, high, (f'<div dir="{way}" style="width:{wide:.1f}pt;font-size:{size:.1f}pt;line-height:{high:.1f}pt;text-align:{"center" if room else "left"}">'
                                         f'{html.escape(text)}</div>')


def nothing_from_outside(url, *a, **k):
    if url.startswith("data:image/png;base64,"):
        return {"string": base64.b64decode(url.partition(",")[2]), "mime_type": "image/png"}
    raise ValueError("closed")


def sign(path: str, marks: list, raw: dict, over: bool) -> dict:
    from pypdf import PdfReader, PdfWriter, Transformation
    from weasyprint import HTML
    r, art = opened(path), pictures(raw)
    writer = PdfWriter(clone_from=r)
    pages = sorted({m["page"] for m in marks})
    if pages[-1] > len(r.pages) or pages[0] < 1:
        raise No(f"There is no page {pages[-1] if pages[-1] > len(r.pages) else pages[0]}: the document has {len(r.pages)}.")
    hidden = []
    for n in pages:
        page = writer.pages[n - 1]
        (w, h), some, put, where = seen(page), words(path, n), [], []
        for m in [m for m in marks if m["page"] == n]:
            left, top, wide, high, body = boxed(m, w, h, art)
            if left < -2 or top < -2 or left + wide > w + 2 or top + high > h + 2:
                raise No(f"The {m['what']} on page {n} would fall off the page. y is the line it stands on, in percent from the top.")
            for x0, y0, x1, y1, word in some:
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                if m["what"] != "stamp" and re.search(r"\w", word.replace("_", "")) and left < cx < left + wide and top + high * .12 < cy < top + high * .9:
                    hidden.append((n, m["what"], word))
            where.append((left + wide / 2, h - (top + high / 2)))
            put.append(f'<div style="position:absolute;left:{left:.1f}pt;top:{top:.1f}pt;width:{wide:.1f}pt;height:{high:.1f}pt;white-space:nowrap">{body}</div>')
        sheet = HTML(string=f'<meta charset="utf-8"><style>@page{{size:{w:.2f}pt {h:.2f}pt;margin:0}}body{{margin:0;color:#14213d;font-family:"Noto Sans Hebrew","Noto Sans","DejaVu Sans",sans-serif}}'
                            f'img{{display:block}}</style>{"".join(put)}', url_fetcher=nothing_from_outside).write_pdf()
        go = back(page)
        page.merge_transformed_page(PdfReader(io.BytesIO(sheet)).pages[0], Transformation(go))
        fields_under(page, [(go[0] * x + go[2] * y + go[4], go[1] * x + go[3] * y + go[5]) for x, y in where])
    if hidden and not over:
        some = {}
        for n, what, word in hidden:
            some.setdefault((n, what), []).append(word)
        raise No("Nothing was signed yet, because words would be covered. " + " ".join(f"Page {n}, the {what} would cover “{' '.join(x[:8])}”." for (n, what), x in some.items())
                 + " Move it to an empty place or give it less width.")
    b = io.BytesIO()
    writer.write(b)
    done = path + ".signed.pdf"
    with open(done, "wb") as f:
        f.write(b.getvalue())
    return {"pdf": base64.b64encode(b.getvalue()).decode(), "of": len(r.pages), "looks": [{"page": n, "jpg": look(done, n)} for n in pages[:6]], "signed": pages}


def fields_under(page, points: list) -> None:
    """An empty field of a form lies on top of the page: the one that is written on goes, or it hides the writing."""
    from pypdf.generic import ArrayObject, NameObject
    old = page.get("/Annots")
    if not old:
        return
    keep = ArrayObject()
    for a in old.get_object():
        o = a.get_object()
        x0, y0, x1, y1 = map(float, o.get("/Rect") or (0, 0, 0, 0))
        if o.get("/Subtype") == "/Widget" and not o.get("/V") and any(min(x0, x1) <= x <= max(x0, x1) and min(y0, y1) <= y <= max(y0, y1) for x, y in points):
            continue
        keep.append(a)
    page[NameObject("/Annots")] = keep


def look(path: str, n: int) -> str:
    """The page as it will be, as a picture."""
    with tempfile.TemporaryDirectory() as d:
        run("pdftoppm", "-jpeg", "-jpegopt", "quality=82", "-cropbox", "-scale-to", "1500", "-f", str(n), "-l", str(n), path, d + "/p")
        with open(os.path.join(d, os.listdir(d)[0]), "rb") as f:
            return base64.b64encode(f.read()).decode()


def main() -> None:
    job = json.load(sys.stdin)
    with tempfile.TemporaryDirectory() as d:
        path = d + "/in.pdf"
        with open(path, "wb") as f:
            f.write(base64.b64decode(job["pdf"]))
        try:
            out = places(path) if job["do"] == "places" else sign(path, job["marks"], job["pictures"], job.get("over", False))
        except No as e:
            out = {"no": str(e)}
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
