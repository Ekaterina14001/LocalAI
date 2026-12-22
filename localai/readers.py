"""Чтение файлов, которые пользователь выбрал явно. Без обхода диска."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TEXT_CHARS = 200_000
MAX_FOLDER_FILES = 200

TEXT_EXTENSIONS = {".txt", ".csv", ".tsv", ".xml", ".html", ".htm", ".json", ".md"}
EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}
PDF_EXTENSIONS = {".pdf"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
UNSUPPORTED_HINTS = {
    ".xls": "Старый формат Excel (.xls) не читается. Сохраните книгу как .xlsx.",
    ".doc": "Формат Word (.doc) не читается. Сохраните документ как PDF или текст.",
    ".docx": "Формат Word (.docx) в этой версии не читается. Сохраните документ как PDF.",
    ".mxl": "Табличный документ 1С (.mxl) не читается. Выгрузите его в Excel, PDF или текст.",
    ".1cd": "Файловая база 1С не открывается. Используйте выгрузку из 1С.",
    ".dt": "Выгрузка информационной базы 1С (.dt) не открывается. Используйте выгрузку отчёта или таблицы.",
}

SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | EXCEL_EXTENSIONS | PDF_EXTENSIONS | IMAGE_EXTENSIONS


@dataclass
class ReadResult:
    doc_id: str
    name: str
    path: str
    kind: str
    text: str
    warning: str
    ok: bool
    chars: int
    sha256: str


def document_id_for(path: Path) -> str:
    digest = hashlib.sha256(str(path.resolve()).encode("utf-8", errors="replace")).hexdigest()
    return digest[:16]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def list_folder_files(folder: Path, recursive: bool = False) -> list[Path]:
    """Список файлов только внутри выбранной папки. Рекурсия — только по явному выбору."""
    folder = folder.resolve()
    if not folder.is_dir():
        return []
    found: list[Path] = []
    iterator = folder.rglob("*") if recursive else folder.iterdir()
    for item in sorted(iterator, key=lambda p: str(p).lower()):
        if item.is_symlink() or not item.is_file():
            continue
        try:
            item.resolve().relative_to(folder)
        except ValueError:
            continue
        suffix = item.suffix.lower()
        if suffix in SUPPORTED_EXTENSIONS or suffix in UNSUPPORTED_HINTS:
            found.append(item)
        if len(found) >= MAX_FOLDER_FILES:
            break
    return found


def read_file(path: Path) -> ReadResult:
    path = path.resolve()
    doc_id = document_id_for(path)
    name = path.name
    suffix = path.suffix.lower()
    if not path.is_file():
        return _fail(doc_id, name, path, "file", "Файл не найден.")
    try:
        size = path.stat().st_size
    except OSError:
        return _fail(doc_id, name, path, "file", "Не удалось открыть файл.")
    if size > MAX_FILE_BYTES:
        return _fail(doc_id, name, path, suffix.lstrip("."), "Файл больше 25 МБ и не загружен.")
    if suffix in UNSUPPORTED_HINTS:
        return _fail(doc_id, name, path, suffix.lstrip("."), UNSUPPORTED_HINTS[suffix])
    if suffix not in SUPPORTED_EXTENSIONS:
        return _fail(doc_id, name, path, suffix.lstrip(".") or "file", "Этот тип файла не поддерживается.")
    try:
        sha = file_sha256(path)
        if suffix in EXCEL_EXTENSIONS:
            text, warning = _read_excel(path)
            kind = "excel"
        elif suffix in PDF_EXTENSIONS:
            text, warning = _read_pdf(path)
            kind = "pdf"
        elif suffix in IMAGE_EXTENSIONS:
            text, warning = _read_image(path)
            kind = "scan"
        elif suffix in {".csv", ".tsv"}:
            text, warning = _read_csv(path, delimiter="\t" if suffix == ".tsv" else None)
            kind = "table"
        elif suffix == ".xml":
            text, warning = _read_xml(path)
            kind = "1c-xml" if _looks_like_1c_xml(text) else "xml"
        elif suffix in {".html", ".htm"}:
            text, warning = _read_html(path)
            kind = "html"
        elif suffix == ".json":
            text, warning = _read_json(path)
            kind = "json"
        else:
            text, warning = _read_text(path)
            kind = "text"
    except Exception:
        return _fail(doc_id, name, path, suffix.lstrip("."), "Не удалось прочитать файл.")
    text = _clip(text)
    ok = bool(text.strip()) or kind == "scan"
    if not text.strip() and not warning:
        warning = "Текст из файла не извлечён."
        ok = False
    return ReadResult(
        doc_id=doc_id,
        name=name,
        path=str(path),
        kind=kind,
        text=text,
        warning=warning,
        ok=ok,
        chars=len(text),
        sha256=sha,
    )


def decode_bytes(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1251", "cp866"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _fail(doc_id: str, name: str, path: Path, kind: str, warning: str) -> ReadResult:
    return ReadResult(
        doc_id=doc_id,
        name=name,
        path=str(path),
        kind=kind,
        text="",
        warning=warning,
        ok=False,
        chars=0,
        sha256="",
    )


def _clip(text: str) -> str:
    text = text.replace("\x00", "")
    if len(text) <= MAX_TEXT_CHARS:
        return text
    return text[:MAX_TEXT_CHARS] + "\n\n[Текст обрезан: показана только начальная часть файла.]"


def _read_text(path: Path) -> tuple[str, str]:
    return decode_bytes(path.read_bytes()), ""


def _read_csv(path: Path, delimiter: str | None) -> tuple[str, str]:
    raw = decode_bytes(path.read_bytes())
    sample = raw[:4096]
    if delimiter is None:
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
    lines = []
    for row in reader:
        lines.append(" | ".join(cell.strip() for cell in row))
        if len(lines) >= 5000:
            lines.append("[Показаны первые 5000 строк.]")
            break
    return "\n".join(lines), ""


def _read_excel(path: Path) -> tuple[str, str]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    parts: list[str] = []
    try:
        for sheet in workbook.worksheets:
            parts.append(f"Лист: {sheet.title}")
            rows_seen = 0
            for row in sheet.iter_rows(values_only=True):
                values = ["" if cell is None else str(cell) for cell in row]
                if any(value.strip() for value in values):
                    parts.append(" | ".join(values))
                rows_seen += 1
                if rows_seen >= 5000:
                    parts.append("[Показаны первые 5000 строк листа.]")
                    break
            parts.append("")
    finally:
        workbook.close()
    return "\n".join(parts).strip(), ""


def _read_pdf(path: Path) -> tuple[str, str]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = []
    for index, page in enumerate(reader.pages, start=1):
        extracted = page.extract_text() or ""
        pages.append(f"Страница {index}\n{extracted}".strip())
    text = "\n\n".join(pages).strip()
    if not text:
        return "", "В PDF нет текстового слоя. Это может быть скан: распознавание страниц PDF в этой версии не выполняется."
    return text, ""


def _read_xml(path: Path) -> tuple[str, str]:
    raw = decode_bytes(path.read_bytes())
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return raw, "XML разобран как текст: структура файла повреждена или нестандартна."
    lines: list[str] = []
    _walk_xml(root, lines)
    text = "\n".join(lines).strip() or raw
    warning = ""
    if _looks_like_1c_xml(raw):
        warning = "Похоже на выгрузку 1С. Прочитан текст файла, запись в базу 1С не выполняется."
    return text, warning


def _walk_xml(element: ET.Element, lines: list[str], depth: int = 0) -> None:
    tag = _local_tag(element.tag)
    own = (element.text or "").strip()
    attrs = " ".join(f"{_local_tag(k)}={v}" for k, v in element.attrib.items())
    label = tag if not attrs else f"{tag} ({attrs})"
    if own:
        lines.append(f"{label}: {own}")
    elif list(element):
        lines.append(label)
    for child in list(element):
        _walk_xml(child, lines, depth + 1)
        if len(lines) > 8000:
            lines.append("[Показана только начальная часть XML.]")
            return
    tail = (element.tail or "").strip()
    if tail:
        lines.append(tail)


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _looks_like_1c_xml(text: str) -> bool:
    lowered = text[:4000].lower()
    markers = ("commerceml", "enterprise data", "enterprisedata", "1c", "v8", "обмен")
    return any(marker in lowered for marker in markers)


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = False

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style"}:
            self._skip = True

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self._skip = False
        if tag in {"p", "div", "tr", "br", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            text = data.strip()
            if text:
                self.parts.append(text + " ")


def _read_html(path: Path) -> tuple[str, str]:
    parser = _HTMLText()
    parser.feed(decode_bytes(path.read_bytes()))
    return "".join(parser.parts).strip(), ""


def _read_json(path: Path) -> tuple[str, str]:
    raw = decode_bytes(path.read_bytes())
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return raw, "JSON прочитан как текст."
    return json.dumps(parsed, ensure_ascii=False, indent=2), ""


def _read_image(path: Path) -> tuple[str, str]:
    tesseract = shutil.which("tesseract")
    if not tesseract:
        return (
            "",
            "Скан принят в список. Локальное распознавание недоступно: программа Tesseract не найдена на этом компьютере.",
        )
    try:
        completed = subprocess.run(
            [tesseract, str(path), "stdout", "-l", "rus+eng"],
            check=False,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "", "Скан принят, но локальное распознавание не удалось."
    text = decode_bytes(completed.stdout).strip()
    if completed.returncode != 0 or not text:
        return "", "Скан принят. Локальное распознавание не дало текста."
    return text, "Текст получен локальным распознаванием Tesseract на этом компьютере."
