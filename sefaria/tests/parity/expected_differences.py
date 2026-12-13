"""
Reviewed differences the parity suites accept when they compare a backend other than the one the snapshots were
recorded with (Mongo). Nothing else is ever accepted.

Each entry names:
  * where: the suite ("http", "orm_read", "orm_read_library", "ssr"), the case (an HTTP case id, or an ORM/SSR case
    name) and the exact subjects (empty tuple: every subject of the case);
  * what: the exact difference -- a path into the compared value (dict keys and list indices, as the failure message
    prints them) and the exact recorded value and the exact value the backend produces there (ABSENT: no such key);
  * why: the reason, reviewed with the owner.

An entry applies only when, at its path, the recorded value equals `recorded` AND the new value equals `actual`
exactly; the new value is then replaced by the recorded one before the comparison, so any other change in the same
case still fails. Adding an entry is a reviewed change, reported with the slice that needs it.

Field-wide rules (one field, one pair of forms, a reason) are in expected_rules.py and run after the entries.
"""

from __future__ import annotations

from dataclasses import dataclass


class _Absent:
    def __repr__(self):
        return "ABSENT"


ABSENT = _Absent()  # the key is not there


@dataclass(frozen=True)
class ExpectedDifference:
    suite: str
    case: str
    subjects: tuple
    path: tuple
    recorded: object
    actual: object
    reason: str
    backends: tuple = ("postgres",)


_TERM_FIELDS_DROPPED = (
    "Term `category`, `good_to_promote` and `order` are not migrated, by owner decision (complete-model.md section 2, "
    "'Term attributes, checked in code': never read on a term, except `category`, whose one reader -- the Chok "
    "LeYisrael calendar item -- queries the Parasha scheme instead on Postgres)."
)

EXPECTED_DIFFERENCES: list[ExpectedDifference] = [
    ExpectedDifference(
        "orm_read",
        "library",
        ("get_term:Bereshit",),
        ("contents", "category"),
        "Torah Portions",
        ABSENT,
        _TERM_FIELDS_DROPPED,
    ),
    ExpectedDifference(
        "orm_read", "library", ("get_term:Bereshit",), ("contents", "order"), 1, ABSENT, _TERM_FIELDS_DROPPED
    ),
    ExpectedDifference(
        "orm_read", "library", ("get_term:Rashi",), ("contents", "category"), "Authors", ABSENT, _TERM_FIELDS_DROPPED
    ),
    ExpectedDifference(
        "orm_read", "library", ("get_term:Rashi",), ("contents", "good_to_promote"), True, ABSENT, _TERM_FIELDS_DROPPED
    ),
] + [
    ExpectedDifference("http", f"terms:/api/terms/{name}", (), ("body", field), recorded, ABSENT, _TERM_FIELDS_DROPPED)
    for name, field, recorded in (
        ("Torah", "category", "Religion"),
        ("Torah", "good_to_promote", True),
        ("Bereshit", "category", "Torah Portions"),
        ("Bereshit", "order", 1),
        ("Rashi", "category", "Authors"),
        ("Rashi", "good_to_promote", True),
        ("Berakhot", "category", "Religion"),
        ("Berakhot", "good_to_promote", True),
        ("בראשית", "category", "Torah Portions"),
        ("בראשית", "order", 1),
    )
]


