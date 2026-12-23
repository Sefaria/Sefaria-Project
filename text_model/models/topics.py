"""Domain 6: topics (complete-model.md section 6.2).

TOPIC, TOPIC_POOL, TOPIC_POOL_MEMBER, TOPIC_OF_THE_DAY and SEASONAL_TOPIC are the existing `django_topics_*` tables,
extended in place (Decided item 30). They are declared here unmanaged (`managed = False`) so the text model can
reference and load them; their DDL is created by the `django_topics` migrations and changed by this app's migration
0002 (integer `topic_id` key, new columns). The `django_topics` app's own models still describe the default
database's unconverted tables; switching them to `topic_id` is part of the code step, not this schema step.
"""

from django.db import models

from text_model.fields import NumericField

from ._helpers import new_public_id, one_of

TOPIC_SUBCLASSES = ("person", "author")
REVIEW_STATES = ("reviewed", "edited", "not reviewed")


class Topic(models.Model):
    """TOPIC: `django_topics_topic`, extended in place."""

    topic_id = models.AutoField(primary_key=True, db_comment="replaces slug as the key")
    slug = models.TextField(unique=True, db_comment="40659 rows")
    subclass = models.TextField(null=True, db_comment="null, person (1772) or author (530)")
    description_en = models.TextField(null=True)
    description_he = models.TextField(null=True)
    category_description_en = models.TextField(null=True, db_comment="17; one-line blurb on the topic category card")
    category_description_he = models.TextField(null=True)
    is_description_published = models.BooleanField(null=True)
    is_top_level = models.BooleanField(null=True)
    display_position = NumericField(null=True)
    is_displayed = models.BooleanField(null=True)
    is_ambiguous = models.BooleanField(null=True)
    is_promotable = models.BooleanField(null=True)
    data_source_slug = models.TextField(null=True, db_comment="1319, all sefaria; API dataSource")
    parasha_name = models.TextField(null=True, db_comment="71, name in the parshiot calendar")
    parasha_anchor = models.ForeignKey(
        "Anchor", models.PROTECT, null=True, related_name="+", db_comment="71, replaces ref en, he and url"
    )
    portal_slug = models.TextField(null=True, db_comment="2, portals stay in Mongo")
    image_url = models.TextField(null=True)
    image_caption_en = models.TextField(null=True)
    image_caption_he = models.TextField(null=True)
    secondary_image_url = models.TextField(null=True)
    extra_properties = models.JSONField(
        null=True, db_comment="source, dedup_needed, bonayich, properties of non-person topics"
    )
    external_links = models.JSONField(
        null=True, db_comment="wiki, Jewish Encyclopedia and NLI links: {kind: {url, data_source_slug}}"
    )

    class Meta:
        managed = False
        db_table = "django_topics_topic"


class TopicPool(models.Model):
    """TOPIC_POOL: `django_topics_topicpool`; its key keeps the existing column name `id` (doc: pool_id)."""

    id = models.AutoField(primary_key=True)
    name = models.CharField(max_length=255, unique=True)

    class Meta:
        managed = False
        db_table = "django_topics_topicpool"


class TopicPoolMember(models.Model):
    """TOPIC_POOL_MEMBER: Django's many-to-many table `django_topics_topic_pools`; keeps its surrogate `id` and the
    column name `topicpool_id` (doc: pool_id); (topic_id, topicpool_id) is unique."""

    id = models.AutoField(primary_key=True)
    topic = models.ForeignKey(Topic, models.CASCADE, related_name="pool_memberships")
    pool = models.ForeignKey(TopicPool, models.CASCADE, db_column="topicpool_id", related_name="members")

    class Meta:
        managed = False
        db_table = "django_topics_topic_pools"


class TopicOfTheDay(models.Model):
    id = models.AutoField(primary_key=True)
    topic = models.ForeignKey(Topic, models.CASCADE, related_name="+")
    start_date = models.DateField()
    lang = models.CharField(max_length=2)

    class Meta:
        managed = False
        db_table = "django_topics_topicoftheday"


class SeasonalTopic(models.Model):
    id = models.AutoField(primary_key=True)
    topic = models.ForeignKey(Topic, models.CASCADE, related_name="+")
    secondary_topic = models.ForeignKey(Topic, models.CASCADE, null=True, related_name="+")
    start_date = models.DateField()
    display_start_date_israel = models.DateField(null=True)
    display_end_date_israel = models.DateField(null=True)
    display_start_date_diaspora = models.DateField(null=True)
    display_end_date_diaspora = models.DateField(null=True)
    display_date_prefix = models.CharField(max_length=255, null=True)
    display_date_suffix = models.CharField(max_length=255, null=True)
    lang = models.CharField(max_length=2)

    class Meta:
        managed = False
        db_table = "django_topics_seasonaltopic"


