#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont


@dataclass
class DiffRow:
    left_no: Optional[int]
    right_no: Optional[int]
    left_text: str
    right_text: str
    left_kind: str
    right_kind: str


COLORS = {
    "bg": "#f6f8fa",
    "text": "#24292f",
    "muted": "#57606a",
    "border": "#d0d7de",
    "context": "#ffffff",
    "add": "#e6ffec",
    "delete": "#ffebe9",
    "change": "#fff8c5",
    "empty": "#f6f8fa",
    "header": "#f6f8fa",
}


def load_font(size: int, font_name: Optional[str] = None) -> ImageFont.ImageFont:
    if font_name:
        try:
            return ImageFont.truetype(font_name, size=size)
        except OSError as exc:
            raise ValueError(f"failed to load font: {font_name}") from exc

    candidates: list[str] = [
        # Prefer fonts that can render Japanese text out of the box.
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/AquaKana.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "Hiragino Sans GB.ttc",
        "AquaKana.ttc",
        "NotoSansCJK-Regular.ttc",
        "DejaVuSansMono.ttf",
        "Menlo.ttc",
        "SFMono-Regular.otf",
        "Courier New.ttf",
    ]
    seen: set[str] = set()
    for name in candidates:
        if name in seen:
            continue
        seen.add(name)
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def is_context_row(row: DiffRow) -> bool:
    return row.left_kind == "context" and row.right_kind == "context"


def collapse_context_rows(rows: list[DiffRow], context_lines: int = 2) -> list[DiffRow]:
    if not rows:
        return rows

    visible = [False] * len(rows)
    changed_indices = [idx for idx, row in enumerate(rows) if not is_context_row(row)]
    for idx in changed_indices:
        start = max(0, idx - context_lines)
        end = min(len(rows), idx + context_lines + 1)
        for i in range(start, end):
            visible[i] = True

    collapsed: list[DiffRow] = []
    i = 0
    while i < len(rows):
        if visible[i]:
            collapsed.append(rows[i])
            i += 1
            continue

        j = i
        while j < len(rows) and not visible[j]:
            j += 1
        count = j - i
        unit = "line" if count == 1 else "lines"
        marker = f"... {count} unchanged {unit} ..."
        collapsed.append(
            DiffRow(
                left_no=None,
                right_no=None,
                left_text=marker,
                right_text=marker,
                left_kind="empty",
                right_kind="empty",
            )
        )
        i = j
    return collapsed


def read_lines(path: Path) -> list[str]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("utf-8", errors="replace")
    return text.splitlines()


def build_rows(old_lines: list[str], new_lines: list[str]) -> list[DiffRow]:
    rows: list[DiffRow] = []
    matcher = SequenceMatcher(a=old_lines, b=new_lines)
    left_no = 1
    right_no = 1

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for i in range(i2 - i1):
                rows.append(
                    DiffRow(
                        left_no=left_no,
                        right_no=right_no,
                        left_text=old_lines[i1 + i],
                        right_text=new_lines[j1 + i],
                        left_kind="context",
                        right_kind="context",
                    )
                )
                left_no += 1
                right_no += 1
        elif tag == "delete":
            for i in range(i1, i2):
                rows.append(
                    DiffRow(
                        left_no=left_no,
                        right_no=None,
                        left_text=old_lines[i],
                        right_text="",
                        left_kind="delete",
                        right_kind="empty",
                    )
                )
                left_no += 1
        elif tag == "insert":
            for j in range(j1, j2):
                rows.append(
                    DiffRow(
                        left_no=None,
                        right_no=right_no,
                        left_text="",
                        right_text=new_lines[j],
                        left_kind="empty",
                        right_kind="add",
                    )
                )
                right_no += 1
        elif tag == "replace":
            left_chunk = old_lines[i1:i2]
            right_chunk = new_lines[j1:j2]
            chunk_len = max(len(left_chunk), len(right_chunk))
            for i in range(chunk_len):
                has_left = i < len(left_chunk)
                has_right = i < len(right_chunk)
                left_kind = "change" if has_left and has_right else ("delete" if has_left else "empty")
                right_kind = "change" if has_left and has_right else ("add" if has_right else "empty")
                rows.append(
                    DiffRow(
                        left_no=left_no if has_left else None,
                        right_no=right_no if has_right else None,
                        left_text=left_chunk[i] if has_left else "",
                        right_text=right_chunk[i] if has_right else "",
                        left_kind=left_kind,
                        right_kind=right_kind,
                    )
                )
                if has_left:
                    left_no += 1
                if has_right:
                    right_no += 1

    return rows


