from django.urls import path

from . import views

urlpatterns = [
    path("api/assets", views.assets, name="library_assets"),
    path("api/assets/user/<int:user_id>", views.user_assets, name="library_assets_user"),
    path("api/assets/ref/<path:tref>", views.ref_assets, name="library_assets_ref"),
    path("api/assets/<uuid:asset_id>", views.asset, name="library_asset"),
    path("api/assets/<uuid:asset_id>/open", views.open_asset, name="library_asset_open"),
]
