import json
import os
import tempfile
from pathlib import Path

from . import capture, converters, images, pdf, translation
from .registry import (
    IMAGES,
    PDF,
    PIL,
    PRINT,
    RENDER,
    RULES,
    available,
    detect,
    options,
    suffix,
)

OPS = {
    "convert": ("Преобразовать файл", "", ""),
    "images": ("PDF из изображений", "pdf", PIL),
    "merge": ("Объединить PDF", "pdf", PDF),
    "insert": ("Вставить PDF после страницы", "pdf", PDF),
    "blank": ("Вставить пустую страницу", "pdf", PDF),
    "insert_image": ("Вставить изображения в PDF", "pdf", PDF + " " + PIL),
    "replace": ("Заменить страницу другим PDF", "pdf", PDF),
    "interleave": ("Чередовать страницы PDF", "pdf", PDF),
    "spreads": ("Разделить развороты", "pdf", PDF),
    "split": ("Разделить PDF по страницам в ZIP", "zip", PDF),
    "select": ("Извлечь и переставить", "pdf", PDF),
    "delete": ("Удалить страницы", "pdf", PDF),
    "rotate": ("Повернуть страницы", "pdf", PDF),
    "compress": ("Сжать потоки PDF", "pdf", PDF),
    "number": ("Пронумеровать страницы", "pdf", PDF + " " + PRINT),
    "watermark": ("Водяной знак", "pdf", PDF + " " + PRINT),
    "lock": ("Задать пароль AES-256", "pdf", PDF + " py:cryptography"),
    "unlock": ("Снять пароль по известному", "pdf", PDF + " py:cryptography"),
    "scan": ("Сканировать в PDF", "pdf", "scanimage " + PIL),
    "ocr": ("Распознать текст", "txt pdf", "tesseract"),
    "translate": ("Перевести текст локально", "txt", "py:ctranslate2 py:sentencepiece"),
    "zip": ("Собрать ZIP", "zip", ""),
    "meta": ("Сохранить метаданные", "json", "file"),
}
MULTI = {
    "interleave",
    "insert_image",
    "replace",
    "merge",
    "insert",
    "images",
    "zip",
    "ocr",
}


def targets(op, files):
    if op == "convert":
        return list(options(files))
    deps = OPS[op][2].split()
    result = OPS[op][1].split()
    if op == "translate" and files:
        kinds = {detect(f) for f in files}
        if not kinds <= {"txt", "docx", "pdf"}:
            raise ValueError("Выберите TXT, DOCX или PDF с текстовым слоем")
        if "docx" in kinds:
            deps.append("py:docx")
        if "pdf" in kinds:
            deps.append("pdftotext")
        if available("py:docx"):
            result.append("docx")
        if "docx" in kinds:
            result.remove("txt")
    if op == "ocr":
        if any(detect(p) == "pdf" for p in files):
            deps += RENDER.split()
        if not available(PDF):
            result.remove("pdf")
    missing = [d for d in deps if not available(d)]
    if missing:
        raise ValueError("Не установлено — " + ", ".join(missing))
    return result


def execute(op, inputs, output, **opts):
    files = [Path(p).resolve(strict=True) for p in inputs]
    dest = Path(output).absolute()
    if os.path.lexists(dest):
        raise FileExistsError(f"Файл уже существует — {dest}")
    if op == "scan":
        if files:
            raise ValueError("Очистите список перед сканированием")
    elif not files or any(not p.is_file() for p in files):
        raise ValueError("Добавьте файлы")
    elif op not in MULTI and len(files) != 1:
        raise ValueError("Нужен один файл")
    if op == "replace" and len(files) != 2:
        raise ValueError("Требуется ровно два PDF")
    if op == "insert_image" and len(files) < 2:
        raise ValueError("Сначала добавьте PDF, затем изображения")
    if op in ("merge", "insert", "interleave") and len(files) < 2:
        raise ValueError("Нужно не менее двух PDF")
    if op in ("delete", "select") and not opts.get("expr"):
        raise ValueError("Укажите страницы")
    for key, lo, hi in [
        ("dpi", 50, 1200),
        ("count", 1, 200),
        ("width", 0, 30000),
        ("quality", 1, 100),
    ]:
        if key in opts and not lo <= opts[key] <= hi:
            raise ValueError("Параметр вне диапазона — " + key)
    dst = suffix(dest)
    rules = options(files) if op == "convert" else None
    if dst not in (rules if rules is not None else targets(op, files)):
        detected = detect(files[0]) if files and op == "convert" else None
        deps = {
            d
            for r in RULES
            if files and r.target == dst and r.source == detected
            for d in r.missing()
        }
        raise ValueError(
            "Недоступное преобразование. Проверьте формат и зависимости "
            + ", ".join(sorted(deps))
        )
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".dno-") as folder:
        tmp = Path(folder)
        out = tmp / ("result." + dst)
        p = files[0] if files else None
        if op == "convert":
            converters.convert(rules[dst], p, out, tmp, opts)
        elif op == "zip":
            converters.archive(files, out)
        elif op == "meta":
            from .system import run

            data = dict(
                name=p.name,
                bytes=p.stat().st_size,
                mime=run("file", "-b", "--mime-type", p),
            )
            if data["mime"] == "application/pdf" and available(PDF):
                doc = pdf.reader(p)
                data.update(pages=len(doc.pages), metadata=dict(doc.metadata or {}))
            out.write_text(
                json.dumps(data, ensure_ascii=False, default=str, indent=2), "utf8"
            )
        elif op == "translate":
            if detect(p) == "pdf":
                text = tmp / "extracted.txt"
                from .system import run

                run("pdftotext", p, text)
                if not text.read_text("utf8").strip():
                    raise ValueError("Сначала распознайте скан через OCR")
                p = text
            translation.translate(p, out, **opts)
        elif op == "insert_image":
            part = tmp / "images.pdf"
            images.convert(files[1:], part, "pdf", **opts)
            pdf.edit([p, part], out, "insert", **opts)
        elif op == "scan":
            capture.scan(out, tmp, **opts)
        elif op in ("ocr", "images"):
            if any(
                detect(f) not in IMAGES.split() + (["pdf"] if op == "ocr" else [])
                or detect(f) != suffix(f)
                for f in files
            ):
                raise ValueError("Проверьте формат и расширения")
            if op == "images":
                images.convert(files, out, dst, **opts)
            else:
                capture.ocr(files, out, tmp, **opts)
        else:
            pdf.edit(files, out, op, **opts)
        if not out.exists() or not out.stat().st_size:
            raise ValueError("Движок не создал результат")
        if (
            dst
            in {
                "docx",
                "xlsx",
                "pptx",
                "odt",
                "odp",
                "ods",
                "epub",
                "rtf",
                "xls",
                "doc",
                "ppt",
            }
            and detect(out) != dst
        ):
            raise ValueError("Формат результата не совпадает с выбранным")
        if dst == "pdf" and available(PDF):
            pdf.reader(out, opts.get("password", ""))
        if dst == "txt" and not out.read_text("utf8").strip():
            raise ValueError("Нет текста. Для сканов используйте OCR")
        out.chmod(0o600)
        os.link(out, dest)
    return dest
