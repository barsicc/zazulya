#!/usr/bin/env python3
"""Поиск по учебнику, доказательным записям и доступному тексту оригиналов."""

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
from urllib.parse import unquote

from sources import KB, ROOT, SOURCES, atomic_write, html_pages


CURRENT = {
    "README.md": "Оглавление",
    "Формулы.md": "Математический справочник",
    "Указатель.md": "Предметный указатель",
    "Маршруты.md": "Научный маршрут",
    "Карта-связей.md": "Карта связей",
    "Перенос.md": "Указатель доказательств",
    "Расхождения.md": "Открытый вопрос",
}
HEADING = re.compile(r"^(#{1,6})\s+(.+)")
ANCHOR = re.compile(r'<a\s+(?:id|name)="([^"]+)"\s*></a>')
REFERENCE = re.compile(r"\[([^\[\]]+)\]\[([^\[\]]*)\]")
DEFINITION = re.compile(r"^\[([^\[\]]+)\]:\s*(<[^>]+>|\S+)")
LINK = re.compile(r"\[([^\[\]]+)\]\((<[^>]+>|[^()\s]+)\)")
TOKEN = re.compile(r"[^\W_]+(?:-[^\W_]+)*")
DASHES = str.maketrans("−–—‑‐ё", "-----е")
LOOKALIKES = str.maketrans("abcehkmoptxy", "авсенкмортху")
STOP = set("и в во с со к по о об для из через на при над под".split())
SOURCE_IDS = "|".join(SOURCES)
CITATION = re.compile(
    rf"(?:(?P<id>{SOURCE_IDS})[\s,·]*\s*)?"
    r"(?:(?P<kind>PDF|HTML)\s*(?:p\s*)?|(?P<prefix>\bp)\s*)"
    r"(?P<first>\d{1,3})(?:\s*[-–—]\s*p?(?P<last>\d{1,3}))?(?!\d)"
    r"(?P<more>(?:\s*(?:,|\bи\b)\s*p?\d{1,3}(?:\s*[-–—]\s*p?\d{1,3})?(?![\d%]))*)",
    re.IGNORECASE,
)
VIEWER_LINK = re.compile(r"[?&]page=(\d+)&documentId=(5395|6966)")
PDF_IDS = {Path(source.files[0]).name: source.id for source in SOURCES.values() if not source.viewer}


def normalize(value):
    return unicodedata.normalize("NFKC", value).casefold().translate(DASHES).translate(LOOKALIKES)


def visible(value):
    value = LINK.sub(r"\1", value)
    value = REFERENCE.sub(r"\1", value)
    value = re.sub(r"<[^>]*>|[`*_]", "", value)
    return " ".join(value.strip(" |").split())


def tokens(value):
    return TOKEN.findall(normalize(value))


def word_key(word):
    if word.startswith("табл"):
        return "табл"
    if re.fullmatch(r"щел(?:ев[а-я]*|ь|и|ей|ью|ям|ями|ях)", word):
        return "щель"
    return word


def stem(word):
    if word.isalpha() and re.fullmatch(r"[а-я]+", word) and len(word) >= 5:
        return word[:-2] if len(word) < 8 else word[:-3]
    return word


@dataclass(frozen=True)
class Result:
    label: str
    path: str
    heading: str
    text: str
    anchor: str = ""
    line: int = 0
    references: tuple = ()
    source: str = ""
    position: int = 0
    title: str = ""

    @property
    def location(self):
        if self.anchor:
            return f"{self.path}:{self.line} · #{self.anchor}"
        if self.line:
            return f"{self.path}:{self.line}"
        return self.path


def references(value, default, definitions):
    found = {}

    def add(source_id, first, last=None):
        source = SOURCES[source_id]
        if 1 <= first <= (last or first) <= source.total:
            previous = found.get((source_id, first), first)
            found[source_id, first] = max(last or first, previous)

    for match in CITATION.finditer(visible(value)):
        source_id = match["id"].upper() if match["id"] else default
        if not source_id:
            continue
        kind = (match["kind"] or "HTML").upper()
        if SOURCES[source_id].kind == kind:
            add(source_id, int(match["first"]), int(match["last"] or match["first"]))
            for first, last in re.findall(r"(\d+)(?:\s*[-–—]\s*p?(\d+))?", match["more"]):
                add(source_id, int(first), int(last) if last else None)
    hrefs = [href for _, href in LINK.findall(value)]
    hrefs += [definitions.get((key or label).casefold(), "") for label, key in REFERENCE.findall(value)]
    for href in hrefs:
        if match := VIEWER_LINK.search(href):
            add("BOR-" + match[2], int(match[1]))
        pdf, link, page = unquote(href.strip("<>")).partition("#page=")
        if link and page.isdecimal() and (source_id := PDF_IDS.get(Path(pdf).name)):
            add(source_id, int(page))
    return tuple((source_id, start, end) for (source_id, start), end in found.items())


