# -*- coding: utf-8 -*-
"""Generate proofreading/fixes/小町ルートその５.py:
manual prose fixes + systematic Шубарт->Швальд rename (per персонажи.md).
"""
import json, re

SLIM = 'proofreading/slim/小町ルートその５_ru.txt'
OUT = 'proofreading/fixes/小町ルートその５.py'

MANUAL = {
    "K031.1": "Хотя, точнее было бы сказать «умом»,\nно это звучит слишком напыщенно, так что отметаем.",
    "K125.1": "Детектив — всего лишь орудие, которым\nразмахивают во имя справедливости.",
    "K225.1": "Мне бы точно не понравилось,\nесли бы при Комачи зашёл такой разговор, как сейчас.",
    "K379.1": "То, чего Комачи боится больше всего,\nможно оставить без опасений.",
    "K399.1": "Как такое может считаться доказательством?",
    "K627.1": "Я понимаю, что ты питаешь сильную неприязнь к\nкульту.",
    "K731.1": "И на этот раз всё так вышло из-за того,\nчто я тебя уговорила влезть в это дело.",
    "K803.1": "Вы глупец, детектив Хирю.",
    "K891.1": "Само собой, Безымянный сомневается.",
    "K895.1": "С этими словами Безымянный уходит.",
}

RENAME = [
    ('Шубарта', 'Швальда'),
    ('Шубартом', 'Швальдом'),
    ('Шубарт', 'Швальд'),
]

fixes = {}
renamed_ids = []
with open(SLIM, encoding='utf-8') as f:
    for line in f:
        line = line.rstrip('\n')
        if not line:
            continue
        parts = line.split('|')
        if len(parts) < 5:
            continue
        tid, ru = parts[0], parts[3]
        new = ru
        if tid in MANUAL:
            new = MANUAL[tid]
        for a, b in RENAME:
            new = new.replace(a, b)
        if new != ru:
            fixes[tid] = new
            if 'Швальд' in new and tid not in MANUAL:
                renamed_ids.append(tid)

with open(OUT, 'w', encoding='utf-8') as f:
    f.write('# -*- coding: utf-8 -*-\n')
    f.write('# Вычитка 小町ルートその５: правки смысла/стиля + унификация имени\n')
    f.write('# シュバルト -> «Швальд» (по for_translate/персонажи.md), ナナシ -> «Безымянный»\n')
    f.write('FIXES = {\n')
    for tid in sorted(fixes):
        f.write('    "%s": %s,\n' % (tid, json.dumps(fixes[tid], ensure_ascii=False)))
    f.write('}\n')

print('total fixes:', len(fixes))
print('renamed lines:', len(renamed_ids))
