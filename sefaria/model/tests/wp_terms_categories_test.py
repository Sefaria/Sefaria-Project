"""
Write-path characterization: Term, TermScheme, NonUniqueTerm and Category -- create / update /
delete through the models, ``sefaria.tracker``, the helpers of ``sefaria/helper/category.py`` and
``sefaria/helper/schema.py`` and the ``/api/terms`` and ``/api/category`` endpoints; the
validation and normalisation each class does; and the cascades: a term rename into the indexes
and categories titled by it, a category rename or move into its sub-categories and indexes, and
the table of contents.

Records are synthetic: terms, schemes and categories named ``WPChar ...``, linker terms with a
``wpchar-`` slug, indexes titled ``WPChar ...`` (see write_path_support); removed by key at
teardown.
"""

import json
import secrets
import uuid

import pytest
from django.test import Client

import sefaria.model as model
import sefaria.tracker as tracker
from sefaria.helper.category import (
    check_term,
    create_category,
    move_category_into,
    move_index_into,
    rename_category,
    update_order_of_category_children,
)
from sefaria.helper.schema import change_term_hebrew
from sefaria.model import Category, CategorySet, NonUniqueTerm, Term, TermScheme, TermSet
from sefaria.model.tests.write_path_support import (
    BACKEND,
    SLUG_PREFIX,
    TEST_UID,
    TitleRegistry,
    he_tag,
    make_simple_index,
    purge_vocabulary,
    simple_index_dict,
    unique_name,
)
from sefaria.system.database import db as mongo_db
from sefaria.system.exceptions import DuplicateRecordError, InputError

SYNTHETIC_USER_ID_FLOOR = 2_000_000_000


@pytest.fixture
def titles():
    """Fixture works first, then the vocabulary they use."""
    reg = TitleRegistry()
    reg.toc = False
    yield reg
    reg.purge()
    purge_vocabulary(toc=reg.toc)


@pytest.fixture
def staff(db):
    from django.contrib.auth.models import User

    token = uuid.uuid4().hex
    user = User.objects.create_user(
        id=SYNTHETIC_USER_ID_FLOOR + secrets.randbelow(100_000_000),
        username=f"wpchar-staff-{token}",
        email=f"wpchar-staff-{token}@example.com",
        password="password",
    )
    user.is_staff = True
    user.save()
    client = Client()
    client.force_login(user)
    yield client, user
    mongo_db.profiles.delete_many({"id": user.id})


def _titles(en, he, **extra):
    return [{"lang": "en", "text": en, "primary": True, **extra}, {"lang": "he", "text": he, "primary": True, **extra}]


def _term(kind="Term", scheme=None, **attrs):
    en, he = unique_name(kind)
    d = {"name": en, "titles": _titles(en, he)}
    if scheme:
        d["scheme"] = scheme
    d.update(attrs)
    return Term(d).save()


def _scheme():
    name = unique_name("Scheme")[0]
    TermScheme({"name": name}).save()
    return name


def _json(response):
    return json.loads(response.content)


# ---------------------------------------------------------------------------------------------
# terms
# ---------------------------------------------------------------------------------------------


