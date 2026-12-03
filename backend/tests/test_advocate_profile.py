import datetime as dt

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from apps.accounts.models import AccountType, AdvocateProfile, VerificationRequest, VerificationStatus
from apps.accounts.verification import decide_verification

from .conftest import client_for, make_user

pytestmark = pytest.mark.django_db
PROFILE = "/api/v1/advocate-profile/"
VERIFY = "/api/v1/advocate-profile/verification/"
PDF = b"%PDF-1.4\n% synthetic test certificate\n"

FORBIDDEN_FIELDS = {
    "rating",
    "ratings",
    "reviews",
    "review_count",
    "stars",
    "badge",
    "badges",
    "success_rate",
    "testimonials",
    "experience_years_self",
    "rank",
    "ranking",
    "is_top",
}


def fill_enrolment(c, number="MAH/1234/2015", date="2015-06-20"):
    response = c.patch(PROFILE, {"enrolment_number": number, "enrolment_date": date}, format="json")
    assert response.status_code == 200, response.json()
    return response


def upload(c, content=PDF, name="cert.pdf"):
    return c.post(VERIFY, {"file": SimpleUploadedFile(name, content)}, format="multipart")


def test_profile_has_only_factual_fields_and_computed_experience():
    c = client_for(make_user("adv@example.test"))
    response = c.patch(
        PROFILE,
        {
            "enrolment_number": "mah/1234/2015",
            "enrolment_date": "2015-06-20",
            "practice_areas": ["civil", "family"],
            "courts": ["district-pune"],
            "languages": ["mr", "en", "mr"],
            "consultation_modes": ["online"],
            "consultation_fee": "1000",
            "city": "Pune",
            "years_of_experience": 40,  # read-only: must be ignored
        },
        format="json",
    )
    assert response.status_code == 200, response.json()
    data = response.json()
    assert data["enrolment_number"] == "MAH/1234/2015"
    assert data["languages"] == ["mr", "en"]
    assert data["practice_areas"] == ["civil", "family"]
    assert data["verification_status"] == "unverified"
    assert not FORBIDDEN_FIELDS & set(data)
    profile = AdvocateProfile.objects.get(user__email="adv@example.test")
    assert data["years_of_experience"] == profile.years_of_experience() != 40


def test_years_of_experience_counts_completed_years():
    profile = AdvocateProfile(enrolment_date=dt.date(2015, 6, 20))
    assert profile.years_of_experience(dt.date(2025, 6, 19)) == 9
    assert profile.years_of_experience(dt.date(2025, 6, 20)) == 10


def test_rejects_future_enrolment_date_and_unknown_practice_area():
    c = client_for(make_user("adv@example.test"))
    future = (dt.date.today() + dt.timedelta(days=5)).isoformat()
    assert c.patch(PROFILE, {"enrolment_date": future}, format="json").status_code == 400
    assert c.patch(PROFILE, {"practice_areas": ["astrology"]}, format="json").status_code == 400


def test_clients_and_staff_have_no_advocate_profile():
    assert client_for(make_user("c@example.test", AccountType.CLIENT)).get(PROFILE).status_code == 403
    assert client_for(make_user("s@example.test", AccountType.STAFF)).get(PROFILE).status_code == 403


def test_verification_requires_enrolment_details_first():
    c = client_for(make_user("adv@example.test"))
    assert upload(c).json()["code"] == "enrolment_missing"


def test_verification_upload_and_admin_decision():
    user = make_user("adv@example.test")
    c = client_for(user)
    fill_enrolment(c)
    response = upload(c)
    assert response.status_code == 201
    assert c.get(PROFILE).json()["verification_status"] == "pending"
    assert upload(c).json()["code"] == "verification_exists"

    admin = make_user("admin@example.test", AccountType.ADMIN, is_staff=True)
    vr = VerificationRequest.objects.get()
    decide_verification(vr, approve=True, reviewer=admin, reason="")
    assert c.get(PROFILE).json()["verification_status"] == "verified"

    # Changing enrolment details removes the verified mark.
    fill_enrolment(c, number="MAH/9999/2015")
    assert c.get(PROFILE).json()["verification_status"] == "unverified"


def test_verification_is_not_applied_if_details_changed_meanwhile():
    user = make_user("adv@example.test")
    c = client_for(user)
    fill_enrolment(c)
    upload(c)
    vr = VerificationRequest.objects.get()
    fill_enrolment(c, number="MAH/5555/2015")  # withdraws the pending request
    vr.refresh_from_db()
    assert vr.status == VerificationRequest.Status.WITHDRAWN
    decide_verification(vr, approve=True, reviewer=make_user("a@example.test", AccountType.ADMIN), reason="")
    assert AdvocateProfile.objects.get(user=user).verification_status != VerificationStatus.VERIFIED


@pytest.mark.parametrize(
    "content,name",
    [
        (b"MZ\x90\x00 fake executable", "cert.pdf"),  # wrong bytes despite .pdf name
        (b"<html><script>alert(1)</script>", "cert.png"),
    ],
)
def test_upload_rejects_files_by_content_not_name(content, name):
    c = client_for(make_user("adv@example.test"))
    fill_enrolment(c)
    response = upload(c, content, name)
    assert response.status_code == 400
    assert "file" in response.json()["errors"]


@override_settings(MAX_UPLOAD_BYTES=100)
def test_upload_rejects_large_files():
    c = client_for(make_user("adv@example.test"))
    fill_enrolment(c)
    response = upload(c, PDF + b"x" * 200)
    assert response.status_code == 400


def test_stored_file_has_random_name(settings):
    c = client_for(make_user("adv@example.test"))
    fill_enrolment(c)
    upload(c, name="Patil enrolment.pdf")
    key = VerificationRequest.objects.get().certificate_key
    assert "Patil" not in key and key.endswith(".pdf")


def test_certificate_download_only_by_owner_or_platform_admin():
    owner = make_user("adv@example.test")
    c = client_for(owner)
    fill_enrolment(c)
    public_id = upload(c).json()["public_id"]
    url = f"{VERIFY}{public_id}/certificate/"

    response = c.get(url)
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == PDF
    assert response["Cache-Control"] == "private, no-store"

    assert client_for(make_user("other@example.test")).get(url).status_code == 404
    django_staff_not_admin = make_user("staffish@example.test", is_staff=True)
    assert client_for(django_staff_not_admin).get(url).status_code == 404
    admin = make_user("admin@example.test", AccountType.ADMIN, is_staff=True)
    assert client_for(admin).get(url).status_code == 200
