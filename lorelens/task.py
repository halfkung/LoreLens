from PySide6.QtCore import QThread, Signal


class BackgroundTask(QThread):
    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation

    def run(self):
        try:
            self.ready.emit(self.operation())
        except Exception as error:
            self.failed.emit(str(error))