class TestTermCreate:
    def test_tracker_add_and_load(self, titles):
        scheme = _scheme()
        en, he = unique_name("Term")
        term = tracker.add(
            TEST_UID,
            Term,
            {"name": en, "scheme": scheme, "titles": [*_titles(en, he), {"lang": "en", "text": en + " Alt"}]},
        )
        loaded = Term().load({"name": en})
        assert loaded._id == term._id
        assert loaded.scheme == scheme
        assert loaded.titles == [*_titles(en, he), {"lang": "en", "text": en + " Alt"}]
        assert loaded.get_primary_title("he") == he
        assert Term().load_by_title(en + " Alt").name == en
        assert Term().load_by_title(he).name == en
        assert [t.name for t in TermScheme().load({"name": scheme}).get_terms()] == [en]
        assert model.library.get_term(en).get_primary_title("he") == he
        h = model.HistorySet({"rev_type": "add term", "new.name": en})
        assert h.count() == 1
        assert (h[0].user, h[0].old) == (TEST_UID, None)

    def test_term_without_scheme(self, titles):
        term = _term()
        loaded = Term().load({"name": term.name})
        assert loaded.titles == term.titles
        assert not hasattr(loaded, "scheme")
        assert Term().load_by_title(term.get_primary_title("he")).name == term.name
        assert TermSet({"name": {"$in": [term.name]}}).count() == 1

    def test_title_presentation_is_kept(self, titles):
        en, he = unique_name("Term")
        Term({"name": en, "titles": _titles(en, he, presentation="alone")}).save()
        assert Term().load({"name": en}).titles == _titles(en, he, presentation="alone")

    def test_validation(self, titles):
        en, he = unique_name("Term")
        other = _term()
        cases = [
            {"name": en + " Other", "titles": _titles(en, he)},  # the name is not the primary English title
            {"name": en, "titles": [{"lang": "en", "text": en, "primary": True}]},  # no Hebrew primary title
            {"name": en, "titles": [*_titles(en, he), {"lang": "en", "text": en}]},  # a title twice
            {"name": en, "titles": _titles(en, other.get_primary_title("he"))},  # a title of another term
            {"name": en + "-x", "titles": _titles(en + "-x", he)},  # a hyphen in the primary English title
            {"name": en, "titles": [*_titles(en, he), {"lang": "en", "text": en + " b", "note": "x"}]},  # a title key
        ]
        for attrs in cases:
            with pytest.raises(InputError):
                Term(attrs).save()
        with pytest.raises(InputError):
            Term({"titles": _titles(en, he)}).save()  # `name` is required
        assert Term().load({"name": en}) is None

    def test_scheme_without_a_scheme_record(self, titles):
        scheme = unique_name("Scheme")[0]
        term = _term(scheme=scheme)
        assert Term().load({"name": term.name}).scheme == scheme
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a term's scheme is a TERM_SCHEME row, created when a term names a scheme that has
            # no record (the loader's `term_scheme_created`); MongoDB keeps the bare string
            assert TermScheme().load({"name": scheme}) is not None
        else:
            assert TermScheme().load({"name": scheme}) is None

    def test_attributes_nothing_reads(self, titles):
        term = _term(
            scheme=_scheme(), order=3, category="Torah Portions", description={"en": "d"}, good_to_promote=True
        )
        loaded = Term().load({"name": term.name})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: `order`, `category`, `description` and `good_to_promote` are not stored (Decided
            # 35 and 48: nothing reads them)
            for attr in ("order", "category", "description", "good_to_promote"):
                assert not hasattr(loaded, attr)
        else:
            assert (loaded.order, loaded.category, loaded.good_to_promote) == (3, "Torah Portions", True)


class TestTermUpdate:
    @pytest.mark.parametrize("with_scheme", [True, False])
    def test_titles_update(self, titles, with_scheme):
        term = _term(scheme=_scheme() if with_scheme else None)
        he = term.get_primary_title("he")
        loaded = Term().load({"name": term.name})
        loaded.add_title(term.name + " Second", "en")
        loaded.save()
        change_term_hebrew(term.name, he + " חדש")
        again = Term().load({"name": term.name})
        assert again._id == term._id
        assert again.get_titles("en") == [term.name, term.name + " Second"]
        assert again.get_titles("he") == [he + " חדש"]
        assert Term().load_by_title(he) is None

    @pytest.mark.parametrize("with_scheme", [True, False])
    def test_rename(self, titles, with_scheme):
        scheme = _scheme() if with_scheme else None
        term = _term(scheme=scheme)
        old, he = term.name, term.get_primary_title("he")
        new = unique_name("Renamed")[0]
        data = {"_id": term._id, "name": new, "titles": _titles(new, he)}
        if scheme:
            data["scheme"] = scheme
        tracker.update(TEST_UID, Term, data)
        assert Term().load({"name": old}) is None
        loaded = Term().load({"name": new})
        assert loaded.titles == _titles(new, he)
        assert getattr(loaded, "scheme", None) == scheme
        assert Term().load_by_title(he).name == new
        h = model.HistorySet({"rev_type": "edit term", "new.name": new})
        assert h.count() == 1
        assert h[0].old["name"] == old

    def test_ref_of_a_term(self, titles):
        title, he = titles.new("TermRef")
        make_simple_index(title, he)
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), "WPChar Term En", "en", ["a", "b", "c"], direction="ltr")
        with_scheme = _term(scheme=_scheme(), ref=f"{title} 1:1-2")
        assert Term().load({"name": with_scheme.name}).ref == f"{title} 1:1-2"
        plain = _term(ref=f"{title} 1:1-2")
        loaded = Term().load({"name": plain.name})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a term without a scheme is a term translation (complete-model.md section 2), which
            # has no anchor: its `ref` is not kept (the loader's `term_ref_dropped`)
            assert not hasattr(loaded, "ref")
        else:
            assert loaded.ref == f"{title} 1:1-2"


