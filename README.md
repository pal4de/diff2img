# diff-img

2つのテキストファイルを比較し、GitHub風の左右レイアウトで差分をPNG画像として出力するCLIツールです。

## 使い方

```bash
python3 diff2png.py old.txt new.txt -o diff.png
```

標準出力にPNGを書き出す場合:

```bash
python3 diff2png.py old.txt new.txt -o - > diff.png
```

オプション:

- `--width`: 画像幅（px, デフォルト `1800`）
- `--font-size`: フォントサイズ（px, デフォルト `16`）
- `--copy`: macOSクリップボードに画像を直接コピー（`-o` と併用不可）
- `--font`: 描画フォント（パス or フォント名）。日本語が文字化け/豆腐になる場合に指定
- `--full-context`: 変更がない行を省略せず全行表示（デフォルトは省略）

## 変更がない部分の省略（デフォルト）

デフォルトでは変更行の前後2行は表示し、それ以外の変更がない連続行は `... N unchanged lines ...` の1行にまとめて表示します。  
省略せずに全行を表示したい場合は `--full-context` を使います。

```bash
python3 diff2png.py old.txt new.txt --full-context -o diff-full.png
```

## 日本語フォントの指定

```bash
python3 diff2png.py old.txt new.txt --font "/System/Library/Fonts/Hiragino Sans GB.ttc" -o diff.png
```

## インストールしてコマンド化する場合

```bash
pip install -e .
diff-img old.txt new.txt -o diff.png
```

## クリップボードに直接コピー（macOS）

```bash
python3 diff2png.py old.txt new.txt --copy
```

## 出力イメージの仕様

- 左右2カラム（左: old, 右: new）
- 行番号表示
- 行ごとの背景色
  - 追加: 緑
  - 削除: 赤
  - 変更: 黄
  - 変更なし: 白
