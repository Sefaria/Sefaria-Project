"""Domain 2: structures, nodes, lexicons, linker terms (complete-model.md section 3)."""

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Q

from ._helpers import exactly_one, one_of

STRUCTURE_KINDS = ("complete", "organizational")
NODE_KINDS = ("schema", "jagged_array", "derived", "reference", "dictionary")
REFERENCEABILITY_VALUES = ("true", "false", "optional")


class Structure(models.Model):
    structure_id = models.AutoField(primary_key=True)
    work = models.ForeignKey("Work", models.CASCADE, related_name="structures")
    name = models.TextField(null=True, db_comment="null for the schema; the alt struct name otherwise")
    kind = models.TextField(db_comment="complete or organizational")
    is_canonical = models.BooleanField(
        default=False, db_default=False, db_comment="the structure legacy refs address (today's schema)"
    )
    is_hidden_in_nav = models.BooleanField(null=True, db_comment="exclude_structs")
    position = models.IntegerField(null=True)

    class Meta:
        db_table = "structure"
        constraints = [models.CheckConstraint(condition=one_of("kind", STRUCTURE_KINDS), name="structure_kind_check")]


class Node(models.Model):
    node_id = models.AutoField(primary_key=True)
    structure = models.ForeignKey(Structure, models.CASCADE, related_name="nodes")
    parent = models.ForeignKey("self", models.CASCADE, null=True, related_name="children")
    position = models.IntegerField(null=True)
    kind = models.TextField(db_comment="schema, jagged_array, derived, reference, dictionary")
    node_key = models.TextField(null=True, db_comment="unique among siblings")
    is_default = models.BooleanField(default=False, db_default=False, db_comment="1159 schema + 88 alt nodes")
    term = models.ForeignKey("Term", models.PROTECT, null=True, related_name="nodes", db_comment="shared title")
    numeric_equivalent = models.IntegerField(null=True, db_comment="linker")
    referenceability = models.TextField(null=True, db_comment="linker: true, false or optional")
    is_segment_level_dibbur_hamatchil = models.BooleanField(
        default=False, db_default=False, db_comment="resolve children by dibbur hamatchil"
    )

    class Meta:
        db_table = "node"
        constraints = [
            models.CheckConstraint(condition=one_of("kind", NODE_KINDS), name="node_kind_check"),
            models.CheckConstraint(
                condition=one_of("referenceability", REFERENCEABILITY_VALUES), name="node_referenceability_check"
            ),
            models.UniqueConstraint(
                fields=["parent", "node_key"], condition=Q(parent__isnull=False), name="node_key_unique_among_siblings"
            ),
            models.UniqueConstraint(
                fields=["structure", "node_key"], condition=Q(parent__isnull=True), name="node_key_unique_among_roots"
            ),
        ]


class SchemaNode(models.Model):
    node = models.OneToOneField(Node, models.CASCADE, primary_key=True, related_name="schema_node")

    class Meta:
        db_table = "schema_node"
        db_table_comment = "NODE subtype; node.kind must be 'schema' (deferred trigger)"


class JaggedArrayNode(models.Model):
    node = models.OneToOneField(Node, models.CASCADE, primary_key=True, related_name="jagged_array_node")
    depth = models.IntegerField()
    dibbur_hamatchil_regexes = ArrayField(
        models.TextField(), null=True, db_comment="splits the dibbur hamatchil from HTML input"
    )
    toc_zoom = models.IntegerField(null=True, db_comment="UI hint")
    index_offsets_by_depth = models.JSONField(
        null=True,
        db_comment="Mongo's index_offsets_by_depth verbatim (Decided 37): how far the displayed numbers of a level "
        "start above 1; null when the node has none",
    )
    lengths = ArrayField(
        models.IntegerField(),
        null=True,
        db_comment="Mongo's lengths verbatim (number of sections, segments...): drives ref validation and the "
        "length fields of text responses; checked against the placements (problem lengths_differ_from_text)",
    )
    ref_lookup_first_work = models.ForeignKey(
        "Work",
        models.PROTECT,
        null=True,
        related_name="+",
        db_comment="37 Bavli roots: the Mishnah work whose ref pattern is tried first",
    )

    class Meta:
        db_table = "jagged_array_node"
        db_table_comment = "NODE subtype; node.kind must be 'jagged_array' (deferred trigger)"


