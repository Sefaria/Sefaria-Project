"""
Database router for the relational text model.

* Models of the `text_model` app are read from and written to the `text_model` alias only, and their migrations run
  only there, so nothing of the text model ever lands in the default database (SQLite locally).
* The `text_model` database also receives the `django_topics` migrations: the model extends the existing
  `django_topics_*` tables in place (complete-model.md section 6.2, Decided item 30), so a local build needs its own
  copy of those tables to extend. In production, where everything is one Postgres database, the same in-place
  statements run against the real tables instead (see docs/text-data-model/schema-reference.md).
* No other app migrates into the `text_model` database.
"""

from text_model.db_settings import TEXT_MODEL_DB_ALIAS

TEXT_MODEL_APP_LABEL = "text_model"
APPS_ALSO_IN_TEXT_MODEL_DB = frozenset({"django_topics"})


class TextModelRouter:
    def db_for_read(self, model, **hints):
        if model._meta.app_label == TEXT_MODEL_APP_LABEL:
            return TEXT_MODEL_DB_ALIAS
        return None

    def db_for_write(self, model, **hints):
        if model._meta.app_label == TEXT_MODEL_APP_LABEL:
            return TEXT_MODEL_DB_ALIAS
        return None

    def allow_relation(self, obj1, obj2, **hints):
        labels = {obj1._meta.app_label, obj2._meta.app_label}
        if TEXT_MODEL_APP_LABEL in labels:
            return labels <= {TEXT_MODEL_APP_LABEL}
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == TEXT_MODEL_DB_ALIAS:
            return app_label == TEXT_MODEL_APP_LABEL or app_label in APPS_ALSO_IN_TEXT_MODEL_DB
        if app_label == TEXT_MODEL_APP_LABEL:
            return False
        return None