def markdown(path, label, source=""):
    heading = title = ""
    anchor = pending_anchor = ""
    block = []
    start = 1
    lines = path.read_text(encoding="utf-8").splitlines()
    definitions = {match[1].casefold(): match[2] for line in lines if (match := DEFINITION.match(line))}

    def result():
        raw = " ".join(block)
        return Result(
            label, str(path.relative_to(ROOT)), heading or title, visible(raw),
            anchor, start, references(raw, source, definitions), source, title=title,
        )

    for number, line in enumerate(lines, 1):
        if DEFINITION.match(line):
            continue
        header = HEADING.match(line)
        marker = ANCHOR.search(line)
        # Табличные строки и пункты выдаются отдельно от соседних строк.
        row = line.startswith(("|", "- ", "* ")) or re.match(r"^\d+\. ", line)
        if block and (not line.strip() or header or marker or row):
            yield result()
            block.clear()
        if marker:
            pending_anchor = marker[1]
            continue
        if header:
            heading = visible(header[2])
            if not title:
                title = heading
            anchor, pending_anchor = pending_anchor, ""
            start = number
            block.append(line.lstrip("# "))
        elif line.strip():
            if not block:
                start = number
            block.append(line)
    if block:
        yield result()


def documents(layer, source_id):
    if layer == "current":
        for path in sorted((KB / "Учебник").glob("*.md")):
            label = "Глава " + path.stem if path.stem.isdecimal() else CURRENT.get(path.name)
            if label:
                for result in markdown(path, label):
                    if not source_id or any(ref[0] == source_id for ref in result.references):
                        yield result
    else:
        for source in SOURCES.values():
            if source_id and source.id != source_id:
                continue
            for path in sorted((KB / source.id).glob("*.md")):
                if path.name in {"Проверки.md", "Расхождения.md", "Оглавление.md"}:
                    continue
                label = "Покрытие" if "покрытие" in path.stem.casefold() else "Первичная запись"
                yield from markdown(path, label, source.id)


def original_pages(source):
    digest = hashlib.sha256()
    for filename in source.files:
        with (ROOT / filename).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    cache = ROOT / "build" / "search" / f"v1-{source.id}-{digest.hexdigest()}.json"
    try:
        return json.loads(cache.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    if source.viewer:
        rendered = html_pages(source)
        pages = [(rendered[i][0], rendered[i][1].text) if i in rendered else ("", "")
                 for i in range(1, source.total + 1)]
    else:
        filename = source.files[0]
        text = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", str(ROOT / filename), "-"],
            check=True, stdout=subprocess.PIPE,
        ).stdout.decode("utf-8")
        parts = text.removesuffix("\f").split("\f")
        if len(parts) != source.total:
            raise ValueError(f"{filename}: извлечено {len(parts)} страниц вместо {source.total}")
        pages = [(filename, text) for text in parts]
    atomic_write(cache, json.dumps(pages, ensure_ascii=False).encode("utf-8"))
    return pages


def originals(source_id, errors, without_text):
    for source in SOURCES.values():
        if source_id and source.id != source_id:
            continue
        try:
            pages = original_pages(source)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            errors.append(f"{source.id}: {error}. Покрытие — {source.coverage.relative_to(ROOT)}")
            continue
        missing = 0
        for number, (filename, raw) in enumerate(pages, 1):
            if gap := source.gap(number):
                missing += 1
                yield Result("Согласованный пробел", str(source.coverage.relative_to(ROOT)),
                             "Схема ВМ-6", gap, source=source.id, position=number)
                continue
            # Соединяем переносы OCR. Позиции страниц остаются раздельными.
            text = " ".join(re.sub(r"(?<=\w)[-‐\u00ad]\s*\n\s*(?=\w)", "", raw).split())
            if not text:
                missing += 1
                continue
            yield Result("Оригинал · текстовый слой", filename, source.position(number),
                         text, source=source.id, position=number)
        if missing:
            without_text.append(f"{source.id} — {missing}, покрытие: {source.coverage.relative_to(ROOT)}")


def history():
    for name in ("КАРТА.md", "ФОРМУЛЫ.md", "ВОПРОСЫ.md", "ШПАРГАЛКА.md"):
        yield from markdown(ROOT / name, "Исторический LEC", "LEC")
    path = ROOT / "конспекты" / "_поиск_постранично.txt"
    for line in path.read_text(encoding="utf-8").splitlines():
        section, position, contents = line.split(" | ", 2)
        number = re.search(r"\d+", position)
        yield Result("Исторический OCR LEC", str(path.relative_to(ROOT)), section,
                     contents, source="LEC", position=int(number[0]) if number else 0)


