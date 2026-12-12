import json
import sys
import tempfile
from pathlib import Path

from PyQt5 import QtCore as C
from PyQt5 import QtGui as G
from PyQt5 import QtWidgets as W

from . import pdf
from .core import OPS, targets
from .registry import RULES, options
from .system import languages
from .translation import models


class Files(W.QListWidget):
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.addItems(
                [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            )
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class Window(W.QWidget):
    def __init__(self, files=(), op="convert"):
        super().__init__()
        self.setWindowTitle("DNO.FileConverter")
        self.resize(1100, 760)
        self.setWindowIcon(G.QIcon.fromTheme("dno-fileconverter"))
        self.setStyleSheet(
            "QPushButton{padding:6px 10px} QListWidget::item{padding:3px} QComboBox,QSpinBox,QLineEdit{padding:4px} QProgressBar{max-height:14px;text-align:center}"
        )
        self.queue = []
        self.proc = C.QProcess(self)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.process_error)
        outer = W.QHBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        left = W.QVBoxLayout()
        outer.addLayout(left)
        left.addWidget(W.QLabel("<h2>DNO.FileConverter</h2>"))
        search = W.QLineEdit(placeholderText="Поиск инструмента")
        left.addWidget(search)
        self.nav = W.QListWidget()
        self.nav.setMinimumWidth(318)
        self.nav.setSpacing(0)
        for key, (title, *_) in OPS.items():
            item = W.QListWidgetItem(title, self.nav)
            item.setData(C.Qt.UserRole, key)
        left.addWidget(self.nav)
        search.textChanged.connect(self.filter)
        self.button(left, "Матрица возможностей", self.matrix)
        self.button(left, "Диагностика", self.diagnostics)
        self.panel = W.QWidget()
        outer.addWidget(self.panel, 1)
        right = W.QVBoxLayout(self.panel)
        self.title = W.QLabel()
        right.addWidget(self.title)
        self.edit = W.QWidget()
        right.addWidget(self.edit, 1)
        box = W.QVBoxLayout(self.edit)
        box.setContentsMargins(0, 0, 0, 0)
        row = W.QHBoxLayout()
        box.addLayout(row)
        self.button(row, "＋ Добавить файлы", self.add, "Ctrl+O")
        self.button(row, "Убрать", self.remove, "Delete")
        self.button(row, "Очистить", lambda: self.files.clear())
        self.button(row, "Страницы PDF…", self.organize)
        row.addStretch()
        split = W.QSplitter()
        box.addWidget(split, 1)
        self.files = Files()
        self.files.setDragDropOverwriteMode(False)
        self.files.setDragDropMode(W.QAbstractItemView.DragDrop)
        self.files.setDefaultDropAction(C.Qt.MoveAction)
        self.files.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.files.setToolTip("Перетащите файлы сюда. Порядок можно менять мышью.")
        split.addWidget(self.files)
        self.preview = W.QLabel("Перетащите файлы сюда", alignment=C.Qt.AlignCenter)
        self.preview.setMinimumSize(170, 140)
        self.preview.setMaximumWidth(260)
        split.addWidget(self.preview)
        self.files.currentTextChanged.connect(self.show_preview)
        self.form = W.QFormLayout()
        box.addLayout(self.form)
        self.format = W.QComboBox()
        self.form.addRow("Результат", self.format)
        self.fields = {}
        self.labels = {}

        def field(name, title, ops, widget):
            self.fields[name] = (ops.split(), widget)
            self.labels[name] = W.QLabel(title)
            self.form.addRow(self.labels[name], widget)
            return widget

        def num(lo, hi, value):
            return W.QSpinBox(minimum=lo, maximum=hi, value=value)

        field(
            "expr",
            "Страницы",
            "select split delete rotate compress number watermark ocr",
            W.QLineEdit(placeholderText="1,3-5,2  /  odd  /  even  /  reverse"),
        )
        field("angle", "По часовой стрелке, °", "rotate", W.QComboBox()).addItems(
            ["90", "180", "270"]
        )
        field(
            "position",
            "После страницы (0 — в начало)",
            "insert blank insert_image replace",
            num(0, 99999, 1),
        )
        field("label", "Текст", "watermark", W.QLineEdit())
        field(
            "password",
            "Пароль",
            "lock unlock",
            W.QLineEdit(echoMode=W.QLineEdit.Password),
        )
        self.finder = field("device", "Устройство SANE", "scan", W.QComboBox())
        self.find = field("find", "", "scan", W.QPushButton("Найти сканеры"))
        self.find.clicked.connect(self.discover)
        field(
            "source",
            "Источник SANE",
            "scan",
            W.QLineEdit(placeholderText="По умолчанию или имя из scanimage -A"),
        )
        field(
            "mode",
            "Режим SANE",
            "scan",
            W.QLineEdit(placeholderText="Например, Gray или Color"),
        )
        field("count", "Число страниц", "scan", num(1, 200, 1))
        field("dpi", "Разрешение, DPI", "scan images ocr", num(50, 1200, 300))
        field("searchable", "", "scan", W.QCheckBox("Добавить текстовый слой OCR"))
        self.lang = field("lang", "Язык OCR", "scan ocr", W.QComboBox())
        self.pair = field("pair", "Модель Argos", "translate", W.QComboBox())
        field("bilingual", "", "translate", W.QCheckBox("Сохранить оригинал и перевод"))
        self.page = field("page", "Страница для экспорта", "convert", num(1, 99999, 1))
        self.page.valueChanged.connect(
            lambda: (
                self.show_preview(self.files.currentItem().text())
                if self.files.currentItem()
                else None
            )
        )
        field(
            "width",
            "Макс. ширина, пикс. (0 — исходная)",
            "images convert",
            num(0, 30000, 0),
        )
        field("quality", "Качество JPEG / WebP", "images convert", num(1, 100, 90))
        self.note = W.QLabel(wordWrap=True)
        self.note.setTextFormat(C.Qt.PlainText)
        box.addWidget(self.note)
        actions = W.QHBoxLayout()
        right.addLayout(actions)
        self.go = self.button(
            actions, "Сохранить результат…", self.launch, "Ctrl+Return"
        )
        self.go.setStyleSheet(
            "QPushButton:enabled{background:#136bc0;color:white;border-radius:5px;padding:10px;font-weight:bold}"
        )
        self.stop = self.button(actions, "Отменить", self.cancel)
        self.stop.setEnabled(False)
        self.bar = W.QProgressBar()
        right.addWidget(self.bar)
        self.history = W.QPlainTextEdit(
            readOnly=True, placeholderText="Журнал текущего сеанса"
        )
        self.history.setMaximumHeight(94)
        right.addWidget(self.history)
        self.nav.currentRowChanged.connect(self.refresh)
        self.format.currentTextChanged.connect(self.hint)
        for sig in [
            self.files.model().rowsInserted,
            self.files.model().rowsRemoved,
            self.files.model().modelReset,
            self.files.model().rowsMoved,
        ]:
            sig.connect(self.refresh)
        self.nav.setCurrentRow(list(OPS).index(op))
        self.files.addItems([str(Path(f).absolute()) for f in files])
        if files:
            self.files.setCurrentRow(0)

    def button(self, layout, title, fn, key=None):
        b = W.QPushButton(title)
        if key:
            b.setShortcut(key)
        b.clicked.connect(fn)
        layout.addWidget(b)
        return b

    def filter(self, q):
        for i in range(self.nav.count()):
            item = self.nav.item(i)
            item.setHidden(q.lower() not in item.text().lower())

    def organize(self):
        try:
            if len(self.paths()) != 1:
                raise ValueError("Добавьте один PDF")
            from .viewer import Pages

            dialog = Pages(Path(self.paths()[0]), self)
            if dialog.exec():
                self.nav.setCurrentRow(list(OPS).index("select"))
                self.fields["expr"][1].setText(dialog.order())
            dialog.deleteLater()
        except Exception as exc:
            self.history.appendPlainText(str(exc))

    def diagnostics(self):
        from .system import diagnostics

        data = diagnostics()
        lines = [
            "Python " + data["python"],
            "Шрифт — " + (data["font"] or "нет"),
            "Языки OCR — "
            + (
                ", ".join(data["ocr"]) if isinstance(data["ocr"], list) else data["ocr"]
            ),
            "Модели — " + ", ".join(data["models"]),
        ]
        for group in ("packages", "programs"):
            lines.extend(
                name + " — " + (value or "нет") for name, value in data[group].items()
            )
        W.QMessageBox.information(self, "Диагностика", "\n".join(lines))

    def matrix(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Матрица преобразований")
        layout = W.QVBoxLayout(dialog)
        table = W.QTableWidget(len(RULES), 6)
        table.setHorizontalHeaderLabels(
            ["Вход", "Выход", "Движок", "Не хватает", "Потери", "Проверка"]
        )
        table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        for i, r in enumerate(RULES):
            rec = r.record()
            for j, val in enumerate(
                [
                    r.source,
                    r.target,
                    r.engine,
                    ", ".join(r.missing()),
                    r.loss,
                    rec["test"],
                ]
            ):
                table.setItem(i, j, W.QTableWidgetItem(val))
        table.resizeColumnsToContents()
        table.setSortingEnabled(True)
        layout.addWidget(table)
        dialog.resize(900, 550)
        dialog.exec()

    def paths(self):
        return [self.files.item(i).text() for i in range(self.files.count())]

    def add(self):
        paths = W.QFileDialog.getOpenFileNames(self, "Исходные файлы")[0]
        self.files.addItems(paths)
        if paths:
            self.files.setCurrentRow(self.files.count() - 1)

    def remove(self):
        for item in self.files.selectedItems():
            self.files.takeItem(self.files.row(item))

    def show_preview(self, path):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(path)
                if p.suffix.lower() == ".pdf":
                    p = pdf.render(
                        p,
                        Path(tmp),
                        self.page.value() if self.op == "convert" else 1,
                        36,
                    )
                reader = G.QImageReader(str(p))
                reader.setAutoTransform(True)
                reader.setScaledSize(
                    reader.size().scaled(190, 175, C.Qt.KeepAspectRatio)
                )
                img = reader.read()
                if not img.isNull():
                    self.preview.setPixmap(G.QPixmap.fromImage(img))
                    return
        except Exception:
            pass
        self.preview.setText(
            "Нет предпросмотра" if path else "Перетащите файлы в список"
        )

    def refresh(self, *unused):
        self.op = self.nav.currentItem().data(C.Qt.UserRole)
        self.title.setText("<h2>" + OPS[self.op][0] + "</h2>")
        self.labels["position"].setText(
            "Заменить страницу №"
            if self.op == "replace"
            else "После страницы (0 — в начало)"
        )
        self.format.clear()
        self.rules = {}
        self.note.clear()
        for key, (ops, w) in self.fields.items():
            w.setVisible(self.op in ops)
            self.labels[key].setVisible(self.op in ops)
        try:
            if self.op == "convert":
                for i, p in enumerate(self.paths()):
                    rules = options([p])
                    self.rules = (
                        rules
                        if not i
                        else {k: v for k, v in self.rules.items() if k in rules}
                    )
                self.format.addItems(list(self.rules))
                if not self.rules:
                    self.note.setText(
                        "Добавьте файлы с общим выходным форматом. Зависимости указаны в матрице."
                    )
            else:
                self.format.addItems(targets(self.op, self.paths()))
                if self.op in ("scan", "ocr"):
                    langs = languages()
                    self.lang.clear()
                    if {"rus", "eng"} <= set(langs):
                        self.lang.addItem("rus+eng")
                    self.lang.addItems(langs)
                    if not langs and self.op == "ocr":
                        raise ValueError("Нет языков OCR")
                if self.op == "translate":
                    self.pair.clear()
                    self.pair.addItems(list(models()))
                    if not self.pair.count():
                        raise ValueError("Нет локальных моделей перевода")
                if self.op == "scan":
                    self.note.setText(
                        "Очистите список файлов. Несколько страниц требуют автоподатчика."
                    )
                if self.op == "translate":
                    self.note.setText(
                        "TXT, DOCX или PDF с текстовым слоем. Для DOCX переводятся простые фрагменты текста и таблицы."
                    )
                if self.op == "spreads":
                    self.note.setText(
                        "Обрезка видимой области сохраняет скрытую часть страницы."
                    )
                if self.op == "compress":
                    self.note.setText(
                        "Повторное сжатие потоков может увеличить размер."
                    )
        except Exception as e:
            self.format.clear()
            self.note.setText(str(e))
        self.go.setEnabled(
            bool(self.format.count())
            and (self.op == "scan" or bool(self.paths()))
            and not self.proc.state()
        )

    def hint(self, fmt):
        if self.op != "convert":
            return
        rule = self.rules.get(fmt)
        for key in ("page", "width", "quality"):
            visible = bool(
                rule
                and (
                    rule.engine == "Poppler" and fmt != "txt"
                    if key == "page"
                    else rule.engine == "Pillow"
                )
            )
            self.fields[key][1].setVisible(visible)
            self.labels[key].setVisible(visible)
        if rule:
            self.note.setText(rule.engine + " · " + rule.loss)

    def launch(self):
        fmt = self.format.currentText()
        paths = self.paths()
        opts = {}
        for key, (ops, w) in self.fields.items():
            if self.op not in ops or key == "find" or w.isHidden():
                continue
            if isinstance(w, W.QSpinBox):
                val = w.value()
            elif isinstance(w, W.QComboBox):
                val = w.currentText()
            elif isinstance(w, W.QCheckBox):
                val = w.isChecked()
            else:
                val = w.text()
            opts[key] = int(val) if key == "angle" else val
        if len(paths) > 1 and self.op in ("convert", "translate", "meta"):
            folder = W.QFileDialog.getExistingDirectory(self, "Каталог результатов")
            if not folder:
                return
            self.queue = [
                dict(
                    op=self.op,
                    inputs=[p],
                    output=str(Path(folder) / (Path(p).stem + "-dno." + fmt)),
                    **opts,
                )
                for p in paths
            ]
        else:
            output = W.QFileDialog.getSaveFileName(
                self,
                "Новый файл",
                "результат." + fmt,
                "*." + fmt,
                options=W.QFileDialog.DontConfirmOverwrite,
            )[0]
            if not output:
                return
            if not output.lower().endswith("." + fmt):
                output += "." + fmt
            self.queue = [dict(op=self.op, inputs=paths, output=output, **opts)]
        self.fields["password"][1].clear()
        self.begin()

    def discover(self):
        self.queue = [dict(op="devices")]
        self.begin()

    def begin(self):
        self.edit.setEnabled(False)
        self.nav.setEnabled(False)
        self.go.setEnabled(False)
        self.stop.setEnabled(True)
        self.total = len(self.queue)
        self.bar.setRange(0, self.total if self.total > 1 else 0)
        self.bar.setValue(0)
        self.next_job()

    def next_job(self):
        self.job = self.queue.pop(0)
        self.history.appendPlainText(
            "В работе — " + self.job.get("output", "Поиск устройств")
        )
        root = str(Path(__file__).resolve().parents[1])
        self.proc.start(
            sys.executable,
            [
                "-c",
                'import sys,runpy;sys.path[0]=sys.argv.pop(1);runpy.run_module("dno",run_name="__main__")',
                root,
                "--worker",
            ],
        )
        self.proc.write(json.dumps(self.job).encode())
        self.proc.closeWriteChannel()

    def cancel(self):
        self.queue.clear()
        self.proc.terminate()

    def process_error(self, error):
        if error == C.QProcess.FailedToStart:
            self.finished(1)

    def finished(self, code, *args):
        out = bytes(self.proc.readAllStandardOutput()).decode(errors="replace").strip()
        err = bytes(self.proc.readAllStandardError()).decode(errors="replace").strip()
        if code:
            self.history.appendPlainText(err or "Операция прервана")
        elif self.job["op"] == "devices":
            self.finder.clear()
            self.finder.addItems(json.loads(out))
            self.history.appendPlainText(f"Найдено устройств — {self.finder.count()}")
        else:
            self.history.appendPlainText("Готово — " + out)
        self.job = {}
        self.bar.setRange(0, self.total)
        self.bar.setValue(self.total - len(self.queue))
        if self.queue:
            self.next_job()
        else:
            self.edit.setEnabled(True)
            self.nav.setEnabled(True)
            self.stop.setEnabled(False)
            self.go.setEnabled(bool(self.format.count()))

    def closeEvent(self, event):
        if self.proc.state():
            self.cancel()
            event.ignore()
        else:
            event.accept()


def start(files, op):
    W.QApplication.setAttribute(C.Qt.AA_EnableHighDpiScaling)
    app = W.QApplication([sys.argv[0]])
    win = Window(files, op)
    win.show()
    sys.exit(app.exec())
