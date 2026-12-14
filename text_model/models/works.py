"""Domain 1: categories, terms, section names, titles, works (complete-model.md section 2)."""

from django.contrib.postgres.fields import ArrayField
from django.db import models

from text_model.fields import NumericField

from ._helpers import exactly_one


class Category(models.Model):
    category_id = models.AutoField(primary_key=True)
    parent = models.ForeignKey(
        "self", models.PROTECT, null=True, related_name="children", db_comment="null at the root"
    )
    term = models.ForeignKey(
        "Term",
        models.PROTECT,
        null=True,
        related_name="categories",
        db_comment="title comes from the term (1265 of 1266)",
    )
    position = models.IntegerField(null=True, db_comment="order")
    is_primary = models.BooleanField(null=True)
    search_root = models.TextField(null=True, db_comment="13 rows")
    description_en = models.TextField(null=True)
    description_he = models.TextField(null=True)
    short_description_en = models.TextField(null=True)
    short_description_he = models.TextField(null=True)

    class Meta:
        db_table = "category"


class TermScheme(models.Model):
    term_scheme_id = models.AutoField(primary_key=True)
    name = models.TextField()

    class Meta:
        db_table = "term_scheme"
        constraints = [models.UniqueConstraint(fields=["name"], name="term_scheme_name_key")]


class Term(models.Model):
    """Shared titles and scheme members only (818 rows); see SectionName and TermTranslation for the rest."""

    term_id = models.AutoField(primary_key=True)
    name = models.TextField(db_comment="818 rows: shared titles and scheme members")
    term_scheme = models.ForeignKey(
        TermScheme, models.PROTECT, null=True, related_name="terms", db_comment="nullable; only Parasha is read"
    )
    anchor = models.ForeignKey(
        "Anchor", models.PROTECT, null=True, related_name="+", db_comment="the 54 parasha terms; read by ref parsing"
    )

    class Meta:
        db_table = "term"
        constraints = [models.UniqueConstraint(fields=["name"], name="term_name_key")]


class SectionName(models.Model):
    section_name_id = models.AutoField(primary_key=True)
    name = models.TextField(db_comment="as stored today, byte for byte (86 rows); may be the empty string")
    name_he = models.TextField(db_comment="what heSectionNames returns today, empty when none")
    is_in_client_terms = models.BooleanField(
        default=False, db_default=False, db_comment="true for the 40 that are terms today"
    )

    class Meta:
        db_table = "section_name"
        constraints = [models.UniqueConstraint(fields=["name"], name="section_name_name_key")]


class TermTranslation(models.Model):
    """Its titles (the primary English and Hebrew among them) are TITLE rows owned by `term_translation_name`."""

    name = models.TextField(primary_key=True, db_comment="1933 rows, former terms with no other role")

    class Meta:
        db_table = "term_translation"


class Title(models.Model):
    TITLE_OWNERS = ("work", "node", "term", "category", "linker_term", "term_translation")

    title_id = models.AutoField(primary_key=True)
    work = models.ForeignKey("Work", models.CASCADE, null=True, related_name="titles", db_comment="exactly one owner")
    node = models.ForeignKey("Node", models.CASCADE, null=True, related_name="titles", db_comment="exactly one owner")
    term = models.ForeignKey(Term, models.CASCADE, null=True, related_name="titles", db_comment="exactly one owner")
    category = models.ForeignKey(
        Category, models.CASCADE, null=True, related_name="titles", db_comment="exactly one owner (1 row)"
    )
    linker_term = models.ForeignKey(
        "LinkerTerm",
        models.CASCADE,
        null=True,
        to_field="slug",
        db_column="linker_term_slug",
        db_index=False,
        related_name="titles",
        db_comment="exactly one owner",
    )
    term_translation = models.ForeignKey(
        "TermTranslation",
        models.CASCADE,
        null=True,
        db_column="term_translation_name",
        db_index=False,
        related_name="titles",
        db_comment="exactly one owner: every title of a term translation, in stored order (ruling of 2026-11-27)",
    )
    language = models.TextField()
    title_text = models.TextField()
    is_primary = models.BooleanField(default=False, db_default=False)
    display_mode = models.TextField(null=True, db_comment="only 'both', 10 rows")

    class Meta:
        db_table = "title"
        indexes = [models.Index(fields=["linker_term"], name="title_linker_term_slug_idx")]
        constraints = [
            models.CheckConstraint(
                condition=exactly_one("work", "node", "term", "category", "linker_term", "term_translation"),
                name="title_exactly_one_owner",
            )
        ]


