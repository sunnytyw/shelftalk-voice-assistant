"""Download optional public voice engines and verify the exact released blobs."""

import hashlib, urllib.request
from pathlib import Path

out = Path(__file__).resolve().parents[1] / ".voice"
out.mkdir(exist_ok=True)
files = [
    (
        "speakGenerator.js",
        "https://raw.githubusercontent.com/kripken/speak.js/master/speakGenerator.js",
        "d83ce9905647988e7496fed48f897564cab264580c77de4d3191cb794dd29898",
    ),
    (
        "pocketsphinx.js",
        "https://raw.githubusercontent.com/syl22-00/pocketsphinx.js/master/webapp/js/pocketsphinx.js",
        "21afb703e4cbf29c7b02765272c3dda47d0686f3625b5742e0e91a32e827cf31",
    ),
    (
        "pocketsphinx.wasm",
        "https://raw.githubusercontent.com/syl22-00/pocketsphinx.js/master/webapp/js/pocketsphinx.wasm",
        "83952230be2af05194ee89ed8a90c26bc0f331c9535fb11f386e959ef2604725",
    ),
]
for name, url, expected in files:
    path = out / name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
        continue
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Asset version changed: " + name)
    path.write_bytes(data)
    print("Installed", name)
