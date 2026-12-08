from django.urls import path

from . import views

app_name = "sites"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("new/", views.site_create, name="create"),
    path("<slug:slug>/", views.site_detail, name="detail"),
    path("<slug:slug>/upload/", views.site_upload, name="upload"),
    path("<slug:slug>/deployments/<int:pk>/activate/", views.deployment_activate, name="activate"),
]
