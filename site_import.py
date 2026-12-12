"""Import opt-in HTTPS data assets or a same-origin motion-catalog/1 index.

Each entry is {"id": "<motion ID>", "title": "<listing title>", "url": "<asset>"}.
An entry references the motion with the same ID in its JSON/CSS asset.
Discovering an index does not fetch its assets. Selected IDs keep index order.
"""

from dataclasses import dataclass, field
from html.parser import HTMLParser
import json
from pathlib import PurePosixPath
import re
import unicodedata
from urllib.parse import urljoin, urlsplit

from motionpack import MAX_BYTES, decode_input, motion_list, number, require, validate_motions
import url_fetch


FORMAT = "motion-catalog/1"
MAX_ENTRIES = 64
MAX_ASSETS = 16
MAX_TOTAL_BYTES = 4 * MAX_BYTES
_APPROVED = object()


@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    url: str


@dataclass(frozen=True)
class Catalog:
    url: str
    entries: tuple
    css_duration_ms: float
    _source_bytes: int = field(repr=False)
    _direct: tuple = field(repr=False)
    _permission: object = field(repr=False)


def _origin(url):
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or 443


def _fetch(url, fetcher, used_bytes):
    require(used_bytes < MAX_TOTAL_BYTES, "索引を含む取得サイズの上限は4 MiBです")
    payload = (url_fetch.fetch if fetcher is None else fetcher)(url)
    require(isinstance(payload, bytes), "取得結果にはバイト列が必要です")
    require(len(payload) <= MAX_BYTES, "1ファイルの上限は1 MiBです")
    require(used_bytes + len(payload) <= MAX_TOTAL_BYTES, "索引を含む取得サイズの上限は4 MiBです")
    return payload


def _decode(url, payload, duration):
    suffix = PurePosixPath(urlsplit(url).path).suffix.lower()
    prefix = payload.removeprefix(b"\xef\xbb\xbf").lstrip()
    if prefix.startswith(b"<"):
        raise ValueError("HTMLページは取り込めません。許諾済みのJSON・CSS・索引のURLを指定してください")
    if suffix not in (".json", ".css"):
        if prefix.startswith(b"{"):
            suffix = ".json"
        elif prefix.startswith((b"@keyframes", b"/*")):
            suffix = ".css"
        else:
            raise ValueError("JSONまたはCSS @keyframes の宣言データを指定してください")
    try:
        return decode_input(payload, suffix, duration)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSONの書式を確認してください（{exc.lineno}行 {exc.colno}列）") from exc
    except RecursionError as exc:
        raise ValueError("入力データの入れ子が深すぎます") from exc


def _motions(document):
    return validate_motions((f"motions[{i}]", record) for i, record in enumerate(motion_list(document)))


def _same_origin(url, ref, path):
    require(isinstance(ref, str) and 0 < len(ref) <= 4096 and "\\" not in ref
            and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in ref),
            f"{path}: URLが不正です")
    asset = url_fetch.validate_url(urljoin(url, ref))
    require(_origin(asset) == _origin(url), f"{path}: 索引と同一オリジンのURLが必要です")
    return asset


