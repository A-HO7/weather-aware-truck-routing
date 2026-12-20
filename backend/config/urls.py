from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("planner.api.urls")),
]

# JSON instead of Django's HTML error pages (used when DEBUG is off).
handler404 = "planner.api.errors.not_found"
handler500 = "planner.api.errors.server_error"