_NAME_GEN_TYPE_REF_REASON = (
    "complete-model.md Decided 52 and section 9 'Open decisions': the autocompleter's TF-IDF scores depend on the order "
    "the library trains its titles in (`TfidfScorer.train_tokens`, sefaria/model/autospell.py, gives a token the idf "
    "of the document count at its last occurrence), and Postgres trains them in table-of-contents order, not MongoDB's "
    "storage order: the idf of `genevah` is 6.94 on MongoDB and 9.54 on Postgres, so `Rambam, Genevah` now scores into "
    "the first ten and `Living Waters, Volume I, Genesis, Genesis` drops out. Not a tie (rule completion_tie_order "
    "does not apply); the code is not changed (owner instruction). Pinned exactly: both lists, both sides."
)
_NAME_GEN_TYPE_REF = {
    "completion_objects": {
        "recorded": [
            {"is_primary": True, "key": "Genesis", "order": 1000000, "title": "Genesis", "type": "ref"},
            {"is_primary": False, "key": "Bereshit Rabbah", "order": 1000000, "title": "Gen. R.", "type": "ref"},
            {
                "is_primary": False,
                "key": "Kedushat Levi, Genesis, Bereshit",
                "order": 1000000,
                "title": "Kedushat Levi, Genesis, Genesis",
                "type": "ref",
            },
            {
                "is_primary": False,
                "key": "Sefat Emet, Genesis, Bereshit",
                "order": 1000000,
                "title": "Sefat Emet, Genesis, Genesis",
                "type": "ref",
            },
            {"is_primary": True, "key": "Onkelos Genesis", "order": 1000000, "title": "Onkelos Genesis", "type": "ref"},
            {
                "is_primary": False,
                "key": "Abarbanel on Torah, Genesis",
                "order": 1000000,
                "title": "Abarbanel, Genesis",
                "type": "ref",
            },
            {
                "is_primary": False,
                "key": "Chizkuni, Genesis",
                "order": 1000000,
                "title": "Chizkooni, Genesis",
                "type": "ref",
            },
            {
                "is_primary": False,
                "key": "Mizrachi, Genesis",
                "order": 1000000,
                "title": "Re'em, Genesis",
                "type": "ref",
            },
            {
                "is_primary": False,
                "key": "Yalkut Shimoni on Torah",
                "order": 1000000,
                "title": "Yalk. Gen.",
                "type": "ref",
            },
            {
                "is_primary": False,
                "key": "Mei HaShiloach, Volume I, Genesis, Bereshit",
                "order": 1000000,
                "title": "Living Waters, Volume I, Genesis, Genesis",
                "type": "ref",
            },
        ],
        "actual": [
            {"title": "Genesis", "key": "Genesis", "type": "ref", "is_primary": True, "order": 1000000},
            {"title": "Gen. R.", "key": "Bereshit Rabbah", "type": "ref", "is_primary": False, "order": 1000000},
            {
                "title": "Kedushat Levi, Genesis, Genesis",
                "key": "Kedushat Levi, Genesis, Bereshit",
                "type": "ref",
                "is_primary": False,
                "order": 1000000,
            },
            {
                "title": "Sefat Emet, Genesis, Genesis",
                "key": "Sefat Emet, Genesis, Bereshit",
                "type": "ref",
                "is_primary": False,
                "order": 1000000,
            },
            {"title": "Onkelos Genesis", "key": "Onkelos Genesis", "type": "ref", "is_primary": True, "order": 1000000},
            {
                "title": "Abarbanel, Genesis",
                "key": "Abarbanel on Torah, Genesis",
                "type": "ref",
                "is_primary": False,
                "order": 1000000,
            },
            {
                "title": "Chizkooni, Genesis",
                "key": "Chizkuni, Genesis",
                "type": "ref",
                "is_primary": False,
                "order": 1000000,
            },
            {
                "title": "Re'em, Genesis",
                "key": "Mizrachi, Genesis",
                "type": "ref",
                "is_primary": False,
                "order": 1000000,
            },
            {
                "title": "Rambam, Genevah",
                "key": "Mishneh Torah, Theft",
                "type": "ref",
                "is_primary": False,
                "order": 1000000,
            },
            {
                "title": "Yalk. Gen.",
                "key": "Yalkut Shimoni on Torah",
                "type": "ref",
                "is_primary": False,
                "order": 1000000,
            },
        ],
    },
    "completions": {
        "recorded": [
            "Genesis",
            "Gen. R.",
            "Kedushat Levi, Genesis, Genesis",
            "Sefat Emet, Genesis, Genesis",
            "Onkelos Genesis",
            "Abarbanel, Genesis",
            "Chizkooni, Genesis",
            "Re'em, Genesis",
            "Yalk. Gen.",
            "Living Waters, Volume I, Genesis, Genesis",
        ],
        "actual": [
            "Genesis",
            "Gen. R.",
            "Kedushat Levi, Genesis, Genesis",
            "Sefat Emet, Genesis, Genesis",
            "Onkelos Genesis",
            "Abarbanel, Genesis",
            "Chizkooni, Genesis",
            "Re'em, Genesis",
            "Rambam, Genevah",
            "Yalk. Gen.",
        ],
    },
}
EXPECTED_DIFFERENCES += [
    ExpectedDifference(
        "http",
        "name:/api/name/Gen?type=ref",
        (),
        ("body", key),
        pair["recorded"],
        pair["actual"],
        _NAME_GEN_TYPE_REF_REASON,
    )
    for key, pair in _NAME_GEN_TYPE_REF.items()
]


