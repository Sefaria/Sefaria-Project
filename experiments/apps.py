from django.apps import AppConfig


class ExperimentsConfig(AppConfig):
    name = "experiments"
    label = "experiments"
    verbose_name = "Reader Experiments catalogue"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        # A change to the kill switch clears this process's copy at once; other processes see it within live.TTL_SECONDS.
        from django.db.models.signals import post_delete, post_save

        from experiments import live
        from remote_config.models import RemoteConfigEntry

        post_save.connect(
            live.on_remote_config_change, sender=RemoteConfigEntry, dispatch_uid="experiments-live-rc-save"
        )
        post_delete.connect(
            live.on_remote_config_change, sender=RemoteConfigEntry, dispatch_uid="experiments-live-rc-del"
        )
