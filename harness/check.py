# -*- coding: utf-8 -*-
"""Единая проверка таблиц перевода.

Проверки (уровень: ОШИБКА / ВНИМАНИЕ):
  ОШИБКИ:
  * строка таблицы битая (меньше 6 колонок — лишний неэкранированный |)
  * русский текст совпадает с японским (не переведено)
  * кана/иероглифы в русском тексте
  * перенос \n в начале/конце ячейки или двойной
  * нарушение порядка ID (позже идущий ID с меньшим номером — смещение)
  * полноширинные символы в русском (１, ？, ！ …)
  * непарные кавычки 「」『』 или «» в переводе
  * кавычки 「」『』 в переводе (стиль проекта: кавычки убираются) — ВНИМАНИЕ
  * следы Markdown/HTML: **, `backtick`, <br>, ведущий #
  * числа в переводе, которых нет в японском/китайском (иероглифные числа
    十三, 三万 и т.п. конвертируются) — ВНИМАНИЕ
  * латиница в переводе вне белого списка имён — ВНИМАНИЕ
  ВНИМАНИЕ (смещение/потеря смысла):
  * короткий перевод: оригинал длинный, а в переводе пара слов
  * слишком длинный перевод (в 4+ раза длиннее оригинала)
  * в оригинале есть ? / … / !, а в переводе нет
  * в переводе есть ?, а в оригинале нет ни ? ни …
  * длинный русский текст (40+ символов), полностью совпадающий с переводом
    другой строки (копипаст/смещение)
  * имя персонажа из перевода отсутствует в оригинале, китайском и контексте
    (сверка по персонажи.md)

Запуск:
    python harness/check.py                     # все таблицы for_translate
    python harness/check.py файл_вычитка.md     # один файл
    python harness/check.py --file ИМЯ          # файл из for_translate
    python harness/check.py --quiet --all       # только сводка
Код возврата: 1 — есть ошибки, 0 — ошибок нет (внимания не влияет).
"""
import os
import re
import sys
import unicodedata
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (CJK_RE, FOR_TRANSLATE, ROOT, all_md, load_names, nfkc,
                    parse_file, split_row)
from wrap import WIDTH, longest_segment

# латиница, допустимая в переводе: имена из персонажи.md + фиксированный набор
LATIN_EXTRA = {'sideliners', 'love', 'peace', 'close', 'old', 'man', 'small',
               'world', 'actor', 'meteor', 'policeman', 'detective', 'queens', 'gps'}
KANJI_DIGIT = {'〇': 0, '零': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
               '六': 6, '七': 7, '八': 8, '九': 9}
KANJI_UNIT = {'十': 10, '百': 100, '千': 1000, '万': 10000}
KANJI_NUM_RE = re.compile(r'[〇零一二三四五六七八九十百千万]+')
PUNCT_ONLY = re.compile(r'[^\w]+')   # строка только из знаков препинания/многоточий

name_pairs = []
ru_name_forms = []
latin_ok = LATIN_EXTRA


def _init_names():
    global name_pairs, ru_name_forms, latin_ok
    pairs, _ = load_names()
    name_pairs = pairs
    ru_name_forms = sorted({ru for _, ru in pairs if len(ru) >= 5},
                           key=len, reverse=True)
    lat = {src.lower() for src, _ in pairs if re.fullmatch(r'[A-Za-z][A-Za-z \-]*', src)}
    latin_ok = LATIN_EXTRA | lat | {w for form in lat for w in form.split()}


def kanji_num(s):
    """『十三』->13, 『三万』->30000; None если не число."""
    if not s or not KANJI_NUM_RE.fullmatch(s):
        return None
    total, section, cur = 0, 0, 0
    for ch in s:
        if ch in KANJI_DIGIT:
            cur = cur * 10 + KANJI_DIGIT[ch] if cur else KANJI_DIGIT[ch]
        elif ch == '万':
            section = (section + cur) * 10000 if (section + cur) else 10000
            total += section
            section, cur = 0, 0
        else:
            section += (cur if cur else 1) * KANJI_UNIT[ch]
            cur = 0
    return total + section + cur


def source_numbers(ja, zh):
    """Множество чисел оригинала (арабские + иероглифные)."""
    src = nfkc(ja) + ' ' + nfkc(zh)
    nums = set(re.findall(r'\d+', src))
    for m in KANJI_NUM_RE.finditer(ja + zh):
        v = kanji_num(m.group())
        if v is not None:
            nums.add(str(v))
    return nums


def is_question(ja, zh):
    """Похоже ли оригинальное предложение на вопрос.

    Учитывает японские и китайские вопросительные конструкции (か/の/だろう,
    吗/吧/呢/嘛), не только знак ?.
    """
    raw = ja + zh
    if any(m in raw for m in '?？吗吧呢嘛'):
        return True
    core = ja.strip('「」『』 \u3000')
    if core.endswith('か') or core.endswith('の'):
        return True
    if any(p in ja for p in ('ですか', 'ますか', 'ないのか', 'だろうか',
                             'なのか', 'ものか', 'ませんか', 'ないか')):
        return True
    return False


