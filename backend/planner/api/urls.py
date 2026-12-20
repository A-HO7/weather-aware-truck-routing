from django.urls import path

from planner.api.views import GeocodeView, HealthView, RoutePlanView

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("route-plans/", RoutePlanView.as_view(), name="route-plans"),
    path("geocode/", GeocodeView.as_view(), name="geocode"),
]
