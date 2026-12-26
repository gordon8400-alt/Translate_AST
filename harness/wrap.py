# -*- coding: utf-8 -*-
"""Перенос длинных строк русского перевода по границам слов.

Игра жёстко рвёт текст по ширине экрана (~55-60 знаков) прямо посреди
слова, если в строке нет явного переноса \\n. Поэтому переводы длиннее
WIDTH знаков надо заранее бить на строки по пробелам.

Функции использует merge.py (при вливании словарей) и fix_tables.py
(разовая правка уже переведённых таблиц).

Правила:
  * ячейка может уже содержать переносы "\\n" (буквальные два символа
    backslash+n в ячейке таблицы) — каждый сегмент проверяется отдельно;
  * сегмент длиннее WIDTH — рвётся по последнему пробелу перед лимитом;
  * строка не заканчивается открывающей кавычкой « (она уезжает вниз);
  * слово длиннее WIDTH (например, длинное имя) остаётся целиком на
    своей строке — резать его нельзя.
"""

WIDTH = 45


def wrap_segment(seg, width=WIDTH):
    """Один сегмент без \\n -> список строк по <= width знаков."""
    seg = seg.strip()
    if len(seg) <= width:
        return [seg] if seg else []
    lines, cur = [], ''
    for word in seg.split(' '):
        if not word:
            continue
        cand = (cur + ' ' + word) if cur else word
        if len(cand) > width and cur:
            # не оставлять открывающую кавычку в конце строки
            if cur.endswith('«'):
                cur = cur[:-1].rstrip()
                word = '«' + word
            if cur:
                lines.append(cur)
            cur = word
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines


def wrap_ru(text, width=WIDTH):
    """Вся ячейка перевода -> строка с \\n по границам слов."""
    segments = text.split('\\n')
    out = []
    for seg in segments:
        out.extend(wrap_segment(seg, width))
    return '\\n'.join(out)


def longest_segment(text):
    """Длина самого длинного сегмента (без учёта \\n)."""
    return max((len(s.strip()) for s in text.split('\\n')), default=0)