class TestTermDelete:
    @pytest.mark.parametrize("with_scheme", [True, False])
    def test_tracker_delete(self, titles, with_scheme):
        term = _term(scheme=_scheme() if with_scheme else None)
        assert tracker.delete(TEST_UID, Term, term._id) == {"response": "ok"}
        assert Term().load({"name": term.name}) is None
        assert Term().load_by_title(term.get_primary_title("he")) is None
        assert model.HistorySet({"rev_type": "delete term", "old.name": term.name}).count() == 1
        assert tracker.delete(TEST_UID, Term, term._id) == {"error": f"item with id: {term._id} not found"}

    def test_delete_of_a_term_in_use(self, titles):
        en, he = unique_name("Cat")
        create_category(["Liturgy", en], en, he)
        term = Term().load({"name": en})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a category points at its term by key, so the term cannot go while the category
            # names it; MongoDB deletes it and leaves a category whose `sharedTitle` names no term
            with pytest.raises(InputError):
                term.delete()
            assert Term().load({"name": en}) is not None
        else:
            term.delete()
            assert Term().load({"name": en}) is None


class TestTermScheme:
    def test_create_rename_delete(self, titles):
        scheme = _scheme()
        a, b = _term(scheme=scheme), _term(scheme=scheme)
        assert sorted(t.name for t in TermScheme().load({"name": scheme}).get_terms()) == sorted([a.name, b.name])
        new = unique_name("SchemeRenamed")[0]
        ts = TermScheme().load({"name": scheme})
        ts.name = new
        ts.save()
        assert TermScheme().load({"name": scheme}) is None
        # the terms of the scheme follow its new name
        assert sorted(t.name for t in TermSet({"scheme": new})) == sorted([a.name, b.name])
        assert Term().load({"name": a.name}).scheme == new
        ts = TermScheme().load({"name": new})
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a scheme that terms belong to cannot be deleted (they point at it by key);
            # MongoDB deletes the record and the terms keep the name of a scheme that is gone
            with pytest.raises(InputError):
                ts.delete()
            for t in (a, b):
                Term().load({"name": t.name}).delete()
            ts.delete()
        else:
            ts.delete()
        assert TermScheme().load({"name": new}) is None


class TestNonUniqueTerm:
    def test_create_update_delete(self, titles):
        slug = f"{SLUG_PREFIX}Linker Term {uuid.uuid4().hex[:8]}"
        term = NonUniqueTerm({"slug": slug, "titles": _titles("WPChar Linker", "מונח בדיקה")}).save()
        assert term.slug == slug.lower().replace(" ", "-")
        loaded = NonUniqueTerm().load({"slug": term.slug})
        assert loaded.titles == _titles("WPChar Linker", "מונח בדיקה")
        assert loaded.get_primary_title("he") == "מונח בדיקה"
        # titles of linker terms need not be unique: a second term with the same titles and slug gets a numbered slug
        second = NonUniqueTerm({"slug": slug, "titles": _titles("WPChar Linker", "מונח בדיקה")}).save()
        assert second.slug == term.slug + "1"

        loaded.add_title("WPChar Linker Alt", "en")
        loaded.save()
        again = NonUniqueTerm().load({"slug": term.slug})
        assert again.get_titles("en") == ["WPChar Linker", "WPChar Linker Alt"]
        again.delete()
        second.delete()
        assert NonUniqueTerm().load({"slug": term.slug}) is None
        assert NonUniqueTerm().load({"slug": second.slug}) is None


