# -*- coding: utf-8 -*-
"""
ast_extract.py — извлечение реплик из файлов сценария .ast для вычитки.

Использование:
    python ast_extract.py -o ВЫХОДНАЯ_ПАПКА файл1.ast [файл2.ast ...]

Создаёт:
    <имя_файла>_вычитка.md    — таблица ID | Автор | Японский | Русский | Китайский
    персонажи.md              — общий список персонажей (merged по всем файлам),
                                с колонкой пола (заполняется вручную)

В таблице вычитки правится ТОЛЬКО колонка «Русский (править)».
Японский и Китайский служат эталоном: при импорте они сверяются,
чтобы не импортировать правки в чужой/изменённый файл.
"""
import argparse
import hashlib
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from astlib import parse_ast, literals_by_path

# ---------------------------------------------------------------- утилиты

def md_escape_cell(s):
    """Значение строки -> безопасная ячейка таблицы Markdown (одна строка)."""
    s = s.replace("\\", "\\\\")      # сначала бэкслеши: \n файла -> \\n
    s = s.replace("|", "\\|")
    s = s.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
    s = s.replace("<br>", "\\<br>")  # не даём ячейке сломаться об html-тег
    return s


def md_unescape_cell(s):
    """Обратное преобразование ячейки -> значение строки."""
    s = s.replace("<br>", "\\n")     # если ИИ вернул <br>, трактуем как перенос
    s = s.replace("\\<br>", "<br>")
    # раскрываем экранирование в обратном порядке: \\ -> плейсхолдер -> \n -> |
    s = s.replace("\\\\", "\x00")
    s = s.replace("\\n", "\n")
    s = s.replace("\\|", "|")
    s = s.replace("\x00", "\\")
    return s


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# счётчик «слов» для оценки объёма текста: знаки CJK (японские слоги
# и иероглифы) считаются по одному, слова латиницей/кириллицей/цифры —
# как последовательности буквенных символов
WORD_RE = re.compile(r"[0-9A-Za-zЁёА-Яа-я]+|[\u3040-\u30FF\u3400-\u4DBF"
                     r"\u4E00-\u9FFF\uF900-\uFAFF\uFF66-\uFF9F]")


def count_words(text):
    """Число слов в строке (CJK — по одному на знак, прочее — по токенам)."""
    return len(WORD_RE.findall(text))


# ---------------------------------------------------------------- разбор ast

