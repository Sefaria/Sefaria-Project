"""
Every route the Reader Experiments app serves, under /api/experiments (see experiments/README.md).
"""

from django.urls import path

from experiments import views

urlpatterns = [
    # Anyone: the catalogue this viewer may see, with can_enter and reason per experiment.
    path("api/experiments", views.catalogue),
]