class TopicTitle(models.Model):
    topic_title_id = models.AutoField(primary_key=True)
    topic = models.ForeignKey(Topic, models.CASCADE, related_name="titles")
    language = models.TextField(db_comment="en 41172, he 19275")
    title_text = models.TextField()
    is_primary = models.BooleanField(default=False, db_default=False)
    is_transliteration = models.BooleanField(default=False, db_default=False, db_comment="1122")
    disambiguation = models.TextField(null=True, db_comment="1153")
    is_from_term = models.BooleanField(default=False, db_default=False, db_comment="79")

    class Meta:
        db_table = "topic_title"


class TopicAltId(models.Model):
    pk = models.CompositePrimaryKey("topic_id", "scheme")
    topic = models.ForeignKey(Topic, models.CASCADE, db_index=False, related_name="alt_ids")
    scheme = models.TextField(db_comment="_temp_id, _old_slug, old-person-key, wikidata, rav_rabi, bfo, _temp_toc_id")
    value = models.TextField(db_comment="rav_rabi is a bool today")

    class Meta:
        db_table = "topic_alt_id"


class PersonTopic(models.Model):
    topic = models.OneToOneField(
        Topic, models.CASCADE, primary_key=True, related_name="person", db_comment="person and author topics"
    )
    birth_year = models.IntegerField(null=True, db_comment="429")
    death_year = models.IntegerField(null=True, db_comment="424")
    birth_year_is_approx = models.BooleanField(null=True, db_comment="328")
    death_year_is_approx = models.BooleanField(null=True, db_comment="327")
    birth_place_key = models.TextField(null=True, db_comment="378, place stays in Mongo")
    death_place_key = models.TextField(null=True, db_comment="337")
    era = models.TextField(null=True, db_comment="513")
    generation = models.TextField(null=True, db_comment="262")
    sex = models.TextField(null=True, db_comment="498")
    bio_en = models.TextField(null=True, db_comment="433")
    bio_he = models.TextField(null=True, db_comment="308")
    property_sources = models.JSONField(null=True, db_comment="data source of each property")

    class Meta:
        db_table = "person_topic"
        db_table_comment = "TOPIC subtype; topic.subclass must be 'person' or 'author' (deferred trigger)"


class TopicLinkType(models.Model):
    topic_link_type_id = models.AutoField(primary_key=True)
    slug = models.TextField(db_comment="37 rows")
    inverse_slug = models.TextField()
    display_name_en = models.TextField(null=True)
    display_name_he = models.TextField(null=True)
    inverse_display_name_en = models.TextField(null=True)
    inverse_display_name_he = models.TextField(null=True)
    plural_display_name_en = models.TextField(null=True, db_comment="14")
    plural_display_name_he = models.TextField(null=True)
    inverse_plural_display_name_en = models.TextField(null=True, db_comment="12")
    inverse_plural_display_name_he = models.TextField(null=True)
    is_displayed = models.BooleanField(null=True)
    is_inverse_displayed = models.BooleanField(null=True)
    is_group_related = models.BooleanField(null=True, db_comment="15")
    is_inverse_group_related = models.BooleanField(null=True, db_comment="13")
    dev_description = models.TextField(null=True, db_comment="0 rows, allowed by code")
    alt_ids = models.JSONField(null=True, db_comment="bfo, 3 rows, both directions")
    scope = models.JSONField(
        null=True, db_comment="topics allowed at each end: {from: [slug], to: [slug]} (validFrom, validTo)"
    )

    class Meta:
        db_table = "topic_link_type"
        constraints = [
            models.UniqueConstraint(fields=["slug"], name="topic_link_type_slug_key"),
            models.UniqueConstraint(fields=["inverse_slug"], name="topic_link_type_inverse_slug_key"),
        ]


class TopicDataSource(models.Model):
    topic_data_source_id = models.AutoField(primary_key=True)
    slug = models.TextField(db_comment="11 rows")
    display_name_en = models.TextField(null=True)
    display_name_he = models.TextField(null=True)
    url = models.TextField(null=True, db_comment="0 rows, allowed by code")
    description = models.TextField(null=True, db_comment="0 rows, allowed by code")

    class Meta:
        db_table = "topic_data_source"
        constraints = [models.UniqueConstraint(fields=["slug"], name="topic_data_source_slug_key")]


