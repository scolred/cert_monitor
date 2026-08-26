"""
Точка входа.

Запуск с демо-данными (без реального Thunderbird/КриптоПро под рукой):
    python main.py --mock

Обычный запуск (читает пути из настроек, при первом запуске пути пустые -
приложение само подставит mock-данные и покажет предупреждение в статус-баре,
пока пути не будут указаны в Настройках):
    python main.py
"""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from frontend.main_window import MainWindow


def main() -> int:
    use_mock = "--mock" in sys.argv

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # окно сворачивается в трей, а не завершает приложение

    window = MainWindow(use_mock=use_mock)
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