def check_row(r):
    """Список (уровень, код, сообщение) для одной строки."""
    out = []
    ja, ru, zh = r['ja'], r['ru'], r['zh']
    if r.get('bad'):
        out.append(('ОШИБКА', 'таблица', r['bad']))
        return out
    if ru:
        if (nfkc(ru).replace(' ', '') == nfkc(ja).replace(' ', '')
                and not PUNCT_ONLY.fullmatch(nfkc(ja).replace(' ', ''))):
            out.append(('ОШИБКА', 'не переведено', 'русский текст совпадает с японским'))
        if CJK_RE.search(ru):
            frag = CJK_RE.search(ru).group()
            out.append(('ОШИБКА', 'иероглифы', f'кана/иероглифы в русском (например «{frag}»)'))
        if re.search(r'[０-９？！：；，。]', ru):
            out.append(('ОШИБКА', 'полноширинные', 'полноширинные символы в русском тексте'))
        if ru.count('「') != ru.count('」') or ru.count('『') != ru.count('』'):
            out.append(('ОШИБКА', 'кавычки', 'непарные кавычки 「」『』'))
        elif '「' in ru or '」' in ru or '『' in ru or '』' in ru:
            out.append(('ВНИМАНИЕ', 'кавычки', 'кавычки 「」 в переводе — стиль проекта: убирать'))
        if ru.count('«') != ru.count('»'):
            out.append(('ОШИБКА', 'кавычки', 'непарные кавычки «»'))
        if re.search(r'\*\*|<br>|`|^#', ru):
            out.append(('ОШИБКА', 'markdown', 'следы Markdown/HTML в тексте'))
        # длинная строка: игра рвёт посреди слова на ~55-60 знаке
        longest = longest_segment(ru)
        if longest > WIDTH:
            out.append(('ВНИМАНИЕ', 'длинная строка',
                        f'сегмент {longest} знаков (лимит {WIDTH}) — '
                        f'игра перенесёт посреди слова'))
        # переносы \n: подозрительное количество / в начале-конце ячейки
        segs = ru.count('\\n') + 1
        if ru.startswith('\\n') or ru.endswith('\\n') or '\\n\\n' in ru:
            out.append(('ОШИБКА', 'переносы',
                        'перенос \\n в начале/конце ячейки или двойной'))
        elif segs > 2 and len(ja) <= 12:
            out.append(('ВНИМАНИЕ', 'переносы',
                        f'{segs} сегментов \\n при коротком оригинале — '
                        f'проверить, не чужой ли перевод (смещение)'))
        # латиницу ищем в тексте с разорванными переносами: «Love\nPeace»
        # не должно склеиваться в «nPeace» (экранированный \n = 2 знака)
        ru_scan = ru.replace('\\n', ' ')
        lat = [w for w in re.findall(r'[A-Za-z][A-Za-z\-]{2,}', ru_scan)
               if w.lower() not in latin_ok]
        if lat:
            out.append(('ВНИМАНИЕ', 'латиница', f'латиница вне белого списка: {", ".join(sorted(set(lat)))}'))
        # числа
        nums_ru = set(re.findall(r'\d+', nfkc(ru)))
        extra = sorted(nums_ru - source_numbers(ja, zh),
                       key=lambda x: (len(x), x))
        extra = [n for n in extra if n not in ('1', '2', '3')]
        if extra:
            out.append(('ВНИМАНИЕ', 'числа', f'числа в переводе отсутствуют в оригинале: {", ".join(extra[:4])}'))
        # --- длина (смещение/потеря текста) ---
        lru, lja, lzh = len(ru), len(ja), len(zh)
        if lja >= 15 and lru < lja * 0.45 or lzh >= 10 and lru < lzh * 1.6:
            out.append(('ВНИМАНИЕ', 'короткий',
                        f'оригинал {lja}+{lzh} симв., перевод {lru} — вероятно потерян текст'))
        if lru > lja * 4 + 30:
            out.append(('ВНИМАНИЕ', 'длинный', f'перевод {lru} симв. при оригинале {lja}'))
        # --- пунктуация ---
        src = nfkc(ja) + nfkc(zh)
        if ('?' in src) and '?' not in ru and '…' not in ru and '...' not in ru:
            out.append(('ВНИМАНИЕ', 'пунктуация', 'в оригинале есть ?, в переводе нет ?'))
        if '?' in ru and not is_question(ja, zh):
            out.append(('ВНИМАНИЕ', 'пунктуация', 'в переводе есть ?, в оригинале вопроса нет (проверить)'))
        if ('…' in ja or '…' in zh or '。。' in ja) and not ('…' in ru or '...' in ru):
            out.append(('ВНИМАНИЕ', 'пунктуация', 'в оригинале есть …, в переводе нет'))
        if ('!' in src or '！' in src) and '!' not in ru and '！' not in ru:
            out.append(('ВНИМАНИЕ', 'пунктуация', 'в оригинале есть !, в переводе нет !'))
        # --- имена (детектор смещения) ---
        for name in ru_name_forms:
            if name in ru:
                src_forms = [s for s, n in name_pairs if n == name]
                if not any(s in r['ja'] + r['zh'] + r['context'] for s in src_forms):
                    out.append(('ВНИМАНИЕ', 'имя',
                                f'«{name}» есть в переводе, но нет в оригинале/контексте (возможно смещение)'))
                break
    return out


