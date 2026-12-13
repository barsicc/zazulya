"""Локаторы оригиналов и общая проверка пагинации."""

from dataclasses import dataclass
from pathlib import Path
import tempfile


ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "03_База_знаний"


@dataclass(frozen=True)
class Source:
    id: str
    total: int
    files: tuple[str, ...]
    viewer: str | None = None

    @property
    def kind(self):
        return "HTML" if self.viewer else "PDF"

    @property
    def coverage(self):
        return KB / self.id / "Покрытие.md"

    def position(self, number):
        printed = PRINTED.get(self.id, {}).get(number)
        if self.id == "LEC" and 2 <= number <= 543:
            printed = str(number + 5)
        elif self.id == "BOR-77" and 3 <= number <= 92:
            if number not in (13, 20, 49, 87):
                printed = f"{number} на нумерованном листе"
        elif self.id == "BOR-65" and 2 <= number <= 34:
            printed = str(number + 1)
        elif self.viewer and 3 <= number < self.total and number not in ({"5395": {35}, "6966": {15, 28}}[self.viewer]):
            printed = str(number)
        index = f"p{number}" if self.viewer else str(number)
        suffix = f" (печ. {printed})" if printed else ""
        return f"{self.id} {self.kind} {index}{suffix}"

    def gap(self, number):
        if self.id == "BOR-6966" and number == 15:
            return f"{self.position(number)} — согласованный недоступный материал (схема ВМ-6). Покрытие — {self.coverage.relative_to(ROOT)}"
        return None


PRINTED = {
    "LEC": {1: "без номера"},
    "BOR-77": {1: "без номера", 2: "без номера"},
    "BOR-65": {1: "без номера", 35: "без номера"},
    "BOR-5395": {1: "без номера", 2: "без номера", 35: "без номера", 75: "без номера"},
    "BOR-6966": {1: "без номера", 2: "без номера", 28: "без номера", 87: "без номера"},
}

SOURCES = {
    source.id: source for source in (
        Source("LEC", 543, ("01_Лекции/Конспект_лекций_Зозуля_Промывка_скважин_и_буровые_растворы.pdf",)),
        Source("BOR-77", 92, ("Borisenko_Chast_1_Osobennosti_sostava_i_svoystv_glinistykh_rastvorov.pdf",)),
        Source("BOR-65", 35, ("Borisenko_Chast_2_Khimreagenty.pdf",)),
        Source("BOR-5395", 75, ("борисенко промывочные жидкости.html", "борисенко промывочные жидкости2.html"), "5395"),
        Source("BOR-6966", 87, ("борисенко регулирование свойтив.html", "борисенко регулирование свойтив2.html"), "6966"),
        Source("BER", 118, ("Lektsii_Berova_1.pdf",)),
    )
}


def html_pages(source, number=None):
    """Возвращает растры и имеющийся OCR с проверкой перекрытия двух снимков."""
    try:
        from elib_pages import read_saved_viewer
    except SystemExit as error:
        raise ValueError(str(error)) from error

    pages = {}
    for filename in source.files:
        viewer = read_saved_viewer(ROOT / filename)
        if viewer.document[1] != source.viewer or viewer.total != source.total:
            raise ValueError(f"{filename}: не совпали документ ЭНГБ или число позиций")
        selected = viewer.pages.items() if number is None else [(number, viewer.pages[number])]
        for position, page in selected:
            if page.problem:
                raise ValueError(f"{filename} p{position}: {page.problem}")
            if page.png is None:
                continue
            previous = pages.get(position)
            if previous and previous[1].pixel_hash != page.pixel_hash:
                raise ValueError(f"{source.id} p{position}: разные растры в снимках")
            if previous is None or (not previous[1].text and page.text):
                pages[position] = (filename, page)
    return pages


def atomic_write(path, data):
    """Не публикует недописанный файл при прерывании или параллельном запуске."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)
