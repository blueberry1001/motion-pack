# MotionPack

[モーションリファレンス](https://motion-reference.takayustudio.jp/) のURLから、AviUtl2に読み込める `.anm2` を作るツールです。

## 使い方

1. Tcl/Tk付きの Python 3.9 以降を入れ、`MotionPack-GUI.cmd` を開きます。
2. 「URLから追加…」にトップURLか、サイトの「リンクをコピー」で取得した個別URLを貼ります。許諾を確認した上で「候補を取得」を押します。
3. 動きを選び、「選択分を追加」を押します。プレビューで動きを確認し、「.anm2 を保存…」で書き出します。

対応しているのは中心軸の回転 `simple-turn` と `tilt-reaction` です。マスク・複数要素・中心以外の支点を使う動きにはまだ対応していません。

Windowsでは候補2件の取得と、`simple-turn` の書き出しを確認しました。AviUtl2での描画は未確認です。CLIでの確認手順と開発の続きは [HANDOFF.md](HANDOFF.md) にあります。

## 素材とライセンス

モーションの配布元は[モーションリファレンス](https://motion-reference.takayustudio.jp/)です。このリポジトリに配布元のデータや変換済みの効果は含めていません。利用時は[配布元の利用規約](https://takayustudio.jp/reference-network/terms.html)と権利者の許諾を確認してください。このリポジトリのコードを再配布するためのライセンスは未設定です。
