"""Put platform/ first on sys.path, so the tests import this checkout's helpers and layers even
where the installed package points at another checkout."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
