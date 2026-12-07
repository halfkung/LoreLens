from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from .discovery import find_installed_games


class GamePicker(QDialog):
    def __init__(self, parent, profile_names=(), *, game_selected=False):
        super().__init__(parent)
        self.setWindowTitle('เลือกเกม')
        self.resize(465, 345)
        self.selected_name = ''
        self.selected_installed = False
        self.clear_selection = False
        self.installed_games = find_installed_games()
        layout = QVBoxLayout(self)
        self.games = QListWidget()
        self.games.setAccessibleName('เกมที่ตรวจพบและโปรไฟล์ที่บันทึกไว้')
        found = {game.name.casefold() for game in self.installed_games}
        for game in self.installed_games:
            self.add_game(game.name, f'ตรวจพบจาก {game.launcher}', True)
        for name in profile_names:
            if name.casefold() not in found:
                self.add_game(name, 'โปรไฟล์ที่บันทึกไว้', False)
        if self.games.count():
            layout.addWidget(QLabel('เลือกเกมที่ตรวจพบหรือเปิดโปรไฟล์ที่บันทึกไว้'))
            layout.addWidget(self.games)
        else:
            layout.addWidget(QLabel('ไม่พบเกมจาก Steam หรือ Epic เพิ่มเกมด้วยชื่อได้เลย'))
            self.games.hide()

        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use_game = actions.addButton('ใช้เกมที่เลือก', QDialogButtonBox.ButtonRole.AcceptRole)
        self.use_game.setEnabled(False)
        self.add_by_name = actions.addButton('เพิ่มด้วยชื่อ…', QDialogButtonBox.ButtonRole.ActionRole)
        if game_selected:
            clear = actions.addButton('เลิกเลือกเกม', QDialogButtonBox.ButtonRole.ActionRole)
            clear.clicked.connect(self.clear_game)
        layout.addWidget(actions)
        actions.accepted.connect(self.use_installed_game)
        actions.rejected.connect(self.reject)
        self.add_by_name.clicked.connect(self.use_custom_name)
        self.games.currentItemChanged.connect(lambda item, _: self.use_game.setEnabled(item is not None))
        self.games.itemDoubleClicked.connect(self.use_installed_game)

    def add_game(self, name, status, installed):
        item = QListWidgetItem(f'{name}  ·  {status}')
        item.setData(Qt.ItemDataRole.UserRole, name)
        item.setData(Qt.ItemDataRole.UserRole + 1, installed)
        self.games.addItem(item)

    def use_installed_game(self):
        item = self.games.currentItem()
        if item is not None:
            self.selected_name = item.data(Qt.ItemDataRole.UserRole)
            self.selected_installed = item.data(Qt.ItemDataRole.UserRole + 1)
            self.accept()

    def use_custom_name(self):
        name, accepted = QInputDialog.getText(self, 'เพิ่มเกมด้วยชื่อ', 'ชื่อเกม')
        if accepted and name.strip():
            self.selected_name = name.strip()
            self.accept()

    def clear_game(self):
        self.clear_selection = True
        self.accept()