class TestTermsApi:
    def test_post_update_get_delete(self, titles, staff):
        client, user = staff
        en, he = unique_name("ApiTerm")
        url = f"/api/terms/{en.replace(' ', '%20')}"
        assert _json(client.get(url)) == {"error": "Term does not exist."}
        body = {"name": en, "titles": _titles(en, he), "scheme": _scheme()}
        r = client.post(url, {"json": json.dumps(body)})
        assert r.status_code == 200
        assert _json(r)["name"] == en
        assert Term().load({"name": en}).titles == _titles(en, he)
        assert model.HistorySet({"rev_type": "add term", "new.name": en, "user": user.id}).count() == 1
        assert _json(client.post(url, {"json": json.dumps(body)})) == {"error": "Term already exists."}

        body["titles"] = [*_titles(en, he), {"lang": "he", "text": he + " נוסף"}]
        r = client.post(url + "?update=1", {"json": json.dumps(body)})
        assert _json(r)["titles"] == body["titles"]
        assert Term().load_by_title(he + " נוסף").name == en
        assert _json(client.get(url))["titles"] == body["titles"]

        assert _json(client.delete(url)) == {"response": "ok"}
        assert Term().load({"name": en}) is None
        assert _json(client.delete(url)) == {"error": f'Term "{en}" does not exist.'}

    def test_requires_staff(self, titles, db):
        en, he = unique_name("ApiTerm")
        r = Client().post(f"/api/terms/{en.replace(' ', '%20')}", {"json": json.dumps({"name": en})})
        assert _json(r) == {"error": "You must be logged in or use an API key to add, edit or delete terms."}
        assert Term().load({"name": en}) is None


class TestCheckTerm:
    def test_creates_a_term_when_neither_title_is_known(self, titles):
        en, he = unique_name("Check")
        assert check_term(en, he) == ""
        term = Term().load({"name": en})
        assert term.titles == _titles(en, he)
        assert not hasattr(term, "scheme")
        assert check_term(en, he) == ""
        other_he = he_tag("other") + " " + he
        assert "do not correspond to the same term" in check_term(en, other_he)
        assert Term().load_by_title(other_he) is None


# ---------------------------------------------------------------------------------------------
# categories
# ---------------------------------------------------------------------------------------------


def _category(parent=("Liturgy",), **kwargs):
    en, he = unique_name("Cat")
    return create_category([*parent, en], en, he, **kwargs)


def _book_in(titles, path, kind="CatBook"):
    title, he = titles.new(kind)
    make_simple_index(title, he, categories=list(path))
    return title


class TestCategoryCreate:
    def test_create_category_helper(self, titles):
        en, he = unique_name("Cat")
        cat = create_category(["Liturgy", en], en, he, searchRoot="Liturgy", order=70)
        loaded = Category().load({"path": ["Liturgy", en]})
        assert loaded._id == cat._id
        assert (loaded.lastPath, loaded.depth, loaded.sharedTitle) == (en, 2, en)
        assert (loaded.order, loaded.searchRoot) == (70, "Liturgy")
        assert loaded.get_primary_title("he") == he
        contents = loaded.contents()
        assert "titles" not in contents and contents["path"] == ["Liturgy", en]
        # the helper made the term of the category, in the scheme of category terms
        term = Term().load({"name": en})
        assert (term.scheme, term.titles) == ("toc_categories", _titles(en, he))
        assert [c.path for c in CategorySet({"path.0": "Liturgy", "path.1": en})] == [["Liturgy", en]]

    def test_existing_term_is_used(self, titles):
        term = _term("Cat")
        cat = create_category(["Liturgy", term.name])
        assert cat.sharedTitle == term.name
        loaded = Category().load({"path": ["Liturgy", term.name]})
        assert loaded.get_primary_title("he") == term.get_primary_title("he")
        assert Term().load({"name": term.name}).titles == term.titles
        with pytest.raises(Exception, match="Need term names"):
            create_category(["Liturgy", unique_name("Cat")[0]])

    def test_category_with_its_own_titles(self, titles):
        en, he = unique_name("Cat")
        cat = Category()
        cat.add_primary_titles(en, he)
        cat.path = ["Liturgy", en]
        cat.enDesc, cat.heDesc = "A fixture category", "קטגוריה"
        cat.enShortDesc, cat.heShortDesc = "short", "קצר"
        cat.isPrimary = True
        cat.save(override_dependencies=True)
        loaded = Category().load({"path": ["Liturgy", en]})
        assert loaded.sharedTitle is None
        assert loaded.get_titles_object() == _titles(en, he)
        assert (loaded.lastPath, loaded.depth) == (en, 2)
        assert (loaded.enDesc, loaded.heDesc, loaded.enShortDesc, loaded.heShortDesc) == (
            "A fixture category",
            "קטגוריה",
            "short",
            "קצר",
        )
        assert loaded.isPrimary is True
        assert Term().load({"name": en}) is None

    def test_duplicate_path_rejected(self, titles):
        cat = _category()
        with pytest.raises(DuplicateRecordError) as e:
            create_category(cat.path)
        assert str(e.value) == f"Category with path {cat.path} already exists"
        assert CategorySet({"path": cat.path}).count() == 1

    def test_validation(self, titles):
        en, he = unique_name("Cat")
        term = _term("Cat")
        cat = Category()
        cat.add_shared_term(term.name)
        cat.path = ["Liturgy", en]  # the path does not end with the category's name
        cat.lastPath = en
        with pytest.raises(AssertionError):
            cat.save(override_dependencies=True)
        cat = Category()
        cat.add_shared_term(term.name)
        cat.path = ["Liturgy", term.name]
        cat.order = "first"
        with pytest.raises(AssertionError):
            cat.save(override_dependencies=True)
        cat = Category()
        cat.add_primary_titles(en + "-x", he)  # a hyphen in the primary English title
        cat.path = ["Liturgy", en + "-x"]
        with pytest.raises(InputError):
            cat.save(override_dependencies=True)
        assert CategorySet({"path.0": "Liturgy", "path.1": {"$in": [en, term.name, en + "-x"]}}).count() == 0

    def test_parent_must_exist(self, titles):
        term = _term("Cat")
        cat = Category()
        cat.add_shared_term(term.name)
        cat.path = ["WPChar No Such Parent", term.name]
        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: a category's path is its parent's path plus its own name, so a category needs its
            # parent; MongoDB stores any path (only the API checks the parent)
            with pytest.raises(InputError):
                cat.save(override_dependencies=True)
            assert Category().load({"path": cat.path}) is None
        else:
            cat.save(override_dependencies=True)
            assert Category().load({"path": cat.path}) is not None


