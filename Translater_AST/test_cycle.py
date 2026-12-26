# -*- coding: utf-8 -*-
"""Полный цикл: extract -> перевод с нуля -> import -> проверки."""
import os
import re
import shutil
import subprocess
import sys

BASE = "/home/z/my-project"
UP = os.path.join(BASE, "upload", "クラリスルートその７.ast")
TMP = os.path.join(BASE, "scripts", "tmp_test")
PY = sys.executable


def run(*argv, expect_rc=0):
    r = subprocess.run([PY, "-I"] + list(argv), capture_output=True,
                       text=True, cwd=BASE)
    if r.returncode != 0 and expect_rc == 0:
        print("=== FAIL:", " ".join(argv))
        print(r.stdout[-3000:])
        print(r.stderr[-2000:])
        sys.exit(1)
    return r


def fill_ru(md_text, rid, new_ru):
    """Заполняет пустую ячейку «Русский» строки с данным ID."""
    out, done = [], False
    for line in md_text.split("\n"):
        if line.startswith("| %s |" % rid):
            cells = re.split(r"(?<!\\)\|", line)
            cells[4] = " %s " % new_ru
            line = "|".join(cells)
            done = True
        out.append(line)
    assert done, "строка %s не найдена" % rid
    return "\n".join(out)


def fill_ja(md_text, rid, new_ja):
    out, done = [], False
    for line in md_text.split("\n"):
        if line.startswith("| %s |" % rid):
            cells = re.split(r"(?<!\\)\|", line)
            cells[3] = " %s " % new_ja
            line = "|".join(cells)
            done = True
        out.append(line)
    assert done, "строка %s не найдена" % rid
    return "\n".join(out)


os.makedirs(TMP, exist_ok=True)
md = os.path.join(TMP, "review.md")
names = os.path.join(TMP, "names.md")

# --- 1. извлечение
r = run(os.path.join(BASE, "scripts", "ast_extract.py"),
        "-o", TMP, UP)
print(r.stdout)
assert os.path.exists(md := os.path.join(TMP,
                       "クラリスルートその７_вычитка.md"))
shutil.copy(md, md + ".orig")
shutil.copy(os.path.join(TMP, "персонажи.md"), names)

txt = open(md, encoding="utf-8").read()
# режим «перевод с нуля»: колонка «Русский» пустая
assert "| 見知らぬ天井が目の前にあった。 |  |" in txt
print("TEST 0 (колонка «Русский» пустая при извлечении): OK")

# --- 2. TEST A: импорт нетронутой (пустой) таблицы -> выход байт-в-байт
out_a = os.path.join(TMP, "out_a.ast")
r = run(os.path.join(BASE, "scripts", "ast_import.py"), UP, md,
        "-o", out_a)
print(r.stdout[-600:])
same = open(UP, "rb").read() == open(out_a, "rb").read()
print("TEST A (пустой перевод = no-op импорт байт-в-байт):",
      "OK" if same else "FAIL")
assert same, "no-op импорт изменил файл!"
assert "не переведено (пусто) 234" in r.stdout

# --- 3. TEST B: переводим 2 строки, импортируем, сверяем
txt = fill_ru(txt, "K001.1", "Передо мной был незнакомый потолок. (правка1)")
txt = fill_ru(txt, "K011.1", "…Не смотри на меня.")
open(md, "w", encoding="utf-8").write(txt)  # перевод на диск перед импортом
out_b = os.path.join(TMP, "out_b.ast")
r = run(os.path.join(BASE, "scripts", "ast_import.py"), UP, md,
        "-o", out_b, "--names", names)
print(r.stdout[-800:])
orig, new = open(UP, "rb").read(), open(out_b, "rb").read()
assert orig != new, "TEST B: правки не попали в файл"
changed = sum(1 for a, b in zip(orig.split(b"\r\n"), new.split(b"\r\n"))
              if a != b)
