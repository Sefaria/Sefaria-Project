from django.urls import path, re_path

from . import views

urlpatterns = [
    path("promotions", views.promotions, name="site_content_promotions"),
    re_path(r"^mobile-message/(?P<locale>en|he)$", views.mobile_message, name="site_content_mobile_message"),
    path("team", views.team, name="site_content_team"),
    path("jobs", views.jobs, name="site_content_jobs"),
    path("products", views.products, name="site_content_products"),
    path("health", views.health, name="site_content_health"),
]
