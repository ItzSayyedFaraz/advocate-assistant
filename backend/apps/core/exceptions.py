"""Uniform API error body: {"detail": "...", "code": "...", "errors": {field: [..]}}.

`code` is a stable machine-readable string the frontend translates; `detail` is English fallback text.
"""

from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler

GENERIC_INVALID = "Please correct the highlighted fields."


def _first_code(codes) -> str:
    """Find the first specific (non-generic) code in DRF's nested code structure."""
    if isinstance(codes, str):
        return codes
    items = codes.values() if isinstance(codes, dict) else codes
    found = "invalid"
    for item in items:
        code = _first_code(item)
        if code not in ("invalid", "required", "blank", "null"):
            return code
        found = found if found != "invalid" else code
    return found


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError):
        codes = exc.get_codes()  # read before mutating: response.data is exc.detail
        data = response.data
        if isinstance(data, dict):
            non_field = data.pop("non_field_errors", None)
            if non_field:
                detail = str(non_field[0])
                code = (
                    _first_code(codes.get("non_field_errors", "invalid"))
                    if isinstance(codes, dict)
                    else "invalid"
                )
            else:
                detail = GENERIC_INVALID
                code = _first_code(codes)
            response.data = {"detail": detail, "code": code, "errors": data}
        else:
            detail = str(data[0]) if data else "Invalid input."
            response.data = {"detail": detail, "code": _first_code(codes), "errors": {}}
        return response
    codes = exc.get_codes() if hasattr(exc, "get_codes") else "error"
    detail = response.data.get("detail", "") if isinstance(response.data, dict) else ""
    response.data = {
        "detail": str(detail),
        "code": codes if isinstance(codes, str) else "error",
        "errors": {},
    }
    return response
