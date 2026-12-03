"""Authentication, account settings, two-factor, advocate profile & verification."""

from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit import service as audit
from apps.core import files
from apps.core.adapters import email as email_adapter
from apps.core.models import Court, PracticeArea

from . import serializers as s
from . import services, tokens
from .models import (
    TWO_FACTOR_TYPES,
    AccountType,
    AdvocateProfile,
    User,
    VerificationRequest,
    VerificationStatus,
)

GENERIC_EMAIL_SENT = "If the address can receive email, a message has been sent."


class AuthThrottled:
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


def error_response(detail: str, code: str, errors: dict | None = None, http_status=400) -> Response:
    """Return (not raise) an error so the request transaction still commits its audit rows."""
    return Response({"detail": detail, "code": code, "errors": errors or {}}, status=http_status)


def me_response(user: User, http_status=status.HTTP_200_OK) -> Response:
    return Response(s.MeSerializer(user).data, status=http_status)


def send_verification(user: User) -> None:
    email_adapter.send(
        user.email,
        "verify_email",
        user.preferred_language,
        name=user.full_name,
        link=tokens.verification_link(user),
    )


@method_decorator(ensure_csrf_cookie, name="get")
class CsrfView(APIView):
    """Sets the CSRF cookie. The SPA calls this once on start-up."""

    permission_classes = [AllowAny]

    @extend_schema(responses={204: None})
    def get(self, request):
        return Response(status=status.HTTP_204_NO_CONTENT)


class SignupView(AuthThrottled, APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=s.SignupSerializer, responses={201: None})
    def post(self, request):
        serializer = s.SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        existing = User.objects.filter(email=data["email"]).first()
        if existing is None:
            user = User.objects.create_user(
                email=data["email"],
                password=data["password"],
                full_name=data["full_name"],
                account_type=data["account_type"],
                preferred_language=data["preferred_language"],
            )
            if user.account_type == AccountType.ADVOCATE:
                AdvocateProfile.objects.create(user=user)
            audit.record(
                "auth.signup",
                request=request,
                actor=user,
                obj=user,
                metadata={"account_type": user.account_type},
            )
            transaction.on_commit(lambda: send_verification(user))
        elif not existing.is_email_verified:
            transaction.on_commit(lambda: send_verification(existing))
        # Same answer whether or not the email exists (no account enumeration).
        return Response({"detail": GENERIC_EMAIL_SENT}, status=status.HTTP_201_CREATED)


class VerifyEmailView(AuthThrottled, APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=s.TokenSerializer, responses={200: None})
    def post(self, request):
        serializer = s.TokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = tokens.read_verification_token(serializer.validated_data["token"])
        if user is None:
            raise ValidationError({"token": ["This link is invalid or has expired."]}, code="invalid_token")
        if not user.is_email_verified:
            user.email_verified_at = timezone.now()
            user.save(update_fields=["email_verified_at"])
            audit.record("auth.email_verified", request=request, actor=user, obj=user)
        return Response({"detail": "Email verified. You can now log in."})


class ResendVerificationView(AuthThrottled, APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=s.EmailSerializer, responses={200: None})
    def post(self, request):
        serializer = s.EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email=serializer.validated_data["email"].lower(), is_active=True).first()
        if user and not user.is_email_verified:
            transaction.on_commit(lambda: send_verification(user))
        return Response({"detail": GENERIC_EMAIL_SENT})


