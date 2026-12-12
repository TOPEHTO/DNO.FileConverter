import argparse
import getpass
import json
import signal
import sys

from .core import OPS, execute
from .registry import RULES, options
from .system import devices, diagnostics, languages
from .translation import models


def cancel(*args):
    raise InterruptedError("Отменено")


def main():
    if sys.argv[1:] == ["--worker"]:
        signal.signal(signal.SIGTERM, cancel)
        job = json.load(sys.stdin)
        if job.get("op") == "devices":
            print(json.dumps(devices()))
        else:
            print(execute(**job))
        return
    parser = argparse.ArgumentParser(
        description="DNO.FileConverter — локальная обработка файлов"
    )
    parser.add_argument("files", nargs="*", help="Исходные файлы")
    parser.add_argument("--op", choices=OPS, default="convert", help="Операция")
    parser.add_argument("-o", "--output", help="Новый файл результата")
    for flag in (
        "matrix",
        "diagnostics",
        "devices",
        "languages",
        "models",
        "formats",
        "bilingual",
        "searchable",
    ):
        parser.add_argument("--" + flag, action="store_true")
    for flag in ("expr", "device", "source", "mode", "lang", "pair", "label"):
        parser.add_argument("--" + flag)
    for flag in ("angle", "page", "dpi", "position", "count", "width", "quality"):
        parser.add_argument("--" + flag, type=int)
    args = vars(parser.parse_args())
    files = args.pop("files")
    op = args.pop("op")
    dest = args.pop("output")
    for key, fn in [
        ("matrix", lambda: [r.record() for r in RULES]),
        ("devices", devices),
        ("diagnostics", diagnostics),
        ("languages", languages),
        ("models", lambda: list(models())),
        ("formats", lambda: list(options(files))),
    ]:
        if args.pop(key):
            print(json.dumps(fn(), ensure_ascii=False, indent=2))
            return
    if dest:
        if op in ("lock", "unlock"):
            args["password"] = getpass.getpass("Пароль PDF — ")
        print(
            execute(op, files, dest, **{k: v for k, v in args.items() if v is not None})
        )
    else:
        from .gui import start

        start(files, op)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Ошибка — {e}", file=sys.stderr)
        sys.exit(1)
