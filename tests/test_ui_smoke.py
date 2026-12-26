import os

import pytest

tk = pytest.importorskip("tkinter")


@pytest.mark.skipif(not os.environ.get("DISPLAY") and os.name != "nt", reason="Нет графического дисплея")
def test_main_window_builds(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAI_DATA_DIR", str(tmp_path / "data"))
    from localai.ui import LocalAIApp

    root = tk.Tk()
    root.withdraw()
    app = LocalAIApp(root)
    root.update_idletasks()
    assert "LocalAI" in root.title()
    labels = _collect_text(root)
    assert any("Выбрать файлы" in text for text in labels)
    assert any("Сохранить" in text for text in labels)
    assert any("1С" in text for text in labels)
    root.destroy()


def _collect_text(widget):
    texts = []
    try:
        value = widget.cget("text")
        if value:
            texts.append(str(value))
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        texts.extend(_collect_text(child))
    return texts
