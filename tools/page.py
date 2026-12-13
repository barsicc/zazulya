#!/usr/bin/env python3
"""Извлекает изображение конкретной физической страницы PDF или позиции HTML."""

import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from sources import ROOT, SOURCES, atomic_write, html_pages


def main():
    parser = argparse.ArgumentParser(description=__doc__, usage="tools/page.sh ID ПОЗИЦИЯ [--dpi DPI] | tools/page.sh ПОЗИЦИЯ [DPI]")
    parser.add_argument("position", nargs="+", help="например LEC 119, BOR-77 64, BOR-5395 p35")
    parser.add_argument("--dpi", type=int, help="разрешение рендера PDF")
    args = parser.parse_args()
    words = args.position
    dpi = args.dpi
    if words[0].isdigit() and len(words) <= 2:
        if len(words) == 2:
            if dpi is not None or not words[1].isascii() or not words[1].isdecimal():
                parser.error("укажите DPI один раз положительным целым числом")
            dpi = int(words[1])
        words = ["LEC", words[0]]
    source = SOURCES.get(words[0].upper())
    if source and len(words) > 2:
        parser.error("открывайте по одной позиции за вызов; разрешение PDF задаётся через --dpi")
    if source is None or len(words) != 2:
        parser.error(f"укажите ID ({', '.join(SOURCES)}) и номер позиции")
    pattern = r"[pPрР]?(\d+)" if source.viewer else r"(\d+)"
    match = re.fullmatch(pattern, words[1])
    if not match or not 1 <= int(match[1]) <= source.total:
        parser.error(f"{source.id}: нужна позиция {source.kind} от 1 до {source.total}")
    number = int(match[1])
    if source.viewer and dpi is not None:
        parser.error("DPI применяется только к PDF")
    dpi = 110 if dpi is None else dpi
    if dpi <= 0:
        parser.error("DPI должно быть положительным целым числом")
    if gap := source.gap(number):
        print(gap, file=sys.stderr)
        return 2

    output = ROOT / "build" / "pages-original" / source.id
    try:
        if source.viewer:
            pages = html_pages(source, number)
            if number not in pages:
                raise ValueError(f"нет сохранённого изображения; покрытие — {source.coverage.relative_to(ROOT)}")
            filename, page = pages[number]
            target = output / f"p{number:03d}.png"
            atomic_write(target, page.png)
        else:
            filename = source.files[0]
            target = output / f"p{number:03d}-{dpi}dpi.jpg"
            output.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=output) as temporary:
                prefix = Path(temporary) / "page"
                subprocess.run([
                    "pdftoppm", "-r", str(dpi), "-jpeg", "-f", str(number), "-l", str(number),
                    "-singlefile", str(ROOT / filename), str(prefix),
                ], check=True)
                prefix.with_suffix(".jpg").replace(target)
    except FileNotFoundError as error:
        print(f"{source.position(number)} — {error}. Для PDF нужен Poppler (pdftoppm).", file=sys.stderr)
        return 1
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"{source.position(number)} — {error}", file=sys.stderr)
        return 1
    print(f"{source.position(number)} · {filename}", file=sys.stderr)
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