class DerivedJaggedArrayNode(models.Model):
    node = models.OneToOneField(Node, models.CASCADE, primary_key=True, related_name="derived_jagged_array_node")
    target_jagged_array_node = models.ForeignKey(JaggedArrayNode, models.PROTECT, related_name="derived_nodes")
    additional_depth = models.IntegerField(db_comment="its added levels are NODE_LEVEL rows")

    class Meta:
        db_table = "derived_jagged_array_node"
        db_table_comment = "NODE subtype; node.kind must be 'derived' (deferred trigger)"


class NodeLevel(models.Model):
    pk = models.CompositePrimaryKey("node_id", "level")
    node = models.ForeignKey(
        Node, models.CASCADE, db_index=False, related_name="levels", db_comment="a jagged-array or derived node"
    )
    level = models.IntegerField(db_comment="0 is the outermost")
    address_type = models.TextField(db_comment="Integer, Talmud, Perek...")
    section_name = models.ForeignKey("SectionName", models.PROTECT, related_name="node_levels")
    is_referenceable = models.BooleanField(null=True, db_comment="linker")

    class Meta:
        db_table = "node_level"
        db_table_comment = "node.kind must be 'jagged_array' or 'derived' (deferred trigger)"
        constraints = [models.CheckConstraint(condition=Q(level__gte=0), name="node_level_level_check")]


class ReferenceNode(models.Model):
    node = models.OneToOneField(Node, models.CASCADE, primary_key=True, related_name="reference_node")
    target_structure = models.ForeignKey(
        Structure, models.PROTECT, null=True, related_name="+", db_comment="may belong to another work"
    )
    target_node = models.ForeignKey(
        Node,
        models.PROTECT,
        related_name="+",
        db_comment="the node the written ref names; with null addresses, the whole node (98 schema, 77 jagged-array)",
    )
    start_address = ArrayField(
        models.IntegerField(),
        null=True,
        db_comment="the written ref's start: displayed address numbers at the depth it was written (null: the whole "
        "target node); with end_address, the data of the entry",
    )
    end_address = ArrayField(
        models.IntegerField(),
        null=True,
        db_comment="the written ref's end, the same length as start_address",
    )
    start_chunk = models.ForeignKey(
        "Chunk",
        models.PROTECT,
        null=True,
        related_name="+",
        db_comment="resolved range, derived from the target and addresses (and the start-only and named-section "
        "rulings); null when the range has no text",
    )
    end_chunk = models.ForeignKey(
        "Chunk",
        models.PROTECT,
        null=True,
        related_name="+",
        db_comment="resolved range, derived; null when the range has no text",
    )
    address_number = models.IntegerField(null=True, db_comment="explicit number among numbered siblings")
    child_address_type = models.TextField(null=True, db_comment="set on a parent of numbered children")
    has_base_section_list = models.BooleanField(
        default=False, db_default=False, db_comment="list the base sections inside the range"
    )
    section_names = ArrayField(
        models.TextField(),
        null=True,
        db_comment="the leaf's sectionNames verbatim (null when Mongo has none); not derivable",
    )
    child_numbering = models.JSONField(
        null=True,
        db_comment="a numbered leaf's startingAddress / addresses / skipped_addresses verbatim (null when none): "
        "the clients number the children from this encoding; address_number holds the resulting numbers",
    )

    class Meta:
        db_table = "reference_node"
        db_table_comment = "NODE subtype; node.kind must be 'reference' (deferred trigger)"
        constraints = [
            models.CheckConstraint(
                condition=Q(start_chunk__isnull=True, end_chunk__isnull=True)
                | Q(start_chunk__isnull=False, end_chunk__isnull=False),
                name="reference_node_chunk_range_both_or_neither",
            ),
            models.CheckConstraint(
                condition=Q(start_address__isnull=True, end_address__isnull=True)
                | Q(
                    start_address__isnull=False,
                    end_address__isnull=False,
                    start_address__len__gte=1,
                    end_address__len=models.F("start_address__len"),
                ),
                name="reference_node_address_pair",
            ),
        ]


class DictionaryNode(models.Model):
    node = models.OneToOneField(Node, models.CASCADE, primary_key=True, related_name="dictionary_node")
    lexicon = models.ForeignKey("Lexicon", models.PROTECT, related_name="dictionary_nodes")
    headword_map = models.JSONField(
        null=True, db_comment="Mongo headwordMap verbatim: [letter, ref] per letter section; checked against entries"
    )
    first_word = models.TextField(null=True, db_comment="Mongo firstWord verbatim; checked against entry order")
    last_word = models.TextField(null=True, db_comment="Mongo lastWord verbatim; checked against entry order")

    class Meta:
        db_table = "dictionary_node"
        db_table_comment = "NODE subtype; node.kind must be 'dictionary' (deferred trigger)"


