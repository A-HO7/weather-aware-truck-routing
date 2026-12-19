from django.utils import timezone
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthView(APIView):
    """Liveness check used by the frontend status chip and the hosting platform."""

    def get(self, request: Request) -> Response:
        return Response({"status": "ok", "time": timezone.now().isoformat()})
