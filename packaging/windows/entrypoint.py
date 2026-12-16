import sys
from pathlib import Path

from desktop.app import main

if __name__ == "__main__":
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    main(sys.argv[1:], default_catalog=root / "fixtures" / "preview")
