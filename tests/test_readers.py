from pathlib import Path

from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from localai.readers import list_folder_files, read_file


def test_reads_cp1251_csv(tmp_path: Path):
    path = tmp_path / "vygruzka.csv"
    path.write_bytes("Контрагент;Сумма\nООО Ромашка;1500,00\n".encode("cp1251"))
    result = read_file(path)
    assert result.ok
    assert "Ромашка" in result.text
    assert "1500,00" in result.text


def test_reads_xlsx_export(tmp_path: Path):
    path = tmp_path / "osv.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "ОСВ"
    sheet["A1"] = "Счёт"
    sheet["B1"] = "Сумма"
    sheet["A2"] = "51"
    sheet["B2"] = 2500
    book.save(path)
    result = read_file(path)
    assert result.ok
    assert "ОСВ" in result.text
    assert "51" in result.text
    assert "2500" in result.text


def test_reads_1c_like_xml(tmp_path: Path):
    path = tmp_path / "obmen.xml"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<КоммерческаяИнформация><Документ><Номер>12</Номер>"
        "<Контрагент>АО Север</Контрагент></Документ></КоммерческаяИнформация>",
        encoding="utf-8",
    )
    result = read_file(path)
    assert result.ok
    assert "Север" in result.text
    assert "12" in result.text


def test_reads_pdf_text(tmp_path: Path):
    path = tmp_path / "schet.pdf"
    _write_text_pdf(path, "Schet 42")
    result = read_file(path)
    assert result.ok
    assert "Schet" in result.text or "42" in result.text


def test_unsupported_1c_base(tmp_path: Path):
    path = tmp_path / "base.1cd"
    path.write_bytes(b"not a real base")
    result = read_file(path)
    assert not result.ok
    assert "1С" in result.warning


def test_folder_listing_is_not_recursive_by_default(tmp_path: Path):
    (tmp_path / "a.csv").write_text("a,b\n", encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "b.csv").write_text("c,d\n", encoding="utf-8")
    top = list_folder_files(tmp_path, recursive=False)
    deep = list_folder_files(tmp_path, recursive=True)
    assert [p.name for p in top] == ["a.csv"]
    assert {p.name for p in deep} == {"a.csv", "b.csv"}


def _write_text_pdf(path: Path, text: str) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 40 120 Td ({text}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = stream
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): font})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    with path.open("wb") as handle:
        writer.write(handle)
