"""Each delivered file belongs to one release group (platform/configs/delivery/*.json): two groups
naming the same file would each overwrite the other's release."""
import json
from fnmatch import fnmatch
from pathlib import Path

DELIVERY = Path(__file__).resolve().parents[2] / "configs" / "delivery"


def test_no_file_belongs_to_two_groups():
    owned = {path.name: (lambda s: s.get("files", []) + s.get("optional_files", []))(
        json.loads(path.read_text(encoding="utf-8"))) for path in sorted(DELIVERY.glob("*.json"))}
    assert owned, "no delivery groups found"
    overlaps = [(a, b, f) for a in owned for b in owned if a < b
                for f in owned[a] for g in owned[b] if fnmatch(f, g) or fnmatch(g, f)]
    assert overlaps == []
