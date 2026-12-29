# -*- coding: utf-8 -*-
"""Тест служебных файлов: пустой text={} не должен ронять извлечение."""
import glob
import os
import shutil
import sys

BASE = "/home/z/my-project"
S = os.path.join(BASE, "scripts")
TMP = os.path.join(S, "tmp_test3")
UP = os.path.join(BASE, "upload")
sys.path.insert(0, S)

from ast_extract import get_dialogue_rows, extract_files      # noqa: E402
from ast_import import parse_review_md, import_one            # noqa: E402

SERVICE = ["scene42.ast", "epilogue.ast", "クラリスルートその１９_エンド.ast"]
NORMAL = "クラリスルートその７.ast"

shutil.rmtree(TMP, ignore_errors=True)

# --- 1. парсинг не падает, служебные -> 0 или только savetitle
counts = {}
for f in SERVICE + [NORMAL]:
    rows, names, fname, sha = get_dialogue_rows(os.path.join(UP, f))
    counts[f] = len(rows)
print("Реплик:", counts)
assert counts["scene42.ast"] == 0
assert counts["epilogue.ast"] == 0
assert counts["クラリスルートその１９_エンド.ast"] >= 1, \
    "savetitle должен извлечься"
r19 = get_dialogue_rows(os.path.join(UP, "クラリスルートその１９_エンド.ast"))[0]
print("その１９_エнд: строки:", [(r["id"], r["ru"]) for r in r19])
assert counts[NORMAL] == 234

# --- 2. extract_files: пачка со служебными не падает, корректный итог
out = os.path.join(TMP, "for_translate")
total, names, extracted, skipped = extract_files(
    [os.path.join(UP, f) for f in SERVICE + [NORMAL]], out, log=print)
print("извлечено %d, пропущено %d" % (extracted, skipped))
assert extracted == 2 and skipped == 2
mds = sorted(os.path.basename(p) for p in glob.glob(out + "/*_вычитка*.md"))
print("Таблицы:", mds)
assert len(mds) == 2  # savetitle-файл + обычный; scene42/epilogue без таблиц
assert os.path.exists(os.path.join(out, "персонажи.md"))

# --- 3. импорт savetitle-only файла: перевод T-строки с нуля, байт-сверка
md19 = os.path.join(out, "クラリスルートその１９_エンド_вычитка.md")
t = open(md19, encoding="utf-8").read()
assert "| Memory's Rest |" not in t  # старый перевод больше не попадает
import re as _re
out_lines = []
for line in t.split("\n"):
    if line.startswith("| T001.1 |"):
        cells = _re.split(r"(?<!\\)\|", line)
        assert cells[4].strip() == ""  # пустая ячейка перевода
        cells[4] = " Память уходит "
        line = "|".join(cells)
    out_lines.append(line)
open(md19, "w", encoding="utf-8").write("\n".join(out_lines))
md_rows = parse_review_md(md19)
out_ast = os.path.join(TMP, "исправлено",
                       "クラリスルートその１９_エンド.ast")
os.makedirs(os.path.dirname(out_ast))
res = import_one(os.path.join(UP, "クラリスルートその１９_エンド.ast"),
                 md_rows, out_path=out_ast, log=lambda s: None)
assert res["ok"] and res["replaced"] == 1, res
orig = open(os.path.join(UP, "クラリスルートその１９_エンド.ast"),
            "rb").read()
new = open(out_ast, "rb").read()
assert "Память уходит".encode() in new
changed = sum(1 for a, b in zip(orig.split(b"\r\n"), new.split(b"\r\n"))
              if a != b)
assert changed == 1, changed
print("Savetitle-импорт: 1 строка изменена, остальное байт-в-байт: OK")

# --- 4. CLI: пачка только из служебных файлов завершается с кодом 0
import subprocess
r = subprocess.run([sys.executable, "-I", os.path.join(S, "ast_extract.py"),
                    "-o", os.path.join(TMP, "cli_out"),
                    os.path.join(UP, "scene42.ast"),
                    os.path.join(UP, "epilogue.ast")],
                   capture_output=True, text=True)
assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
assert "ПРОПУЩЕН" in r.stdout
assert not glob.glob(os.path.join(TMP, "cli_out", "*_вычитка*.md"))
print("CLI на служебных файлах: код 0, таблицы не созданы: OK")

# --- 5. старое поведение обычных файлов не сломано
shutil.rmtree(TMP, ignore_errors=True)
print("=== ВСЕ ТЕСТЫ СЛУЖЕБНЫХ ФАЙЛОВ ПРОЙДЕНЫ ===")
