from django.apps import AppConfig


class TextModelConfig(AppConfig):
    name = "text_model"
    label = "text_model"
    verbose_name = "Relational text model"
    default_auto_field = "django.db.models.AutoField"
