from django.urls import path
from . import views, atlas_views

app_name = 'inquiry'
urlpatterns = [
    path('atlas/', atlas_views.page, name='atlas'),
    path('api/atlas/activity/', atlas_views.activity, name='atlas-activity'),
    path('', views.index, name='index'),
    path('demo/', views.demo, name='demo'),
    path('api/state/', views.state),
    path('api/consent/', views.consent),
    path('api/baseline/', views.baseline),
    path('api/events/', views.events),
    path('api/history/', views.history),
    path('api/native-history/', views.native_history),
    path('api/assessment/', views.assessment),
    path('api/withdraw/', views.withdraw),
    path('api/my-export/', views.my_export),
    path('api/review-queue/', views.review_queue),
    path('api/review/', views.review),
    path('api/publish/', views.publish),
    path('api/rate/', views.rate),
    path('api/study-export/', views.study_export),
    path('api/study-summary/', views.study_summary),
]
