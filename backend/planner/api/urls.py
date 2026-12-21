from django.urls import path

from planner.api.views import GeocodeView, HealthView, HeatmapView, RoutePlanView

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("route-plans/", RoutePlanView.as_view(), name="route-plans"),
    path("route-plans/heatmap/", HeatmapView.as_view(), name="route-plan-heatmap"),
    path("geocode/", GeocodeView.as_view(), name="geocode"),
]
