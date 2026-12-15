# MotionPack Search 0.1.0 試用版

AviUtl ExEdit2 2.1.22 向けの Windows x64 用検索ウィンドウです。検索と簡易プレビューはオフラインで動作します。

[試用版 ZIP](https://blueberry1001.github.io/motion-pack/MotionPack-Search-0.1.0.au2pkg.zip) · [SHA-256](https://blueberry1001.github.io/motion-pack/MotionPack-Search-0.1.0.au2pkg.zip.sha256) · [Web で試す](https://blueberry1001.github.io/motion-pack/)

## 導入と使い方

1. ZIP を解凍せず、AviUtl2 のプレビュー画面にドロップします。パッケージには未署名の `MotionPack.aux2` と全 782 件を含む `@MotionPack.anm2` が入っています。同じ統合版を重複して入れないでください。
2. 再起動後にウィンドウメニューから「MotionPack」を開きます。まずは新規プロジェクトにテキストか画像を 1 件置いて選びます。
3. モーションの名前、ファイル名、カテゴリ、調整項目、参照 URL で絞り込みます。ひらがな・カタカナや空白で区切った複数語でも検索できます。
4. カードにカーソルを合わせて確認し、クリックして選択します。カードを選んだ後は矢印キーでも移動できます。「追加」を押すと素材に効果を追加します。

サムネイルは各モーションの初期設定での簡易表示です。現在の素材は読み取りません。編集を依頼するのは「追加」を押したときだけです。効果の登録名が見つからない場合、レイヤーがロックされている場合、選択中の素材が 1 件でない場合は追加しません。

公式 SDK のインターフェイスを使ったテスト用ホストで、登録・検索・プレビュー・スクロール・追加・追加できない条件・終了を確認しました。AviUtl2 本体でのインストール、登録名の一致、描画は未確認です。

## ビルド

Visual Studio 2022 の C++ デスクトップ開発環境、Windows SDK、Python 3.10 以降、Node.js、Microsoft Edge が必要です。

[公式サイト](https://spring-fragrance.mints.ne.jp/aviutl/) の AviUtl ExEdit2 Plugin SDK（2026-12-12 版）を `work/aviutl2_sdk.zip` に置いてください。`prepare.py` が SHA-256 を照合します。リポジトリのルートから次を実行します。

```powershell
npm install --no-save --package-lock=false playwright-core
node plugin/sprites.mjs
.\plugin\build.cmd
python -X utf8 plugin/package.py
```

`sprites.mjs` は `docs/preview` の数値と共通の描画コードから 20 コマずつ生成します。`build.cmd` は x64 プラグインとテスト用ホストをビルドし、テストを実行します。成功したら、最後のコマンドで `docs/scripts.bin` から統合版を組み立て、プラグイン・SDK ライセンスとともに `docs` に ZIP とチェックサムを出力します。
