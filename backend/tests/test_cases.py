import pytest
from django.utils import timezone

from apps.cases.models import Case, CaseType, Stage, TimelineEvent

from .conftest import add_member, client_for, make_case, make_client, make_user

pytestmark = pytest.mark.django_db
CASES = "/api/v1/cases/"


def civil_type():
    return CaseType.objects.get(chamber=None, code="civil-suit")


def new_case_payload(client, **extra):
    data = {
        "title": "Patil vs. Joshi",
        "court": "district-pune",
        "case_type": civil_type().id,
        "clients": [{"client": str(client.public_id), "role": "Plaintiff"}],
        "source": "own_client",
        "tags": ["civil", "property"],
        "court_case_number": "RCS 123/2025",
        "cnr": "mhpu010012342025",
    }
    data.update(extra)
    return data


def test_owner_creates_case_with_defaults(world):
    client = make_client(world["chamber_a"])
    owner = client_for(world["owner_a"])
    response = owner.post(CASES, new_case_payload(client, fee_agreed="25000"), format="json")
    assert response.status_code == 201, response.json()
    data = response.json()
    assert data["internal_ref"] == f"C-{timezone.localdate().year}-0001"
    assert data["cnr"] == "MHPU010012342025"
    assert data["stage"] == civil_type().stages.order_by("order").first().id
    assert data["billing_client"] == str(client.public_id)
    assert data["tags"] == ["civil", "property"] or set(data["tags"]) == {"civil", "property"}
    assert data["fee_agreed"] == "25000.00"
    case = Case.objects.get(public_id=data["public_id"])
    assert TimelineEvent.objects.filter(case=case, kind="case_created").exists()
    second = owner.post(CASES, new_case_payload(client, title="Second matter"), format="json").json()
    assert second["internal_ref"].endswith("-0002")


@pytest.mark.parametrize(
    "override,field",
    [
        ({"status": "disposed"}, "outcome"),
        ({"cnr": "12345"}, "cnr"),
        ({"court": None, "court_other": ""}, "court"),
        ({"title": "x"}, "title"),
    ],
)
def test_case_validation(world, override, field):
    client = make_client(world["chamber_a"])
    response = client_for(world["owner_a"]).post(CASES, new_case_payload(client, **override), format="json")
    assert response.status_code == 400
    assert field in response.json()["errors"]


def test_stage_must_belong_to_case_type(world):
    client = make_client(world["chamber_a"])
    criminal_stage = Stage.objects.filter(case_type__code="criminal-case").first()
    response = client_for(world["owner_a"]).post(
        CASES, new_case_payload(client, stage=criminal_stage.id), format="json"
    )
    assert response.status_code == 400 and "stage" in response.json()["errors"]


def test_disposing_a_case_records_outcome_in_timeline(world):
    case = make_case(world["chamber_a"])
    owner = client_for(world["owner_a"])
    response = owner.patch(
        f"{CASES}{case.public_id}/",
        {"status": "disposed", "outcome": "allowed", "disposal_date": "2026-11-30"},
        format="json",
    )
    assert response.status_code == 200, response.json()
    event = TimelineEvent.objects.get(case=case, kind="status_changed")
    assert event.data["new"] == "disposed" and event.data["outcome"] == "allowed"


def test_junior_sees_only_assigned_cases_unless_allowed(world):
    chamber = world["chamber_a"]
    assigned = make_case(chamber, "Assigned matter")
    other = make_case(chamber, "Other matter")
    assigned.assigned_members.add(world["m_junior_a"])
    junior = client_for(world["junior_a"])
    titles = [c["title"] for c in junior.get(CASES).json()["results"]]
    assert titles == ["Assigned matter"]
    assert junior.get(f"{CASES}{other.public_id}/").status_code == 404
    world["m_junior_a"].permissions["cases.view_all"] = True
    world["m_junior_a"].save()
    assert len(junior.get(CASES).json()["results"]) == 2


def test_junior_created_case_is_assigned_to_them(world):
    client = make_client(world["chamber_a"])
    junior = client_for(world["junior_a"])
    response = junior.post(CASES, new_case_payload(client), format="json")
    assert response.status_code == 201
    assert [m["full_name"] for m in response.json()["assigned_members"]] == ["Junior A"]
    assert junior.get(f"{CASES}{response.json()['public_id']}/").status_code == 200


def test_junior_limits_on_fees_assignment_and_editing(world):
    case = make_case(world["chamber_a"], fee_agreed=10000)
    case.assigned_members.add(world["m_junior_a"])
    junior = client_for(world["junior_a"])
    data = junior.get(f"{CASES}{case.public_id}/").json()
    assert "fee_agreed" not in data and "balance" not in data
    assert junior.patch(f"{CASES}{case.public_id}/", {"fee_agreed": "1"}, format="json").status_code == 400
    assert (
        junior.patch(f"{CASES}{case.public_id}/", {"assigned_members": []}, format="json").status_code == 400
    )
    world["m_junior_a"].permissions["cases.edit"] = False
    world["m_junior_a"].save()
    assert junior.patch(f"{CASES}{case.public_id}/", {"remarks": "x"}, format="json").status_code == 403


