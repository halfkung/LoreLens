from PySide6.QtCore import QThread, Signal

from .core import OllamaConnectionError


class BackgroundTask(QThread):
    ready = Signal(object)
    failed = Signal(str)
    connection_failed = Signal(str)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation

    def run(self):
        try:
            self.ready.emit(self.operation())
        except OllamaConnectionError as error:
            self.connection_failed.emit(str(error))
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(str(error))
