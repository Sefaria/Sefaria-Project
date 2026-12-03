from django.urls import path

from . import admin_api

urlpatterns = [
    path("meta/", admin_api.meta_view),
    path("images/", admin_api.images_view),
    path("<str:collection>/", admin_api.collection_view),
    path("<str:collection>/<uuid:item_id>", admin_api.item_view),
]
