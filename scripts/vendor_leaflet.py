"""Download Leaflet 1.9.4 into app/static/vendor/leaflet so the map works without internet on demo day.

Run once while online:  python scripts/vendor_leaflet.py
The UI uses the local copy when present, else the CDN, else an offline plain-background map. Map tiles still need
internet; without them Leaflet shows polygons and markers on a plain background.
"""
import hashlib
import os
import urllib.request

BASE = "https://unpkg.com/leaflet@1.9.4/dist/"
FILES = ["leaflet.js", "leaflet.css", "images/marker-icon.png", "images/marker-shadow.png", "images/layers.png"]
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "static", "vendor", "leaflet")

for f in FILES:
    dst = os.path.join(OUT, f)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with urllib.request.urlopen(BASE + f, timeout=30) as r:
        data = r.read()
    with open(dst, "wb") as fh:
        fh.write(data)
    print(f"{f:28s} {len(data):8d} bytes sha256 {hashlib.sha256(data).hexdigest()[:16]}")
print("Leaflet vendored to", OUT)
