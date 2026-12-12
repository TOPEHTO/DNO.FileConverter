import json
import os
import subprocess
import sys
import zipfile

import pytest
from PIL import Image

from dno.core import execute, targets
from dno.pdf import pages, reader
from dno.registry import detect, options
from dno.system import available, devices, languages
from dno.translation import models


@pytest.fixture
def docs(tmp_path):
    results = []
    for i in range(3):
        p = tmp_path / f"лист {i}.txt"
        p.write_text(f"Page {i} Document example", "utf8")
        results.append(execute("convert", [p], p.with_suffix(".pdf")))
    return results


@pytest.mark.parametrize("expr", ["0", "-2", "4", "1,", "1-0", "a"])
def test_ranges(expr):
    with pytest.raises(ValueError):
        pages(expr, 3)


def content(p):
    return [x.extract_text().splitlines()[0] for x in reader(p).pages]


def test_order(docs, tmp_path):
    base = execute("merge", docs[:2], tmp_path / "merged.pdf")
    ins = execute("insert", [base, docs[2]], tmp_path / "insert.pdf", position=1)
    assert content(ins) == [content(docs[i])[0] for i in (0, 2, 1)]
    sel = execute("select", [ins], tmp_path / "sel.pdf", expr="3-1,3")
    assert content(sel) == [content(docs[i])[0] for i in (1, 2, 0, 1)]
    rem = execute("delete", [sel], tmp_path / "del.pdf", expr="1,4")
    assert content(rem) == content(ins)[1::-1]
    rot = execute("rotate", [rem], tmp_path / "rot.pdf", expr="2", angle=180)
    assert [p.rotation for p in reader(rot).pages] == [0, 180]
    with pytest.raises(ValueError):
        execute("delete", [base], tmp_path / "empty.pdf", expr="1-2")
    assert not list(tmp_path.glob(".dno-*"))


@pytest.mark.parametrize("op", ["number", "watermark", "compress"])
def test_overlay(docs, tmp_path, op):
    out = execute(op, [docs[0]], tmp_path / "out.pdf", label="Копия")
    text = reader(out).pages[0].extract_text()
    assert "Page 0" in text
    if op == "watermark":
        assert "Копия" in text
    if op == "number":
        assert "1" in text


def test_password(docs, tmp_path):
    pytest.importorskip("cryptography")
    enc = execute("lock", [docs[0]], tmp_path / "enc.pdf", password="test пароль")
    with pytest.raises(ValueError):
        execute("unlock", [enc], tmp_path / "bad.pdf", password="wrong")
    assert content(
        execute("unlock", [enc], tmp_path / "dec.pdf", password="test пароль")
    ) == content(docs[0])


def test_images(tmp_path):
    a = tmp_path / "Картинка.png"
    Image.new("RGBA", (100, 80), (1, 2, 3, 0)).save(a)
    jpeg = execute("convert", [a], a.with_suffix(".jpg"), width=50)
    with Image.open(jpeg) as im:
        assert im.size == (50, 40) and im.getpixel((0, 0)) == (255, 255, 255)
    assert len(reader(execute("images", [jpeg, a], tmp_path / "two.pdf")).pages) == 2
    wrong = a.rename(a.with_suffix(".txt"))
    assert detect(wrong) == "png"
    with pytest.raises(FileExistsError):
        execute("convert", [wrong], jpeg)


def test_broken(tmp_path):
    p = tmp_path / "oops.pdf"
    p.write_bytes(b"%PDF-1.5\ninvalid")
    with pytest.raises(Exception):
        execute("rotate", [p], tmp_path / "out.pdf")
    assert list(tmp_path.iterdir()) == [p]