class TestCategoryChange:
    def test_rename_category(self, titles):
        cat = _category()
        old_path = cat.path[:]
        child_name, child_he = unique_name("Sub")
        child = create_category([*old_path, child_name], child_name, child_he)
        titles.toc = True
        model.library.rebuild_toc()  # (the helpers save without notifications: the caller rebuilds, as the scripts do)
        book = _book_in(titles, old_path)
        child_book = _book_in(titles, child.path)
        en, he = unique_name("CatRenamed")
        renamed = rename_category(Category().load({"path": old_path}), en, he)
        new_path = ["Liturgy", en]
        assert renamed.path == new_path
        assert Category().load({"path": old_path}) is None
        loaded = Category().load({"path": new_path})
        assert (loaded.sharedTitle, loaded.lastPath, loaded.get_primary_title("he")) == (en, en, he)
        assert Term().load({"name": en}).scheme == "toc_categories"
        # sub-categories and the indexes below follow
        assert Category().load({"path": [*new_path, child_name]}) is not None
        assert Category().load({"path": [*old_path, child_name]}) is None
        assert model.Index().load({"title": book}).categories == new_path
        assert model.Index().load({"title": child_book}).categories == [*new_path, child_name]
        # the term of the old name stays
        assert Term().load({"name": old_path[-1]}) is not None

    def test_move_category_into(self, titles):
        cat = _category()
        old_path = cat.path[:]
        sub_en, sub_he = unique_name("Sub")
        create_category([*old_path, sub_en], sub_en, sub_he)
        target = _category(parent=("Liturgy",))
        titles.toc = True
        model.library.rebuild_toc()
        book = _book_in(titles, [*old_path, sub_en])
        move_category_into(old_path, target.path)
        new_path = [*target.path, old_path[-1]]
        assert Category().load({"path": old_path}) is None
        assert Category().load({"path": new_path}).depth == 3
        assert Category().load({"path": [*new_path, sub_en]}).depth == 4
        assert model.Index().load({"title": book}).categories == [*new_path, sub_en]
        # and to the root of the table of contents
        move_category_into(new_path, None)
        assert Category().load({"path": [old_path[-1]]}).depth == 1
        assert Category().load({"path": [old_path[-1], sub_en]}).depth == 2
        assert model.Index().load({"title": book}).categories == [old_path[-1], sub_en]

    def test_move_index_into(self, titles):
        cat = _category()
        titles.toc = True
        model.library.rebuild_toc()
        book = _book_in(titles, ["Liturgy"])
        move_index_into(book, cat.path)
        assert model.Index().load({"title": book}).categories == cat.path
        move_index_into(model.library.get_index(book), Category().load({"path": ["Liturgy"]}))
        assert model.Index().load({"title": book}).categories == ["Liturgy"]

    def test_update_attributes_with_tracker(self, titles):
        cat = _category()
        titles.toc = True
        data = Category().load({"path": cat.path}).contents()
        data.update({"enDesc": "Described", "heDesc": "תיאור", "order": 15})
        updated = tracker.update(TEST_UID, Category, data)
        assert updated._id == cat._id
        loaded = Category().load({"path": cat.path})
        assert (loaded.enDesc, loaded.heDesc, loaded.order) == ("Described", "תיאור", 15)
        h = model.HistorySet({"rev_type": "edit category", "new.path": cat.path})
        assert h.count() == 1
        # a save that notifies puts the category into the table of contents
        node = model.library.get_toc_tree().lookup(cat.path)
        assert node is not None and node.get_primary_title("en") == cat.path[-1]

    def test_path_change_cascades(self, titles):
        """The category editor's rename: `origPath` names the stored category, `path` its new place."""
        cat = _category()
        titles.toc = True
        old_path = cat.path[:]
        sub_en, sub_he = unique_name("Sub")
        tracker.add(TEST_UID, Category, {"path": [*old_path, sub_en], "sharedTitle": _named_term(sub_en, sub_he)})
        book = _book_in(titles, [*old_path, sub_en])
        target = _term("CatTarget")
        data = Category().load({"path": old_path}).contents()
        data.update({"origPath": old_path, "path": ["Liturgy", target.name], "sharedTitle": target.name})
        tracker.update(TEST_UID, Category, data)
        new_path = ["Liturgy", target.name]
        assert Category().load({"path": old_path}) is None
        assert Category().load({"path": new_path}).lastPath == target.name
        assert Category().load({"path": [*new_path, sub_en]}) is not None
        assert model.Index().load({"title": book}).categories == [*new_path, sub_en]
        assert model.library.get_index(book).categories == [*new_path, sub_en]
        toc = model.library.get_toc_tree()
        assert toc.lookup(old_path) is None
        assert toc.lookup([*new_path, sub_en]) is not None

    def test_reorder_children(self, titles):
        cat = _category()
        titles.toc = True
        sub_en, sub_he = unique_name("Sub")
        tracker.add(TEST_UID, Category, {"path": [*cat.path, sub_en], "sharedTitle": _named_term(sub_en, sub_he)})
        first, second = _book_in(titles, cat.path), _book_in(titles, cat.path)
        results = update_order_of_category_children(cat.path, TEST_UID, [second, sub_en, first])
        assert [r.get("order") for r in results] == [[5], 10, [15]]
        assert model.Index().load({"title": second}).order == [5]
        assert model.Index().load({"title": first}).order == [15]
        assert Category().load({"path": [*cat.path, sub_en]}).order == 10


