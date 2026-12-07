from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from .discovery import find_installed_games


class GamePicker(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('เลือกเกม')
        self.resize(465, 345)
        self.selected_name = ''
        self.selected_installed = False
        self.installed_games = find_installed_games()
        layout = QVBoxLayout(self)
        self.games = QListWidget()
        self.games.setAccessibleName('เกมที่ติดตั้งในเครื่อง')
        for game in self.installed_games:
            item = QListWidgetItem(f'{game.name}  ·  {game.launcher}')
            item.setData(Qt.ItemDataRole.UserRole, game.name)
            self.games.addItem(item)
        if self.games.count():
            layout.addWidget(QLabel('เกมที่พบจาก Steam และ Epic'))
            layout.addWidget(self.games)
        else:
            layout.addWidget(QLabel('ไม่พบเกมจาก Steam หรือ Epic เพิ่มเกมด้วยชื่อได้เลย'))
            self.games.hide()

        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use_game = actions.addButton('ใช้เกมที่เลือก', QDialogButtonBox.ButtonRole.AcceptRole)
        self.use_game.setEnabled(False)
        self.add_by_name = actions.addButton('เพิ่มด้วยชื่อ…', QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(actions)
        actions.accepted.connect(self.use_installed_game)
        actions.rejected.connect(self.reject)
        self.add_by_name.clicked.connect(self.use_custom_name)
        self.games.currentItemChanged.connect(lambda item, _: self.use_game.setEnabled(item is not None))
        self.games.itemDoubleClicked.connect(self.use_installed_game)

    def use_installed_game(self):
        item = self.games.currentItem()
        if item is not None:
            self.selected_name = item.data(Qt.ItemDataRole.UserRole)
            self.selected_installed = True
            self.accept()

    def use_custom_name(self):
        name, accepted = QInputDialog.getText(self, 'เพิ่มเกมด้วยชื่อ', 'ชื่อเกม')
        if accepted and name.strip():
            self.selected_name = name.strip()
            self.accept()
