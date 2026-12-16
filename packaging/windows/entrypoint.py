import sys
from pathlib import Path

from desktop.app import main

if __name__ == "__main__":
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    main(["--catalog", str(root / "fixtures" / "preview"), *sys.argv[1:]])