class Work(models.Model):
    work_id = models.AutoField(primary_key=True)
    title = models.TextField()
    category = models.ForeignKey(Category, models.PROTECT, null=True, related_name="works")
    default_structure = models.ForeignKey(
        "Structure", models.SET_NULL, null=True, related_name="+", db_comment="default_struct"
    )
    collective_term = models.ForeignKey(
        Term, models.PROTECT, null=True, related_name="collective_works", db_comment="collective_title"
    )
    dependence = models.TextField(null=True, db_comment="Commentary, Targum, Midrash, Guides")
    base_text_mapping = models.TextField(null=True, db_comment="for commentaries that stay jagged-array nodes")
    composition_year_start = models.IntegerField(null=True)
    composition_year_end = models.IntegerField(null=True)
    has_error_margin = models.BooleanField(
        null=True,
        db_comment="Mongo hasErrorMargin verbatim (null when absent): the composition date is approximate, shown "
        "with 'c.'; editorial, not derivable from the date range (20 works disagree with that rule)",
    )
    publication_year_start = models.IntegerField(null=True)
    publication_year_end = models.IntegerField(null=True)
    era = models.TextField(null=True)
    composition_place_key = models.TextField(null=True, db_comment="place stays in Mongo")
    publication_place_key = models.TextField(null=True)
    description_en = models.TextField(null=True)
    description_he = models.TextField(null=True)
    short_description_en = models.TextField(null=True)
    short_description_he = models.TextField(null=True)
    dedication_en = models.TextField(null=True, db_comment="19 rows")
    dedication_he = models.TextField(null=True)
    is_cited = models.BooleanField(null=True)
    is_hidden = models.BooleanField(null=True)
    category_position = NumericField(null=True, db_comment="order[0]")
    corpus = models.TextField(null=True, db_comment="188 rows")
    is_complete_he = models.BooleanField(null=True, db_comment="vstate flag")
    is_complete_en = models.BooleanField(null=True, db_comment="vstate flag")
    editorial_flags = models.JSONField(null=True, db_comment="5 dashboard-only vstate flags")
    empty_date_fields = ArrayField(
        models.TextField(),
        null=True,
        db_comment="compDate / pubDate stored as an empty list in Mongo (3 works); the mobile About box reads [] "
        "differently from a missing date",
    )

    class Meta:
        db_table = "work"
        constraints = [models.UniqueConstraint(fields=["title"], name="work_title_key")]


class WorkAuthor(models.Model):
    pk = models.CompositePrimaryKey("work_id", "topic_id")
    work = models.ForeignKey(Work, models.CASCADE, db_index=False, related_name="authors")
    topic = models.ForeignKey(
        "Topic", models.PROTECT, related_name="authored_works", db_comment="author topic, section 6.2"
    )
    position = models.IntegerField(null=True)

    class Meta:
        db_table = "work_author"


class WorkBaseText(models.Model):
    pk = models.CompositePrimaryKey("work_id", "base_work_id")
    work = models.ForeignKey(Work, models.CASCADE, db_index=False, related_name="base_texts")
    base_work = models.ForeignKey(Work, models.PROTECT, related_name="dependent_works")
    position = models.IntegerField(null=True)
    written_title = models.TextField(
        null=True,
        db_comment="the base text title as Mongo writes it, when it is not the base work's title (9 rows, e.g. "
        "'Shulchan_Arukh,_Orach_Chayim'); null otherwise",
    )

    class Meta:
        db_table = "work_base_text"
