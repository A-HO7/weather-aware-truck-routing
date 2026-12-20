"""JSON error responses for failures that would otherwise return HTML pages.

Every error the API returns has the same shape: ``{"code": ..., "detail": ...}``
(validation errors keep DRF's per-field format). Internal details are logged,
never sent to the client.
"""

import logging

from django.conf import settings
from django.http import JsonResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)

SERVER_ERROR_DETAIL = "Something went wrong on our side. Please try again."


def api_exception_handler(exc, context):
    """DRF's handler, plus a JSON 500 for unexpected exceptions."""
    response = exception_handler(exc, context)
    if response is not None:
        return response
    if settings.DEBUG:
        return None  # let Django show the full traceback in development
    logger.exception("Unhandled error in %s", context.get("view").__class__.__name__)
    return Response(
        {"code": "server_error", "detail": SERVER_ERROR_DETAIL},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def not_found(request, exception=None):
    return JsonResponse({"code": "not_found", "detail": "Not found."}, status=404)


def server_error(request):
    return JsonResponse({"code": "server_error", "detail": SERVER_ERROR_DETAIL}, status=500)