EXPECTED_DIFFERENCES.append(
    ExpectedDifference(
        "http",
        "preview:/api/preview/Rashi on Genesis",
        (),
        ("body", "preview", 25, 7, "en"),
        "וישקף אבימלך וגומר AND AVIMELEKH  OBSERVED, ET CETERA — He saw him having sexu",
        "כי ארכו WHEN HE HAD BEEN THERE A LONG TIME — He thought, “From now I need have n",
        "complete-model.md 4.1 'Not migrated' (whitespace-only strings, rule empty_placeholders_not_stored): in "
        "MongoDB the version 'Sefaria Edition' (en, the highest priority) holds ' ' at Rashi on Genesis 26:8:1, which "
        "the merge of the English versions takes as text (a non-empty string), so the preview of 26:8 starts at its "
        "second comment; that string was not migrated, so the merge takes the next version's comment 1 instead. "
        "Verified with scripts: the only difference between the two stores' text of this work is that one string.",
    )
)


# Records not migrated by decision (reports/orphan_versions.md; complete-model.md section 7): the library-wide orphan
# probe (orm_read_parity_library_test.py, test_library_orphan_records) finds them only on MongoDB.
_ORPHAN_VERSIONS_REASON = (
    "reports/orphan_versions.md (decided, not migrated): the 2 versions whose title names no index -- `Teruma` (an "
    "empty stub) and `On the Account of Creation` (an exact duplicate of the version under the renamed index `On the "
    "Account of the World's Creation`) -- are unreachable by any ref, API or table-of-contents path, and were not "
    "loaded. Accepted only as exactly these two titles."
)
_STALE_VSTATE_REASON = (
    "complete-model.md section 7 (decided): `vstate` is not migrated; availability is computed from the text. The "
    "99 MongoDB version-state documents whose title names no index (left behind by renames and deletions) have "
    "nothing to be computed from. Accepted only as exactly these titles."
)
EXPECTED_DIFFERENCES += [
    ExpectedDifference(
        "orm_read_library",
        "orphans",
        ("all",),
        ("version_titles",),
        {
            "$multiset": [
                "On the Account of Creation",
                "Teruma",
            ]
        },
        {"$multiset": []},
        _ORPHAN_VERSIONS_REASON,
    ),
    ExpectedDifference(
        "orm_read_library",
        "orphans",
        ("all",),
        ("vstate_titles",),
        {
            "$multiset": [
                "Alshikh on Torah",
                "Avot DeRabbi Natan Recension B",
                "Avot DeRabbi Natan Recension II",
                "Bedek HaBayit on Torat HaBayit HaAroch",
                "Charedim",
                "Chidushei HaRashash on Bamidbar Rabbah",
                "Chidushei HaRashash on Bereshit Rabbah",
                "Chidushei HaRashash on Esther Rabbah",
                "Chidushei HaRashash on Kohelet Rabbah",
                "Chidushei HaRashash on Shemot Rabbah",
                "Chidushei HaRashash on Shir HaShirim Rabbah",
                "Chidushei HaRashash on Vayikra Rabbah",
                "Da'at Tevunoth NEW",
                "Da'at Tevunoth",
                "Derekh HaShem",
                "Derekh Mitsvotekha",
                "Derush Chidushei HaLevana",
                "Dikdukeh HaTa'amim",
                "Dina d'Garmei",
                "Enei Moshe on Ruth",
                "Footnotes to Teshuvot haRashba part IV",
                "Footnotes to Teshuvot haRashba part V",
                "Footnotes to Teshuvot haRashba part VI",
                "Future Tense; A Vision for Jews and Judaism in the Global Culture (Hebrew)",
                "Guide of the Perplexed",
                "Hasagot HaRamban al Sefer HaMitzvot",
                "Hilchos Talmud Torah",
                "I Believe<br> A Weekly Reading of the Jewish Bible",
                "Ibn Ezra on Exodus; Perush HaArokh",
                "JPS 1985 Footnotes",
                "Keter Malchut",
                "Kitzur Baal Haturim on Exodus",
                "Kuntres Matan Torah",
                "Lehem Mishneh on Mishneh Torah, Appraisals and Devoted Property",
                "Lehem Mishneh on Mishneh Torah, Blessings",
                "Likutei Maamarim",
                "Linear Selichot Nusach Lita",
                "Maamar Zohar HaRakia",
                "Maarechet Heidenheim on Pesach Haggadah",
                "Magen Avot",
                "Maharam Shif on Bava Batra",
                "Maharam Shif on Bava Kamma",
                "Maharam Shif on Bava Metzia",
                "Maharam Shif on Beitzah",
                "Maharam Shif on Chullin",
                "Maharam Shif on Gittin",
                "Maharam Shif on Ketubot",
                "Maharam Shif on Sanhedrin",
                "Maharam Shif on Shabbat",
                "Mahberet Menachem",
                "Many to One on Genesis",
                "Massat Moshe on Esther",
                "Megilat Esther on Sefer HaMitzvot",
                "Megillat Eifa",
                "Melamed Leho'il Part I",
                "Melamed Leho'il Part II",
                "Melamed Leho'il Part III",
                "Melechet Shlomo on Mishnah Berakhot",
                "Melechet Shlomo on Mishnah Bikkurim",
                "Melechet Shlomo on Mishnah Chagigah",
                "Melechet Shlomo on Mishnah Chullin",
                "Melechet Shlomo on Mishnah Eduyot",
                "Melechet Shlomo on Mishnah Kiddushin",
                "Melechet Shlomo on Mishnah Parah",
                "Melechet Shlomo on Mishnah Sanhedrin",
                "Melechet Shlomo on Mishnah Shabbat",
                "Melechet Shlomo on Mishnah Shekalim",
                "Melechet Shlomo on Mishneh Torah, Hiring",
                "Melechet Shlomo on Mishneh Torah, Sacrificial Procedure",
                "Melechet Shlomo on Pirkei Avot",
                "Midrash Yelamdenu, Yalkut Talmud Torah",
                "Mishnah Yomit on Mishnah Chullin",
                "Mishnah Yomit on Mishnah Maasrot",
                "Mishnah Yomit on Pirkei Avot",
                "Morality; Restoring the Common Good in Divided Times (Hebrew)",
                "Nahalat Yaakov on Tractate Soferim",
                "Nefesh HaChaim",
                "Noam Elimelech",
                "Not in God's Name; Confronting Religious Violence (Hebrew)",
                "Or Ne'erav",
                "Or Neerav",
                "Pardes Rimonim",
                "Peninei Halakhah, Emunah u'Mitzvoteha",
                "Pithei Teshuva on Shulchan Arukh, Choshen Mishpat",
                "Pithei Teshuva on Shulchan Arukh, Yoreh De'ah",
                "Pri Megadim on Yoreh De'ah",
                "Resurrection of the Dead",
                "Sefer HaKana",
                "Sefer HaMitzvot LaRambam",
                "Sefer Tomer Devorah",
                "Sha'ar Ha'Gemul of the Ramban",
                "Sha'arei HaKedusha",
                "Shulchan Aruch HaRav",
                "Shut min haShamayim",
                "Ta'anit",
                "Tanna Debei Eliyahu Rabbah",
                "To Heal a Fractured World; The Ethics of Responsibility (Hebrew)",
                "Tosefta Tohorot",
                "Yaarot Devash I",
            ]
        },
        {"$multiset": []},
        _STALE_VSTATE_REASON,
    ),
]


