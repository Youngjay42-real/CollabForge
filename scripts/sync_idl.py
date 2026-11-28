#!/usr/bin/env python3
"""Copy the Anchor-generated IDL into the checked-in server/client locations."""

from pathlib import Path
import json
import shutil

root = Path(__file__).resolve().parents[1]
source = root / "target/idl/collabforge.json"
idl = json.loads(source.read_text())
assert idl["metadata"]["name"] == "collabforge"
for destination in [root / "idl/collabforge.json", root / "frontend/src/lib/idl.json"]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
print("Synced IDL for", idl["address"])