def test_owner_assigns_members_only_from_own_chamber(world):
    case = make_case(world["chamber_a"])
    owner = client_for(world["owner_a"])
    ok = owner.patch(
        f"{CASES}{case.public_id}/", {"assigned_members": [str(world["m_junior_a"].public_id)]}, format="json"
    )
    assert ok.status_code == 200
    foreign = owner.patch(
        f"{CASES}{case.public_id}/", {"assigned_members": [str(world["m_junior_b"].public_id)]}, format="json"
    )
    assert foreign.status_code == 400


def test_search_and_filters(world):
    chamber = world["chamber_a"]
    kale = make_client(chamber, "Sunita Kale")
    make_case(chamber, "Kale vs. State", client=kale, status="pending")
    make_case(chamber, "Deshpande vs. Rao", next_hearing_date=timezone.localdate())
    owner = client_for(world["owner_a"])
    titles = lambda q: [c["title"] for c in owner.get(f"{CASES}?{q}").json()["results"]]  # noqa: E731
    assert titles("q=sunita") == ["Kale vs. State"]
    assert titles("status=pending") == ["Kale vs. State"]
    today = timezone.localdate().isoformat()
    assert titles(f"next_from={today}&next_to={today}") == ["Deshpande vs. Rao"]
    assert owner.get(f"{CASES}?next_from=31-12-2026").status_code == 400


def test_saved_filters_are_personal(world):
    owner = client_for(world["owner_a"])
    created = owner.post(
        "/api/v1/saved-filters/", {"name": "Pending", "params": {"status": "pending"}}, format="json"
    ).json()
    assert client_for(world["junior_a"]).get("/api/v1/saved-filters/").json() == []
    assert (
        client_for(world["junior_a"]).delete(f"/api/v1/saved-filters/{created['public_id']}/").status_code
        == 404
    )
    assert owner.delete(f"/api/v1/saved-filters/{created['public_id']}/").status_code == 204


def test_owner_configures_own_case_type(world):
    owner = client_for(world["owner_a"])
    payload = {
        "name_en": "Rent matter",
        "name_mr": "भाडे प्रकरण",
        "category": "civil",
        "stages": [{"name_en": "Filing", "name_mr": "दाखल"}, {"name_en": "Order", "name_mr": "आदेश"}],
    }
    created = owner.post("/api/v1/case-types/", payload, format="json")
    assert created.status_code == 201
    ct = created.json()
    assert [s["name_en"] for s in ct["stages"]] == ["Filing", "Order"]
    assert (
        client_for(world["junior_a"]).post("/api/v1/case-types/", payload, format="json").status_code == 403
    )
    system = civil_type()
    assert owner.patch(f"/api/v1/case-types/{system.id}/", {"name_en": "X"}, format="json").status_code == 404
    # Other chamber neither sees nor edits it.
    b_types = [t["name_en"] for t in client_for(world["owner_b"]).get("/api/v1/case-types/").json()]
    assert "Rent matter" not in b_types
    assert (
        client_for(world["owner_b"])
        .patch(f"/api/v1/case-types/{ct['id']}/", {"name_en": "X"}, format="json")
        .status_code
        == 404
    )
    # A stage used by a case cannot be removed.
    case = make_case(world["chamber_a"])
    case.case_type_id, case.stage_id = ct["id"], ct["stages"][0]["id"]
    case.save()
    response = owner.patch(f"/api/v1/case-types/{ct['id']}/", {"stages": [ct["stages"][1]]}, format="json")
    assert response.status_code == 400 and response.json()["code"] == "stage_in_use"


def test_notes(world):
    case = make_case(world["chamber_a"])
    case.assigned_members.add(world["m_junior_a"])
    junior = client_for(world["junior_a"])
    note = junior.post(
        f"{CASES}{case.public_id}/notes/", {"body": "Client to bring 7/12 extract"}, format="json"
    )
    assert note.status_code == 201
    owner = client_for(world["owner_a"])
    assert (
        owner.patch(f"/api/v1/notes/{note.json()['public_id']}/", {"body": "x"}, format="json").status_code
        == 403
    )
    assert (
        junior.patch(
            f"/api/v1/notes/{note.json()['public_id']}/", {"body": "Updated"}, format="json"
        ).status_code
        == 200
    )
    kinds = [e["kind"] for e in owner.get(f"{CASES}{case.public_id}/timeline/").json()["results"]]
    assert "note_added" in kinds


def test_staff_without_case_permissions(world):
    staff = make_user("clerk@example.test", "staff")
    add_member(world["chamber_a"], staff, role="staff")
    c = client_for(staff)
    make_case(world["chamber_a"])
    assert len(c.get(CASES).json()["results"]) == 1  # staff default: cases.view_all
    client = make_client(world["chamber_a"])
    assert c.post(CASES, new_case_payload(client), format="json").status_code == 403  # no cases.create