# Topics domain (slice 6): loader data losses the library-level topic cases see (load_topics.md,
# load_ref_topic_links.md).
_EMPTY_SLUG_TOPIC_REASON = (
    "Loader data loss (load_topics.md, problem `empty_slug`): the one MongoDB topic with an empty slug "
    "(`6198c4ceb1e27c8c2da9a95f`, title `సృష్టి`) was not migrated (TOPIC.slug is the key every link and pool uses)."
)
_DROPPED_REF_TOPIC_LINKS_REASON = (
    "Loader data loss (load_ref_topic_links.md, T1): the 311 ref-topic links whose `toTopic` is no topic were not "
    "loaded (REF_TOPIC_LINK.topic_id is NOT NULL)."
)
EXPECTED_DIFFERENCES += [
    ExpectedDifference(
        "orm_read",
        "topic.library",
        ("topic_mapping",),
        ("",),
        {"en": "సృష్టి", "he": ""},
        ABSENT,
        _EMPTY_SLUG_TOPIC_REASON,
    ),
    ExpectedDifference(
        "orm_read", "topic.library", ("topic_set_counts",), ("topics",), 40659, 40658, _EMPTY_SLUG_TOPIC_REASON
    ),
    ExpectedDifference(
        "orm_read",
        "topic.library",
        ("topic_set_counts",),
        ("ref_links",),
        788111,
        787800,
        _DROPPED_REF_TOPIC_LINKS_REASON,
    ),
]

# Rule-based differences (sefaria/tests/parity/expected_rules.py, owner rulings of 2026-11-27) apply on these backends
RULE_BACKENDS = ("postgres",)


_COMPACTED_REASON = (
    "Snapshot value stored compacted (a digest), so the field rules of expected_rules.py cannot see inside it. "
    "Verified on 2026-11-27 (again after Decided 52) by recomputing the case uncompacted on both backends: after the "
    "rule empty_vs_missing nothing differs. The entry pins both digests exactly, so any other change in the value "
    "still fails."
)


