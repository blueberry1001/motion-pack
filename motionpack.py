"""Compile local numeric keyframes into one AviUtl ExEdit2 animation effect."""
import argparse
from copy import deepcopy
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unicodedata
import zlib

from easing import compile_easing

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 1024 * 1024
CHANNELS = {"x": (-100000, 100000), "y": (-100000, 100000),
            "rotation": (-36000, 36000), "scale": (0, 100),
            "scaleX": (0, 100), "scaleY": (0, 100), "opacity": (0, 1)}


@dataclass(frozen=True)
class Motion:
    id: str
    name: str
    key: int
    duration_ms: float
    tracks: dict
    native: dict = field(default_factory=dict, repr=False, compare=False)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def object_keys(value, keys, path):
    require(isinstance(value, dict) and set(value) == set(keys),
            f"{path}: 必要な項目は {', '.join(keys)} です")


def number(value, bounds, path):
    low, high = bounds
    require(type(value) in (int, float) and low <= value <= high and math.isfinite(value),
            f"{path}: {low} から {high} の有限数を指定してください")
    return value


def parse_track(points, channel, path):
    require(isinstance(points, list) and 2 <= len(points) <= 256,
            f"{path}: 2〜256個のキーが必要です")
    result = []
    for i, point in enumerate(points):
        here = f"{path}[{i}]"
        require(isinstance(point, list) and len(point) in (2, 3),
                f"{here}: [時刻, 値] または [時刻, 値, イージング] が必要です")
        t = number(point[0], (0, 1), here)
        require(not result or t > result[-1][0], f"{here}: 時刻は昇順で重複不可です")
        v = number(point[1], CHANNELS[channel], here)
        curve = compile_easing(point[2], here) if len(point) == 3 else 0
        result.append((t, v, curve))
    require(result[0][0] == 0 and result[-1][0] == 1,
            f"{path}: 始点0と終点1が必要です")
    return result


def lua_literal(value):
    if isinstance(value, (tuple, list)):
        return "{" + ",".join(lua_literal(item) for item in value) + "}"
    return repr(value)


def motion_list(data):
    if isinstance(data, dict) and "format" in data:
        from webframes import convert
        data = convert(data)
    object_keys(data, ("version", "motions"), "root")
    require(type(data["version"]) is int and data["version"] == 1, "version: 1 を指定してください")
    motions = data["motions"]
    require(isinstance(motions, list) and 1 <= len(motions) <= 64,
            "motions: 1〜64件が必要です")
    return motions


