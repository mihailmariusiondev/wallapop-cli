#!/usr/bin/env python3
"""Offline checks for the separate listing actions and item JSON."""
import contextlib
import io
import json
import runpy
import tempfile
from pathlib import Path

cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / "wallapop"))
env = cli["main"].__globals__
env["JSON"] = True
env["login"] = lambda: (_ for _ in ()).throw(AssertionError("unexpected login"))
calls = []
env["preview"] = lambda method, url, **options: calls.append((method, url, options))

with tempfile.TemporaryDirectory() as work:
    photo = Path(work) / "example.jpg"
    photo.write_bytes(b"fixture")
    examples = [
        (["create-item", str(photo), "--data", '{"upload_id":"draft"}'], "POST", "/items"),
        (["upload-draft-photo", "draft", str(photo)], "POST", "/upload/draft/pictures"),
        (["photo-add", "example-item", str(photo), "--order", "2"], "POST", "/items/example-item/picture2"),
        (["edit", "example-item", "--data", "{}", "--photo", str(photo)], "PUT", "/items/example-item"),
    ]
    for argv, method, path in examples:
        env["sys"].argv = ["wallapop", "--json", "--dry-run", *argv]
        calls.clear()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            assert env["main"]() == 0
        reply = json.loads(output.getvalue())
        assert (reply["ok"], reply["outcome"], reply["dry_run"]) == (True, "preview", True)
        assert len(calls) == 1 and calls[0][:2] == (method, "https://api.wallapop.com/api/v3" + path)
        assert calls[0][2]["files"]["image"][0] == photo.name

env["get"] = lambda _s, path: {"id": path.rsplit("/", 1)[-1], "images": [
    {"id": "pic", "urls": {"medium": "https://cdn.example/p.jpg?pictureSize=W640",
                          "big": "https://cdn.example/p.jpg?pictureSize=W800"}}]}
output = io.StringIO()
with contextlib.redirect_stdout(output):
    env["item"](object(), env["p"].parse_args(["--json", "item", "sparse-item"]))
data = json.loads(output.getvalue())["data"]
assert data["id"] == "sparse-item"
assert data["images"][0]["urls"]["medium"].endswith("W640")
assert data["images"][0]["urls"]["big"].endswith("W800")
assert env["p"].parse_args(["item", "sparse-item", "--json"]).json
print("PASS: each listing preview uses one request, and item JSON preserves photo URLs")
