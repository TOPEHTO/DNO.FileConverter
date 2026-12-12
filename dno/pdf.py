import re
from io import BytesIO

from .system import FONT, run


def pages(expr, count):
    if expr == "odd":
        return list(range(0, count, 2))
    if expr == "even":
        return list(range(1, count, 2))
    if expr == "reverse":
        return list(reversed(range(count)))
    if not expr:
        return list(range(count))
    result = []
    for part in expr.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part.strip())
        if not m:
            raise ValueError("Пример диапазона страниц — 1,3-5,2")
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= min(a, b) <= max(a, b) <= count:
            raise ValueError(f"Страницы должны быть от 1 до {count}")
        step = 1 if b >= a else -1
        result.extend(range(a - 1, b - 1 + step, step))
    return result


def reader(p, password=""):
    from pypdf import PdfReader

    doc = PdfReader(p)
    if doc.is_encrypted and not doc.decrypt(password):
        raise ValueError("Нужен верный пароль PDF")
    if not len(doc.pages):
        raise ValueError("В PDF нет страниц")
    return doc


def edit(
    files, out, op, expr="", angle=90, position=0, label="", password="", **kwargs
):
    from pypdf import PdfWriter

    w = PdfWriter()
    docs = [reader(p, password if op == "unlock" else "") for p in files]
    src = docs[0]
    ids = pages(expr, len(src.pages))
    if op == "split":
        import zipfile

        if not ids:
            raise ValueError("Нет выбранных страниц")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, n in enumerate(ids, 1):
                part = PdfWriter()
                part.add_page(src.pages[n])
                buf = BytesIO()
                part.write(buf)
                archive.writestr(f"{index:04d}-page-{n + 1}.pdf", buf.getvalue())
        return
    if op == "interleave":
        for i in range(max(len(doc.pages) for doc in docs)):
            for doc in docs:
                if i < len(doc.pages):
                    w.add_page(doc.pages[i])
    elif op == "blank":
        if not 0 <= position <= len(src.pages):
            raise ValueError("Неверная позиция")
        w.append(src)
        ref = src.pages[max(0, position - 1)].mediabox
        w.insert_blank_page(
            width=float(ref.width), height=float(ref.height), index=position
        )
    elif op == "replace":
        if not 1 <= position <= len(src.pages):
            raise ValueError("Укажите номер заменяемой страницы")
        for i, page in enumerate(src.pages, 1):
            if i == position:
                w.append(docs[1])
            else:
                w.add_page(page)
    elif op == "spreads":
        for page in src.pages:
            for edge in ("right", "left"):
                part = w.add_page(page)
                if part.rotation:
                    part.transfer_rotation_to_content()
                box = part.cropbox
                mid = (float(box.left) + float(box.right)) / 2
                setattr(box, edge, mid)
    elif op in ("merge", "insert"):
        w.append(src)
        at = len(w.pages) if op == "merge" else position
        if not 0 <= at <= len(w.pages):
            raise ValueError("Недопустимая позиция вставки")
        for doc in docs[1:]:
            w.merge(at, doc)
            at += len(doc.pages)
    else:
        selected = set(ids)
        for n in ids if op == "select" else range(len(src.pages)):
            if op == "delete" and n in selected:
                continue
            page = w.add_page(src.pages[n])
            if n not in selected:
                continue
            if op == "rotate":
                page.rotate(angle)
            if op == "compress":
                page.compress_content_streams()
            if op in ("number", "watermark"):
                from reportlab.pdfgen.canvas import Canvas

                font()
                page.transfer_rotation_to_content()
                width, height = map(float, (page.mediabox.width, page.mediabox.height))
                buf = BytesIO()
                c = Canvas(buf, pagesize=(width, height))
                c.setFont("DNO", 12 if op == "number" else 32)
                if op == "watermark":
                    if not label.strip():
                        raise ValueError("Введите водяной знак")
                    c.setFillAlpha(0.28)
                    c.translate(width / 2, height / 2)
                    c.rotate(35)
                    c.drawCentredString(0, 0, label)
                else:
                    c.drawCentredString(width / 2, 18, str(n + 1))
                c.save()
                page.merge_page(reader(buf).pages[0])
    if not w.pages:
        raise ValueError("Нельзя удалить все страницы")
    if op == "lock":
        if not password:
            raise ValueError("Введите пароль")
        w.encrypt(password, algorithm="AES-256")
    w.write(str(out))
    if len(reader(out, password).pages) != len(w.pages):
        raise ValueError("Ошибка проверки PDF")


def font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    pdfmetrics.registerFont(TTFont("DNO", FONT))


def text_pdf(p, out):
    from xml.sax.saxutils import escape

    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    font()
    style = ParagraphStyle("body", fontName="DNO", fontSize=11, leading=15)
    story = [
        Paragraph(escape(line), style) if line.strip() else Spacer(1, 15)
        for line in p.read_text("utf-8-sig").splitlines()
    ]
    SimpleDocTemplate(str(out)).build(story)


def render(p, folder, n, dpi, kind="png"):
    if not 1 <= n <= len(reader(p).pages):
        raise ValueError("Неверный номер страницы")
    base = folder / f"page-{n}"
    run(
        "pdftoppm",
        "-f",
        n,
        "-l",
        n,
        "-singlefile",
        "-r",
        dpi,
        "-png" if kind == "png" else "-jpeg",
        p,
        base,
    )
    return base.with_suffix("." + kind)