print("TEST B: изменённых строк в файле: %d (ожидали 2)" % changed)
assert changed == 2
# правка1 и … должны быть в новом файле
assert "правка1)".encode() in new
assert "…Не смотри".encode() in new
# нетронутые строки остались
assert "Почувствовав мягкое тепло".encode() in new
print("TEST B (частичный перевод с нуля): OK")

# --- 4. TEST C: битая таблица должна ловиться
# 4a: удалим строку K003
bad1 = "\n".join(l for l in txt.split("\n") if not l.startswith("| K003.1"))
open(os.path.join(TMP, "bad1.md"), "w", encoding="utf-8").write(bad1)
r = run(os.path.join(BASE, "scripts", "ast_import.py"), UP,
        os.path.join(TMP, "bad1.md"), "-o", os.path.join(TMP, "x.ast"),
        expect_rc=1)
assert "нет в таблице" in r.stdout
print("TEST C1 (пропавшая строка ловится): OK")

# 4b: непарные скобки + CJK + markdown + копия ja
bad2 = fill_ru(txt, "K003.1", "Не смотри на меня 「")
bad2 = fill_ru(bad2, "K004.1", "Передо мной был **потолок**.")
bad2 = fill_ru(bad2, "K005.1", "我坐起来了。")
bad2 = fill_ru(bad2, "K006.1", "Не важно, что здесь написано по-японски —"
               " проверяем копию: " )  # заменим ниже на ja-копию
# для «копия ja»: берём ja строку K006.1 из таблицы и вставляем как перевод
for line in bad2.split("\n"):
    if line.startswith("| K006.1 |"):
        ja = re.split(r"(?<!\\)\|", line)[3].strip()
        bad2 = fill_ru(bad2, "K006.1", ja)
        break
open(os.path.join(TMP, "bad2.md"), "w", encoding="utf-8").write(bad2)
r = run(os.path.join(BASE, "scripts", "ast_import.py"), UP,
        os.path.join(TMP, "bad2.md"), "-o", os.path.join(TMP, "x2.ast"),
        expect_rc=1)
for frag in ("непарные скобки", "жирный Markdown", "CJK-символ",
             "совпадает с японским"):
    assert frag in r.stdout, "не поймали: " + frag
print("TEST C2 (скобки/CJK/markdown/копия ja ловятся): OK")

# 4c: изменённый японский в таблице (чужой файл)
bad3 = fill_ja(txt, "K001.1", "別の天井だった。")
open(os.path.join(TMP, "bad3.md"), "w", encoding="utf-8").write(bad3)
r = run(os.path.join(BASE, "scripts", "ast_import.py"), UP,
        os.path.join(TMP, "bad3.md"), "-o", os.path.join(TMP, "x3.ast"),
        expect_rc=1)
assert "японский текст в таблице не совпадает" in r.stdout
print("TEST C3 (несовпадение ja ловится): OK")

# --- 5. TEST D: имена персонажей
nd = open(names, encoding="utf-8").read()
old_row = None
for line in nd.split("\n"):
    if line.startswith("| ルカ |"):
        old_row = line
        break
assert old_row is not None
cells = re.split(r"(?<!\\)\|", old_row)
cells[6], cells[7], cells[8] = " Ж ", " Рука ", " главная героиня "
nd = nd.replace(old_row, "|".join(cells))
open(names, "w", encoding="utf-8").write(nd)
out_d = os.path.join(TMP, "out_d.ast")
r = run(os.path.join(BASE, "scripts", "ast_import.py"), UP, md,
        "-o", out_d, "--names", names)
assert 'name={name="ルカ",ja="ルカ",en="Рука"'.encode() in open(out_d, "rb").read()
cnt = open(out_d, "rb").read().decode().count('en="Рука"')
print("TEST D (подстановка имён): OK, заменено имен: %d (ожидали 55)" % cnt)
assert cnt == 55

shutil.rmtree(TMP, ignore_errors=True)
print("\n=== ВСЕ ТЕСТЫ ПРОЙДЕНЫ ===")