def _named_term(en, he):
    Term({"name": en, "titles": _titles(en, he)}).save()
    return en


class TestCategoryDelete:
    def test_delete(self, titles):
        cat = _category()
        titles.toc = True
        loaded = Category().load({"path": cat.path})
        # a category the table of contents does not know (saved without notifications) is not deleted
        assert loaded.can_delete() is False
        loaded.delete()
        assert Category().load({"path": cat.path}) is not None
        model.library.rebuild_toc()
        book = _book_in(titles, cat.path)
        assert Category().load({"path": cat.path}).can_delete() is False  # it has a book
        model.library.get_index(book).delete()
        loaded = Category().load({"path": cat.path})
        assert loaded.can_delete() is True
        loaded.delete()
        assert Category().load({"path": cat.path}) is None
        assert Term().load({"name": cat.path[-1]}) is not None  # its term stays


class TestCategoryApi:
    def test_post_get_delete(self, titles, staff):
        client, user = staff
        titles.toc = True
        en, he = unique_name("ApiCat")
        path = ["Liturgy", en]
        url = "/api/category/" + "/".join(path).replace(" ", "%20")
        assert _json(client.get(url))["error"] == "Category not found"
        assert _json(client.get(url))["closest_parent"]["path"] == ["Liturgy"]
        r = client.post(
            "/api/category",
            json.dumps({"path": path, "sharedTitle": en, "heSharedTitle": he, "enDesc": "By API"}),
            content_type="application/json",
        )
        assert r.status_code == 200
        assert _json(r)["update"]["path"] == path
        loaded = Category().load({"path": path})
        assert (loaded.sharedTitle, loaded.enDesc, loaded.get_primary_title("he")) == (en, "By API", he)
        assert Term().load({"name": en}).titles == _titles(en, he)
        assert model.HistorySet({"rev_type": "add category", "new.path": path, "user": user.id}).count() == 1
        assert model.library.get_toc_tree().lookup(path) is not None
        assert _json(client.get(url))["path"] == path
        again = client.post(
            "/api/category", json.dumps({"path": path, "sharedTitle": en}), content_type="application/json"
        )
        assert _json(again) == {"error": f"Category Liturgy, {en} already exists."}
        orphan = client.post(
            "/api/category",
            json.dumps({"path": ["WPChar No Such Parent", en], "sharedTitle": en}),
            content_type="application/json",
        )
        assert _json(orphan) == {"error": "No parent category found: WPChar No Such Parent"}

        assert _json(client.delete(url)) == {"status": "OK"}
        assert Category().load({"path": path}) is None
        assert model.library.get_toc_tree().lookup(path) is None
        assert _json(client.delete(url)) == {"error": f"Category {'/'.join(path)} doesn't exist"}

    def test_requires_staff(self, titles, db):
        en = unique_name("ApiCat")[0]
        r = Client().post("/api/category", json.dumps({"path": ["Liturgy", en]}), content_type="application/json")
        assert _json(r) == {"error": "You must be logged in or use an API key to add or delete categories."}
        assert Category().load({"path": ["Liturgy", en]}) is None


