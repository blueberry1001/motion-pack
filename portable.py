"""Build and check a portable pair of editable source and compiled AviUtl2 effect."""
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import struct
import unicodedata
import zipfile
import zlib

from motionpack import (MAX_BYTES, compile_pack, decode_input, encode_effect, encode_native, motion_list,
                        read_local_bytes, validate_motions, write_bytes)


def member_names(label):
    # The same names must survive Windows Explorer, zip tools and the host.
    forbidden = '<>:"/\\|?*'
    device = re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]",
                          label.partition(".")[0].rstrip(" "), re.IGNORECASE | re.ASCII)
    if (not label or len(label.encode("utf-16-le")) > 160 or label != label.strip()
            or device or label.endswith(".") or any(c in forbidden or unicodedata.category(c)[0] == "C" for c in label)):
        raise ValueError("ZIP名にはWindowsで使える名前を指定してください（UTF-16で80単位以内、予約名・末尾のピリオドは不可）。")
    stem = f"MP-{label}"
    return f"Script/{stem}.anm2", f"Source/{stem}.json"


def readme(effect, source):
    lines = [
        "MotionPack　素材パック",
        "",
        f"効果　{effect}",
        f"編集元　{source}",
        "",
        "ZIP全体を展開し、効果の .anm2 を AviUtl ExEdit2 2.1.22 のプレビュー画面に",
        "ドラッグ＆ドロップして再起動します。効果の「モーション」で項目を選びます。",
        "同名の効果が導入済みの場合は、置き換える前に既存ファイルを保管してください。",
        "",
        "変更するときは、編集元の JSON を MotionPack の生成画面で開いてください。",
        "編集元は単独で読み込めます。元のCSSや画像、外部ライブラリは不要です。",
        "",
    ]
    return "\r\n".join(lines).encode("utf-8")


def source_motions(data, name):
    try:
        records = motion_list(decode_input(data, ".json"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name}:{exc.lineno}:{exc.colno}: JSONの書式を確認してください ({exc.msg})") from exc
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{name}: {exc}") from exc
    return validate_motions((f"{name}:motions[{i}]", record) for i, record in enumerate(records))


def write_portable(path, motions, force=False):
    path = Path(path)
    if path.suffix.lower() != ".zip":
        raise ValueError("持ち運び用パックの保存先には .zip を指定してください。")
    effect, source = member_names(path.stem)
    data = BytesIO()
    native_bytes = encode_native(motions)
    compiled = encode_effect(compile_pack(source_motions(native_bytes, source)))
    members = [(effect, compiled), (source, native_bytes), ("README.txt", readme(effect, source))]
    with zipfile.ZipFile(data, "w") as archive:
        for name, payload in members:
            item = zipfile.ZipInfo(name)  # fixed timestamp for reproducible exports
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(item, payload, compress_type=zipfile.ZIP_DEFLATED)
    write_bytes(path, data.getvalue(), force)


def check_member(item, limit, directory=False):
    name = item.filename
    if item.orig_filename != name:
        raise ValueError("ZIP内のファイル名を確認してください。")
    kind = stat.S_IFDIR if directory else stat.S_IFREG
    if stat.S_IFMT(item.external_attr >> 16) not in (0, kind) or (not directory and item.external_attr & 0x10):
        raise ValueError(f"{name}: ファイルの種類が一致しません。")
    if item.flag_bits & 1 or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError(f"{name}: 暗号化していないZIPで、無圧縮またはDeflateを使用してください。")
    if item.file_size > limit:
        raise ValueError(f"{name}: 展開後のサイズ上限は {limit:,} バイトです。")


def read_members(archive):
    infos = archive.infolist()
    parents = {"Script/", "Source/"}
    layout_error = "必要な3ファイルは Script/MP-名前.anm2、Source/MP-名前.json、README.txt です。"
    if not 3 <= len(infos) <= 5:
        raise ValueError(layout_error)
    names = {item.filename for item in infos}
    if len(names) != len(infos):
        raise ValueError("ZIP内の項目名が重複しています。同名の項目は1つにしてください。")
    effects = [name for name in names if name.startswith("Script/MP-") and name.endswith(".anm2")]
    if len(effects) != 1:
        raise ValueError(layout_error)
    label = effects[0][len("Script/MP-"):-len(".anm2")]
    effect, source = member_names(label)
    limits = {effect: 4 * MAX_BYTES, source: MAX_BYTES, "README.txt": 8192}
    if names - parents != set(limits):
        raise ValueError(layout_error)
    for item in infos:
        directory = item.filename in parents
        check_member(item, 0 if directory else limits[item.filename], directory)
    payloads = {}
    for item in infos:
        limit = limits.get(item.filename, 0)
        with archive.open(item) as member:
            data = member.read(limit + 1)
        if len(data) != item.file_size or len(data) > limit:
            raise ValueError(f"{item.filename}: 読み取ったサイズがZIPの記録と一致しません。")
        if item.filename in limits:
            payloads[item.filename] = data
    if payloads["README.txt"] != readme(effect, source):
        raise ValueError("README.txt が生成時の書式と一致しません。")
    return effect, source, payloads[source], payloads[effect]


def check_directory(data):
    """Count the bounded list before ZipFile allocates per-entry metadata (ZIP APPNOTE 4.3)."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65535 - 22))
    invalid = "ZIPのファイル一覧を読み取れません。通常の単一ZIPで保存してください。"
    if end < 0 or end + 22 > len(data):
        raise ValueError(invalid)
    disk, index_disk, here, count, size, start, comment = struct.unpack_from("<4H2IH", data, end + 4)
    if end + 22 + comment != len(data):
        raise ValueError(invalid)
    # Small archives may have ZIP64 footer records even though the files are small.
    if end >= 20 and data[end - 20:end - 16] == b"PK\x06\x07":
        disk64, end64, volumes = struct.unpack_from("<IQI", data, end - 16)
        if (disk64 or volumes != 1 or end64 + 56 != end - 20
                or data[end64:end64 + 4] != b"PK\x06\x06"
                or struct.unpack_from("<Q", data, end64 + 4)[0] != 44):
            raise ValueError(invalid)
        disk, index_disk, here, count, size, start = struct.unpack_from("<II4Q", data, end64 + 16)
        end = end64
    if disk or index_disk or here != count or start + size != end:
        raise ValueError(invalid)
    if not 3 <= count <= 5:
        raise ValueError("必要な3ファイルと、その親フォルダーだけをまとめてください。")
    # Skip variable-length names, comments and extra fields without loading entries.
    pos = start
    for _ in range(count):
        if pos + 46 > end or data[pos:pos + 4] != b"PK\x01\x02":
            raise ValueError(invalid)
        pos += 46 + sum(struct.unpack_from("<3H", data, pos + 28))
    if pos != end:
        raise ValueError(invalid)


def verify_portable(path):
    """Compare the source and script using the current compiler without running package code."""
    data = read_local_bytes(Path(path), 8 * MAX_BYTES)
    if len(data) > 8 * MAX_BYTES:
        raise ValueError("素材パックの検査上限は8 MiBです。")
    check_directory(data)
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            effect, source, native_bytes, compiled = read_members(archive)
    except (zipfile.BadZipFile, EOFError, NotImplementedError, zlib.error) as exc:
        raise ValueError(f"ZIPを読み込めません: {exc}") from exc
    motions = source_motions(native_bytes, source)
    if encode_effect(compile_pack(motions)) != compiled:
        raise ValueError(f"{effect}: 現在の生成器で編集元から再生成した効果と一致しません。")
    return motions
