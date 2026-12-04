"""Run the application from the repository root: ``python main.py``."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from defense.ui.app import main  # noqa: E402

if __name__ == "__main__":
    main()