# ---------------------------------------------------------------------------------------------
# a term rename and what is titled by the term
# ---------------------------------------------------------------------------------------------


class TestTermRenameCascade:
    def test_rename_reaches_indexes_and_categories(self, titles):
        scheme = _scheme()
        node_term = _term("NodeTerm", scheme=scheme)
        cat = _category()
        titles.toc = True
        model.library.rebuild_toc()
        cat_name = cat.path[-1]
        title, he = titles.new("TermBook")
        d = simple_index_dict(title, he, categories=cat.path)
        d["schema"] = {
            "nodeType": "SchemaNode",
            "key": title,
            "titles": _titles(title, he),
            "nodes": [
                {
                    "nodeType": "JaggedArrayNode",
                    "key": node_term.name,
                    "sharedTitle": node_term.name,
                    "depth": 1,
                    "sectionNames": ["Paragraph"],
                    "addressTypes": ["Integer"],
                }
            ],
        }
        model.Index(d).save()
        tracker.modify_text(
            TEST_UID, model.Ref(f"{title}, {node_term.name}"), "WPChar Term En", "en", ["a", "b"], direction="ltr"
        )
        assert model.library.get_toc_tree().lookup([*cat.path, title]) is not None

        new_node = unique_name("NodeRenamed")[0]
        t = Term().load({"name": node_term.name})
        t.name = new_node
        t.title_group.add_title(new_node, "en", True, True)
        t.title_group.remove_title(node_term.name, "en")
        t.save()
        new_cat = unique_name("CatRenamed")[0]
        t = Term().load({"name": cat_name})
        t.name = new_cat
        t.title_group.add_title(new_cat, "en", True, True)
        t.title_group.remove_title(cat_name, "en")
        t.save()

        if BACKEND == "postgres":
            # EXPECTED DIFFERENCE: nodes, categories and works point at a term by key, so a renamed term renames what
            # it titles: the node's shared title and refs, the category's path, the paths of the indexes below it and
            # the table of contents. MongoDB has no cascade for a term's name (dependencies.py: "TODO cascade change
            # to Term.name"): the index and the category keep the old name and no longer find their term.
            node = model.Index().load({"title": title}).nodes.children[0]
            assert node.sharedTitle == new_node
            assert model.Ref(f"{title}, {new_node} 2").text("en").text == "b"
            new_path = [*cat.path[:-1], new_cat]
            assert Category().load({"path": cat.path}) is None
            assert Category().load({"path": new_path}).sharedTitle == new_cat
            assert model.Index().load({"title": title}).categories == new_path
            assert model.library.get_index(title).categories == new_path
            toc = model.library.get_toc_tree()
            assert toc.lookup(cat.path) is None
            assert toc.lookup([*new_path, title]) is not None
        else:
            raw = mongo_db.index.find_one({"title": title})
            assert raw["schema"]["nodes"][0]["sharedTitle"] == node_term.name
            assert mongo_db.category.find_one({"path": cat.path})["sharedTitle"] == cat_name
