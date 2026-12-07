
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

PROJECT_DIR = Path(__file__).resolve().parent

# Add src directory to Python import path
SRC_DIR = PROJECT_DIR / "src"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def resource_path(relative_path):
    """Resolve resources in development and PyInstaller."""

    if getattr(sys, "frozen", False):
        base_path = Path(sys._MEIPASS)
    else:
        base_path = PROJECT_DIR

    return base_path / relative_path

# Import after adding src to sys.path
from ui.main_window import MainWindow

def main():

    app = QApplication(sys.argv)

    app.setApplicationName("Fluent Preprocessor")

    # Application icon
    app.setWindowIcon(
        QIcon(str(resource_path("image/app.ico")))
    )

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