def test_table_zip(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text('имя,поле\nАня,"один,два"', "utf8")
    out = execute("convert", [p], tmp_path / "a.json")
    assert json.loads(out.read_text()) == [{"имя": "Аня", "поле": "один,два"}]
    with zipfile.ZipFile(execute("zip", [out, p], tmp_path / "test.zip")) as z:
        assert z.read(p.name) == p.read_bytes()


def test_missing(monkeypatch, docs):
    monkeypatch.setattr("dno.core.available", lambda d: False)
    with pytest.raises(ValueError):
        targets("merge", docs)
    monkeypatch.setattr("dno.registry.available", lambda d: False)
    assert not options([docs[0]])


def test_ocr(tmp_path, docs):
    if "eng" not in languages() or not available("pdftoppm"):
        pytest.skip("Нужны OCR eng и Poppler")
    out = execute("ocr", docs[:2], tmp_path / "ocr.pdf", lang="eng")
    assert len(reader(out).pages) == 2
    assert "Document" in reader(out).pages[0].extract_text()


def test_scan(tmp_path):
    if not os.getenv("DNO_TEST_SANE"):
        pytest.skip("Требуется явное включение виртуального SANE")
    assert "test:0" in devices()
    out = execute("scan", [], tmp_path / "scan.pdf", device="test:0", count=2, dpi=75)
    assert len(reader(out).pages) == 2


def test_translation(tmp_path):
    if "en → ru" not in models():
        pytest.skip("Нет модели en → ru")
    p = tmp_path / "eng.txt"
    p.write_text("Hello world!\nhttps://example.org\n=SUM(A1:A2)", "utf8")
    out = execute(
        "translate", [p], tmp_path / "rus.txt", pair="en → ru", bilingual=True
    )
    text = out.read_text()
    assert "Привет" in text and "https://example.org" in text and "=SUM(A1:A2)" in text


def test_cli(docs, tmp_path):
    path = tmp_path / "cli.pdf"
    subprocess.run(
        [sys.executable, "-m", "dno", "--op", "merge", "-o", path, *docs], check=True
    )
    assert len(reader(path).pages) == 3


def test_window(docs, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PyQt5")
    from dno.gui import OPS, C, W, Window

    app = W.QApplication.instance() or W.QApplication([])
    win = Window([str(x) for x in docs])
    win.show()
    for i in range(len(OPS)):
        win.nav.setCurrentRow(i)
        app.processEvents()
    win.queue = [
        dict(op="merge", inputs=list(map(str, docs)), output=str(tmp_path / "job.pdf"))
    ]
    win.begin()
    loop = C.QEventLoop()
    win.proc.finished.connect(loop.quit)
    C.QTimer.singleShot(10000, loop.quit)
    loop.exec()
    assert len(reader(tmp_path / "job.pdf").pages) == 3
    win.close()


def test_more_pages(docs, tmp_path):
    base = execute("merge", docs, tmp_path / "all.pdf")

    def save(op, inputs, **kwargs):
        return execute(op, inputs, tmp_path / (op + ".pdf"), **kwargs)

    assert content(save("interleave", [base, docs[2]])) == [
        content(docs[i])[0] for i in [0, 2, 1, 2]
    ]
    assert (
        content(save("replace", [base, docs[2]], position=2))[1] == content(docs[2])[0]
    )
    assert len(reader(save("blank", [base], position=0)).pages) == 4
    image = tmp_path / "x.png"
    Image.new("RGB", (32, 32)).save(image)
    assert len(reader(save("insert_image", [base, image], position=1)).pages) == 4
    spreads = reader(save("spreads", [base]))
    assert len(spreads.pages) == 6
    assert spreads.pages[0].cropbox.right == spreads.pages[1].cropbox.left
    assert content(save("select", [base], expr="reverse")) == content(base)[::-1]
    archive = execute("split", [base], tmp_path / "parts.zip", expr="odd")
    with zipfile.ZipFile(archive) as z:
        from io import BytesIO

        assert [content(BytesIO(z.read(n)))[0] for n in z.namelist()] == content(base)[
            ::2
        ]


def test_docx(tmp_path):
    if "en → ru" not in models():
        pytest.skip("Нет модели en → ru")
    docx = pytest.importorskip("docx")
    doc = docx.Document()
    doc.add_paragraph().add_run("Hello world!").bold = True
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "=A1+B2"
    path = tmp_path / "hello.docx"
    doc.save(path)
    translated = docx.Document(
        execute("translate", [path], tmp_path / "out.docx", pair="en → ru")
    )
    run = translated.paragraphs[0].runs[0]
    assert run.bold and "Привет" in run.text
    assert translated.tables[0].cell(0, 0).text == "=A1+B2"


def test_viewer(docs, tmp_path):
    if not available("pdftoppm"):
        pytest.skip("Нужен Poppler")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PyQt5")
    from dno.viewer import Pages, W

    app = W.QApplication.instance() or W.QApplication([])
    dialog = Pages(execute("merge", docs, tmp_path / "book.pdf"), None)
    dialog.show()
    app.processEvents()
    for _ in range(3):
        dialog.proc.waitForFinished(3000)
    assert not dialog.grid.item(0).icon().isNull()
    dialog.reverse()
    assert dialog.order() == "3,2,1"
    dialog.grid.item(1).setSelected(True)
    dialog.remove()
    assert dialog.order() == "3,1"
    dialog.reject()
