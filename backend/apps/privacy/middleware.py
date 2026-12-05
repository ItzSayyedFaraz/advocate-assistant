"""While an account waits to be erased, only a few API calls work (D-136).

The person can still log in to see the date, cancel, download their exports and log out.
Everything else answers 403 `account_deletion_pending`, so nothing new is added to records that
are about to be erased.
"""

from django.http import JsonResponse

ALLOWED = (
    "/api/v1/auth/me/",
    "/api/v1/auth/logout/",
    "/api/v1/auth/logout-all/",
    "/api/v1/auth/login/",
    "/api/v1/auth/csrf/",
    "/api/v1/privacy/",
    "/api/v1/site/",
    "/api/v1/reference/",
    "/api/v1/notifications/unread-count/",
)


class DeletionPendingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith("/api/") and not request.path.startswith(ALLOWED):
            user = getattr(request, "user", None)
            if user is not None and user.is_authenticated and user.deletion_due_at is not None:
                return JsonResponse(
                    {
                        "detail": "Your account is waiting to be deleted. Cancel the deletion to use it again.",
                        "code": "account_deletion_pending",
                        "errors": {},
                    },
                    status=403,
                )
        return self.get_response(request)