class TopicLink(models.Model):
    topic_link_id = models.AutoField(primary_key=True, db_comment="31572 rows")
    from_topic = models.ForeignKey(
        Topic,
        models.PROTECT,
        null=True,
        related_name="links_from",
        db_comment="null only for an unmappable end (section 10)",
    )
    to_topic = models.ForeignKey(
        Topic,
        models.PROTECT,
        null=True,
        related_name="links_to",
        db_comment="null only for an unmappable end (section 10)",
    )
    topic_link_type = models.ForeignKey(TopicLinkType, models.PROTECT, related_name="topic_links")
    topic_data_source = models.ForeignKey(TopicDataSource, models.PROTECT, null=True, related_name="topic_links")
    generated_by = models.TextField(null=True, db_comment="17727")
    is_judgement_call = models.BooleanField(null=True, db_comment="0 rows, allowed by code")
    ranking_scores = models.JSONField(null=True, db_comment="derived: tfidf, fromTfidf, toTfidf, linksInCommon")

    class Meta:
        db_table = "topic_link"


class RefTopicLink(models.Model):
    external_resource = models.OneToOneField(
        "ExternalResource",
        models.CASCADE,
        primary_key=True,
        related_name="ref_topic_link",
        db_comment="788111 rows, target in RESOURCE_TARGET",
    )
    public_id = models.TextField(db_default=new_public_id(), db_comment="shown by the topic-prompts admin API")
    topic = models.ForeignKey(Topic, models.PROTECT, related_name="ref_links", db_comment="toTopic")
    topic_link_type = models.ForeignKey(
        TopicLinkType,
        models.PROTECT,
        related_name="ref_topic_links",
        db_comment="mention 494514, about 292686, popular-writing-of 911",
    )
    topic_data_source = models.ForeignKey(TopicDataSource, models.PROTECT, null=True, related_name="ref_topic_links")
    generated_by = models.TextField(null=True, db_comment="117726")
    is_judgement_call = models.BooleanField(null=True, db_comment="27")
    unambiguous_topic = models.ForeignKey(Topic, models.PROTECT, null=True, related_name="+", db_comment="45219")
    curated_rank_en = models.IntegerField(null=True, db_comment="15782")
    curated_rank_he = models.IntegerField(null=True, db_comment="2178")
    editorial_position = NumericField(null=True, db_comment="907")
    user_votes = NumericField(null=True, db_comment="19432; 6029 fractional")
    original_start_char = models.IntegerField(
        null=True, db_comment="Mongo charLevelData.startChar (HTML offset), kept only when not converted"
    )
    original_end_char = models.IntegerField(
        null=True, db_comment="Mongo charLevelData.endChar (HTML offset), kept only when not converted"
    )
    ranking_scores = models.JSONField(
        null=True, db_comment="derived: tfidf, pr, comp_date, order_id; sheet links: views, relevance..."
    )

    class Meta:
        db_table = "ref_topic_link"
        db_table_comment = (
            "EXTERNAL_RESOURCE subtype; external_resource.kind must be 'ref_topic_link' (deferred trigger)"
        )
        constraints = [models.UniqueConstraint(fields=["public_id"], name="ref_topic_link_public_id_key")]


class RefTopicLinkDescription(models.Model):
    pk = models.CompositePrimaryKey("ref_topic_link", "language")
    ref_topic_link = models.ForeignKey(
        RefTopicLink, models.CASCADE, db_column="external_resource_id", db_index=False, related_name="descriptions"
    )
    language = models.TextField(db_comment="en 15654, he 1580")
    title = models.TextField(null=True)
    learning_prompt = models.TextField(null=True, db_comment="API prompt")
    ai_draft_title = models.TextField(null=True, db_comment="API ai_title")
    ai_draft_learning_prompt = models.TextField(null=True, db_comment="API ai_prompt")
    ai_draft_context = models.TextField(null=True, db_comment="API ai_context")
    is_published = models.BooleanField(null=True, db_comment="en only")
    review_state = models.TextField(null=True, db_comment="en only: reviewed, edited, not reviewed")

    class Meta:
        db_table = "ref_topic_link_description"
        constraints = [
            models.CheckConstraint(
                condition=one_of("review_state", REVIEW_STATES), name="ref_topic_link_description_review_state_check"
            )
        ]
