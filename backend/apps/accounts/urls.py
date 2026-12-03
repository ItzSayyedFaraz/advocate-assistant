from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf/", views.CsrfView.as_view(), name="auth-csrf"),
    path("auth/signup/", views.SignupView.as_view(), name="auth-signup"),
    path("auth/verify-email/", views.VerifyEmailView.as_view(), name="auth-verify-email"),
    path(
        "auth/resend-verification/", views.ResendVerificationView.as_view(), name="auth-resend-verification"
    ),
    path("auth/login/", views.LoginView.as_view(), name="auth-login"),
    path("auth/logout/", views.LogoutView.as_view(), name="auth-logout"),
    path("auth/logout-all/", views.LogoutAllView.as_view(), name="auth-logout-all"),
    path("auth/me/", views.MeView.as_view(), name="auth-me"),
    path("auth/password-reset/", views.PasswordResetRequestView.as_view(), name="auth-password-reset"),
    path(
        "auth/password-reset/confirm/",
        views.PasswordResetConfirmView.as_view(),
        name="auth-password-reset-confirm",
    ),
    path("auth/password-change/", views.PasswordChangeView.as_view(), name="auth-password-change"),
    path("auth/2fa/setup/", views.TwoFactorSetupView.as_view(), name="auth-2fa-setup"),
    path("auth/2fa/enable/", views.TwoFactorEnableView.as_view(), name="auth-2fa-enable"),
    path("auth/2fa/disable/", views.TwoFactorDisableView.as_view(), name="auth-2fa-disable"),
    path("auth/2fa/recovery-codes/", views.RecoveryCodesView.as_view(), name="auth-2fa-recovery-codes"),
    path("reference/practice-areas/", views.PracticeAreaListView.as_view(), name="practice-areas"),
    path("reference/courts/", views.CourtListView.as_view(), name="courts"),
    path("advocate-profile/", views.AdvocateProfileView.as_view(), name="advocate-profile"),
    path(
        "advocate-profile/verification/",
        views.VerificationRequestView.as_view(),
        name="verification-requests",
    ),
    path(
        "advocate-profile/verification/<uuid:public_id>/certificate/",
        views.VerificationCertificateView.as_view(),
        name="verification-certificate",
    ),
]
