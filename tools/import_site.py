"""List or import authorized motion assets from a public HTTPS source."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from motionpack import compile_pack, write_native, write_output
from site_import import discover, load_selected


def main(argv=None):
    parser = argparse.ArgumentParser(description="利用許諾を確認した HTTPS 配布元からモーションを選んで取得します")
    parser.add_argument("url", help="公開の素材索引、数値JSON、WebキーフレームJSON、CSSのURL")
    parser.add_argument("--authorized", action="store_true", required=True,
                        help="この配布元と取得する素材の利用・変換許諾を確認済み")
    parser.add_argument("--only", action="append", metavar="ID", help="取得する候補ID。複数回指定可")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true", help="候補のIDと名前を表示")
    action.add_argument("-o", "--output", type=Path, metavar="FILE", help="選んだ効果を .anm2 に保存")
    action.add_argument("--to-json", type=Path, metavar="FILE", help="選んだ素材を編集用JSONに保存")
    parser.add_argument("--css-duration-ms", type=float, default=1000, help="CSSの尺をミリ秒で指定")
    args = parser.parse_args(argv)
    if args.list and args.only:
        parser.error("--list には取得するIDを指定しません")
    if not args.list and not args.only:
        parser.error("保存する候補のIDを --only で指定してください")
    try:
        catalog = discover(args.url, authorized=args.authorized, css_duration_ms=args.css_duration_ms)
        if args.list:
            for item in catalog.entries:
                print(f"{item.id}\t{item.name}")
            return
        motions = load_selected(catalog, args.only)
        if args.to_json:
            write_native(args.to_json, motions, force=False)
        else:
            write_output(args.output, compile_pack(motions), force=False)
        print(f"{len(motions)} 件を保存しました　{args.to_json or args.output}")
    except (ValueError, OSError, RecursionError) as exc:
        parser.exit(2, f"エラー: {exc}\n")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    main()