def _motion_fields(path, data, ids, names, report):
    object_keys(data, ("id", "name", "durationMs", "tracks"), path)
    slug, name = data["id"], data["name"]
    require(isinstance(slug, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", slug),
            f"{path}.id: 英字で始まる40字以内の半角英数字、_、- が必要です")
    key = zlib.crc32(slug.encode("ascii")) & 0x7fffff
    if key in ids:
        report(f"{path}.id ({slug}): {ids[key]} とIDまたは選択値が重複しています")
    else:
        ids[key] = f"{path}.id ({slug})"
    require(isinstance(name, str) and 1 <= len(name) <= 40 and name.strip() == name
            and all(unicodedata.category(c)[0] in "LN" or c in " -_.()" for c in name),
            f"{path}.name: 1〜40文字の表示名を指定してください（文字、数字、空白、-_.()）")
    if name in names:
        report(f"{path}.name ({name}): {names[name]} と表示名が重複しています")
    else:
        names[name] = f"{path}.name"
    duration = number(data["durationMs"], (1, 3600000), f"{path}.durationMs")
    raw_tracks = data["tracks"]
    require(isinstance(raw_tracks, dict) and raw_tracks and raw_tracks.keys() <= CHANNELS.keys(),
            f"{path}.tracks: 使用可能なトラックは {', '.join(CHANNELS)} です")
    require("scale" not in raw_tracks or not ({"scaleX", "scaleY"} & raw_tracks.keys()),
            f"{path}.tracks: scale と scaleX/scaleY はどちらか一方の形式で指定してください")
    tracks = {}
    for channel in CHANNELS:
        if channel in raw_tracks:
            tracks[channel] = parse_track(raw_tracks[channel], channel, f"{path}.tracks.{channel}")
    return slug, name, key, duration, tracks


def validate_motions(entries, *, problems=None):
    """Validate in input order. With a collector, continue at the next independent record."""
    motions = []
    ids, names = {}, {}
    total_keys = total_stops = count = 0

    def report(message):
        if problems is None:
            raise ValueError(message)
        problems.append(message)

    for path, data in entries:
        count += 1
        if count == 65:
            report(f"{path}: 1パックの上限は64件です")
        try:
            slug, name, key, duration, tracks = _motion_fields(path, data, ids, names, report)
        except ValueError as exc:
            if problems is None:
                raise
            report(str(exc))
            continue
        keys = sum(len(points) for points in tracks.values())
        stops = sum(len(curve[0]) for points in tracks.values() for _, _, curve in points
                    if isinstance(curve, tuple) and len(curve) == 2)
        if total_stops <= 16384 < total_stops + stops:
            report(f"{path}: パック全体の linear() 制御点の上限は16384です")
        if total_keys <= 4096 < total_keys + keys:
            report(f"{path}: パック全体のキー数の上限は4096です")
        total_keys += keys
        total_stops += stops
        if count <= 64 and total_keys <= 4096 and total_stops <= 16384:
            motions.append(Motion(slug, name, key, duration, tracks, deepcopy(data)))
    if not count and not problems:
        report("1件以上のモーションが必要です")
    return motions


def compile_pack(motions):
    # The original Python entry point also accepts native JSON motion objects.
    if not motions or not isinstance(motions[0], Motion):
        motions = validate_motions((f"motions[{i}]", data) for i, data in enumerate(motions))
    options, branches = [], []
    for i, motion in enumerate(motions):
        fields = [f"        {channel} = {lua_literal(points)},"
                  for channel, points in motion.tracks.items()]
        options.append(f"{motion.name}={motion.key}")
        prefix = "if" if i == 0 else "elseif"
        branches.extend([f"{prefix} preset == {motion.key} then", f"    duration = {motion.duration_ms!r}",
                         "    tracks = {", *fields, "    }"])
    # An old project may refer to a removed ID. Leave the object as it is.
    branches.extend(["else", "    return", "end"])
    default = options[0].rsplit("=", 1)[1]
    selector = f"--select@preset:モーション={default}," + ",".join(options)
    template = (ROOT / "effect.lua.in").read_text(encoding="utf-8")
    return template.replace("{{SELECT}}", selector).replace("{{MOTIONS}}", "\n".join(branches))


def unique_members(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"JSON項目 {key!r} が重複しています")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"JSON: {value} は有限数ではありません")


def read_local_bytes(path, limit):
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("通常のファイルを選択してください。")

    def open_local(name, flags):
        return os.open(name, flags | getattr(os, "O_NONBLOCK", 0))

    with open(path, "rb", opener=open_local) as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("通常のファイルを選択してください。")
        return stream.read(limit + 1)


def read_input(path, css_duration_ms):
    return decode_input(read_local_bytes(path, MAX_BYTES), path.suffix.lower(), css_duration_ms)


def decode_input(data, suffix, css_duration_ms=1000):
    require(len(data) <= MAX_BYTES, "入力サイズの上限は1 MiBです")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"UTF-8で保存してください（バイト位置 {exc.start}）") from exc
    if suffix == ".css":
        from cssframes import convert_css
        return convert_css(text, css_duration_ms)
    return json.loads(text, object_pairs_hook=unique_members,
                      parse_constant=reject_constant)


