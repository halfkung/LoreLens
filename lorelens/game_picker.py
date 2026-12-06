from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

from .discovery import find_installed_games


class GamePicker(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Choose a game')
        self.resize(465, 345)
        self.selected_name = ''
        layout = QVBoxLayout(self)
        self.games = QListWidget()
        self.games.setAccessibleName('Installed games')
        for game in find_installed_games():
            item = QListWidgetItem(f'{game.name}  ·  {game.launcher}')
            item.setData(Qt.ItemDataRole.UserRole, game.name)
            self.games.addItem(item)
        if self.games.count():
            layout.addWidget(QLabel('Installed games from Steam and Epic'))
            layout.addWidget(self.games)
        else:
            layout.addWidget(QLabel('No games found in Steam or Epic. Add your game by name.'))
            self.games.hide()

        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use_game = actions.addButton('Use selected game', QDialogButtonBox.ButtonRole.AcceptRole)
        self.use_game.setEnabled(False)
        self.add_by_name = actions.addButton('Add by name…', QDialogButtonBox.ButtonRole.ActionRole)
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
            self.accept()

    def use_custom_name(self):
        name, accepted = QInputDialog.getText(self, 'Add game by name', 'Game name')
        if accepted and name.strip():
            self.selected_name = name.strip()
            self.accept()
