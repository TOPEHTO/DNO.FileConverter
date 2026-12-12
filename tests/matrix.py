"""Запуск из корня через python3 -m tests.matrix. Обновляет отчёт для текущей среды."""

import json
import tempfile
import zipfile
from pathlib import Path

from PIL import Image

from dno.core import execute
from dno.pdf import reader
from dno.registry import AUDIO, IMAGES, RULES, VIDEO, detect, probe
from dno.system import run


def samples(d):
    for fmt in IMAGES.split():
        Image.new("RGB", (128, 96), "orange").save(d / ("input." + fmt))
    for ext, data in dict(
        txt="Тест текста",
        md="# Тест\n\nПроверка",
        csv="a,b\nx,y",
        tsv="a\tb\nx\ty",
        json='[{"a":"x","b":"y"}]',
        srt="1\n00:00:00,000 --> 00:00:01,000\nTest\n",
        vtt="WEBVTT\n\n00:00.000 --> 00:01.000\nTest\n",
    ).items():
        (d / ("input." + ext)).write_text(data, "utf8")
    execute("convert", [d / "input.txt"], d / "input.pdf")
    for fmt in ["docx", "odt", "epub", "pptx", "rtf"]:
        run("pandoc", "-s", d / "input.md", "-o", d / ("input." + fmt))
    for a, b in [
        ("docx", "doc"),
        ("pptx", "ppt"),
        ("pptx", "odp"),
        ("csv", "xlsx"),
        ("xlsx", "xls"),
        ("xlsx", "ods"),
    ]:
        run(
            "libreoffice",
            "-env:UserInstallation=" + (d / "profile").as_uri(),
            "--headless",
            "--convert-to",
            b,
            "--outdir",
            d,
            d / ("input." + a),
        )
    for fmt in AUDIO.split() + VIDEO.split():
        args = [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.4",
        ]
        if fmt in VIDEO.split():
            args += ["-f", "lavfi", "-i", "color=c=blue:s=64x64:d=0.4"]
        run(*args, d / ("input." + fmt))


def check(out, fmt):
    if fmt == "pdf":
        assert reader(out).pages
    elif fmt in IMAGES.split():
        with Image.open(out) as img:
            img.load()
            assert img.size[0] > 0
    elif fmt in (AUDIO + " " + VIDEO + " srt vtt").split():
        assert probe(out)
    elif fmt in ("md", "txt", "html", "csv", "tsv", "json"):
        assert out.read_text("utf8").strip()
    else:
        assert detect(out) == fmt
        if zipfile.is_zipfile(out):
            with zipfile.ZipFile(out) as z:
                assert z.testzip() is None


def main():
    report = {}
    with tempfile.TemporaryDirectory() as folder:
        d = Path(folder)
        samples(d)
        for i, r in enumerate(RULES):
            key = " ".join((r.source, r.target, r.engine))
            src = d / ("input." + r.source)
            out = d / (str(i) + "." + r.target)
            try:
                if not src.is_file() or r.missing():
                    report[key] = "Нет образца или зависимости"
                    continue
                from dno.registry import options

                if options([src])[r.target].engine != r.engine:
                    report[key] = "Резервный движок"
                    continue
                execute("convert", [src], out)
                check(out, r.target)
                report[key] = "Пройдено"
            except Exception as e:
                print(key, repr(e), flush=True)
                report[key] = "Ошибка"
    Path("dno/results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf8"
    )
    from collections import Counter

    print(Counter(report.values()))


if __name__ == "__main__":
    main()