class Lexicon(models.Model):
    lexicon_id = models.AutoField(primary_key=True)
    name = models.TextField()
    work = models.ForeignKey(
        "Work",
        models.PROTECT,
        null=True,
        related_name="lexicons",
        db_comment="null for Strong's and Halachic Terminology",
    )
    edition = models.ForeignKey(
        "Edition", models.PROTECT, null=True, related_name="lexicons", db_comment="the edition entries are served under"
    )
    metadata = models.JSONField(null=True, db_comment="language, to_language, source, attribution, text_categories...")

    class Meta:
        db_table = "lexicon"
        constraints = [models.UniqueConstraint(fields=["name"], name="lexicon_name_key")]


class LexiconEntry(models.Model):
    lexicon_entry_id = models.AutoField(primary_key=True)
    first_chunk = models.OneToOneField(
        "Chunk",
        models.PROTECT,
        null=True,
        related_name="lexicon_entry",
        db_comment="unique; segment 1 of the entry; null for Strong's and Halachic Terminology",
    )
    segment_count = models.IntegerField(null=True, db_comment="written by the renderer; null when there is no chunk")
    lexicon = models.ForeignKey(Lexicon, models.CASCADE, related_name="entries")
    headword = models.TextField(db_comment="as stored, homograph superscripts included")
    ref_headword = models.TextField(
        null=True, db_comment="the headword as refs use it; unique per lexicon; null when there is no chunk"
    )
    content = models.JSONField(null=True, db_comment="senses tree and the remaining fields")

    class Meta:
        db_table = "lexicon_entry"
        # word lookup by (lexicon, headword) (migration 0014, schema-reference.md section 9)
        indexes = [models.Index(fields=["lexicon", "headword"], name="lexicon_entry_lexicon_headword")]
        constraints = [
            models.UniqueConstraint(fields=["lexicon", "ref_headword"], name="lexicon_entry_ref_headword_key"),
            models.CheckConstraint(
                condition=Q(first_chunk__isnull=True, ref_headword__isnull=True, segment_count__isnull=True)
                | Q(first_chunk__isnull=False, ref_headword__isnull=False, segment_count__isnull=False),
                name="lexicon_entry_chunk_iff_ref_headword_and_count",
            ),
            models.CheckConstraint(condition=Q(segment_count__gte=1), name="lexicon_entry_segment_count_check"),
        ]


class LinkerTerm(models.Model):
    slug = models.TextField(primary_key=True)

    class Meta:
        db_table = "linker_term"


class MatchTemplate(models.Model):
    match_template_id = models.AutoField(primary_key=True)
    node = models.ForeignKey(
        Node, models.CASCADE, null=True, related_name="match_templates", db_comment="exactly one owner"
    )
    category = models.ForeignKey(
        "Category", models.CASCADE, null=True, related_name="match_templates", db_comment="exactly one owner (9 rows)"
    )
    passage = models.ForeignKey(
        "Passage", models.CASCADE, null=True, related_name="match_templates", db_comment="exactly one owner"
    )
    position = models.IntegerField(null=True)
    match_scope = models.TextField(null=True, db_comment="alone, any, or null")
    term_slugs = ArrayField(models.TextField(), db_comment="checked by trigger against LINKER_TERM")

    class Meta:
        db_table = "match_template"
        constraints = [
            models.CheckConstraint(
                condition=exactly_one("node", "category", "passage"), name="match_template_exactly_one_owner"
            ),
            models.CheckConstraint(
                condition=one_of("match_scope", ("alone", "any")), name="match_template_scope_check"
            ),
        ]


class RefContextMutation(models.Model):
    pk = models.CompositePrimaryKey("node_id", "position")
    node = models.ForeignKey(Node, models.CASCADE, db_index=False, related_name="ref_context_mutations")
    position = models.IntegerField()
    operation = models.TextField(db_comment="swap or add")
    input_terms = ArrayField(models.TextField(), null=True)
    output_terms = ArrayField(models.TextField(), null=True)

    class Meta:
        db_table = "ref_context_mutation"
        db_table_comment = "No key in the diagram; primary key (node_id, position) chosen by the schema"
        constraints = [
            models.CheckConstraint(
                condition=one_of("operation", ("swap", "add")), name="ref_context_mutation_operation_check"
            )
        ]
