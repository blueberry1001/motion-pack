# MotionPack を Windows で引き継ぐ

モーションリファレンスのトップURLから中心軸の回転2件（simple-turn、tilt-reaction）を選べます。サイトの「リンクをコピー」で取得した個別URLも使えます。AviUtl2では適用先のテキストや図形が回転します。マスク、複数要素、別の支点を使う動きは未対応です。

## ローカル Web 版（2026-12-12）

この PC では MotionPack-Web.cmd をダブルクリックします。Node.js と Python が必要です。初回は依存関係がなければ npm ci を実行します。ビルド後に 127.0.0.1 のみで起動し、既定のブラウザーを開きます。終了はコンソールで Ctrl+C。取り込んだ内容は再読み込みで消えます。

「ファイル・URL」から許諾を確認して候補を取得し、対象にチェックして追加します。再生位置にミリ秒を入力できます。保存対象は現在のプレビュー 1 件です。同じ ID の再取り込みは一覧の該当項目を置き換えます。キー編集、複数件の一括出力、JSON・ZIP 保存には従来版を使います。

Web 版で指定サイトの候補 2 件を取得し、simple-turn の 935 ms で 90.0° を確認しました。数値表記を保持する修正後にダウンロードした .anm2 は CLI 出力と SHA-256 が一致しました。AviUtl2 は付属文書が 2.1.21a の一時コピーで、修正前の効果の信頼確認画面まで到達しました。実際の文字への適用・描画と 2.1.22 での動作は未確認です。

## 従来版の動作確認

PCで MotionPack のプロジェクトフォルダーを開きます。Python 3.9以降（Tcl/Tk付き）があれば、MotionPack-GUI.cmd をダブルクリックして始められます。コマンドで候補と出力を確認するには、同じフォルダーでPowerShellを開いてください。

```powershell
py -3 --version
py -3 tools/import_site.py "https://motion-reference.takayustudio.jp/" --authorized --list
py -3 tools/import_site.py "https://motion-reference.takayustudio.jp/#motion=simple-turn" --authorized --only simple-turn -o "$env:TEMP\MotionPack-first-turn.anm2"
.\MotionPack-GUI.cmd
```

出力先には新しいファイル名を使ってください。GUIでは「URLから追加…」にトップURLを貼り、許諾の確認欄をオンにして「候補を取得」を押します。simple-turn を選んで「選択分を追加」し、プレビューの42.5%（935 ms）で90度を確認します。「.anm2 を保存…」で効果を保存できます。AviUtl ExEdit2 2.1.22 にファイルをドロップして再起動し、文字に効果を追加して動きを確認してください。

## 確認済みの範囲

Linuxの開発環境で全162テストが通過。実サイトの試験は simple-turn の1件です。CloudのHTTPS経路で取得したデータをGUIとCLIに渡し、上記の角度と両者の出力一致を確認しました。本番の取得処理は公開IPへ直接TLS接続します。Cloudからこの接続は成立せず、Windows 11 の Python 3.13／Tk 8.6 で、同梱の7テストに合格しました。Windowsの通常設定から候補2件を取得し、simple-turn を .anm2 に書き出せることを確認しました。AviUtl2上の描画は未確認です。配布元の描画定義が変わると変換を停止します。変更時は数値と再生規則を再確認してください。

履歴なしの引き継ぎ用ソースでは、次のコマンドで自作データのテストを実行できます。

```powershell
py -3 -m unittest discover -s tests
```

## 公開前に

収録ファイルの一覧は tools/handoff-files.txt にあります。examples/site はGUIの試験用に作った配布ページです。TkとLua 5.1がある環境では、候補の取得からプレビュー、保存、再読み込みまでを自動で試せます。

公開用のライセンスは未決定です。変更をコミットする前に、git status --short で追加対象を確認してください。実サイトの生データやそこから生成した効果はローカルの試験用です。これらをコミットせず、公開時にはライセンスとクレジット表記を決めてください。権利者に次に確認したいのは、ID・尺・支点・区間ごとの補間をバージョン付きで取得できる公式形式の有無です。[配布元](https://motion-reference.takayustudio.jp/) ／ [共通利用規約](https://takayustudio.jp/reference-network/terms.html)

## 次の Codex チャットに貼る文

> HANDOFF.md を読み、Windowsで MotionPack-GUI.cmd を開き、指定サイトのURLから simple-turn を生成してください。AviUtl2 2.1.22で文字に適用し、プレビューと照合してください。CLIでの取得と保存は確認済みです。実行できた段階と未確認点を記録し、再現した問題だけ修正してください。サイト素材や生成物はコミットせず、新機能の追加やリリースより先に実機の確認結果を記録してください。