def check_file(path, quiet=False):
    """Проверить файл; вернуть (rows, findings, stats)."""
    rows = parse_file(path)
    findings = []          # (id, line, level, code, msg)
    by_id = defaultdict(list)
    filled = 0
    for r in rows:
        if r.get('bad'):
            findings.append((r['id'], r['line'], 'ОШИБКА', 'таблица', r['bad']))
            continue
        by_id[r['id']].append(r)
        if r['ru']:
            filled += 1
        for lvl, code, msg in check_row(r):
            findings.append((r['id'], r['line'], lvl, code, msg))
    for rid, rr in by_id.items():
        if len(rr) > 1:
            findings.append((rid, rr[0]['line'], 'ОШИБКА', 'дубль ID',
                             f'ID {rid} встречается {len(rr)} раз'))
    # порядок ID: позже идущий ID с меньшим номером = смещение/дубль блока
    prev = None
    for r in rows:
        if r.get('bad'):
            continue
        m = re.match(r'([A-Z]+)(\d+)\.(\d+)$', r['id'])
        if not m:
            continue
        key = (m.group(1), int(m.group(2)), int(m.group(3)))
        if prev is not None and key < prev:
            findings.append((r['id'], r['line'], 'ОШИБКА', 'порядок ID',
                             f'ID {r["id"]} идёт после '
                             f'{prev[0]}{prev[1]}.{prev[2]} — '
                             f'возможно смещение или продублированный блок'))
        prev = key
    # копипаст длинных фраз
    seen = {}
    for r in rows:
        if not r['ru']:
            continue
        key = unicodedata.normalize('NFKC', r['ru']).lower().replace('ё', 'е')
        key = re.sub(r'\s+', ' ', key).strip()
        if len(key) >= 40:
            if key in seen:
                findings.append((r['id'], r['line'], 'ВНИМАНИЕ', 'копипаст',
                                 f'перевод совпадает с {seen[key]} (возможно смещение)'))
            else:
                seen[key] = r['id']
    stats = {'rows': len(rows), 'filled': filled,
             'empty': len(rows) - filled,
             'errors': sum(1 for f_ in findings if f_[2] == 'ОШИБКА'),
             'warns': sum(1 for f_ in findings if f_[2] == 'ВНИМАНИЕ')}
    if not quiet:
        print(f'\n=== {os.path.basename(path)} ===')
        print(f"строк: {stats['rows']}, переведено: {stats['filled']} "
              f"({100 * filled // max(stats['rows'], 1)}%), ошибок: {stats['errors']}, "
              f"вниманий: {stats['warns']}")
        for lvl in ('ОШИБКА', 'ВНИМАНИЕ'):
            cur = [f_ for f_ in findings if f_[2] == lvl]
            if cur:
                print(f'--- {lvl} ({len(cur)}) ---')
                for rid, line, _, code, msg in cur[:80]:
                    print(f'  [{rid}] стр.{line} {code}: {msg}')
                if len(cur) > 80:
                    print(f'  ... ещё {len(cur) - 80}')
    return rows, findings, stats


def main():
    args = sys.argv[1:]
    _init_names()
    quiet = '--quiet' in args
    args = [a for a in args if a != '--quiet']
    if args and args[0] == '--file':
        paths = [os.path.join(FOR_TRANSLATE, args[1])]
    elif args and not args[0].startswith('--'):
        paths = [os.path.abspath(args[0])]
    else:
        paths = all_md()
    total_err = total_warn = 0
    print(f'Проверка {len(paths)} файл(ов):')
    for p in paths:
        if not os.path.exists(p):
            print(f'не найден: {p}')
            total_err += 1
            continue
        _, findings, st = check_file(p, quiet=quiet)
        total_err += st['errors']
        total_warn += st['warns']
    print(f'\nИТОГО: ошибок {total_err}, вниманий {total_warn}')
    sys.exit(1 if total_err else 0)


if __name__ == '__main__':
    main()
