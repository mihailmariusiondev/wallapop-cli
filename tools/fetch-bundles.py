#!/usr/bin/env -S python3 -I
"""Download a site's current web JavaScript bundles for tools/resolve-routes.mjs. The site is picked by argument.

  python3 -I tools/fetch-bundles.py wp BUNDLE_DIR      # then: node tools/resolve-routes.mjs SITE BUNDLE_DIR > calls.jsonl

Unauthenticated GETs of public pages and static assets only, sequential, 1-2 s apart; stops on 403/429 (exit 5). Starts from the entry pages,
follows every chunk the downloaded code names (Angular `./chunk-X.js`, Next.js `static/chunks/X.js`) on the
site's static host. Hashed filenames never change content, so files already in BUNDLE_DIR are not fetched again. Writes BUNDLE_DIR/manifest.tsv
(file, url, sha256, bytes) and prints the bundle id (sha256 of the sorted manifest) so two runs can be compared.
"""
import hashlib
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SITES = {
    "wp": (["https://es.wallapop.com/", "https://es.wallapop.com/app/catalog/published"], "web-static.wallapop.com"),
}
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"
MAX_FILES = 6000  # shortcut: hard stop against a crawl loop; Wallapop ships ~2,800 files today, raise it if the manifest hits it


def get(url):
    time.sleep(random.uniform(1, 2))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r: return r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429): sys.exit(print(f"HTTP {e.code} on {url}: stopping (Retry-After {e.headers.get('Retry-After')})", file=sys.stderr) or 5)
        print(f"skip HTTP {e.code} {url}", file=sys.stderr); return None


def refs(text, url, host):
    """Chunk URLs on the static host named by this HTML or JS."""
    found = set(re.findall(rf"https://{re.escape(host)}/[\w./-]+\.js", text))
    base = url.rsplit("/", 1)[0] + "/"
    if urllib.parse.urlsplit(url).hostname == host:  # bare Angular imports are relative to the importing file
        found |= {base + n for n in re.findall(r"(?<![\w-])(chunk-[A-Z0-9]{8}\.js)", text)}
    if "/_next/" in url or "_next/static" in text:
        found |= {f"https://{host}/nextjs/_next/" + n for n in re.findall(r"static/chunks/[\w.-]+\.js", text)}
    return found


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in SITES: sys.exit(print(__doc__) or 2)
    entries, host = SITES[sys.argv[1]]
    out = sys.argv[2]; os.makedirs(out, exist_ok=True)
    queue, seen, manifest = [], set(), {}
    for page in entries:
        html = get(page)
        if html: queue += sorted(refs(html, page, host))
    while queue and len(seen) < MAX_FILES:
        url = queue.pop(0)
        if url in seen: continue
        seen.add(url)
        name = urllib.parse.urlsplit(url).path.rsplit("/", 1)[1]
        path = os.path.join(out, name)
        if os.path.exists(path): text = open(path, encoding="utf-8", errors="replace").read()
        else:
            text = get(url)
            if text is None: continue
            with open(path, "w", encoding="utf-8") as f: f.write(text)
        data = text.encode()
        manifest[name] = (url, hashlib.sha256(data).hexdigest(), len(data))
        queue += sorted(refs(text, url, host) - seen)
    rows = [f"{n}\t{u}\t{h}\t{b}" for n, (u, h, b) in sorted(manifest.items())]
    with open(os.path.join(out, "manifest.tsv"), "w") as f: f.write("file\turl\tsha256\tbytes\n" + "\n".join(rows) + "\n")
    print(f"{len(rows)} files; bundle id {hashlib.sha256(chr(10).join(rows).encode()).hexdigest()}" + (" (MAX_FILES reached)" if len(seen) >= MAX_FILES else ""))


if __name__ == "__main__":
    main()