class LoginView(AuthThrottled, APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=s.LoginSerializer, responses={200: s.MeSerializer})
    def post(self, request):
        serializer = s.LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        if services.is_locked(email):
            raise PermissionDenied(
                "Too many failed attempts. Please wait 15 minutes or reset your password.", code="locked"
            )
        user = authenticate(request, username=email, password=serializer.validated_data["password"])
        if user is None:
            services.register_failure(email)
            audit.record("auth.login_failed", request=request, actor=None, metadata={"email": email})
            return error_response("Email or password is incorrect.", "invalid_credentials")
        if not user.is_email_verified:
            raise PermissionDenied(
                "Please verify your email first. Check your inbox.", code="email_not_verified"
            )
        if user.totp_enabled:
            code = serializer.validated_data.get("otp_code", "")
            if not code:
                return error_response("Enter the 6-digit code from your authenticator app.", "otp_required")
            if not services.check_second_factor(user, code):
                services.register_failure(email)
                audit.record("auth.login_failed", request=request, actor=user, metadata={"reason": "otp"})
                return error_response(
                    "The code is not correct.", "otp_invalid", {"otp_code": ["The code is not correct."]}
                )
        services.clear_failures(email)
        login(request, user)
        audit.record("auth.login", request=request, actor=user, obj=user)
        return me_response(user)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        audit.record("auth.logout", request=request, obj=request.user)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LogoutAllView(APIView):
    """Log out of every other device; this session stays logged in."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        user = request.user
        user.session_epoch += 1
        user.save(update_fields=["session_epoch"])
        update_session_auth_hash(request, user)
        audit.record("auth.logout_all", request=request, obj=user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = s.MeSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch"]

    def get_object(self):
        return self.request.user

    def perform_update(self, serializer):
        changed = [k for k in serializer.validated_data if k in ("full_name", "preferred_language")]
        serializer.save()
        audit.record(
            "account.update", request=self.request, obj=self.request.user, metadata={"fields": changed}
        )


class PasswordResetRequestView(AuthThrottled, APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=s.EmailSerializer, responses={200: None})
    def post(self, request):
        serializer = s.EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(email=serializer.validated_data["email"].lower(), is_active=True).first()
        if user:
            audit.record("auth.password_reset_requested", request=request, actor=user, obj=user)
            link = tokens.password_reset_link(user)
            transaction.on_commit(
                lambda: email_adapter.send(
                    user.email, "password_reset", user.preferred_language, name=user.full_name, link=link
                )
            )
        return Response({"detail": GENERIC_EMAIL_SENT})


class PasswordResetConfirmView(AuthThrottled, APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=s.PasswordResetConfirmSerializer, responses={200: None})
    def post(self, request):
        serializer = s.PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = tokens.read_password_reset(data["uid"], data["token"])
        if user is None:
            raise ValidationError({"token": ["This link is invalid or has expired."]}, code="invalid_token")
        try:
            s.validate_new_password(data["new_password"], user)
        except ValidationError as exc:
            raise ValidationError({"new_password": exc.detail}) from exc
        user.set_password(data["new_password"])
        user.session_epoch += 1  # log out everywhere
        if not user.is_email_verified:
            user.email_verified_at = timezone.now()  # they proved control of the mailbox
        user.save()
        services.clear_failures(user.email)
        audit.record("auth.password_reset", request=request, actor=user, obj=user)
        return Response({"detail": "Password changed. You can now log in."})


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=s.PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        serializer = s.PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(serializer.validated_data["old_password"]):
            raise ValidationError({"old_password": ["Current password is not correct."]})
        try:
            s.validate_new_password(serializer.validated_data["new_password"], user)
        except ValidationError as exc:
            raise ValidationError({"new_password": exc.detail}) from exc
        user.set_password(serializer.validated_data["new_password"])
        user.save()
        update_session_auth_hash(request, user)  # keep this session; others are logged out
        audit.record("auth.password_changed", request=request, obj=user)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Two-factor -----------------------------------------------------------------
def _require_2fa_eligible(user: User) -> None:
    if user.account_type not in TWO_FACTOR_TYPES:
        raise PermissionDenied(
            "Two-factor login is available for advocate and team accounts.", code="2fa_not_available"
        )


class TwoFactorSetupView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={200: None})
    def post(self, request):
        _require_2fa_eligible(request.user)
        if request.user.totp_enabled:
            raise ValidationError(
                {"non_field_errors": ["Two-factor login is already on."]}, code="2fa_enabled"
            )
        return Response(services.start_totp_setup(request.user))


class TwoFactorEnableView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=s.OtpCodeSerializer, responses={200: None})
    def post(self, request):
        _require_2fa_eligible(request.user)
        serializer = s.OtpCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if user.totp_enabled:
            raise ValidationError(
                {"non_field_errors": ["Two-factor login is already on."]}, code="2fa_enabled"
            )
        if not services.verify_totp(user, serializer.validated_data["code"]):
            raise ValidationError({"code": ["The code is not correct. Check the time on your phone."]})
        user.totp_enabled = True
        user.save(update_fields=["totp_enabled"])
        codes = services.new_recovery_codes(user)
        audit.record("auth.2fa_enabled", request=request, obj=user)
        return Response({"recovery_codes": codes})


class TwoFactorDisableView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=s.DisableTwoFactorSerializer, responses={204: None})
    def post(self, request):
        serializer = s.DisableTwoFactorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.totp_enabled:
            raise ValidationError({"non_field_errors": ["Two-factor login is not on."]}, code="2fa_disabled")
        if not user.check_password(serializer.validated_data["password"]):
            raise ValidationError({"password": ["Password is not correct."]})
        if not services.check_second_factor(user, serializer.validated_data["code"]):
            raise ValidationError({"code": ["The code is not correct."]})
        services.disable_totp(user)
        audit.record("auth.2fa_disabled", request=request, obj=user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RecoveryCodesView(APIView):
    """Generate a fresh set of recovery codes (old ones stop working)."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=s.OtpCodeSerializer, responses={200: None})
    def post(self, request):
        serializer = s.OtpCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.totp_enabled:
            raise ValidationError({"non_field_errors": ["Two-factor login is not on."]}, code="2fa_disabled")
        if not services.verify_totp(user, serializer.validated_data["code"]):
            raise ValidationError({"code": ["The code is not correct."]})
        codes = services.new_recovery_codes(user)
        audit.record("auth.recovery_codes_regenerated", request=request, obj=user)
        return Response({"recovery_codes": codes})