def _compacted_entries():
    import json
    from pathlib import Path

    path = Path(__file__).with_name("expected_compacted.json")
    if not path.exists():
        return []
    return [
        ExpectedDifference(
            "orm_read", e["case"], (e["subject"],), tuple(e["path"]), e["recorded"], e["actual"], _COMPACTED_REASON
        )
        for e in json.loads(path.read_text(encoding="utf-8"))
    ]


EXPECTED_DIFFERENCES += _compacted_entries()


_ALT_REFS_RECOUNT_REASON = (
    "Rule availability_stale_stored_state (complete-model.md Decided 53), applied to the `refs` and `offset` that "
    "`Index.contents()` derives for an alt-structure leaf with `includeSections`: `Ref(wholeRef).split_spanning_ref()` "
    "ends the first piece at the last segment the version state gives, and MongoDB's stored state is out of date with "
    "its own text there. Proved per leaf by scripts/relational_text_model/alt_refs_state_check.py: MongoDB's own code "
    "over MongoDB's text (the state recomputed now) gives exactly the Postgres value. Nothing of these refs is stored."
)


def _alt_refs_recount_entries():
    import json
    from pathlib import Path

    path = Path(__file__).with_name("expected_alt_refs_recount.json")
    if not path.exists():
        return []
    return [
        ExpectedDifference(
            "orm_read_library",
            "fingerprints",
            (e["subject"],),
            tuple(e["path"]),
            e["recorded"],
            e["actual"],
            _ALT_REFS_RECOUNT_REASON,
        )
        for e in json.loads(path.read_text(encoding="utf-8"))
    ]


_CONTENT_KEY_NOT_IN_SCHEMA_REASON = (
    "complete-model.md Decided 54: the version 'Mishnah Yomit by Dr. Joshua Kulp' of English Explanation of Mishnah "
    "Makhshirin holds 4 strings under a content key its schema does not name (`intro`, an earlier draft of the "
    "Introduction node). No ref reaches them; MongoDB shows them only in the whole-version download and export. Not "
    "migrated, reported as `content_key_not_in_schema` with the full text (open question to the owner). The hashes and "
    "counts of the version's whole text differ by exactly those 4 strings."
)
_MAKHSHIRIN = "English Explanation of Mishnah Makhshirin"
EXPECTED_DIFFERENCES += [
    ExpectedDifference(
        "orm_read_library",
        "fingerprints",
        ("shard-02-of-16",),
        (_MAKHSHIRIN, "versions", 0, field),
        recorded,
        actual,
        _CONTENT_KEY_NOT_IN_SCHEMA_REASON,
    )
    for field, recorded, actual in (
        ("nonempty_segments", 197, 193),
        ("nonempty_segments_without_placeholders", 197, 193),
        ("text_sha", "06b52edcb908cfe387c7abfb", "a928a3552ba7b96980b59cc5"),
        ("text_sha_normal_form", "06b52edcb908cfe387c7abfb", "a928a3552ba7b96980b59cc5"),
        ("text_sha_without_placeholders", "06b52edcb908cfe387c7abfb", "a928a3552ba7b96980b59cc5"),
    )
]


EXPECTED_DIFFERENCES += _alt_refs_recount_entries()


def _get(value, path):
    for part in path:
        try:
            value = value[part]
        except (KeyError, IndexError, TypeError):
            return ABSENT
    return value


def _set(value, path, new):
    for part in path[:-1]:
        value = value[part]
    if new is ABSENT:
        del value[path[-1]]
    else:
        value[path[-1]] = new


def accept(suite: str, case: str, subject: str, backend: str, recorded, actual, counts=None):
    """`actual` with every applicable allow-listed difference replaced by the recorded value, and the entries used.
    `counts` (a Counter), when given, is increased by the number of values each rule accepted and by one per entry
    (`entry:<suite>/<case>`); the harness logs it once per case (expected_rules.log_rule_use)."""
    used = []
    for entry in EXPECTED_DIFFERENCES:
        if entry.suite != suite or entry.case != case or backend not in entry.backends:
            continue
        if entry.subjects and subject not in entry.subjects:
            continue
        if _get(recorded, entry.path) == entry.recorded and _get(actual, entry.path) == entry.actual:
            if entry.path:
                _set(actual, entry.path, entry.recorded)
            else:
                actual = entry.recorded  # the whole value
            used.append(entry)
            if counts is not None:
                counts[f"entry:{suite}/{case}"] += 1
    if backend in RULE_BACKENDS:
        from sefaria.tests.parity.expected_rules import apply_rules

        rule_counts = apply_rules(suite, case, subject, recorded, actual)
        used.extend(f"rule:{name}" for name in rule_counts)
        if counts is not None:
            counts.update(rule_counts)
    return actual, used
