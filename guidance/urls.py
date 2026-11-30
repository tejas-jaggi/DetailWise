"""Customer-only weather guidance endpoints."""

from django.urls import path

from . import views

app_name = "guidance"

urlpatterns = [
    path("forecast/", views.forecast, name="forecast"),
    path("explain/", views.explain, name="explain"),
    path("suggest/", views.suggest, name="suggest"),
]
