import codecs
import json
import zipfile
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from .system import FONT, available, run

IMAGES = "png jpg webp tif bmp gif"
AUDIO = "wav mp3 flac ogg m4a opus"
VIDEO = "mp4 mkv webm avi mov"
OFFICE = ["doc docx odt rtf", "ppt pptx odp", "xls xlsx ods"]
PANDOC = "md docx odt epub"
PDF = "py:pypdf"
PIL = "py:PIL.Image"
PRINT = "py:reportlab " + FONT
RENDER = "pdftoppm " + PDF
ALIASES = {"jpeg": "jpg", "tiff": "tif", "markdown": "md"}


def suffix(path):
    ext = Path(path).suffix[1:].lower()
    return ALIASES.get(ext, ext)


@dataclass(frozen=True)
class Rule:
    source: str
    target: str
    engine: str
    dependencies: tuple
    structure: str
    loss: str
    batch: bool = True

    def missing(self):
        missing = [d for d in self.dependencies if not available(d)]
        if not missing and self.engine == "FFmpeg":
            try:
                missing.extend(sorted(set(CODECS[self.target].split()) - encoders()))
            except (ValueError, OSError):
                missing.append("FFmpeg не запускается")
        if not missing and self.engine == "Pillow":
            from PIL import Image

            Image.init()
            for ext, registry in [(self.source, Image.OPEN), (self.target, Image.SAVE)]:
                if {"jpg": "JPEG", "tif": "TIFF"}.get(ext, ext.upper()) not in registry:
                    missing.append("Pillow " + ext)
        return missing

    def record(self):
        missing = self.missing()
        return dict(
            asdict(self),
            missing=missing,
            read=not missing,
            write=not missing,
            test=TESTED.get(
                " ".join((self.source, self.target, self.engine)), "Не проверено"
            ),
        )


report = Path(__file__).with_name("results.json")
TESTED = json.loads(report.read_text("utf8")) if report.exists() else {}
RULES = []


def add(inputs, outputs, engine, deps, structure, loss):
    for a in inputs.split():
        for b in outputs.split():
            if a != b:
                RULES.append(Rule(a, b, engine, tuple(deps.split()), structure, loss))


add(
    IMAGES,
    IMAGES,
    "Pillow",
    PIL,
    "Один кадр",
    "Возможна потеря прозрачности, метаданных и качества",
)
add(IMAGES, "pdf", "Pillow", PIL, "Кадры как страницы", "Растр, возможна перекодировка")
add("pdf", "txt", "Poppler", "pdftotext", "Текст", "Для сканов нужен OCR")
add("pdf", "png jpg", "Poppler", RENDER, "Одна страница", "Без текстового слоя")
add("txt", "pdf", "ReportLab", PRINT, "Абзацы", "Перенос строк, шрифт DejaVu Sans")
add(
    PANDOC,
    PANDOC + " txt html",
    "Pandoc",
    "pandoc",
    "Частично",
    "Сложная вёрстка и вложения могут измениться",
)
for group in OFFICE:
    add(
        group,
        group + " pdf",
        "LibreOffice",
        "libreoffice",
        "Частично",
        "Проверьте шрифты, формулы и макросы",
    )
add(
    AUDIO + " " + VIDEO,
    AUDIO,
    "FFmpeg",
    "ffmpeg ffprobe",
    "Первая звуковая дорожка",
    "Без видео, возможны потери качества",
)
add(
    VIDEO,
    "mp4 mkv webm",
    "FFmpeg",
    "ffmpeg ffprobe",
    "Первое видео и первый звук",
    "Без субтитров, перекодирование",
)
add(
    "csv tsv json",
    "csv tsv json",
    "Python",
    "",
    "Таблица строк",
    "Только одинаковые поля, UTF-8",
)
add(
    "srt vtt",
    "srt vtt",
    "FFmpeg",
    "ffmpeg ffprobe",
    "Таймкоды",
    "Стили могут измениться",
)
CODECS = dict(
    mp3="libmp3lame",
    wav="pcm_s16le",
    flac="flac",
    ogg="libvorbis",
    m4a="aac",
    opus="libopus",
    webm="libvpx-vp9 libopus",
    mp4="libx264 aac",
    mkv="libx264 aac",
    vtt="webvtt",
    srt="srt",
)


