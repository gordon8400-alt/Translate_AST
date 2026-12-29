# -*- coding: utf-8 -*-
"""
ast_gui.py — графический интерфейс для извлечения и импорта перевода .ast.

Запуск: двойной клик по файлу (если .py ассоциирован с Python),
`python ast_gui.py` или открыть в IDLE и нажать F5.

Экран «1. Извлечение»:
    выбираете папку с файлами .ast (папку script) -> «Извлечь реплики».
    Рядом с папкой script создаётся папка for_translate с таблицами
    вычитки (*.md) и файлом персонажи.md. Опционально каждая таблица
    режется на части по N строк (для скармливания нейросети по кускам).

Экран «2. Импорт»:
    выбираете папку с ПРАВЛЕНЫМИ таблицами (можно ту же for_translate) ->
    «Импортировать». Для каждого .ast собираются его таблицы
    (<имя>_вычитка*.md, включая куски), проходят все проверки,
    и исправленные .ast пишутся в папку «исправлено» рядом с script.
"""
import glob
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ast_extract import extract_files, get_dialogue_rows   # noqa: E402
from ast_import import import_one, parse_review_md, parse_names_md  # noqa: E402
from ast_refresh import refresh_files                      # noqa: E402

CHUNK_LOG = 40  # сколько строк лога показывать за один опрос


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Вычитка перевода .ast — извлечение и импорт")
        self.geometry("880x600")
        self.minsize(720, 480)

        self.ast_folder = tk.StringVar()
        self.md_folder = tk.StringVar()
        self.chunk_size = tk.IntVar(value=100)
        self.allow_missing = tk.BooleanVar(value=True)
        self.use_names = tk.BooleanVar(value=True)
        self.check_only = tk.BooleanVar(value=False)
        self.force = tk.BooleanVar(value=False)

        self.q = queue.Queue()
        self.busy = False

        self._build_ui()
        self.after(150, self._poll_log)

    # ------------------------------------------------------------ интерфейс
    def _build_ui(self):
        pad = dict(padx=8, pady=4)

        # --- блок извлечения ---
        f1 = ttk.LabelFrame(self, text="1. Извлечение реплик для вычитки")
        f1.pack(fill="x", **pad)
        row = ttk.Frame(f1); row.pack(fill="x", **pad)
        ttk.Button(row, text="Выбрать папку с файлами .ast…",
                   command=self.pick_ast_folder).pack(side="left")
        ttk.Label(row, textvariable=self.ast_folder, relief="groove",
                  anchor="w").pack(side="left", fill="x", expand=True,
                                   padx=6, ipady=2)
        row2 = ttk.Frame(f1); row2.pack(fill="x", **pad)
        ttk.Label(row2, text="Разрезать каждую таблицу на части по "
                    ).pack(side="left")
        self.chunk_spin = ttk.Spinbox(row2, from_=0, to=10000,
                                      width=7, textvariable=self.chunk_size)
        self.chunk_spin.pack(side="left", padx=4)
        ttk.Label(row2, text="строк (0 — не резать; для нейросети удобно "
                             "100–150)").pack(side="left")
        row3 = ttk.Frame(f1); row3.pack(fill="x", **pad)
        self.btn_extract = ttk.Button(row3, text="ИЗВЛЕЧЬ РЕПЛИКИ",
                                      command=self.do_extract)
        self.btn_extract.pack(side="left")
        ttk.Label(row3, text="Создаст папку for_translate рядом с папкой "
                             "script + персонажи.md").pack(side="left", padx=8)

        # --- блок обновления шапок ---
        f1b = ttk.LabelFrame(self, text="1б. Обновить шапки и авторов "
                             "(после заполнения персонажи.md)")
        f1b.pack(fill="x", **pad)
        rowg = ttk.Frame(f1b); rowg.pack(fill="x", **pad)
        self.btn_refresh = ttk.Button(rowg, text="ОБНОВИТЬ ШАПКИ",
                                      command=self.do_refresh)
        self.btn_refresh.pack(side="left")
        ttk.Label(rowg, text="Заполнили Пол/Имя/Обращения в персонажи.md "
                             "(и глоссарий.md) — нажмите: в шапки всех "
                             "таблиц добавятся справочник родов и "
                             "глоссарий, в колонку «Автор» — пол, "
                             "рассказчик станет «— [Рассказчик: …]». "
                             "Уже сделанные правки реплик сохранятся."
                     ).pack(side="left", padx=8)

        # --- блок импорта ---
        f2 = ttk.LabelFrame(self, text="2. Импорт правленного перевода в .ast")
        f2.pack(fill="x", **pad)
        rowi = ttk.Frame(f2); rowi.pack(fill="x", **pad)
        ttk.Button(rowi, text="Выбрать папку с таблицами .md…",
                   command=self.pick_md_folder).pack(side="left")
        ttk.Label(rowi, textvariable=self.md_folder, relief="groove",
                  anchor="w").pack(side="left", fill="x", expand=True,
                                   padx=6, ipady=2)
        rowi2 = ttk.Frame(f2); rowi2.pack(fill="x", **pad)
        ttk.Checkbutton(rowi2, text="Отсутствующие в таблицах строки оставить "
                        "как было (--allow-missing)",
                        variable=self.allow_missing).pack(side="left")
        ttk.Checkbutton(rowi2, text="Подставлять имена из персонажи.md",
                        variable=self.use_names).pack(side="left", padx=12)
        rowi3 = ttk.Frame(f2); rowi3.pack(fill="x", **pad)
        ttk.Checkbutton(rowi3, text="Только проверить, не записывать "
                        "(--check)", variable=self.check_only).pack(side="left")
        ttk.Checkbutton(rowi3, text="Записать несмотря на ошибки (--force, "
                        "не рекомендуется)", variable=self.force).pack(
                        side="left", padx=12)
        rowi4 = ttk.Frame(f2); rowi4.pack(fill="x", **pad)
        self.btn_import = ttk.Button(rowi4, text="ИМПОРТИРОВАТЬ",
                                     command=self.do_import)
        self.btn_import.pack(side="left")
        ttk.Label(rowi4, text="Исправленные .ast появятся в папке "
                             "«исправлено» рядом с папкой script"
                     ).pack(side="left", padx=8)

        # --- лог ---
        f3 = ttk.LabelFrame(self, text="Журнал")
        f3.pack(fill="both", expand=True, **pad)
        self.log = tk.Text(f3, height=12, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True, side="left")
        sb = ttk.Scrollbar(f3, command=self.log.yview)
        sb.pack(side="right", fill="y")
        self.log["yscrollcommand"] = sb.set

        self.status = tk.StringVar(value="Готово.")
        ttk.Label(self, textvariable=self.status, relief="sunken",
                  anchor="w").pack(fill="x", padx=8, pady=(0, 8))

    # ------------------------------------------------------------ утилиты
    def logline(self, s):
        self.q.put(s)

    def _poll_log(self):
        try:
            n = 0
            while n < CHUNK_LOG:
                s = self.q.get_nowait()
                if s is None:  # конец задания
                    self.busy = False
                    self.btn_extract["state"] = "normal"
                    self.btn_import["state"] = "normal"
                    self.btn_refresh["state"] = "normal"
                    self.status.set("Готово.")
                    n += 1
                    continue
                self.log["state"] = "normal"
                self.log.insert("end", s + "\n")
                self.log.see("end")
                self.log["state"] = "disabled"
                n += 1
        except queue.Empty:
            pass
        self.after(150, self._poll_log)

    def _start_job(self, fn, *a):
        if self.busy:
            messagebox.showwarning("Занят", "Дождитесь окончания текущей "
                                            "операции.")
            return
        self.busy = True
        self.btn_extract["state"] = "disabled"
        self.btn_import["state"] = "disabled"
        self.btn_refresh["state"] = "disabled"
        self.status.set("Работаю…")
        threading.Thread(target=fn, args=a, daemon=True).start()

    def _job_done(self, done_msg):
        self.q.put(None)
        self.q.put(done_msg)

    # ------------------------------------------------------------ выбор папок
    def pick_ast_folder(self):
        d = filedialog.askdirectory(title="Папка с файлами .ast (script)")
        if d:
            self.ast_folder.set(d)

    def pick_md_folder(self):
        d = filedialog.askdirectory(title="Папка с правлеными таблицами .md")
        if d:
            self.md_folder.set(d)

    def _find_ast_files(self, folder):
        """Ищет .ast в выбранной папке (на 2 уровня вглубь)."""
        pats = [os.path.join(folder, "*.ast"),
                os.path.join(folder, "*", "*.ast"),
                os.path.join(folder, "*", "*", "*.ast")]
        found = []
        for p in pats:
            found.extend(glob.glob(p))
        return sorted(set(found))

    def _out_dirs(self, ast_files):
        """for_translate и «исправлено» — рядом с папкой .ast файлов
        (если папка называется script/scripts — рядом с ней, т.е. в
        родителе; иначе внутри выбранной папки)."""
        src_dir = os.path.dirname(ast_files[0])
        if os.path.basename(src_dir).lower() in ("script", "scripts"):
            base = os.path.dirname(src_dir)
        else:
            base = src_dir
        return (os.path.join(base, "for_translate"),
                os.path.join(base, "исправлено"))

    # ------------------------------------------------------------ действия
    def do_extract(self):
        folder = self.ast_folder.get().strip()
        if not folder:
            messagebox.showerror("Нет папки", "Сначала выберите папку с "
                                              "файлами .ast.")
            return
        files = self._find_ast_files(folder)
        if not files:
            messagebox.showerror("Пусто", "В выбранной папке (до 2 уровней "
                                          "вглубь) файлы .ast не найдены.")
            return
        outdir = self._out_dirs(files)[0]
        chunk = max(0, int(self.chunk_size.get()))
        self.log["state"] = "normal"
        self.log.insert("end", "=" * 70 + "\nИЗВЛЕЧЕНИЕ: %d файлов .ast -> %s"
                        " (часть по %s строк)\n" % (
                            len(files), outdir,
                            chunk if chunk else "вся таблица"))
        self.log.see("end")
        self.log["state"] = "disabled"

        def job():
            try:
                extract_files(files, outdir, chunk_size=chunk,
                              log=self.logline)
                self._job_done("ИЗВЛЕЧЕНИЕ ЗАВЕРШЕНО. Таблицы в: %s" % outdir)
            except Exception as e:  # noqa: BLE001
                self.logline("ОШИБКА: %r" % e)
                self._job_done("Извлечение упало с ошибкой — см. журнал.")
        self._start_job(job)

    def do_refresh(self):
        folder = self.ast_folder.get().strip()
        if not folder:
            messagebox.showerror("Нет папки", "Сначала выберите папку с "
                                              "файлами .ast.")
            return
        ast_files = self._find_ast_files(folder)
        if not ast_files:
            messagebox.showerror("Пусто", "Файлы .ast не найдены в %s" % folder)
            return
        md_folder = self.md_folder.get().strip() or self._out_dirs(ast_files)[0]
        if not os.path.isdir(md_folder):
            messagebox.showerror("Нет папки", "Папка с таблицами не найдена: "
                                             "%s" % md_folder)
            return
        self.log["state"] = "normal"
        self.log.insert("end", "=" * 70 + "\nОБНОВЛЕНИЕ ШАПОК: %s <- "
                        "персонажи.md + глоссарий.md\n" % md_folder)
        self.log.see("end")
        self.log["state"] = "disabled"

        def job():
            try:
                refresh_files(ast_files, md_folder, log=self.logline)
                self._job_done("ОБНОВЛЕНИЕ ЗАВЕРШЕНО. Таблицы в: %s"
                               % md_folder)
            except Exception as e:  # noqa: BLE001
                self.logline("ОШИБКА: %r" % e)
                self._job_done("Обновление упало с ошибкой — см. журнал.")
        self._start_job(job)

    def do_import(self):
        folder = self.ast_folder.get().strip()
        if not folder:
            messagebox.showerror("Нет папки", "Выберите папку с файлами .ast "
                                             "(та же, что при извлечении).")
            return
        md_folder = self.md_folder.get().strip() or \
            self._out_dirs(self._find_ast_files(folder))[0]
        if not os.path.isdir(md_folder):
            messagebox.showerror("Нет папки", "Папка с таблицами .md не "
                                              "найдена: %s" % md_folder)
            return
        ast_files = self._find_ast_files(folder)
        if not ast_files:
            messagebox.showerror("Пусто", "Файлы .ast не найдены в %s" % folder)
            return
        outdir = self._out_dirs(ast_files)[1]
        os.makedirs(outdir, exist_ok=True)
        names_map = None
        if self.use_names.get():
            np = os.path.join(md_folder, "персонажи.md")
            if os.path.exists(np):
                try:
                    names_map = parse_names_md(np)
                except Exception as e:  # noqa: BLE001
                    self.logline("ОШИБКА чтения персонажи.md: %r" % e)
                if names_map:
                    self.logline("Имена персонажей: %d шт. из %s"
                                 % (len(names_map), np))
            else:
                self.logline("персонажи.md не найден в %s — имена не "
                             "меняются" % md_folder)

        mode = "ПРОВЕРКА (--check)" if self.check_only.get() else "ИМПОРТ"
        # снимаем настройки галочек ЗАРАНЕЕ, в главном потоке: tkinter
        # нельзя трогать из рабочего потока
        opt_allow_missing = self.allow_missing.get()
        opt_force = self.force.get()
        opt_check_only = self.check_only.get()
        self.log["state"] = "normal"
        self.log.insert("end", "=" * 70 + "\n%s: таблицы из %s -> %s\n"
                        % (mode, md_folder, outdir))
        self.log.see("end")
        self.log["state"] = "disabled"

        def job():
            ok = bad = service = 0
            nl_total = 0   # переносы строк по всем файлам (итоговый лог)
            for ast_path in ast_files:
                base = os.path.splitext(os.path.basename(ast_path))[0]
                md_files = sorted(glob.glob(os.path.join(
                    md_folder, base + "_вычитка*.md")))
                if not md_files:
                    # нет таблицы: либо служебный файл (0 реплик), либо
                    # таблица потерялась — различаем по содержимому
                    try:
                        n_rows = len(get_dialogue_rows(ast_path)[0])
                    except Exception:  # noqa: BLE001
                        n_rows = -1
                    if n_rows == 0:
                        self.logline("%s — служебный файл (реплик нет), "
                                     "пропущен" % base)
                        service += 1
                    else:
                        self.logline("%s: таблиц вычитки не найдено, хотя в "
                                     "файле %s реплик — ПРОВЕРЬТЕ"
                                     % (base, n_rows if n_rows >= 0 else "?"))
                        bad += 1
                    continue
                md_rows = {}
                dup = []
                for mdf in md_files:
                    part = parse_review_md(mdf)
                    for rid, v in part.items():
                        if rid in md_rows:
                            dup.append(rid)
                        md_rows[rid] = v
                if dup:
                    self.logline("%s: ЖЁСТКАЯ ОШИБКА — ID в нескольких "
                                 "кусках: %s" % (base, ", ".join(dup[:5])))
                    bad += 1
                    continue
                self.logline("— %s: таблиц %d (строк %d)"
                             % (base, len(md_files), len(md_rows)))
                if opt_check_only:
                    out_p = None
                else:
                    out_p = os.path.join(outdir, base + ".ast")
                try:
                    res = import_one(ast_path, md_rows, out_path=out_p,
                                     names_map=names_map,
                                     allow_missing=opt_allow_missing,
                                     force=opt_force,
                                     check_only=opt_check_only,
                                     log=self.logline)
                except Exception as e:  # noqa: BLE001
                    self.logline("ОШИБКА при %s: %r" % (base, e))
                    bad += 1
                    continue
                nl_total += res.get("newlines", 0)
                if res["ok"]:
                    ok += 1
                else:
                    bad += 1
            self.logline("Переносов строк по всем файлам: %d" % nl_total)
            self._job_done("%s ЗАВЕРШЕНО: успешно %d, с проблемами %d, "
                           "служебных пропущено %d. Результат в: %s"
                           % (mode, ok, bad, service, outdir))
        self._start_job(job)


if __name__ == "__main__":
    app = App()
    app.mainloop()