def get_dialogue_rows(ast_path):
    """Возвращает (строки_таблицы, имена_персонажей, имя_файла, sha256).

    row = dict(id, block_no, speaker_ja, speaker_en, ja, ru, cn,
               lit_offset, lit_end, lit_value)
    ВАЖНО: для корректных смещений литерал ищется по точному пути в дереве.
    """
    root, literals, text = parse_ast(ast_path)
    by_path = literals_by_path(literals)
    inner = root["ast"]
    text_table = inner.get("text")
    # ВАЖНО: у служебных файлов text={} пустой — парсер возвращает его
    # как пустой СПИСОК. Это не ошибка: просто нет реплик (block_keys=[]),
    # файл вернётся с 0 строк (и, возможно, с savetitle-строкой).
    if not isinstance(text_table, dict):
        text_table = {}

    # блоки: ключи ('idx', N)
    block_keys = sorted([k for k in text_table if isinstance(k, tuple)
                         and k[0] == "idx"], key=lambda k: k[1])

    rows = []
    names = {}   # ja -> {en, cn, tw, count}
    for bkey in block_keys:
        n = bkey[1]
        block = text_table[bkey]
        if not isinstance(block, dict):
            continue
        speaker_ja = speaker_en = None
        name_paths = {}
        if isinstance(block.get("name"), dict):
            nm = block["name"]
            speaker_ja = nm.get("name") or nm.get("ja")
            speaker_en = nm.get("en")
            name_paths = {"en": (("ast", "text", bkey, "name", "en"),)}
            rec = names.setdefault(speaker_ja, {"en": {}, "cn": {}, "tw": {},
                                                "count": 0})
            for lang in ("en", "cn", "tw"):
                if nm.get(lang):
                    rec[lang].setdefault(nm[lang], 0)
                    rec[lang][nm[lang]] += 1
            rec["count"] += 1
        for lang_i, lang in enumerate(("ja", "en", "cn")):
            pass  # (заглушка для читаемости; реальные строки берём ниже)

        # строки каждого языка — плоский список страниц
        flat = {}
        paths = {}
        for lang in ("ja", "en", "cn"):
            arr = block.get(lang, [])
            seq, spath = [], []
            page_no = 0
            for page in arr:
                if isinstance(page, list):
                    for s_i, s in enumerate(page):
                        seq.append(s)
                        spath.append(("ast", "text", bkey, lang,
                                      ("idx", page_no), ("idx", s_i)))
                    page_no += 1
                else:  # строка без обёртки-страницы
                    seq.append(page)
                    spath.append(("ast", "text", bkey, lang,
                                  ("idx", page_no)))
                    page_no += 1
            flat[lang], paths[lang] = seq, spath

        length = max(len(flat.get(l, [])) for l in ("ja", "en", "cn")) or 1
        for i in range(length):
            def gv(lang):
                seq = flat.get(lang, [])
                return seq[i] if i < len(seq) else None
            row_id = "K%03d.%d" % (n, i + 1)
            lit = by_path.get(paths["en"][i]) if i < len(paths["en"]) else None
            if lit is None:
                # en-строки нет — брать нечего (нечего и править)
                continue
            rows.append({
                "id": row_id,
                "block": n,
                "speaker_ja": speaker_ja,
                "speaker_en": speaker_en,
                "ja": gv("ja") or "",
                # режим «перевод с нуля»: старый (испорченный) перевод
                # в таблицу не попадает, колонка остаётся пустой;
                # оригинал сохраняется в ru_old для предупреждений импорта
                "ru": "",
                "ru_old": gv("en") or "",
                "cn": gv("cn") or "",
                "lit_start": lit.start,
                "lit_end": lit.end,
                "lit_value": lit.value,
            })

    # savetitle (заголовок сохранения) — первый блок с командой savetitle
    top_keys = [k for k in inner if isinstance(k, tuple) and k[0] == "idx"]
    for k in sorted(top_keys, key=lambda k: k[1]):
        cmd_table = inner[k]
        if isinstance(cmd_table, list):
            cmd_items = list(enumerate(cmd_table))
        elif isinstance(cmd_table, dict):
            cmd_items = [v for kk, v in cmd_table.items()
                         if isinstance(kk, tuple) and kk[0] == "idx"]
            cmd_items = list(enumerate(cmd_items))
        else:
            continue
        for ci, cmd in cmd_items:
            if isinstance(cmd, dict) and cmd.get(("idx", 0)) == "savetitle":
                tt, te, tc = cmd.get("text"), cmd.get("en"), cmd.get("cn")
                lit = by_path.get(("ast", k, ("idx", ci), "en"))
                if lit is not None and (te is not None):
                    rows.append({
                        "id": "T%03d.1" % (len([r for r in rows
                                                if r["id"][0] == "T"]) + 1),
                        "block": -1,
                        "speaker_ja": None,
                        "speaker_en": None,
                        "ja": tt if tt is not None else te,
                        "ru": "",
                        "ru_old": te or "",
                        "cn": tc if tc is not None else "",
                        "lit_start": lit.start,
                        "lit_end": lit.end,
                        "lit_value": lit.value,
                        "note": "заголовок сохранения — savetitle",
                    })
                break

    return rows, names, os.path.basename(ast_path), sha256_file(ast_path)


# ---------------------------------------------------------------- вывод .md