@lru_cache(None)
def encoders():
    return {
        p[1]
        for line in run("ffmpeg", "-encoders").splitlines()
        if len(p := line.split()) >= 2
    }


def options(files):
    if not files:
        return {}
    sources = [detect(p) for p in files]
    streams = (
        probe(Path(files[0]).resolve())
        if sources[0] in (AUDIO + " " + VIDEO).split()
        else []
    )
    multiple = False
    if sources[0] in IMAGES.split():
        from PIL import Image

        with Image.open(files[0]) as im:
            multiple = getattr(im, "n_frames", 1) > 1
    result = {}
    for r in RULES:
        if r.source != sources[0] or r.missing():
            continue
        if (
            r.engine == "FFmpeg"
            and r.target in AUDIO.split()
            and "audio" not in streams
        ):
            continue
        if r.engine == "Pillow" and multiple and r.target != "pdf":
            continue
        if all(src == r.source for src in sources):
            result.setdefault(r.target, r)
    return result


def detect(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file() or not p.stat().st_size:
        raise ValueError("Пустой файл или каталог")
    ext = suffix(p)
    mime = run("file", "-b", "--mime-type", "--", p) if available("file") else ""
    with p.open("rb") as f:
        head = f.read(1024)
    if b"%PDF-" in head and (mime == "application/pdf" or head.startswith(b"%PDF-")):
        return "pdf"
    if zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            for name, fmt in [
                ("word/document.xml", "docx"),
                ("xl/workbook.xml", "xlsx"),
                ("ppt/presentation.xml", "pptx"),
            ]:
                if name in z.namelist() and "[Content_Types].xml" in z.namelist():
                    return fmt
            if "mimetype" in z.namelist() and z.getinfo("mimetype").file_size < 128:
                kind = z.read("mimetype").decode()
                return {
                    "application/epub+zip": "epub",
                    **{
                        "application/vnd.oasis.opendocument." + k: v
                        for k, v in [
                            ("text", "odt"),
                            ("spreadsheet", "ods"),
                            ("presentation", "odp"),
                        ]
                    },
                }.get(kind, "zip")
        return "zip"
    if mime.startswith("image/") or ext in IMAGES.split():
        if available(PIL):
            from PIL import Image

            with Image.open(p) as im:
                fmt = im.format.lower()
                im.verify()
                return ALIASES.get(fmt, fmt)
        raise ValueError("Требуется Pillow")
    if ext in (AUDIO + " " + VIDEO + " srt vtt").split():
        if not available("ffprobe"):
            raise ValueError("Требуется ffprobe")
        streams = probe(p)
        if (
            "video"
            if ext in VIDEO.split()
            else "audio"
            if ext in AUDIO.split()
            else "subtitle"
        ) in streams:
            return ext
    if ext in ["txt", "md", "csv", "tsv", "json"] and b"\0" not in head:
        codecs.getincrementaldecoder("utf8")().decode(head, final=len(head) < 1024)
        if (
            not mime
            or mime.startswith("text/")
            or mime in ("application/json", "application/csv")
        ):
            return ext
    if ext in ["doc", "xls", "ppt"] and head.startswith(
        bytes.fromhex("d0cf11e0a1b11ae1")
    ):
        return ext
    if head.startswith(b"{\\rtf"):
        return "rtf"
    raise ValueError(f"Формат не поддерживается или файл повреждён ({mime or ext})")


def probe(p):
    return run(
        "ffprobe",
        "-protocol_whitelist",
        "file",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "csv=p=0",
        p,
    ).splitlines()
