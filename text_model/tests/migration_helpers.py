"""A stand-in for the loader Context in unit tests: collects problems and stats, hands out ids from a counter."""

from collections import Counter

from text_model.migration.base import Options


class FakeIds:
    def __init__(self, preset=None):
        self.maps = {}
        for (entity, key), value in (preset or {}).items():
            self.maps.setdefault(entity, {})[key] = value
        self.next = 1000

    def get(self, entity, key):
        return self.maps.get(entity, {}).get(key)

    def get_or_create(self, entity, key, table=None):
        m = self.maps.setdefault(entity, {})
        if key not in m:
            self.next += 1
            m[key] = self.next
        return m[key]

    def get_or_create_many(self, entity, keys, table=None):
        return {k: self.get_or_create(entity, k) for k in keys}

    def allocate(self, table, n):
        out = list(range(self.next + 1, self.next + 1 + n))
        self.next += n
        return out


class FakeCtx:
    def __init__(self, ids=None, options=None):
        self.problems = []
        self.stats = Counter()
        self.ids = ids or FakeIds()
        self.options = options or Options()
        self.domain = "test"

    def problem(self, code, key=None, detail=None, entity=None, severity="error"):
        self.problems.append((code, key, detail, entity, severity))

    def codes(self):
        return Counter(p[0] for p in self.problems)

    def check_known_fields(self, doc, known, entity, key):
        unknown = [k for k in doc if k != "_id" and k not in set(known)]
        for k in unknown:
            self.problem("unknown_field", key, {"field": k}, entity=entity)
        return unknown

    def stat(self, name, n=1):
        self.stats[name] += n

    def log(self, msg):
        pass