def _read_records(path, css_duration_ms):
    try:
        if path.suffix.lower() == ".zip":
            from portable import verify_portable
            # Reuse the same verification as --verify before merging or selecting.
            return [motion.native for motion in verify_portable(path)]
        return motion_list(read_input(path, css_duration_ms))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}:{exc.lineno}:{exc.colno}: JSONの書式を確認してください ({exc.msg})") from exc
    except (RecursionError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from exc


def load_pack(paths, css_duration_ms=1000, *, problems=None):
    require(1 <= len(paths) <= 64, "1〜64個の入力ファイルを指定してください")
    number(css_duration_ms, (1, 3600000), "CSS durationMs")
    if isinstance(css_duration_ms, float) and css_duration_ms.is_integer():
        css_duration_ms = int(css_duration_ms)

    def entries():
        for path in paths:
            try:
                items = _read_records(path, css_duration_ms)
            except (ValueError, OSError) as exc:
                if problems is None:
                    raise
                problems.append(str(exc))
                continue
            for i, item in enumerate(items):
                yield f"{path}:motions[{i}]", item

    return validate_motions(entries(), problems=problems)


def select_motions(motions, ids):
    if ids is None:
        return motions
    require(ids, "1件以上のモーションを選択してください")
    wanted = set(ids)
    require(len(wanted) == len(ids), "選択したIDが重複しています")
    missing = wanted - {motion.id for motion in motions}
    require(not missing, f"入力に見つからないID: {', '.join(sorted(missing))}")
    return [motion for motion in motions if motion.id in wanted]


def encode_effect(content):
    return content.replace("\n", "\r\n").encode("utf-8")


def write_output(path, content, force):
    require(path.suffix.lower() == ".anm2" and not path.name.startswith("@"),
            "出力には @ で始まらない .anm2 ファイル名を指定してください")
    write_bytes(path, encode_effect(content), force)


def write_native(path, motions, force=False):
    require(path.suffix.lower() == ".json", "編集データの出力先には .json を指定してください")
    write_bytes(path, encode_native(motions), force)


def encode_native(motions):
    # Validate source-form data as well as the displayed tracks. This preserves
    # authored timing functions, including exact values at discontinuities.
    data = [m.native for m in motions]
    validate_motions((f"motions[{i}]", m) for i, m in enumerate(data))
    pack = {"version": 1, "motions": data}
    encoded = (json.dumps(pack, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if len(encoded) > MAX_BYTES:
        encoded = (json.dumps(pack, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
    require(len(encoded) <= MAX_BYTES, "再読込できるJSONは1 MiBまでです。保存対象を分けてください")
    return encoded


def write_bytes(path, encoded, force):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(encoded)
        if force:
            os.replace(tmp, path)
        elif os.name == "nt":
            os.rename(tmp, path)  # Windows rejects an existing destination.
        else:
            os.link(tmp, path)  # Atomic publish without replacing another writer.
    except FileExistsError:
        raise ValueError(f"{path}: 出力が既に存在します。更新する場合は --force を指定してください") from None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="JSONのモーション集をAviUtl2用の1ファイルに変換")
    parser.add_argument("inputs", type=Path, nargs="+", help="数値JSON、WebキーフレームJSON、CSS、持ち運びZIP")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("-o", "--output", type=Path, help="出力する .anm2")
    action.add_argument("--to-json", type=Path, metavar="FILE", help="選んだ動きを編集用の数値JSONに保存")
    action.add_argument("--check", action="store_true", help="入力を検証して一覧を表示")
    action.add_argument("--diagnose", action="store_true", help="複数素材をまとめて検査し、問題のある位置を表示")
    parser.add_argument("--only", metavar="ID", action="append",
                        help="取り込むモーションID（複数回指定可、表示順は入力の順）")
    parser.add_argument("--css-duration-ms", type=float, default=1000, help="CSSの1周期をミリ秒で指定（既定1000）")
    parser.add_argument("--force", action="store_true", help="既存の出力を置き換える")
    args = parser.parse_args()
    try:
        if (args.check or args.diagnose) and args.force:
            parser.error("--force は -o または --to-json と組み合わせてください")
        destination = args.output or args.to_json
        if destination:
            require(all(p.resolve() != destination.resolve() for p in args.inputs), "入力と出力には別のパスを指定してください")
        problems = [] if args.diagnose else None
        materials = load_pack(args.inputs, args.css_duration_ms, problems=problems)
        if problems:
            parser.exit(2, f"素材の問題 {len(problems)} 件\n" + "\n".join(problems) + "\n")
        motions = select_motions(materials, args.only)
        if args.check or args.diagnose:
            print(f"{len(motions)} 件のモーション")
            for m in motions:
                print(f"{m.id}  {m.name}  {m.duration_ms:g} ms  {', '.join(m.tracks)}")
            return
        if args.to_json:
            write_native(destination, motions, args.force)
        else:
            write_output(destination, compile_pack(motions), args.force)
    except (ValueError, OSError, RecursionError) as exc:
        parser.exit(2, f"エラー: {exc}\n")
    print(f"生成しました: {destination}")


if __name__ == "__main__":
    # A redirected Windows stream can use a legacy code page. Listing or
    # reporting a valid UTF-8 path must not change the conversion result.
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.stderr.reconfigure(errors="backslashreplace")
    main()
