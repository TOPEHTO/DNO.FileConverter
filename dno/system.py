import os
import signal
import subprocess
from functools import lru_cache
from importlib import import_module
from pathlib import Path
from shutil import which


def run(*args, timeout=300):
    with subprocess.Popen(
        list(map(str, args)),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    ) as p:
        try:
            out, err = p.communicate(timeout=timeout)
        except BaseException:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
        if p.returncode:
            raise ValueError(
                f"Ошибка {args[0]} ({p.returncode}) "
                + err.decode(errors="replace")[-500:]
            )
        return out.decode(errors="replace").strip()


@lru_cache(None)
def available(dep):
    if dep.startswith("py:"):
        try:
            import_module(dep[3:])
        except Exception:
            return False
        return True
    if dep.startswith("/"):
        return Path(dep).is_file()
    return bool(which(dep))


FONT = next(
    (
        str(p)
        for p in [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
        ]
        if p.exists()
    ),
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
)


def languages():
    if not which("tesseract"):
        return []
    return sorted(
        set(run("tesseract", "--list-langs", timeout=10).splitlines()[1:]) - {"osd"}
    )


def devices():
    return run("scanimage", "-f", "%d%n", timeout=30).splitlines()


def diagnostics():
    import platform
    from importlib.metadata import PackageNotFoundError, version

    from .translation import models

    deps = {}
    for name in (
        "PyQt5",
        "pypdf",
        "cryptography",
        "Pillow",
        "reportlab",
        "ctranslate2",
        "sentencepiece",
        "python-docx",
    ):
        try:
            deps[name] = version(name)
        except PackageNotFoundError:
            deps[name] = None
    bins = {}
    for cmd in (
        "file",
        "libreoffice",
        "pdftoppm",
        "pdftotext",
        "scanimage",
        "tesseract",
        "ffmpeg",
        "ffprobe",
        "pandoc",
    ):
        bins[cmd] = which(cmd)
    try:
        langs = languages()
    except Exception as exc:
        langs = str(exc)
    return dict(
        python=platform.python_version(),
        packages=deps,
        programs=bins,
        font=FONT if available(FONT) else None,
        ocr=langs,
        models=list(models()),
    )
