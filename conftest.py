import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
os.environ.setdefault("TH_DATABASE_URL", "sqlite+aiosqlite:///:memory:")
