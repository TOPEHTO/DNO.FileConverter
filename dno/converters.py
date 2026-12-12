import csv
import json
import zipfile

from . import images, pdf
from .registry import AUDIO, CODECS, probe
from .system import run


def table(p, out, src, dst):
    with p.open(encoding="utf-8-sig", newline="") as f:
        if src == "json":
            rows = json.load(f)
        else:
            r = csv.DictReader(f, delimiter="," if src == "csv" else "\t")
            if not r.fieldnames or len(set(r.fieldnames)) != len(r.fieldnames):
                raise ValueError("Проверьте заголовки")
            rows = list(r)
    if (
        not isinstance(rows, list)
        or not rows
        or any(
            not isinstance(row, dict)
            or not row
            or row.keys() != rows[0].keys()
            or None in row
            or not all(isinstance(v, str) for v in row.values())
            for row in rows
        )
    ):
        raise ValueError("Ожидается непустая таблица с одинаковыми строковыми полями")
    with out.open("w", encoding="utf8", newline="") as f:
        if dst == "json":
            json.dump(rows, f, ensure_ascii=False, indent=2)
        else:
            writer = csv.DictWriter(
                f, fieldnames=list(rows[0]), delimiter="," if dst == "csv" else "\t"
            )
            writer.writeheader()
            writer.writerows(rows)


def archive(files, out):
    if len(set(p.name for p in files)) != len(files):
        raise ValueError("Совпадают имена файлов")
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.name)
    with zipfile.ZipFile(out) as z:
        if z.testzip():
            raise ValueError("Ошибка проверки архива")


def media(p, out, dst):
    args = ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-i", p]
    codecs = CODECS[dst].split()
    if dst in AUDIO.split():
        args += ["-map", "0:a:0", "-c:a", codecs[0]]
    elif dst in ["srt", "vtt"]:
        args += ["-map", "0:s:0", "-c:s", codecs[0]]
    else:
        args += [
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            codecs[0],
            "-c:a",
            codecs[1],
        ]
    run(*args, out, timeout=3600)
    if not probe(out):
        raise ValueError("Нет выходных потоков")


def convert(rule, p, out, tmp, opts):
    dst = rule.target
    engine = rule.engine
    if engine == "Pillow":
        images.convert([p], out, dst, **opts)
    elif engine == "ReportLab":
        pdf.text_pdf(p, out)
    elif engine == "Poppler":
        if dst == "txt":
            run("pdftotext", "-layout", p, out)
        else:
            pdf.render(p, tmp, opts.get("page", 1), opts.get("dpi", 150), dst).rename(
                out
            )
    elif engine == "Python":
        table(p, out, rule.source, dst)
    elif engine == "FFmpeg":
        media(p, out, dst)
    elif engine == "Pandoc":
        fmt = {"txt": "plain", "md": "markdown"}
        run(
            "pandoc",
            "-f",
            fmt.get(rule.source, rule.source),
            "-t",
            fmt.get(dst, dst),
            "-o",
            out,
            p,
        )
    elif engine == "LibreOffice":
        folder = tmp / "office"
        folder.mkdir()
        run(
            "libreoffice",
            "-env:UserInstallation=" + (tmp / "profile").as_uri(),
            "--headless",
            "--convert-to",
            dst,
            "--outdir",
            folder,
            p,
        )
        result = folder / (p.stem + "." + dst)
        if not result.is_file():
            raise ValueError("LibreOffice не создал файл. Проверьте фильтр формата")
        result.rename(out)
    else:
        raise ValueError("Нет обработчика")