# --- Reference data -------------------------------------------------------------
class PracticeAreaListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = s.PracticeAreaSerializer
    queryset = PracticeArea.objects.all()
    pagination_class = None


class CourtListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = s.CourtSerializer
    queryset = Court.objects.all()
    pagination_class = None


# --- Advocate profile & verification ------------------------------------------
def _own_profile(user: User) -> AdvocateProfile:
    if user.account_type not in {AccountType.ADVOCATE, AccountType.JUNIOR}:
        raise PermissionDenied("Only advocate accounts have an advocate profile.", code="not_advocate")
    profile, _ = AdvocateProfile.objects.get_or_create(user=user)
    return profile


class AdvocateProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = s.AdvocateProfileSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "patch"]

    def get_object(self):
        return _own_profile(self.request.user)

    @transaction.atomic
    def perform_update(self, serializer):
        profile = serializer.instance
        before = (profile.enrolment_number, profile.enrolment_date)
        profile = serializer.save()
        after = (profile.enrolment_number, profile.enrolment_date)
        if before != after and profile.verification_status in (
            VerificationStatus.VERIFIED,
            VerificationStatus.PENDING,
        ):
            # Changing enrolment details cancels verification; documents must be checked again.
            profile.verification_status = VerificationStatus.UNVERIFIED
            profile.verified_at = None
            profile.save(update_fields=["verification_status", "verified_at", "updated_at"])
            profile.verification_requests.filter(status=VerificationRequest.Status.PENDING).update(
                status=VerificationRequest.Status.WITHDRAWN
            )
        audit.record(
            "advocate_profile.update",
            request=self.request,
            obj=profile,
            metadata={"fields": sorted(serializer.validated_data.keys())},
        )


class VerificationRequestView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]

    @extend_schema(responses={200: s.VerificationRequestSerializer(many=True)})
    def get(self, request):
        profile = _own_profile(request.user)
        return Response(s.VerificationRequestSerializer(profile.verification_requests.all(), many=True).data)

    @extend_schema(request=s.VerificationUploadSerializer, responses={201: s.VerificationRequestSerializer})
    @transaction.atomic
    def post(self, request):
        profile = _own_profile(request.user)
        if profile.verification_status in (VerificationStatus.VERIFIED, VerificationStatus.PENDING):
            raise ValidationError(
                {"non_field_errors": ["Verification is already pending or done."]}, code="verification_exists"
            )
        if not profile.enrolment_number or not profile.enrolment_date:
            raise ValidationError(
                {"non_field_errors": ["Save your enrolment number and date first."]}, code="enrolment_missing"
            )
        serializer = s.VerificationUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        upload = serializer.validated_data["file"]
        mime = files.validate_upload(upload, {"application/pdf", "image/jpeg", "image/png"})
        key = files.store_private(upload, mime, "verification")
        vr = VerificationRequest.objects.create(
            profile=profile,
            certificate_key=key,
            certificate_mime=mime,
            certificate_size=upload.size,
            enrolment_number=profile.enrolment_number,
            enrolment_date=profile.enrolment_date,
        )
        profile.verification_status = VerificationStatus.PENDING
        profile.save(update_fields=["verification_status", "updated_at"])
        audit.record("verification.submitted", request=request, obj=vr)
        return Response(s.VerificationRequestSerializer(vr).data, status=status.HTTP_201_CREATED)


class VerificationCertificateView(APIView):
    """Download an uploaded certificate. Only its owner or a platform admin."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={(200, "application/octet-stream"): bytes})
    def get(self, request, public_id):
        vr = get_object_or_404(
            VerificationRequest.objects.select_related("profile__user"), public_id=public_id
        )
        user = request.user
        is_platform_admin = user.is_staff and user.account_type == AccountType.ADMIN
        if vr.profile.user_id != user.id and not is_platform_admin:
            raise NotFound()
        audit.record("file.download", request=request, obj=vr, metadata={"kind": "enrolment_certificate"})
        ext = files.SIGNATURES[vr.certificate_mime][1]
        response = FileResponse(
            files.open_private(vr.certificate_key),
            as_attachment=True,
            filename=f"enrolment-certificate{ext}",
            content_type=vr.certificate_mime,
        )
        response["Cache-Control"] = "private, no-store"
        return response