DEFAULT_GLOSSARY = """\
# Глоссарий и обязательные правила (для всех файлов)

## Валюта и числа — СТАРЫЙ ПЕРЕВОД СДЕЛАН С АНГЛИЙСКОГО, ЧИСЛА ИСКАЖЕНЫ
- Валюта — японские ЙЕНЫ (円). Никаких «долларов», «баксов», «$», «цент».
- Не меняйте разряды сумм: ３万 = 30 000 йен, １００万 = 1 миллион йен,
  ６４万８０００円 = 648 000 йен, １０００円 = 1000 йен.
- Полноширинные цифры (１, ３, １００…) записывайте обычными арабскими
  цифрами по-русски.

## Место действия и термины
- Рука — детектив, работает в ПОЛИЦИИ (警察, 警察署): «полиция»,
  «полицейский», «участок». НЕ «агентство», НЕ «контора», НЕ «офис».
- 先輩 / 前辈 — «сэмпай» (Кларис так обращается к Руке); старший коллега.
- ピクシー — пикси (раса фей); ストライコス — Стрихос; メリッサ — Мелисса.
  Имена персонажей и названия рас не переводить и не искажать.

## Род и обращения (сверять по китайской колонке!)
- Повествование без автора («—») — по умолчанию от первого лица от имени
  Руки (мужской род), если из контекста не следует иное.
- Рука говорит грубовато и по-мужски (あんた, オレ); Кларис — вежливо
  (です/ます), обращается к Руке уважительно («Вы», «сэмпай»).
- Если род или обращение в японской строке не видны — ищите подсказку в
  китайской колонке: 前辈 = «сэмпай/старший», 你 = «ты», 您 = «Вы».

## Смысл — старый перевод в игре сделан с английского и врёт
- Переводите с ЯПОНСКОГО с нуля; китайский столбец — контроль смысла,
  рода и обращений.
- Примеры искажений старого перевода: ガセ (фейк/дезинформация) переводилось
  как «Вы уверены?»; 箱 (коробка) — как «банку»; 一発逆転 (разом перевернуть
  ситуацию) — потеряно; ３万 превращалось в «300 баксов»; смыслы предложений
  менялись на противоположные.
"""


def write_glossary_template(path):
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(DEFAULT_GLOSSARY)


