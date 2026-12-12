from . import images, pdf
from .system import devices, languages, run


def scan(out, tmp, device="", mode="", source="", count=1, dpi=300, **opts):
    if opts.get("searchable"):
        from .system import available

        if not available("py:pypdf") or not set(
            opts.get("lang", "rus+eng").split("+")
        ) <= set(languages()):
            raise ValueError(
                "До сканирования установите pypdf и выбранные языки Tesseract"
            )
    if not device or device not in devices():
        raise ValueError("Выберите доступный сканер SANE")
    cmd = ["scanimage", "-d", device, "--format=png", "--resolution", dpi]
    if mode:
        cmd += ["--mode", mode]
    if source:
        cmd += ["--source", source]
    run(
        *cmd,
        "--batch=" + str(tmp).replace("%", "%%") + "/scan-%04d.png",
        "--batch-count",
        count,
        timeout=600,
    )
    files = sorted(tmp.glob("scan-*.png"))
    if len(files) != count:
        raise ValueError(f"Получено {len(files)} из {count} страниц")
    if opts.get("searchable"):
        ocr(files, out, tmp, dpi=dpi, **opts)
    else:
        images.convert(files, out, "pdf", dpi=dpi)


def ocr(files, out, tmp, lang="rus+eng", dpi=300, expr="", **opts):
    if not set(lang.split("+")) <= set(languages()):
        raise ValueError(f"Нет данных Tesseract для {lang}")
    parts = []
    for p in files:
        if p.suffix.lower() == ".pdf":
            frames = (
                pdf.render(p, tmp, i + 1, dpi)
                for i in pdf.pages(expr, len(pdf.reader(p).pages))
            )
        else:
            frames = [p]
        for frame in frames:
            base = tmp / f"ocr-{len(parts)}"
            run("tesseract", frame, base, "-l", lang, "--dpi", dpi, out.suffix[1:])
            parts.append(base.with_suffix(out.suffix))
    if out.suffix == ".pdf":
        pdf.edit(parts, out, "merge")
    else:
        text = "\n\f\n".join(p.read_text("utf8") for p in parts)
        if not text.strip():
            raise ValueError("Текст не распознан")
        out.write_text(text, "utf8")
