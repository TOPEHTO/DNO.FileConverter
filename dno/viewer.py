from PyQt5 import QtCore as C
from PyQt5 import QtGui as G
from PyQt5 import QtWidgets as W

from .pdf import reader
from .system import available


class Pages(W.QDialog):
    """По одной миниатюре за раз, без блокировки окна."""

    def __init__(self, path, parent):
        super().__init__(parent)
        if not available("pdftoppm"):
            raise ValueError("Требуется pdftoppm")
        self.path = str(path.resolve())
        self.setWindowTitle("Порядок страниц")
        self.resize(840, 610)
        layout = W.QVBoxLayout(self)
        self.status = W.QLabel(
            "Перетащите страницы в нужном порядке. Выделите несколько с Ctrl или Shift."
        )
        layout.addWidget(self.status)
        self.grid = W.QListWidget()
        self.grid.setViewMode(W.QListView.IconMode)
        self.grid.setResizeMode(W.QListView.Adjust)
        self.grid.setMovement(W.QListView.Snap)
        self.grid.setDragDropMode(W.QAbstractItemView.InternalMove)
        self.grid.setDefaultDropAction(C.Qt.MoveAction)
        self.grid.setSelectionMode(W.QAbstractItemView.ExtendedSelection)
        self.grid.setIconSize(C.QSize(146, 180))
        self.grid.setGridSize(C.QSize(180, 220))
        layout.addWidget(self.grid)
        self.pending = []
        for n in range(1, len(reader(path).pages) + 1):
            item = W.QListWidgetItem(str(n), self.grid)
            item.setData(C.Qt.UserRole, n)
            self.pending.append(n)
        self.pending.reverse()
        row = W.QHBoxLayout()
        layout.addLayout(row)
        for title, fn in [
            ("Убрать выбранные", self.remove),
            ("Обратный порядок", self.reverse),
            ("Отмена", self.reject),
            ("Применить порядок", self.accept),
        ]:
            button = W.QPushButton(title)
            button.clicked.connect(fn)
            row.addWidget(button)
        self.proc = C.QProcess(self)
        self.proc.finished.connect(self.loaded)
        self.finished.connect(self.stop)
        self.load()

    def load(self):
        if self.pending:
            self.current = self.pending.pop()
            n = str(self.current)
            self.proc.start(
                "pdftoppm",
                [
                    "-png",
                    "-singlefile",
                    "-scale-to",
                    "180",
                    "-f",
                    n,
                    "-l",
                    n,
                    self.path,
                ],
            )

    def loaded(self, code, *unused):
        image = G.QPixmap()
        if code or not image.loadFromData(self.proc.readAllStandardOutput(), "PNG"):
            self.status.setText("Не удалось показать одну или несколько страниц")
        else:
            for item in self.grid.findItems(str(self.current), C.Qt.MatchExactly):
                item.setIcon(G.QIcon(image))
        self.load()

    def stop(self):
        self.pending.clear()
        if self.proc.state():
            self.proc.kill()
            self.proc.waitForFinished(1000)

    def remove(self):
        if len(self.grid.selectedItems()) < self.grid.count():
            for item in self.grid.selectedItems():
                self.grid.takeItem(self.grid.row(item))

    def reverse(self):
        for i in range(1, self.grid.count()):
            self.grid.insertItem(0, self.grid.takeItem(i))

    def order(self):
        return ",".join(self.grid.item(i).text() for i in range(self.grid.count()))
