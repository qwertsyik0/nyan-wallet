#!/usr/bin/env python3
"""Read-only deployment check. Never prints environment values or user data."""
from pathlib import Path
import hashlib
import urllib.request
import urllib.error

home = Path.home()
stage = home / "nyan-wallet-private/site-preparation"
public = home / "domains/nyanwallet.ru/public_html"

def digest(path):
    if not path.is_file():
        return "MISSING"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]

for label, root, names in [
    ("stage", stage, ["server/nyan_collectibles.py", "server/gift_diagnostics.py", "server/__init__.py", "index.html", "gift-diagnostics.js"]),
    ("public", public, ["nyan_api.wsgi", "index.html", "gift-diagnostics.js", "nyan-collectibles.js"]),
]:
    print(label)
    for name in names:
        print(" ", name, digest(root / name))
    index = root / "index.html"
    if index.is_file():
        html = index.read_text(encoding="utf-8", errors="replace")
        print(" diagnostics_script_link:", "gift-diagnostics.js" in html)
registry = stage / "server/__init__.py"
if registry.is_file():
    print("diagnostics_registered:", "NYAN_GIFT_DIAGNOSTICS_V1" in registry.read_text(errors="replace"))

for path in ["/nyan_api.wsgi/api/collectibles/state",
             "/nyan_api.wsgi/api/collectibles/diagnostics",
             "/gift-diagnostics.js?v=1"]:
    try:
        with urllib.request.urlopen("https://nyanwallet.ru" + path, timeout=15) as response:
            print("HTTP", path.split("?")[0], response.status, response.headers.get("Content-Type", ""))
    except urllib.error.HTTPError as exc:
        print("HTTP", path.split("?")[0], exc.code)
    except OSError as exc:
        print("HTTP", path.split("?")[0], type(exc).__name__)
print("Read-only check complete. No purchases or messages sent.")
