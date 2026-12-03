"""Download the external datasets. Usage: python scripts/download_data.py [--force]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.sources import download_all  # noqa: E402

if __name__ == "__main__":
    failed = download_all(force="--force" in sys.argv)
    if failed:
        print("\nNot downloaded:", ", ".join(failed))
        print("See data/external/README.md for manual download links.")
        sys.exit(1)