class _HeadLink(HTMLParser):
    void = frozenset("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self):
        super().__init__()
        self.stack = []
        self.seen_head = False
        self.hrefs = []
        self.has_base = False

    def handle_starttag(self, tag, attrs):
        if tag == "head" and self.stack in ([], ["html"]):
            require(not self.seen_head, "HTMLに複数のheadがあります")
            self.seen_head = True
        if self.stack in (["head"], ["html", "head"]):
            if tag == "base" and any(k == "href" for k, _ in attrs):
                self.has_base = True
            if tag == "link" and any(k == "rel" and "motionpack-catalog" in (v or "").lower().split()
                                     for k, v in attrs):
                require(sum(k == "rel" for k, _ in attrs) == 1 and sum(k == "href" for k, _ in attrs) == 1,
                        "HTMLの索引リンクに単一の rel と href が必要です")
                self.hrefs.append(dict(attrs)["href"])
                require(len(self.hrefs) == 1, "HTMLの索引リンクが複数あります")
        if tag not in self.void:
            require(len(self.stack) < 256, "HTMLの入れ子が深すぎます")
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()


def _homepage(url, payload):
    try:
        html = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("HTMLはUTF-8で指定してください") from exc
    parser = _HeadLink()
    try:
        parser.feed(html)
        parser.close()
    except AssertionError as exc:
        raise ValueError("HTMLの構文を確認してください") from exc
    require(parser.seen_head and len(parser.hrefs) == 1, "このページには対応する素材索引のリンクがありません。配布元が案内する索引JSON、または許諾済みのモーションJSON・CSSの直接URLを入力してください")
    require(not parser.has_base, "base href で基準URLを変更するHTMLには対応していません")
    index = _same_origin(url, parser.hrefs[0], "HTML")
    require(urlsplit(index).path.lower().endswith(".json"), "HTMLから参照する索引は .json を指定してください")
    return index


def _catalog_entries(document):
    require(set(document) == {"format", "entries"}, "索引で使用できる項目は format と entries です")
    return document["entries"]


# Maintainers may register trusted, pure format converters locally. The output
# of every converter still passes the same ID, count and same-origin checks.
INDEX_ADAPTERS = {FORMAT: _catalog_entries}


def _adapter(document):
    if isinstance(document, dict) and isinstance(document.get("format"), str):
        return INDEX_ADAPTERS.get(document["format"])
    return None


def _index(url, entries):
    require(isinstance(entries, list) and 1 <= len(entries) <= MAX_ENTRIES,
            "索引には1〜64件の候補を指定してください")
    result, ids, assets = [], set(), set()
    for i, raw in enumerate(entries):
        path = f"entries[{i}]"
        require(isinstance(raw, dict) and set(raw) == {"id", "title", "url"},
                f"{path}: id・title・url が必要です")
        slug, title, ref = raw["id"], raw["title"], raw["url"]
        require(isinstance(slug, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", slug)
                and slug not in ids, f"{path}: 無効または重複したIDです")
        require(isinstance(title, str) and 1 <= len(title) <= 80 and title.strip() == title
                and all(unicodedata.category(c)[0] != "C" and c not in "\u2028\u2029" for c in title),
                f"{path}: title は制御文字を含まない1〜80文字で指定してください")
        asset = _same_origin(url, ref, path)
        ids.add(slug)
        assets.add(asset)
        require(len(assets) <= MAX_ASSETS, "索引が参照できるファイルは16個までです")
        result.append(Entry(slug, title, asset))
    return tuple(result)


def is_reference_page(url):
    try:
        page = urlsplit(url)
        return (page.scheme == "https" and page.netloc.lower() in
                (url_fetch.BLOCKED_DOMAIN, url_fetch.BLOCKED_DOMAIN + ":443"))
    except ValueError:
        return False


def discover(url, *, authorized=False, fetcher=None, css_duration_ms=1000):
    """Fetch one authorized document. Index entries are lazy and ordered."""
    require(authorized is True, "配布元の利用許諾を確認し、URL取得を明示的に許可してください")
    duration = number(css_duration_ms, (1, 3600000), "CSS durationMs")
    if is_reference_page(url):
        from reference_import import read
        motions = read(url, lambda path: _fetch(path, fetcher, 0))
        entries = tuple(Entry(m.id, m.name, url) for m in motions)
        return Catalog(url, entries, duration, 0, motions, _APPROVED)
    url = url_fetch.validate_url(url)
    payload = _fetch(url, fetcher, 0)
    used = len(payload)
    homepage = payload.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")
    if homepage:
        url = _homepage(url, payload)
        payload = _fetch(url, fetcher, used)
        used += len(payload)
    document = _decode(url, payload, duration)
    adapter = _adapter(document)
    if homepage:
        require(adapter is not None, "HTMLのリンク先には対応するJSON索引が必要です")
    direct = ()
    if adapter is not None:
        entries = _index(url, adapter(document))
    else:
        direct = tuple(_motions(document))
        entries = tuple(Entry(m.id, m.name, url) for m in direct)
    return Catalog(url, entries, duration, used, direct, _APPROVED)


def load_selected(catalog, ids, *, fetcher=None):
    """Resolve a selection atomically. Reuse shared assets within this call."""
    require(isinstance(catalog, Catalog) and catalog._permission is _APPROVED,
            "取得を許可して読み込んだ候補一覧が必要です")
    require(not isinstance(ids, (str, bytes)), "選択IDは一覧で指定してください")
    chosen = set()
    try:
        iterator = iter(ids)
    except TypeError as exc:
        raise ValueError("選択IDは一覧で指定してください") from exc
    for slug in iterator:
        require(isinstance(slug, str) and slug not in chosen, "選択IDが不正または重複しています")
        chosen.add(slug)
        require(len(chosen) <= MAX_ENTRIES, "選択は64件までです")
    require(chosen and chosen <= {e.id for e in catalog.entries}, "一覧にある候補を1件以上選んでください")
    assets = {}
    if catalog._direct:
        assets[catalog.url] = {m.id: m for m in catalog._direct}
    used = catalog._source_bytes
    records = []
    for e in catalog.entries:
        if e.id not in chosen:
            continue
        if e.url not in assets:
            payload = _fetch(e.url, fetcher, used)
            used += len(payload)
            document = _decode(e.url, payload, catalog.css_duration_ms)
            require(_adapter(document) is None,
                    f"{e.id}: 索引の入れ子には対応していません")
            assets[e.url] = {m.id: m for m in _motions(document)}
        require(e.id in assets[e.url], f"{e.id}: 参照先に同じIDのモーションがありません")
        records.append((e.id, assets[e.url][e.id].native))
    return validate_motions(records)
