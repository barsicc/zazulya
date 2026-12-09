#!/usr/bin/env python3
"""Проверяет SingleFile-сохранения ЭНГБ и извлекает выбранные страницы без сети.

PNG сохраняются побайтно. Текстовый слой служит для поиска.
"""

import argparse
import base64
from collections import Counter
from dataclasses import dataclass, field
import hashlib
from html.parser import HTMLParser
from io import BytesIO
from itertools import groupby
from pathlib import Path
import re

try:
    from PIL import Image
except ImportError:
    raise SystemExit('Для проверки PNG нужен Pillow (python -m pip install Pillow).') from None


CANVAS_PNG = re.compile(r'url\(\s*["\']?data:image/png;base64,([^"\')]+)')
DOCUMENT_ID = re.compile(r'/catalog/read/(\d+)\?[^\s]*?\bdocumentId=(\d+)\b')


@dataclass
class Page:
    png: bytes | None = None
    pixel_hash: bytes | None = None
    size: tuple[int, int] | None = None
    uniform: bool = False
    text_parts: list[str] = field(default_factory=list)
    problem: str | None = None

    @property
    def text(self):
        return ''.join(self.text_parts).strip()

    def read_canvas(self, attrs):
        if self.png is not None or self.problem is not None:
            self.problem = 'несколько canvas в странице'
            return
        encoded = CANVAS_PNG.search(attrs.get('style') or '')
        if encoded is None:
            self.problem = 'canvas без встроенного PNG'
            return
        try:
            self.png = base64.b64decode(''.join(encoded[1].split()), validate=True)
            with Image.open(BytesIO(self.png)) as image:
                if image.format != 'PNG':
                    raise ValueError(f'обнаружен формат {image.format} вместо PNG')
                image.verify()
            with Image.open(BytesIO(self.png)) as image:
                expected_size = (int(attrs['width']), int(attrs['height']))
                if image.size != expected_size:
                    raise ValueError(f'размер {image.size} расходится с canvas {expected_size}')
                self.size = image.size
                pixels = image.convert('RGBA')
                self.pixel_hash = hashlib.sha256(pixels.tobytes()).digest()
                self.uniform = all(low == high for low, high in pixels.getextrema())
        except (OSError, KeyError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            self.problem = str(error)


class SavedViewer(HTMLParser):
    """Связывает canvas и текст со страницей по структуре сохранённого DOM."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.document = None
        self.total_parts = []
        self.in_total = False
        self.pages = {}
        self.page = None
        self.div_depth = 0
        self.text_depth = None

    def handle_comment(self, data):
        if 'Page saved with SingleFile' in data:
            identity = DOCUMENT_ID.search(data)
            if identity:
                self.document = identity.groups()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if attrs.get('id') == 'numPages':
            self.in_total = True
        if tag == 'div':
            classes = (attrs.get('class') or '').split()
            if 'page' in classes and 'data-page-number' in attrs:
                number = int(attrs['data-page-number'])
                if number in self.pages:
                    raise ValueError(f'повторный блок страницы {number}')
                self.page = Page()
                self.pages[number] = self.page
                self.div_depth = 0
                self.text_depth = None
            if self.page is not None:
                self.div_depth += 1
                if 'textLayer' in classes:
                    self.text_depth = self.div_depth
        if self.page is None:
            return
        if tag == 'canvas':
            self.page.read_canvas(attrs)
        if tag == 'br' and self.text_depth is not None:
            self.page.text_parts.append('\n')

    def handle_endtag(self, tag):
        if tag == 'span':
            self.in_total = False
        if tag == 'div' and self.page is not None:
            if self.div_depth == self.text_depth:
                self.text_depth = None
            self.div_depth -= 1
            if self.div_depth == 0:
                self.page = None

    def handle_data(self, data):
        if self.in_total:
            self.total_parts.append(data)
        if self.page is not None and self.text_depth is not None:
            self.page.text_parts.append(data)

    @property
    def total(self):
        label = ''.join(self.total_parts).strip()
        match = re.fullmatch(r'из\s+(\d+)', label)
        if not match:
            raise ValueError(f'не удалось прочитать число страниц из numPages ({label!r})')
        return int(match[1])


def format_ranges(numbers):
    ranges = []
    for _, indices in groupby(enumerate(sorted(numbers)), lambda pair: pair[1] - pair[0]):
        values = [number for _, number in indices]
        if len(values) == 1:
            ranges.append(str(values[0]))
        else:
            ranges.append(f'{values[0]}–{values[-1]}')
    return ', '.join(ranges) or 'нет'


def read_saved_viewer(path):
    viewer = SavedViewer()
    try:
        viewer.feed(path.read_text(encoding='utf-8'))
        viewer.close()
        if not viewer.document or not viewer.pages:
            raise ValueError('нет идентификатора ЭНГБ или блоков страниц')
        if not viewer.pages.keys() <= set(range(1, viewer.total + 1)):
            raise ValueError('номер блока выходит за объявленный диапазон')
    except (OSError, ValueError) as error:
        raise ValueError(f'{path}: {error}') from error
    return viewer


def read_ranges(value, total):
    result = set()
    for item in value.split(','):
        match = re.fullmatch(r'\s*(\d+)(?:\s*[-–]\s*(\d+))?\s*', item)
        if not match:
            raise ValueError(f'неверный диапазон {item!r}')
        start = int(match[1])
        end = int(match[2]) if match[2] else start
        if not 1 <= start <= end <= total:
            raise ValueError(f'диапазон {item!r} выходит за страницы 1–{total}')
        result.update(range(start, end + 1))
    return result


def run(args):
    combined = {}
    same_png = set()
    same_pixels = set()
    conflicts = set()
    text_diffs = set()
    invalid = False
    identity = None
    for path in args.html:
        viewer = read_saved_viewer(path)
        total = viewer.total
        expected = set(range(1, total + 1))
        signature = viewer.document, total
        if identity is not None and identity != signature:
            raise ValueError('входные файлы относятся к разным документам или имеют разное число страниц')
        identity = signature
        print(f'{path} — документ {viewer.document[1]}, заявлено {total} страниц')
        if list(viewer.pages) != sorted(viewer.pages):
            print('  Порядок блоков отличается от сквозной нумерации')
            invalid = True
        if viewer.pages.keys() != expected:
            print(f'  Отсутствуют блоки — {format_ranges(expected - viewer.pages.keys())}')
        rendered = set()
        with_text = set()
        uniform = set()
        dimensions = Counter()
        for number, page in viewer.pages.items():
            if page.text:
                with_text.add(number)
            if page.problem is not None:
                print(f'  Ошибка PNG на странице {number} — {page.problem}')
                invalid = True
                continue
            if page.png is None:
                continue
            rendered.add(number)
            if page.uniform:
                uniform.add(number)
            dimensions[page.size] += 1
            if number not in combined:
                combined[number] = page
                continue
            previous = combined[number]
            if previous.size != page.size or previous.pixel_hash != page.pixel_hash:
                conflicts.add(number)
                continue
            if previous.png == page.png:
                same_png.add(number)
            else:
                same_pixels.add(number)
            if previous.text and page.text and previous.text != page.text:
                text_diffs.add(number)
            if not previous.text and page.text:
                combined[number] = page
        print(f'  С PNG ({len(rendered)}) — {format_ranges(rendered)}')
        print(f'  Без PNG ({len(expected - rendered)}) — {format_ranges(expected - rendered)}')
        print(f'  Непустой текстовый слой ({len(with_text)}) — {format_ranges(with_text)}')
        print('  Размеры PNG — ' + ', '.join(f'{w}×{h} ({count})' for (w, h), count in dimensions.items()))
        if uniform:
            print(f'  Однотонные PNG, проверьте оригинал — {format_ranges(uniform)}')
    print(f'Объединение — {len(combined)} из {total}, без PNG — {format_ranges(expected - combined.keys())}')
    if len(args.html) > 1:
        print(f'  Побайтово совпадающие страницы ({len(same_png)}) — {format_ranges(same_png)}')
        if same_pixels:
            print(f'  Одинаковые пиксели при различной записи PNG — {format_ranges(same_pixels)}')
        if text_diffs:
            print(f'  Несовпадающий распознанный текст при одинаковых изображениях — {format_ranges(text_diffs)}')
        if conflicts:
            print(f'  Разные изображения для одного номера — {format_ranges(conflicts)}')
            invalid = True
    if args.output is not None:
        requested = read_ranges(args.pages, total)
        if invalid:
            raise ValueError('сначала устраните ошибки или выберите один проверенный файл')
        missing = requested - combined.keys()
        if missing:
            raise ValueError(f'запрошены страницы без PNG ({format_ranges(missing)})')
        args.output.mkdir(parents=True, exist_ok=False)
        for number in sorted(requested):
            page = combined[number]
            target = args.output / f'page-{number:0{len(str(total))}d}'
            target.with_suffix('.png').write_bytes(page.png)
            if args.text and page.text:
                target.with_suffix('.txt').write_text(page.text + '\n', encoding='utf-8')
        print(f'Выбранные изображения сохранены в {args.output}')
    return int(invalid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', nargs='+', type=Path, help='одно или несколько сохранений одного документа')
    parser.add_argument('--pages', help='номера страниц в просмотрщике, например 2,10-12')
    parser.add_argument('--output', type=Path, help='новый каталог для выбранных PNG')
    parser.add_argument('--text', action='store_true', help='сохранить также непустой текстовый слой выбранных страниц')
    args = parser.parse_args()
    if bool(args.pages) != bool(args.output) or (args.text and not args.output):
        parser.error('указывайте --pages и --output вместе, а --text только при извлечении')
    try:
        return run(args)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
