import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "community_books_e2e_cleanup.py"
spec = importlib.util.spec_from_file_location("community_books_e2e_cleanup", SCRIPT)
cleanup_script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup_script)

Ref = cleanup_script.CommunityBookRef


class FakeRepository:
    def __init__(self, books):
        self.books = list(books)
        self.deleted = []

    def find_by_prefix(self, prefix):
        return [b for b in self.books if cleanup_script.title_matches_prefix(b.title, prefix)]

    def delete(self, title):
        self.deleted.append(title)
        self.books = [b for b in self.books if b.title != title]


class TestDatabaseAllowList:
    @pytest.mark.parametrize(
        "db_name,host",
        [("sefaria", "localhost"), ("sefaria", "127.0.0.1"), ("sefaria-community-books", "mongo")],
    )
    def test_allows_the_e2e_and_cauldron_databases(self, db_name, host):
        assert cleanup_script.check_database_allowed(db_name, host) is None

    @pytest.mark.parametrize(
        "db_name,host",
        [("sefaria-prod", "localhost"), ("sefaria-integration", "mongo"), ("admin", "localhost")],
    )
    def test_refuses_any_other_database(self, db_name, host):
        with pytest.raises(cleanup_script.RefusedError, match="allowed are"):
            cleanup_script.check_database_allowed(db_name, host)

    def test_refuses_the_production_name_on_a_remote_host(self):
        with pytest.raises(cleanup_script.RefusedError, match="allowed hosts"):
            cleanup_script.check_database_allowed("sefaria", "mongo.prod.internal")


class TestPrefix:
    def test_matches_only_titles_that_start_with_the_prefix(self):
        assert cleanup_script.title_matches_prefix("e2e-1 Book", "e2e-1")
        assert not cleanup_script.title_matches_prefix("My e2e-1 Book", "e2e-1")

    def test_pattern_escapes_regex_characters_and_anchors_the_start(self):
        assert cleanup_script.prefix_pattern("e2e.1+") == r"^e2e\.1\+"

    @pytest.mark.parametrize("prefix", ["", "e2", "abc"])
    def test_refuses_a_prefix_too_short_to_be_a_run_id(self, prefix):
        repo = FakeRepository([Ref("anything", 1)])
        with pytest.raises(cleanup_script.RefusedError, match="at least"):
            cleanup_script.cleanup(repo, prefix, lambda ids: 0)
        assert repo.deleted == []


class TestCleanup:
    def test_deletes_only_prefixed_books_and_reports_zero_left(self):
        repo = FakeRepository([Ref("e2e-7 One", 5), Ref("e2e-7 Two", 5), Ref("e2e-8 Other", 5), Ref("Genesis", 1)])
        seen_ids = []

        def record(ids):
            seen_ids.extend(ids)
            return 0

        left = cleanup_script.cleanup(repo, "e2e-7", record)

        assert left == 0
        assert repo.deleted == ["e2e-7 One", "e2e-7 Two"]
        assert [b.title for b in repo.books] == ["e2e-8 Other", "Genesis"]
        assert seen_ids == [5, 5]

    def test_reports_books_that_survived_deletion(self):
        class StubbornRepository(FakeRepository):
            def delete(self, title):
                self.deleted.append(title)

        repo = StubbornRepository([Ref("e2e-7 One", 5)])
        assert cleanup_script.cleanup(repo, "e2e-7", lambda ids: 0) == 1


class TestStoredOriginals:
    def test_removes_only_the_submitters_upload_folders(self, tmp_path):
        for user_id in (5, 6):
            (tmp_path / "uploads" / str(user_id)).mkdir(parents=True)
            (tmp_path / "uploads" / str(user_id) / "a.docx").write_bytes(b"x")

        removed = cleanup_script.remove_stored_originals(tmp_path, [5, 5, 9])

        assert removed == 1
        assert not (tmp_path / "uploads" / "5").exists()
        assert (tmp_path / "uploads" / "6" / "a.docx").read_bytes() == b"x"
