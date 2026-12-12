"""Read literal rotation keys from the reviewed Motion Reference data layout."""
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit

from motionpack import require, validate_motions

ROOT = "https://motion-reference.takayustudio.jp/"
INDEX = "data/motions.js"
POSES = "assets/motion-base-fixes.js"
RUNTIME = "assets/motion-runtime.js"
# Runtime shaping and transform origin affect the meaning of the numeric table.
REVISIONS = {POSES: "3049412336c70fa3552491df3f4cab35f8949393d2a056d45d4a1e0320457543",
             RUNTIME: "8f9548521a31f9dcfbcb76139515f7d8aca8b04e97dcb282eb62313b6a29a6f5"}
PATTERNS = {"simpleRotate", "tilt"}
LABEL = re.compile(r'^\s*motion\("([A-Za-z][\w-]*)",\s*"rotate",\s*"([^"\\]+)",\s*"[^"\\]*",\s*"(\w+)"', re.M)
PAIR = r'\[\s*(-?(?:\d+(?:\.\d+)?|\.\d+))\s*,\s*(-?(?:\d+(?:\.\d+)?|\.\d+))\s*\]'


class Sources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = {}

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        src = (fields.get("data-reference-src") if fields.get("type") == "application/x-reference-script" else fields.get("src")) or ""
        if tag == "script" and re.fullmatch(r"(?:data/motions|assets/motion-base-fixes|assets/motion-runtime)\.js(?:\?v=[\w.-]+)?", src):
            self.paths[src.partition("?")[0]] = src


def read(url, fetch):
    page = urlsplit(url)
    require(page.path in ("", "/") and not page.query, "サイトのトップURLか「リンクをコピー」のURLを入力してください")
    selected = None
    if page.fragment:
        match = re.fullmatch(r"motion=([A-Za-z][A-Za-z0-9_-]{0,63})", page.fragment)
        require(match, "個別リンクは #motion=ID の形式です")
        selected = match[1]
    sources = Sources()
    sources.feed(fetch(ROOT).decode("utf-8"))
    require(all(p in sources.paths for p in (INDEX, POSES, RUNTIME)), "配布ページの形式が変わりました")
    labels = LABEL.findall(fetch(ROOT + sources.paths[INDEX]).decode("utf-8"))
    rows = [(i, title, pattern) for i, title, pattern in labels if pattern in PATTERNS and (not selected or i == selected)]
    require(rows, "この項目は未対応です。サイトのトップURLを貼ると、取り込める回転を選べます。")
    for path, digest in REVISIONS.items():
        blob = fetch(ROOT + sources.paths[path])
        require(sha256(blob).hexdigest() == digest, "配布元の描画定義が更新されました。対応版を確認してください")
        if path == POSES:
            definition = blob.decode("utf-8")
    duration = re.search(r"duration:\s*(\d+),\s*easing:\s*'linear',\s*\.\.\.metadata", definition)
    require(duration, "回転の尺を読み取れません")
    records = []
    for slug, title, pattern in rows:
        table = re.search(r"\['" + pattern + r"',\s*\[(\s*" + PAIR + r"(?:\s*,\s*" + PAIR + r")*\s*)\]\]", definition)
        require(table, "回転のキーを読み取れません")
        # Only these two patterns have a fixed centre. For tilt each moving
        # segment lies between rests/direction changes in this reviewed revision.
        curve = [.65, 0, .35, 1] if pattern == "simpleRotate" else [.45, .05, .2, 1]
        keys = [[float(t), float(v), curve] for t, v in re.findall(PAIR, table[1])]
        keys[-1].pop()
        records.append((slug, dict(id=slug, name=title, durationMs=int(duration[1]), tracks={"rotation": keys})))
    return tuple(validate_motions(records))
