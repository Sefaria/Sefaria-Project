"""The switch endpoint, /api/siddur/switch (reader/views.py, siddur_switch_api)."""

import pytest
from django.test import TestCase


class SiddurSwitchApiTest(TestCase):
    url = "/api/siddur/switch"

    def get(self, **params):
        return self.client.get(self.url, params).json()

    def test_a_target_not_offered_is_an_error(self):
        for book in ("Rabbi Sacks on Siddur", "Genesis", ""):
            with self.subTest(book=book):
                self.assertIn("error", self.get(ref="Siddur Sefard, Weekday Mincha, Korbanot", book=book))

    def test_a_missing_target_is_an_error(self):
        self.assertIn("error", self.get(ref="Siddur Sefard, Weekday Mincha, Korbanot"))

    def test_a_ref_that_does_not_parse_is_an_error(self):
        self.assertIn("error", self.get(ref="No Such Book At All 4:5", book="Siddur Sefard"))

    def test_a_missing_ref_is_an_error(self):
        self.assertIn("error", self.get(book="Siddur Sefard"))

    @pytest.mark.needs_corpus
    def test_returns_the_ref_and_how_it_landed(self):
        self.assertEqual(
            self.get(ref="Siddur_Sefard,_Upon_Arising,_Upon_Entering_Synagogue.2", book="Siddur Ashkenaz"),
            {"ref": "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Ma Tovu", "how": "prayer"},
        )

    @pytest.mark.needs_corpus
    def test_needs_no_login_and_returns_the_book_when_nothing_matches(self):
        self.assertEqual(self.get(ref="Genesis 1:1", book="Siddur Sefard"), {"ref": "Siddur Sefard", "how": "book"})
