"""Queries over a published snapshot of the live Marble catalogue."""

from functools import cached_property, lru_cache
import gzip
import json
import random


def normalized(value):
    return value.strip().lower()


class Catalogue:
    def __init__(self, rows, prompt_chunks):
        self.rows = {row[0]: tuple(row) for row in rows}
        self.prompt_chunks = tuple(prompt_chunks)
        self.models = sorted({row[5] for row in self.rows.values() if row[5]})
        self.downloaded = sum(bool(row[7]) for row in self.rows.values())
        self.by_creator = {}
        for row in self.rows.values():
            self.by_creator.setdefault(row[2].lower(), []).append(row)
        self.results = lru_cache(maxsize=12)(self._results)

    @cached_property
    def descriptions(self):
        return {uid: text for chunk in self.prompt_chunks for uid, text in json.loads(gzip.decompress(chunk))}

    def _results(self, availability, kind, model, start, end, creator, query, order, liked, descriptions, saved):
        rows = self.by_creator.get(creator, ()) if creator else self.rows.values()
        if saved is not None:
            if creator:
                rows = (row for row in rows if row[0] in saved)
            else:
                rows = (self.rows[uid] for uid in saved if uid in self.rows)
        use_descriptions = descriptions and bool(query)
        descriptions_by_id = self.descriptions if use_descriptions else {}
        matches = [
            row for row in rows
            if (not availability or bool(row[7]) == (availability == 'yes'))
            and (not kind or ('pano' if row[4] else row[3]) == kind)
            and (not model or row[5].lower() == model)
            and (not start or row[6] >= start)
            and (not end or row[6] <= end)
            and (not liked or (len(row) > 14 and row[14] > 0))
            and (not query or query in f'{row[1]} {row[2]} {row[0]} {descriptions_by_id.get(row[0], "")}'.lower())
        ]
        keys = {
            'new': lambda row: row[6],
            'old': lambda row: row[6],
            'likes': lambda row: row[14] if len(row) > 14 else 0,
            'large': lambda row: row[7],
            'small': lambda row: row[7] or float('inf'),
            'az': lambda row: row[1].casefold(),
        }
        matches.sort(key=keys.get(order, keys['new']), reverse=order not in ('old', 'small', 'az'))
        return matches, any(row[7] for row in matches)

    def query(self, params, saved=None):
        def value(name, default=''):
            return params.get(name, [default])[0]

        mode = value('mode', 'page')
        uid = value('id')
        if mode == 'world':
            return {'row': self.rows.get(uid)}
        if mode == 'related':
            related = self.by_creator.get(normalized(value('creator')), ())
            examples = sorted((row for row in related if row[0] != uid), key=lambda row: not row[7])
            return {'rows': examples[:3], 'count': len(related)}

        args = tuple(normalized(value(name)) for name in ('available', 'type', 'model', 'from', 'to', 'creator'))
        matches, playable = self.results(
            *args, normalized(value('query')).removeprefix('@'), value('order', 'new'),
            value('liked') == 'yes', value('prompts') == '1', saved,
        )
        if mode == 'random':
            offset = random.randrange(len(matches)) if matches else -1
            return {'row': matches[offset] if offset >= 0 else None, 'offset': offset}
        if mode == 'radio':
            return {'rows': [row for row in matches if row[7]]}
        if mode == 'locate':
            row = self.rows.get(uid)
            try:
                offset = matches.index(row)
            except ValueError:
                offset = -1
            return {'offset': offset}

        size = int(value('size', '24'))
        if size not in (24, 48, 96, 192):
            raise ValueError('Invalid page size')
        if mode == 'position':
            offset = int(value('offset'))
            return {'row': matches[offset] if 0 <= offset < len(matches) else None}
        if mode != 'page':
            raise ValueError('Invalid catalogue mode')
        page = min(max(1, int(value('page', '1'))), max(1, (len(matches) + size - 1) // size))
        start = (page - 1) * size
        return {
            'rows': matches[start:start + size], 'page': page, 'count': len(matches),
            'playable': playable, 'models': self.models, 'downloaded': self.downloaded, 'total': len(self.rows),
        }
