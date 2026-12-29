"""What Sefaria serves for the Wiki for Torah (github.com/Sefaria/torah-wiki). See wiki/views.py and wiki/refs.py."""

from django.urls import path

from wiki import refs, views

urlpatterns = [
    path("api/wiki/token", views.wiki_token),
    path("api/wiki/refs/check", refs.refs_check),
]