def wrap_line(text: str, max_width_px: int, draw: ImageDraw.ImageDraw, font: ImageFont.ImageFont) -> list[str]:
    expanded = text.expandtabs(4)
    if not expanded:
        return [""]

    parts: list[str] = []
    current = ""
    current_width = 0.0
    for ch in expanded:
        ch_width = draw.textlength(ch, font=font)
        if current and (current_width + ch_width) > max_width_px:
            parts.append(current)
            current = ch
            current_width = ch_width
        else:
            current += ch
            current_width += ch_width
    if current or not parts:
        parts.append(current)
    return parts


def measure_line_height(font: ImageFont.ImageFont) -> int:
    try:
        ascent, descent = font.getmetrics()
        return max(ascent + descent, 1)
    except (AttributeError, OSError):
        return max(font.getbbox("Ag")[3] - font.getbbox("Ag")[1], 1)


def calc_char_width(draw: ImageDraw.ImageDraw, font: ImageFont.ImageFont) -> float:
    return max(draw.textlength("0", font=font), 1.0)


def render_png(
    old_path: Path,
    new_path: Path,
    rows: list[DiffRow],
    width: int,
    font_size: int,
    font_name: Optional[str],
) -> Image.Image:
    if width < 700:
        raise ValueError("--width must be >= 700")

    font = load_font(font_size, font_name=font_name)
    header_font = load_font(font_size + 2, font_name=font_name)
    measure_draw = ImageDraw.Draw(Image.new("RGB", (1, 1), COLORS["bg"]))
    char_width = calc_char_width(measure_draw, font=font)
    line_height = measure_line_height(font)

    margin = 16
    pane_gap = 14
    header_h = 54
    file_header_h = 32
    row_h = line_height + 8

    content_w = width - (margin * 2)
    left_w = (content_w - pane_gap) // 2
    right_w = content_w - pane_gap - left_w
    left_x = margin
    right_x = margin + left_w + pane_gap

    max_line_no = max(
        [len(str(r.left_no)) for r in rows if r.left_no is not None]
        + [len(str(r.right_no)) for r in rows if r.right_no is not None]
        + [1]
    )
    line_no_w = max(int((max_line_no * char_width) + 18), 38)
    text_pad = 8
    left_text_w = left_w - line_no_w - (text_pad * 2)
    right_text_w = right_w - line_no_w - (text_pad * 2)
    if left_text_w < int(char_width * 8) or right_text_w < int(char_width * 8):
        raise ValueError("Width/font-size combination is too small")

    prepared: list[tuple[DiffRow, list[str], list[str], int]] = []
    total_visual_rows = 0
    for row in rows:
        left_parts = wrap_line(row.left_text, left_text_w, draw=measure_draw, font=font)
        right_parts = wrap_line(row.right_text, right_text_w, draw=measure_draw, font=font)
        visual_rows = max(len(left_parts), len(right_parts))
        prepared.append((row, left_parts, right_parts, visual_rows))
        total_visual_rows += visual_rows

    diff_top = margin + header_h
    diff_h = file_header_h + (total_visual_rows * row_h)
    height = diff_top + diff_h + margin

    image = Image.new("RGB", (width, height), COLORS["bg"])
    draw = ImageDraw.Draw(image)

    title = f"Diff: {old_path.name} -> {new_path.name}"
    adds = sum(1 for r in rows if r.right_kind == "add")
    dels = sum(1 for r in rows if r.left_kind == "delete")
    changes = sum(1 for r in rows if r.left_kind == "change" or r.right_kind == "change")
    stats = f"+{adds}  -{dels}  ~{changes}"
    draw.text((margin, margin + 8), title, fill=COLORS["text"], font=header_font)
    draw.text((margin, margin + 29), stats, fill=COLORS["muted"], font=font)

    panel_x2 = width - margin
    panel_y2 = diff_top + diff_h
    draw.rectangle((margin, diff_top, panel_x2, panel_y2), fill=COLORS["context"], outline=COLORS["border"])
    draw.rectangle((left_x + left_w, diff_top, right_x, panel_y2), fill=COLORS["bg"])
    draw.line((left_x + left_w + (pane_gap // 2), diff_top, left_x + left_w + (pane_gap // 2), panel_y2), fill=COLORS["border"])

    draw.rectangle((left_x, diff_top, left_x + left_w, diff_top + file_header_h), fill=COLORS["header"], outline=COLORS["border"])
    draw.rectangle((right_x, diff_top, right_x + right_w, diff_top + file_header_h), fill=COLORS["header"], outline=COLORS["border"])
    draw.text((left_x + 8, diff_top + 8), str(old_path), fill=COLORS["muted"], font=font)
    draw.text((right_x + 8, diff_top + 8), str(new_path), fill=COLORS["muted"], font=font)

    y = diff_top + file_header_h
    for row, left_parts, right_parts, visual_rows in prepared:
        for idx in range(visual_rows):
            line_y = y + (idx * row_h)

            draw.rectangle((left_x, line_y, left_x + left_w, line_y + row_h), fill=COLORS[row.left_kind])
            draw.rectangle((right_x, line_y, right_x + right_w, line_y + row_h), fill=COLORS[row.right_kind])
            draw.line((left_x, line_y, left_x + left_w, line_y), fill=COLORS["border"])
            draw.line((right_x, line_y, right_x + right_w, line_y), fill=COLORS["border"])
            draw.line((left_x + line_no_w, line_y, left_x + line_no_w, line_y + row_h), fill=COLORS["border"])
            draw.line((right_x + line_no_w, line_y, right_x + line_no_w, line_y + row_h), fill=COLORS["border"])

            baseline = line_y + ((row_h - line_height) // 2) - 1
            if idx == 0 and row.left_no is not None:
                left_no = str(row.left_no)
                left_no_x = left_x + line_no_w - 6 - draw.textlength(left_no, font=font)
                draw.text((left_no_x, baseline), left_no, fill=COLORS["muted"], font=font)
            if idx == 0 and row.right_no is not None:
                right_no = str(row.right_no)
                right_no_x = right_x + line_no_w - 6 - draw.textlength(right_no, font=font)
                draw.text((right_no_x, baseline), right_no, fill=COLORS["muted"], font=font)

            left_text = left_parts[idx] if idx < len(left_parts) else ""
            right_text = right_parts[idx] if idx < len(right_parts) else ""
            draw.text((left_x + line_no_w + text_pad, baseline), left_text, fill=COLORS["text"], font=font)
            draw.text((right_x + line_no_w + text_pad, baseline), right_text, fill=COLORS["text"], font=font)

        y += visual_rows * row_h

    return image


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render a side-by-side GitHub-like diff image (PNG) for two text files."
    )
    parser.add_argument("old_file", type=Path, help="Original file path")
    parser.add_argument("new_file", type=Path, help="Modified file path")
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output PNG path ('-' to write PNG to stdout)",
    )
    parser.add_argument(
        "--copy",
        action="store_true",
        help="Copy image to macOS clipboard (mutually exclusive with -o/--output)",
    )
    parser.add_argument(
        "--font",
        default=None,
        help="Font path/name for rendering text (use this when Japanese is garbled)",
    )
    parser.add_argument(
        "--full-context",
        action="store_true",
        help="Show all unchanged lines (default: show only 2 context lines around changes)",
    )
    parser.add_argument("--width", type=int, default=1800, help="Image width in pixels (default: 1800)")
    parser.add_argument("--font-size", type=int, default=16, help="Font size in pixels (default: 16)")
    args = parser.parse_args()
    if args.copy and args.output is not None:
        parser.error("--copy cannot be used with -o/--output")
    return args


def copy_image_to_clipboard(image: Image.Image) -> None:
    if sys.platform != "darwin":
        raise RuntimeError("--copy is only supported on macOS")

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        image.save(tmp_path, format="PNG")
        script = (
            "tell current application\n"
            f'  set the clipboard to (read (POSIX file "{tmp_path}") as «class PNGf»)\n'
            "end tell"
        )
        proc = subprocess.run(
            ["osascript", "-e", script],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip() or "unknown osascript error"
            raise RuntimeError(f"failed to copy image to clipboard: {err}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    args = parse_args()
    if not args.old_file.exists():
        raise FileNotFoundError(f"File not found: {args.old_file}")
    if not args.new_file.exists():
        raise FileNotFoundError(f"File not found: {args.new_file}")

    old_lines = read_lines(args.old_file)
    new_lines = read_lines(args.new_file)
    rows = build_rows(old_lines, new_lines)
    if not args.full_context:
        rows = collapse_context_rows(rows)
    try:
        image = render_png(
            old_path=args.old_file,
            new_path=args.new_file,
            rows=rows,
            width=args.width,
            font_size=args.font_size,
            font_name=args.font,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.copy:
        copy_image_to_clipboard(image)
        print("Copied image to clipboard")
    elif args.output == "-":
        image.save(sys.stdout.buffer, format="PNG")
    else:
        out_path = Path(args.output) if args.output is not None else Path("diff.png")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(out_path, format="PNG")
        print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