def read_glossary(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return None


def author_display(row, chars_map=None):
    """Автор для колонки «Автор»: имя + пол (если есть в персонажи.md),
    для реплик без автора — рассказчик из персонажи.md (если указан)."""
    if row["speaker_ja"] or row["speaker_en"]:
        name = row["speaker_en"] or ("(неизвестный: %s)" % row["speaker_ja"])
        if chars_map:
            info = chars_map.get(row["speaker_ja"] or "")
            if info and info["пол"] in ("М", "Ж"):
                return "%s (%s)" % (name, info["пол"])
        return name
    if chars_map:
        n = chars_map.get("（рассказчик）")
        if n and (n["пол"] in ("М", "Ж") or n["new"]):
            who = n["new"] or "неизвестен"
            pol = " (%s)" % n["пол"] if n["пол"] in ("М", "Ж") else ""
            return "— [Рассказчик: %s%s]" % (who, pol)
    return "—"


def build_context(rows, n_prev=2, max_len=150):
    """Для каждой строки — текст предыдущих n_prev реплик (японский,
    с ID и автором). Возвращает список той же длины, что rows."""
    ctxs = []
    for i in range(len(rows)):
        parts = []
        for p in rows[max(0, i - n_prev):i]:
            t = p["ja"]
            if len(t) > max_len:
                t = t[:max_len] + "…"
            author = p["speaker_en"] or ("(неизв.)" if p["speaker_ja"]
                                         else "—")
            parts.append("[%s %s] %s" % (p["id"], author, t))
        ctxs.append(" // ".join(parts) if parts else "—")
    return ctxs


def build_chars_section(rows, chars_map):
    """Справочник родов и обращений для шапки файла: персонажи, которые
    реально встречаются в этом файле (+ рассказчик), с данными из
    персонажи.md."""
    names = {}
    for r in rows:
        if r["speaker_ja"]:
            names.setdefault(r["speaker_ja"], 0)
            names[r["speaker_ja"]] += 1
    pol_word = {"М": "мужской род (М)", "Ж": "женский род (Ж)"}
    lines = []
    n = (chars_map or {}).get("（рассказчик）")
    if n and (n["пол"] in pol_word or n["new"] or n["note"]):
        who = n["new"] or "рассказчик"
        if n["пол"] in pol_word:
            line = ("- **Повествование («—»)** — от первого лица от имени "
                    "**%s (%s)**: %s." % (who, n["пол"], pol_word[n["пол"]]))
        else:
            line = "- **Повествование («—»)** — рассказчик: **%s** " \
                   "(пол не указан)." % who
        if n["note"]:
            line = line.rstrip(".") if line.endswith(".") else line
            line += ". " + n["note"]
        lines.append(line)
    for ja, cnt in sorted(names.items(), key=lambda kv: -kv[1]):
        en = next((r["speaker_en"] for r in rows
                   if r["speaker_ja"] == ja and r["speaker_en"]), None)
        disp = en or ja
        info = (chars_map or {}).get(ja)
        if info and info["пол"] in pol_word:
            s = "- **%s**: %s" % (disp, pol_word[info["пол"]])
            extra = []
            if info["new"]:
                extra.append("имя в русской версии: «%s»" % info["new"])
            if info["note"]:
                extra.append(info["note"])
            if extra:
                s += "; " + "; ".join(extra)
            lines.append(s + ".")
        elif info and info["note"]:
            lines.append("- **%s**: %s." % (disp, info["note"]))
        else:
            lines.append("- **%s**: пол не указан — заполните в "
                         "персонажи.md и запустите «Обновить шапки»."
                         % disp)
    return lines


def parse_characters_md(path):
    """Читает персонажи.md -> dict: ключ (японское имя или «（рассказчик）»)
    -> dict(пол, new, note)."""
    out = {}
    try:
        f = open(path, "r", encoding="utf-8")
    except FileNotFoundError:
        return out
    with f:
        for line in f:
            line = line.rstrip("\n").rstrip("\r")
            if not line.startswith("|") or "---" in line:
                continue
            cells = re.split(r"(?<!\\)\|", line)
            cells = [c.strip() for c in cells]
            if len(cells) < 9:
                continue
            key = md_unescape_cell(cells[1])
            if key in ("Японское имя", ""):
                continue
            out[key] = {
                "пол": md_unescape_cell(cells[6]).strip(),
                "new": md_unescape_cell(cells[7]).strip(),
                "note": md_unescape_cell(cells[8]).strip(),
            }
    return out


def write_review_md(out_path, rows, fname, sha, part_no=None, part_total=None,
                    chars_map=None, glossary=None, context=None):
    n_named = len([r for r in rows if r["speaker_ja"]])
    buf = io.StringIO()
    if part_no is not None:
        buf.write("<!-- ast_extract | файл: %s | sha256: %s | часть %d/%d -->\n"
                  % (fname, sha, part_no, part_total))
        buf.write("\n# Вычитка перевода: %s — часть %d из %d\n\n"
                  % (fname, part_no, part_total))
    else:
        buf.write("<!-- ast_extract | файл: %s | sha256: %s -->\n" % (fname, sha))
        buf.write("\n# Вычитка перевода: %s\n\n" % fname)
        buf.write("Реплик: **%d** (с автором: %d, от рассказчика: %d).\n\n"
                  % (len(rows), n_named, len(rows) - n_named))
    buf.write("**Правила (важно):**\n")
    buf.write("\n")
    buf.write("1. Заполните **только** колонку «Русский (перевод)» — "
              "переводите с японского С НУЛЯ. Старого перевода в таблице "
              "нет (текущий перевод в игре сделан с английского и "
              "испорчен: см. глоссарий ниже).\n")
    buf.write("2. Не меняйте ID и колонки «Автор», «Японский», «Китайский», "
              "«Контекст» — по ним импорт сверяет, что перевод относится "
              "к этому файлу.\n")
    buf.write("3. Если в японском тексте есть `…`,`—` "
              "обычно их стоит сохранить в русском тоже. Служебный "
              "перенос строки `\\n` (принудительный перенос в игре) "
              "ставьте там, где длинные реплики нужно разбить, ориентируясь "
              "на японский текстбокс. Символ `|` пишите как `\\|`; текст "
              "в ячейке — одной строкой.\n")
    buf.write("4. Строку можно оставить пустой — тогда в игре останется "
              "старый перевод (удобно для частичного перевода).\n")
    buf.write("5. **Переводите по японской колонке**, китайскую используйте "
              "как контроль смысла и обращений: если в японской реплике "
              "не виден род/обращение, сверяйте по китайской (前辈 = "
              "«сэмпай», 你/您 = «ты»/«Вы»). Контекстные реплики справа "
              "помогают не потерять нить разговора.\n")
    buf.write("6. Валюта — японские йены, разряды сумм не менять, "
              "имена и термины — по глоссарию ниже.\n\n")

    if chars_map:
        sec = build_chars_section(rows, chars_map)
        if sec:
            buf.write("**Справочник родов и обращений для этого файла "
                      "(строго соблюдать):**\n\n")
            for line in sec:
                buf.write(line + "\n")
            buf.write("\n")

    if glossary:
        buf.write("---\n\n")
        buf.write(glossary)
        buf.write("\n\n---\n\n")

    buf.write("| ID | Автор | Японский (оригинал) | Русский (перевод, "
              "заполнить) | Китайский (справка) | "
              "Контекст (2 предыдущие реплики) |\n")
    buf.write("|----|-------|---------------------|-------------------|"
              "---------------------|----------------------------------|\n")
    for i, r in enumerate(rows):
        author = author_display(r, chars_map)
        note = ""
        if r.get("note"):
            note = " *(%s)*" % r["note"]
        ctx = context[i] if context is not None and i < len(context) else "—"
        buf.write("| %s | %s%s | %s | %s | %s | %s |\n" % (
            r["id"], author, note,
            md_escape_cell(r["ja"]),
            md_escape_cell(r["ru"]),
            md_escape_cell(r["cn"]),
            md_escape_cell(ctx),
        ))
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(buf.getvalue())


def _clean_variants(variants):
    """Убирает пустые строки и заглушки «неопознанный» (？？？, ? и т.п.)
    из списка вариантов имени. Возвращает очищенный dict вариант->счётчик."""
    out = {}
    for v, c in variants.items():
        v = (v or "").strip()
        if not v:
            continue
        if all(ch in "？?―—…－–" for ch in v):
            continue
        out[v] = out.get(v, 0) + c
    return out


def write_characters_md(out_path, all_names, preserve_path=None):
    """all_names: ja -> {en:{variant:count}, cn:{...}, tw:{...}, count}.
    preserve_path: существующий персонажи.md — заполненные пользователем
    колонки (Пол/Имя/Примечания) переносятся в новый файл, чтобы
    пересоздание списка не затирало работу."""
    prev = parse_characters_md(preserve_path) \
        if preserve_path and os.path.exists(preserve_path) else {}
    buf = io.StringIO()
    buf.write("<!-- ast_extract | общий список персонажей -->\n")
    buf.write("\n# Персонажи (заполните Пол, при желании Имя и Примечания, "
              "затем нажмите «Обновить шапки»)\n\n")
    buf.write("«Пол» (`М`/`Ж`) — попадает в колонку «Автор» каждой таблицы "
              "и в справочник родов в шапке. «Имя для русской версии»: "
              "пусто — в игре останется английское имя; вписали — будет "
              "подставлено во все реплики персонажа при импорте. "
              "«Обращения и примечания» — свободная строка, попадёт в "
              "справочник в шапке каждого файла (обращения, манера речи, "
              "кто кому на «ты»). Строка «（рассказчик）» — заполните, КТО "
              "ведёт повествование (обычно Рука) и его пол — это покажет "
              "рассказчика как «— [Рассказчик: Ruka (М)]».\n\n")
    buf.write("В колонке «Сейчас в игре (en)» показано ОСНОВНОЕ имя "
              "(самое частое). Если имя меняется по сценам (личина, "
              "флешбэк, «неопознанный»), остальные варианты перечислены "
              "в примечаниях. Заглушки вида «？？?» не показываются. "
              "Уже заполненные вами Пол/Имя/Примечания сохраняются при "
              "пересоздании списка.\n\n")
    buf.write("После заполнения запустите «Обновить шапки и авторов» в "
              "программе — шапки и колонки «Автор» обновятся во всех "
              "таблицах, уже сделанный перевод сохранится.\n\n")
    buf.write("| Японское имя | Сейчас в игре (en) | 简体中文 | 繁體中文 | "
              "Реплик | Пол (М/Ж) | Имя для русской версии | "
              "Обращения и примечания (попадут в шапку файлов) |\n")
    buf.write("|----|----|----|----|----|----|----|----|\n")
    n = prev.get("（рассказчик）", {})
    buf.write("| （рассказчик） | — | — | — | — | %s | %s | %s |\n"
              % (n.get("пол") or "?", n.get("new") or "",
                 n.get("note") or
                 "укажите, кто ведёт повествование (обычно Рука), и его пол; "
                 "примечания о манере повествования"))
    for ja, rec in sorted(all_names.items(),
                          key=lambda kv: -kv[1]["count"]):
        en_vars = _clean_variants(rec["en"])
        cn_vars = _clean_variants(rec["cn"])
        tw_vars = _clean_variants(rec["tw"])
        en = max(en_vars, key=en_vars.get) if en_vars else ""
        cn = max(cn_vars, key=cn_vars.get) if cn_vars else ""
        tw = max(tw_vars, key=tw_vars.get) if tw_vars else ""
        note_extra = ""
        if len(en_vars) > 1:
            others = ", ".join("%s×%d" % (v, c) for v, c in
                               sorted(en_vars.items(), key=lambda kv: -kv[1])
                               if v != en)
            note_extra = ("имя в игре меняется по сценам (%s) — решите, "
                          "какое оставить, или используйте основное"
                          % others)
        old = prev.get(ja, {})
        pol = old.get("пол") or "?"
        new = old.get("new") or ""
        # маркер «варианты различаются!» был машинным мусором старого
        # формата — при переносе не сохраняем (варианты теперь считаются
        # заново и попадают в примечания отдельно)
        note = (old.get("note") or "").replace(
            "**варианты различаются!**", "")
        note = re.sub(r"[;,\s]+$", "", note).strip()
        if note and note_extra:
            note = note + "; " + note_extra
        elif note_extra:
            note = note_extra
        buf.write("| %s | %s | %s | %s | %d | %s | %s | %s |\n"
                  % (md_escape_cell(ja), md_escape_cell(en),
                     md_escape_cell(cn), md_escape_cell(tw),
                     rec["count"], md_escape_cell(pol),
                     md_escape_cell(new), md_escape_cell(note)))
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(buf.getvalue())


# ---------------------------------------------------------------- main

def extract_files(files, outdir, chunk_size=0, chars_map=None,
                  glossary_path=None, log=print):
    """Извлекает реплики из всех файлов. Возвращает (всего_реплик,
    все_имена_персонажей, извлечено_файлов, пропущено_файлов).
    При chunk_size > 0 каждая таблица режется на части по chunk_size
    строк: <имя>_вычитка_01из03.md и т.д.
    Служебные файлы без реплик (пустой text={}) пропускаются; ошибка
    на одном файле не останавливает пачку.
    В шапку каждой таблицы вставляется глоссарий (файл глоссарий.md в
    outdir; при отсутствии создаётся шаблон). Если в outdir уже есть
    заполненный персонажи.md — пол и обращения попадают в шапку и
    колонку «Автор»."""
    os.makedirs(outdir, exist_ok=True)
    if glossary_path is None:
        glossary_path = os.path.join(outdir, "глоссарий.md")
    write_glossary_template(glossary_path)
    glossary = read_glossary(glossary_path)
    if chars_map is None:
        cm_path = os.path.join(outdir, "персонажи.md")
        if os.path.exists(cm_path):
            chars_map = parse_characters_md(cm_path)
            if chars_map:
                log("персонажи.md найден (%d записей) — пол и обращения "
                    "попадут в шапки" % len(chars_map))
    all_names = {}
    total_rows = 0
    total_words = 0
    extracted = skipped = 0
    for path in files:
        base = os.path.splitext(os.path.basename(path))[0]
        try:
            rows, names, fname, sha = get_dialogue_rows(path)
        except Exception as e:  # noqa: BLE001
            log("!! %s: ошибка чтения (%r) — ПРОПУЩЕН, идём дальше"
                % (os.path.basename(path), e))
            skipped += 1
            continue
        if not rows:
            log("%s — служебный файл, реплик нет: ПРОПУЩЕН" % fname)
            skipped += 1
            continue
        for ja, rec in names.items():
            dst = all_names.setdefault(ja, {"en": {}, "cn": {}, "tw": {},
                                            "count": 0})
            for lang in ("en", "cn", "tw"):
                for v, c in rec[lang].items():
                    dst[lang][v] = dst[lang].get(v, 0) + c
            dst["count"] += rec["count"]
        # контекст строится по ПОЛНОМУ списку строк: у первой строки
        # куска N шлейф включает последние строки куска N-1
        ctxs = build_context(rows)
        if chunk_size and chunk_size > 0 and len(rows) > chunk_size:
            parts = [rows[i:i + chunk_size]
                     for i in range(0, len(rows), chunk_size)]
            ctx_parts = [ctxs[i:i + chunk_size]
                         for i in range(0, len(ctxs), chunk_size)]
            written = []
            for pi, part in enumerate(parts, 1):
                out_md = os.path.join(
                    outdir, "%s_вычитка_%02dиз%02d.md"
                    % (base, pi, len(parts)))
                write_review_md(out_md, part, fname, sha,
                                part_no=pi, part_total=len(parts),
                                chars_map=chars_map, glossary=glossary,
                                context=ctx_parts[pi - 1])
                written.append(os.path.basename(out_md))
            log("%s -> %d реплик, %d частей (%s…)"
                % (fname, len(rows), len(parts),
                   ", ".join(written[:2])))
        else:
            out_md = os.path.join(outdir, base + "_вычитка.md")
            write_review_md(out_md, rows, fname, sha, chars_map=chars_map,
                            glossary=glossary, context=ctxs)
            log("%s -> %s (%d реплик%s)"
                % (fname, os.path.basename(out_md), len(rows),
                   ", только заголовок сохранения"
                   if all(r["id"][0] == "T" for r in rows) else ""))
        total_rows += len(rows)
        total_words += sum(count_words(r["ja"]) for r in rows)
        extracted += 1

    chars_path = os.path.join(outdir, "персонажи.md")
    write_characters_md(chars_path, all_names, preserve_path=chars_path)
    log("-" * 60)
    log("Персонажей (уникальных имён): %d -> %s" % (len(all_names),
                                                    os.path.basename(chars_path)))
    log("Итого файлов: извлечено %d, пропущено служебных/битых %d; "
        "всего реплик: %d" % (extracted, skipped, total_rows))
    log("количество слов всего: %d" % total_words)
    return total_rows, all_names, extracted, skipped


def main():
    ap = argparse.ArgumentParser(
        description="Извлечение реплик из .ast для вычитки перевода")
    ap.add_argument("files", nargs="+", help="файлы .ast")
    ap.add_argument("-o", "--outdir", required=True, help="папка вывода")
    ap.add_argument("--chunk", type=int, default=0, metavar="N",
                    help="резать каждую таблицу на части по N строк "
                         "(0 = не резать)")
    args = ap.parse_args()

    extract_files(args.files, args.outdir, chunk_size=args.chunk)


if __name__ == "__main__":
    main()