def ranking(result, query, terms):
    text = normalize(result.text)
    heading = normalize(result.heading)
    heading_words = [word_key(word) for word in TOKEN.findall(heading)]
    text_words = [word_key(word) for word in TOKEN.findall(text)]
    title_words = {word_key(word) for word in tokens(result.title)}
    direct_words = set(heading_words + text_words)
    words = direct_words | title_words

    def matches(term, vocabulary):
        prefix = stem(term)
        return term in vocabulary or (
            len(prefix) < len(term) and any(word.startswith(prefix) for word in vocabulary)
        )

    literal = query in heading or query in text
    matched = sum(matches(term, words) for term in terms)
    direct = sum(matches(term, direct_words) for term in terms)
    in_heading = sum(matches(term, heading_words) for term in terms)
    if not literal and (matched < max(1, len(terms) - 1) or direct < min(2, len(terms))):
        return None

    # Оба слова короткого запроса, числа и обозначения должны присутствовать.
    if not literal and any(
        term not in words for term in terms if not term.isalpha()
    ):
        return None
    pair = any(
        matches(left, (first,)) and matches(right, (second,))
        for left, right in zip(terms, terms[1:])
        for words_in_block in (heading_words, text_words)
        for first, second in zip(words_in_block, words_in_block[1:])
    )
    return (query == heading, query in heading, literal, matched, pair, in_heading,
            direct, sum(term in words for term in terms), bool(result.references))


def excerpt(text, terms, width):
    key = {stem(term) for term in terms}
    hit = next((
        match.start() for match in TOKEN.finditer(text)
        if any(word_key(normalize(match[0])).startswith(word) for word in key)
    ), 0)
    start = max(0, hit - width // 3)
    end = min(len(text), start + width)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def print_result(result, terms, width):
    print(f"[{result.label}] {result.location} · {result.heading}")
    addresses = []
    if result.position:
        addresses.append(SOURCES[result.source].position(result.position))
    elif result.references:
        for source_id, start, end in result.references:
            source = SOURCES[source_id]
            address = source.position(start)
            if start != end:
                address += f" — {source.position(end)}"
            addresses.append(address)
    elif result.source:
        addresses.append(result.source)
    if addresses:
        print("  " + " · ".join(addresses))
    print("  " + excerpt(result.text, terms, width))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="фраза или несколько слов в кавычках")
    parser.add_argument("context", type=int, nargs="?", default=240, help="длина фрагмента")
    parser.add_argument("--source", type=str.upper, choices=SOURCES, help="ограничить выдачу источником")
    parser.add_argument("--layer", choices=("current", "evidence", "original"), help="искать в одном слое")
    parser.add_argument("--limit", type=int, default=8, help="число результатов на слой (по умолчанию 8)")
    parser.add_argument("--historical", action="store_true", help="искать только в исторических материалах LEC")
    args = parser.parse_args()
    if args.context <= 0 or args.limit <= 0:
        parser.error("длина фрагмента и число результатов должны быть положительными")
    if args.historical and (args.source or args.layer):
        parser.error("--historical задаёт отдельный режим поиска по LEC")
    query = " ".join(normalize(args.query).split())
    query_tokens = tokens(query)
    if not query_tokens:
        parser.error("введите запрос с буквами или цифрами")
    terms = tuple(dict.fromkeys(word_key(token) for token in query_tokens if token not in STOP))
    terms = terms or tuple(query_tokens)
    errors = []
    without_text = []
    labels = {"current": "Учебник и справочники", "evidence": "Доказательные записи",
              "original": "Оригиналы", "history": "Исторический LEC · для сверки прежних записей"}
    layers = ("history",) if args.historical else (args.layer,) if args.layer else tuple(labels)[:3]
    for layer in layers:
        print(f"\n=== {labels[layer]} ===")
        if layer == "original":
            candidates = originals(args.source, errors, without_text)
        elif layer == "history":
            candidates = history()
        else:
            candidates = documents(layer, args.source)
        matches = []
        for result in candidates:
            if (score := ranking(result, query, terms)) is not None:
                matches.append((score, result))
        seen = set()
        for _, result in sorted(matches, key=lambda match: match[0], reverse=True):
            section = (result.path, result.heading, result.position)
            if section in seen:
                continue
            seen.add(section)
            print_result(result, terms, args.context)
            if len(seen) == args.limit:
                break
        if not seen:
            print("Совпадений нет.")
    if "original" in layers:
        print("\nТекстовые слои могут содержать ошибки OCR. Изображения открываются через tools/page.sh ID ПОЗИЦИЯ.")
        if without_text:
            print("Позиций без доступного текста: " + "; ".join(without_text))
        if args.source:
            print(f"Покрытие — {SOURCES[args.source].coverage.relative_to(ROOT)}")
        if args.source in (None, "BOR-6966"):
            print(SOURCES["BOR-6966"].gap(15))
        print("Реестр и указатели — 03_База_знаний/Источники.md")
    for error in errors:
        print(f"Оригиналы: {error}", file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
