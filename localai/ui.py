"""Русский интерфейс первой версии LocalAI."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from localai.config import API_CHOICES, Settings
from localai.llm import ask_model, draft_prompt, probe_model
from localai.netguard import LocalNetworkError
from localai.readers import ReadResult, list_folder_files, read_file
from localai.store import Store

FILE_TYPES = [
    ("Учётные файлы", "*.xlsx *.xlsm *.csv *.tsv *.txt *.xml *.html *.htm *.json *.pdf *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp"),
    ("Все файлы", "*.*"),
]


class LocalAIApp:
    def __init__(self, root: tk.Tk, store: Store | None = None) -> None:
        self.root = root
        self.store = store or Store()
        self.documents: list[dict] = self.store.documents()
        self.chat: list[dict] = self.store.chat()
        self.draft_text = ""
        self.busy = False
        self._ui_queue: queue.Queue = queue.Queue()
        self.model_status_text = tk.StringVar(value="Проверка локальной модели…")
        self.status_text = tk.StringVar(value="Выберите файлы или папку. Программа сама диск не просматривает.")
        self._build()
        self._refresh_documents()
        self._refresh_chat()
        self.root.after(50, self._drain_ui_queue)
        self.root.after(100, self.refresh_model_status)

    def _build(self) -> None:
        self.root.title("LocalAI — локальный помощник бухгалтера")
        self.root.geometry("1180x820")
        self.root.minsize(980, 700)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        header = ttk.Frame(self.root, padding=8)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)
        ttk.Label(header, text="LocalAI", font=("Segoe UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(
            header,
            text="Модель только на этом компьютере. Черновик не записывается в 1С.",
        ).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Button(header, text="Настройки модели", command=self.open_settings).grid(row=0, column=2, sticky="e")

        ttk.Label(self.root, textvariable=self.model_status_text, padding=(8, 0), wraplength=1100).grid(
            row=1, column=0, sticky="ew"
        )

        body = ttk.Panedwindow(self.root, orient=tk.HORIZONTAL)
        body.grid(row=2, column=0, sticky="nsew", padx=8, pady=8)
        self._panes = body
        self.root.after(150, self._place_sash)

        left = ttk.Frame(body, padding=4)
        right = ttk.Frame(body, padding=4)
        body.add(left, weight=1)
        body.add(right, weight=4)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=3)
        right.rowconfigure(5, weight=2)
        right.rowconfigure(8, weight=2)

        buttons = ttk.Frame(left)
        buttons.grid(row=0, column=0, sticky="ew")
        buttons.columnconfigure(0, weight=1)
        ttk.Button(buttons, text="Выбрать файлы", command=self.choose_files).grid(row=0, column=0, sticky="ew", pady=2)
        ttk.Button(buttons, text="Выбрать папку", command=self.choose_folder).grid(row=1, column=0, sticky="ew", pady=2)
        ttk.Button(buttons, text="Убрать выбранный", command=self.remove_selected).grid(row=2, column=0, sticky="ew", pady=2)
        ttk.Button(buttons, text="Очистить список", command=self.clear_documents).grid(row=3, column=0, sticky="ew", pady=2)

        ttk.Label(left, text="Прочитанные документы").grid(row=1, column=0, sticky="w", pady=(8, 2))
        self.doc_list = tk.Listbox(left, exportselection=False, height=16)
        self.doc_list.grid(row=2, column=0, sticky="nsew")
        self.doc_list.bind("<<ListboxSelect>>", self.on_select_document)

        ttk.Label(right, text="Что прочитано из файла").grid(row=0, column=0, sticky="w")
        self.preview = tk.Text(right, wrap=tk.WORD, height=12)
        self.preview.grid(row=1, column=0, sticky="nsew")
        self.preview.configure(state=tk.DISABLED)

        ttk.Label(right, text="Вопрос по загруженным документам").grid(row=2, column=0, sticky="w", pady=(8, 2))
        question_row = ttk.Frame(right)
        question_row.grid(row=3, column=0, sticky="ew")
        question_row.columnconfigure(0, weight=1)
        self.question = ttk.Entry(question_row)
        self.question.grid(row=0, column=0, sticky="ew")
        self.question.bind("<Return>", lambda _event: self.ask())
        ttk.Button(question_row, text="Спросить", command=self.ask).grid(row=0, column=1, padx=(6, 0))

        ttk.Label(right, text="Ответ").grid(row=4, column=0, sticky="w", pady=(8, 2))
        self.answer = tk.Text(right, wrap=tk.WORD, height=7)
        self.answer.grid(row=5, column=0, sticky="nsew")
        self.answer.configure(state=tk.DISABLED)

        draft_bar = ttk.Frame(right)
        draft_bar.grid(row=6, column=0, sticky="ew", pady=(8, 2))
        draft_bar.columnconfigure(0, weight=1)
        ttk.Label(draft_bar, text="Черновик — сохраняется только после вашего подтверждения").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Button(draft_bar, text="Заметка", command=lambda: self.prepare_draft("note")).grid(row=0, column=1, padx=2)
        ttk.Button(draft_bar, text="Описание документов", command=lambda: self.prepare_draft("description")).grid(
            row=0, column=2, padx=2
        )
        ttk.Button(draft_bar, text="Сохранить…", command=self.save_draft).grid(row=0, column=3, padx=2)

        self.draft = tk.Text(right, wrap=tk.WORD, height=6)
        self.draft.grid(row=8, column=0, sticky="nsew")

        footer = ttk.Frame(self.root, padding=8)
        footer.grid(row=3, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status_text).grid(row=0, column=0, sticky="w")
        ttk.Button(footer, text="Очистить локальные данные", command=self.clear_local_data).grid(row=0, column=1, sticky="e")

    def _place_sash(self) -> None:
        try:
            self._panes.sashpos(0, 250)
        except tk.TclError:
            pass

    def refresh_model_status(self) -> None:
        def work():
            return probe_model(self.store.settings())

        def done(status, error):
            if error:
                self.model_status_text.set("Локальная модель недоступна. Просмотр документов работает.")
                return
            self.model_status_text.set(status.message)
            if status.available and status.models and not self.store.settings().model:
                settings = self.store.settings()
                settings.model = status.models[0]
                try:
                    self.store.set_settings(settings)
                except LocalNetworkError:
                    pass

        self._run_bg(work, done, quiet=True)

    def choose_files(self) -> None:
        paths = filedialog.askopenfilenames(title="Выберите файлы", filetypes=FILE_TYPES)
        if paths:
            self._load_paths([Path(p) for p in paths])

    def choose_folder(self) -> None:
        folder = filedialog.askdirectory(title="Выберите папку с выгрузками или документами")
        if not folder:
            return
        FolderConfirm(self.root, Path(folder), self._load_paths)

    def _load_paths(self, paths: list[Path]) -> None:
        loaded = 0
        failed = 0
        for path in paths:
            result = read_file(path)
            record = _result_to_doc(result)
            self.documents = [item for item in self.documents if item.get("path") != record["path"]]
            self.documents.append(record)
            self.store.record(
                "document_read",
                ok=result.ok,
                doc_id=result.doc_id,
                kind=result.kind,
                chars=result.chars,
            )
            if result.ok:
                loaded += 1
            else:
                failed += 1
        self.store.set_documents(self.documents)
        self.store.save()
        self._refresh_documents()
        self.status_text.set(f"Прочитано файлов: {loaded}. С предупреждением или ошибкой: {failed}.")
        if self.documents:
            self.doc_list.selection_clear(0, tk.END)
            self.doc_list.selection_set(tk.END)
            self.on_select_document()

    def remove_selected(self) -> None:
        index = self._selected_index()
        if index is None:
            return
        doc = self.documents.pop(index)
        self.store.record("document_removed", doc_id=doc.get("doc_id"))
        self.store.set_documents(self.documents)
        self.store.save()
        self._refresh_documents()
        self._set_preview("")

    def clear_documents(self) -> None:
        if not self.documents:
            return
        if not messagebox.askyesno("Очистить список", "Убрать прочитанные документы из программы? Исходные файлы останутся на месте."):
            return
        self.documents = []
        self.store.record("documents_cleared")
        self.store.set_documents(self.documents)
        self.store.save()
        self._refresh_documents()
        self._set_preview("")

    def on_select_document(self, _event=None) -> None:
        index = self._selected_index()
        if index is None:
            return
        doc = self.documents[index]
        lines = [
            f"Файл: {doc.get('name')}",
            f"Тип: {doc.get('kind')}",
            f"Знаков извлечено: {doc.get('chars')}",
        ]
        if doc.get("warning"):
            lines.append(f"Замечание: {doc.get('warning')}")
        lines.append("")
        lines.append(doc.get("text") or "[Текст не извлечён]")
        self._set_preview("\n".join(lines))

    def ask(self) -> None:
        question = self.question.get().strip()
        if not question:
            return
        if not self.documents:
            messagebox.showinfo("Нет документов", "Сначала выберите файлы или папку.")
            return
        self._ask_model(question, save_as_draft=False)

    def prepare_draft(self, kind: str) -> None:
        if not self.documents:
            messagebox.showinfo("Нет документов", "Сначала выберите файлы или папку.")
            return
        self._ask_model(draft_prompt(kind), save_as_draft=True)

    def _ask_model(self, question: str, save_as_draft: bool) -> None:
        if self.busy:
            return
        settings = self.store.settings()
        documents = list(self.documents)
        history = [] if save_as_draft else list(self.chat)

        def work():
            status = probe_model(settings)
            if not status.available:
                raise LocalNetworkError(status.message)
            return ask_model(settings, documents, question, history=history)

        def done(result, error):
            self.busy = False
            if error:
                message = str(error) if isinstance(error, LocalNetworkError) else "Не удалось получить ответ локальной модели."
                self.model_status_text.set(message)
                self.store.record("model_request", ok=False, code="unavailable")
                self.store.save()
                messagebox.showwarning("Локальная модель", message)
                return
            self.store.record("model_request", ok=True, count=len(documents))
            if save_as_draft:
                self.draft_text = result
                self.draft.delete("1.0", tk.END)
                self.draft.insert("1.0", result)
                self.store.record("draft_prepared", count=len(documents))
                self.status_text.set("Черновик подготовлен. Проверьте текст и сохраните его явно, если он нужен.")
            else:
                self.chat.append({"role": "user", "content": question})
                self.chat.append({"role": "assistant", "content": result})
                self.store.set_chat(self.chat)
                self._refresh_chat()
                self.status_text.set("Ответ получен от локальной модели.")
            self.store.save()

        self.busy = True
        self.status_text.set("Запрос к локальной модели…")
        self._run_bg(work, done)

    def save_draft(self) -> None:
        text = self.draft.get("1.0", tk.END).strip()
        if not text:
            messagebox.showinfo("Черновик пуст", "Сначала подготовьте черновик и проверьте текст.")
            return
        if not messagebox.askyesno(
            "Сохранить черновик",
            "Сохранить черновик в файл, который вы укажете?\n\n"
            "Программа не записывает документы в 1С, не отправляет платежи и не использует КЭП.",
        ):
            return
        path = filedialog.asksaveasfilename(
            title="Сохранить черновик",
            defaultextension=".txt",
            filetypes=[("Текст", "*.txt"), ("Все файлы", "*.*")],
            initialfile="chernovik-localai.txt",
        )
        if not path:
            self.store.record("draft_save_cancelled")
            self.store.save()
            return
        Path(path).write_text(text + "\n", encoding="utf-8")
        self.store.record("draft_saved")
        self.store.save()
        self.status_text.set("Черновик сохранён в выбранный файл. В 1С ничего не записано.")

    def open_settings(self) -> None:
        SettingsDialog(self.root, self.store, self.refresh_model_status)

    def clear_local_data(self) -> None:
        if not messagebox.askyesno(
            "Очистить локальные данные",
            "Удалить из программы прочитанный текст, переписку и журнал? Исходные файлы не удаляются.",
        ):
            return
        self.store.clear_working_data()
        self.documents = []
        self.chat = []
        self.draft_text = ""
        self.draft.delete("1.0", tk.END)
        self._refresh_documents()
        self._refresh_chat()
        self._set_preview("")
        self.status_text.set("Локальные данные программы очищены.")

    def _refresh_documents(self) -> None:
        self.doc_list.delete(0, tk.END)
        for doc in self.documents:
            mark = "" if doc.get("ok") else " !"
            self.doc_list.insert(tk.END, f"{doc.get('name')}{mark}")

    def _refresh_chat(self) -> None:
        lines = []
        for item in self.chat:
            who = "Вы" if item.get("role") == "user" else "LocalAI"
            lines.append(f"{who}: {item.get('content')}")
            lines.append("")
        self.answer.configure(state=tk.NORMAL)
        self.answer.delete("1.0", tk.END)
        self.answer.insert("1.0", "\n".join(lines).strip())
        self.answer.configure(state=tk.DISABLED)

    def _set_preview(self, text: str) -> None:
        self.preview.configure(state=tk.NORMAL)
        self.preview.delete("1.0", tk.END)
        self.preview.insert("1.0", text)
        self.preview.configure(state=tk.DISABLED)

    def _selected_index(self) -> int | None:
        selection = self.doc_list.curselection()
        if not selection:
            return None
        return int(selection[0])

    def _drain_ui_queue(self) -> None:
        while True:
            try:
                done, result, error = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            done(result, error)
        self.root.after(50, self._drain_ui_queue)

    def _run_bg(self, work, done, quiet: bool = False) -> None:
        def runner():
            try:
                result = work()
                error = None
            except Exception as exc:  # noqa: BLE001 — UI показывает безопасное сообщение
                result = None
                error = exc
            self._ui_queue.put((done, result, error))

        threading.Thread(target=runner, daemon=True).start()


class FolderConfirm(tk.Toplevel):
    def __init__(self, master: tk.Tk, folder: Path, on_load) -> None:
        super().__init__(master)
        self.title("Файлы в выбранной папке")
        self.folder = folder
        self.on_load = on_load
        self.recursive = tk.BooleanVar(value=False)
        self.geometry("640x420")
        ttk.Label(self, text=f"Папка: {folder}", wraplength=600).pack(anchor=tk.W, padx=8, pady=8)
        ttk.Checkbutton(
            self,
            text="Искать во вложенных папках (только после этой отметки)",
            variable=self.recursive,
            command=self.reload,
        ).pack(anchor=tk.W, padx=8)
        self.listbox = tk.Listbox(self, selectmode=tk.EXTENDED)
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        bar = ttk.Frame(self)
        bar.pack(fill=tk.X, padx=8, pady=8)
        ttk.Button(bar, text="Загрузить отмеченные", command=self.confirm).pack(side=tk.RIGHT)
        ttk.Button(bar, text="Отмена", command=self.destroy).pack(side=tk.RIGHT, padx=6)
        self.paths: list[Path] = []
        self.reload()
        self.transient(master)
        self.grab_set()

    def reload(self) -> None:
        self.paths = list_folder_files(self.folder, recursive=self.recursive.get())
        self.listbox.delete(0, tk.END)
        for path in self.paths:
            self.listbox.insert(tk.END, str(path.relative_to(self.folder)))
        if self.paths:
            self.listbox.selection_set(0, tk.END)

    def confirm(self) -> None:
        selected = [self.paths[i] for i in self.listbox.curselection()]
        self.destroy()
        if selected:
            self.on_load(selected)


class SettingsDialog(tk.Toplevel):
    def __init__(self, master: tk.Tk, store: Store, on_saved) -> None:
        super().__init__(master)
        self.store = store
        self.on_saved = on_saved
        self.title("Настройки локальной модели")
        self.geometry("560x280")
        settings = store.settings()
        self.url = tk.StringVar(value=settings.base_url)
        self.model = tk.StringVar(value=settings.model)
        self.api = tk.StringVar(value=settings.api)
        pad = {"padx": 8, "pady": 4}
        ttk.Label(self, text="Адрес только на этом компьютере, например http://127.0.0.1:11434").pack(anchor=tk.W, **pad)
        ttk.Entry(self, textvariable=self.url).pack(fill=tk.X, **pad)
        ttk.Label(self, text="Имя модели (можно оставить пустым — возьмётся первая найденная)").pack(anchor=tk.W, **pad)
        ttk.Entry(self, textvariable=self.model).pack(fill=tk.X, **pad)
        ttk.Label(self, text="Тип сервера").pack(anchor=tk.W, **pad)
        ttk.Combobox(self, textvariable=self.api, values=API_CHOICES, state="readonly").pack(fill=tk.X, **pad)
        ttk.Label(
            self,
            text="Облачные адреса отклоняются. Если сервер не запущен, программа остаётся просмотром документов.",
            wraplength=520,
        ).pack(anchor=tk.W, **pad)
        bar = ttk.Frame(self)
        bar.pack(fill=tk.X, padx=8, pady=8)
        ttk.Button(bar, text="Сохранить", command=self.save).pack(side=tk.RIGHT)
        ttk.Button(bar, text="Отмена", command=self.destroy).pack(side=tk.RIGHT, padx=6)
        self.transient(master)
        self.grab_set()

    def save(self) -> None:
        settings = Settings(base_url=self.url.get(), model=self.model.get(), api=self.api.get())
        try:
            self.store.set_settings(settings)
        except LocalNetworkError as exc:
            messagebox.showerror("Адрес отклонён", str(exc), parent=self)
            return
        self.destroy()
        self.on_saved()


def _result_to_doc(result: ReadResult) -> dict:
    return {
        "doc_id": result.doc_id,
        "name": result.name,
        "path": result.path,
        "kind": result.kind,
        "text": result.text,
        "warning": result.warning,
        "ok": result.ok,
        "chars": result.chars,
        "sha256": result.sha256,
    }


def run_ui() -> None:
    root = tk.Tk()
    LocalAIApp(root)
    root.mainloop()
