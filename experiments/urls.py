"""
Every route the Reader Experiments app serves, under /api/experiments (see experiments/README.md).
"""

from django.urls import path

from experiments import views

urlpatterns = [
    # Anyone: the catalogue this viewer may see, with can_enter and reason per experiment.
    path("api/experiments", views.catalogue),
    # Signed in (session + CSRF): start or return to an experiment; leave it, with optional feedback.
    path("api/experiments/<str:slug>/enter", views.enter),
    path("api/experiments/<str:slug>/exit", views.exit_experiment),
    # Anyone (CSRF applies): POST a comment, rate-limited. Staff: GET the comments, newest first, paged.
    path("api/experiments/<str:slug>/feedback", views.feedback),
    # Signed in and enrolled (session + CSRF): add (POST) or remove (DELETE) the user's vote.
    path("api/experiments/<str:slug>/vote", views.vote),
    # Signed in and enrolled, on an experiment with stores_data: the user's saved keys; one value (GET, PUT, DELETE).
    path("api/experiments/<str:slug>/data", views.data_keys),
    path("api/experiments/<str:slug>/data/<str:key>", views.data_item),
]
