"""Fill the LOCAL DEMO with synthetic data so every screen has something to show.

    DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py seed_demo

Everything is invented (names, cases, phone numbers, documents). Almost all data is created through
the app's own API as the right person (senior, junior, client, moderator, admin), so timelines,
notifications, audit entries, reviews and invoices come out exactly as in real use. Existing demo
data is kept. The command refuses to run on anything but the demo settings, and runs only once
(it stops if the extra demo people already exist).

See docs/DEMO_GUIDE.md for the logins and a tour of every screen.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import time

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from rest_framework.test import APIClient

PASSWORD = "Demo-Pass-2026!"
TODAY = timezone.localdate()
MARKER_EMAIL = "advocate2@demo.test"


def day(n: int) -> str:
    return (TODAY + dt.timedelta(days=n)).isoformat()


# --------------------------------------------------------------------------------- sample files


def scan_pdf(title: str, lines: list[str], pages: int = 1) -> bytes:
    """A 'scanned' A4 page (an image inside a PDF), so OCR has something real to read."""
    from PIL import Image, ImageDraw, ImageFont

    font_big = ImageFont.load_default(size=34)
    font = ImageFont.load_default(size=24)
    images = []
    for page in range(pages):
        img = Image.new("RGB", (1240, 1754), (250, 249, 245))
        d = ImageDraw.Draw(img)
        d.text((110, 110), title, fill=(20, 20, 20), font=font_big)
        d.text((110, 160), "SYNTHETIC DEMO DOCUMENT - NOT A REAL CASE", fill=(150, 30, 30), font=font)
        y = 240
        for line in lines:
            d.text((110, y), line, fill=(30, 30, 30), font=font)
            y += 42
        d.text((110, 1650), f"Page {page + 1} of {pages}", fill=(90, 90, 90), font=font)
        images.append(img)
    buf = io.BytesIO()
    images[0].save(buf, "PDF", resolution=150, save_all=True, append_images=images[1:])
    return buf.getvalue()


def photo_jpg(caption: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1000, 700), (205, 220, 235))
    d = ImageDraw.Draw(img)
    d.rectangle((60, 60, 940, 640), outline=(60, 80, 110), width=6)
    d.text((100, 320), caption, fill=(30, 40, 60), font=ImageFont.load_default(size=36))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def up(name: str, data: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data, content_type="application/octet-stream")


def blocks(*texts: str) -> dict:
    return {"blocks": [{"id": f"p{i + 1}", "text": t} for i, t in enumerate(texts)]}


def pm_doc(*paras: str) -> dict:
    return {
        "type": "doc",
        "content": [
            {"type": "paragraph", "attrs": {"blockId": f"b{i + 1}"}, "content": [{"type": "text", "text": t}]}
            for i, t in enumerate(paras)
        ],
    }


# --------------------------------------------------------------------------------- command


class Command(BaseCommand):
    help = "Fill the local demo database with synthetic data for every screen (demo settings only)."

    def handle(self, *args, **opts):
        if settings.SETTINGS_MODULE != "config.settings.demo" or not settings.DEBUG:
            raise CommandError("seed_demo only runs with DJANGO_SETTINGS_MODULE=config.settings.demo.")
        from apps.accounts.models import User

        if User.objects.filter(email=MARKER_EMAIL).exists():
            raise CommandError(
                "The demo has already been filled (advocate2@demo.test exists). Nothing changed."
            )
        self.problems: list[str] = []
        self.steps = 0
        started = time.monotonic()
        self.people()
        self.platform_and_plan()
        self.team()
        self.clients_and_cases()
        self.hearings_and_fees()
        self.tasks_and_reviews()
        self.documents_and_tools()
        self.drafting()
        self.client_door()
        self.library_and_ai()
        self.forum()
        self.support_admin_privacy()
        self.wait_for_background_jobs()
        took = time.monotonic() - started
        self.stdout.write(self.style.SUCCESS(f"\nDemo filled: {self.steps} API steps in {took:.0f} s."))
        if self.problems:
            self.stdout.write(self.style.WARNING(f"{len(self.problems)} step(s) did not work:"))
            for p in self.problems:
                self.stdout.write(f"* {p}")
        self.stdout.write(
            f"Log in at http://localhost:5173 with any *@demo.test account, password {PASSWORD}"
        )

    # ----------------------------------------------------------------------------- helpers

    def api(self, user) -> APIClient:
        c = APIClient(SERVER_NAME="localhost")
        c.force_authenticate(user=user)
        return c

    def call(self, client: APIClient, method: str, url: str, data=None, fmt="json", label: str = ""):
        """Call the API; on an unexpected status remember the problem and carry on."""
        self.steps += 1
        url = url if url.startswith("/api/") else f"/api/v1/{url.lstrip('/')}"
        kwargs = {"format": fmt} if data is not None else {}
        r = getattr(client, method)(url, data, **kwargs) if data is not None else getattr(client, method)(url)
        if r.status_code >= 400:
            try:
                detail = r.json()
            except Exception:  # noqa: BLE001 - non-JSON error page
                detail = r.content[:200]
            self.problems.append(f"{label or method.upper() + ' ' + url}: {r.status_code} {detail}")
            return None
        if r.status_code == 204 or not r.content:
            return {}
        if r.get("Content-Type", "").startswith("application/json"):
            return r.json()
        return r

    def say(self, text: str) -> None:
        self.stdout.write(f"- {text}")

    def user(self, email, full_name, account_type, verified_advocate=False, **profile):
        from apps.accounts.models import AdvocateProfile, User

        u = User.objects.create_user(
            email=email, password=PASSWORD, full_name=full_name, account_type=account_type,
            email_verified_at=timezone.now(), preferred_language=profile.pop("language", "en"),
        )  # fmt: skip
        if account_type in ("advocate", "junior"):
            p = AdvocateProfile.objects.create(user=u)
            for k, v in profile.items():
                setattr(p, k, v)
            if verified_advocate:
                p.verification_status = "verified"
            p.save()
        return u

    # ----------------------------------------------------------------------------- 1. people

    def people(self):
        from apps.accounts.models import User
        from apps.chambers.models import Chamber, Membership, Role
        from apps.chambers.permissions import normalise

        self.say("people")
        U = User.objects
        self.senior, self.junior = U.get(email="senior@demo.test"), U.get(email="junior@demo.test")
        self.client1, self.admin = U.get(email="client@demo.test"), U.get(email="admin@demo.test")
        self.chamber = Chamber.objects.get(owner=self.senior)
        jp = self.junior.advocate_profile
        jp.verification_status, jp.enrolment_number, jp.district = "verified", "MAH/2210/2022", "Pune"
        jp.save()

        self.junior2 = self.user("junior2@demo.test", "Adv. Sneha Kulkarni", "junior", verified_advocate=True,
                                 district="Pune", enrolment_number="MAH/3301/2023")  # fmt: skip
        self.clerk = self.user("clerk@demo.test", "Ganesh Pawar (clerk)", "staff")
        Membership.objects.create(chamber=self.chamber, user=self.junior2, role=Role.JUNIOR,
                                  permissions=normalise(Role.JUNIOR, {"documents.upload": True}))  # fmt: skip
        Membership.objects.create(chamber=self.chamber, user=self.clerk, role=Role.STAFF,
                                  permissions=normalise(Role.STAFF, {}))  # fmt: skip

        self.adv2 = self.user(MARKER_EMAIL, "Adv. Anil Shinde", "advocate", district="Nagpur",
                              enrolment_number="MAH/1187/2009", enrolment_date=dt.date(2009, 7, 1))  # fmt: skip
        self.adv3 = self.user("advocate3@demo.test", "Adv. Priya Deshpande", "advocate", verified_advocate=True,
                              district="Mumbai", enrolment_number="MAH/4420/2014", enrolment_date=dt.date(2014, 2, 10),
                              language="mr")  # fmt: skip
        self.adv4 = self.user("advocate4@demo.test", "Adv. Kiran More", "advocate", district="Nashik")
        for adv, name in ((self.adv2, "Shinde & Associates"), (self.adv3, "Deshpande Law Chambers"),
                          (self.adv4, "More Legal")):  # fmt: skip
            ch = Chamber.objects.create(name=name, owner=adv)
            Membership.objects.create(
                chamber=ch, user=adv, role=Role.OWNER, permissions=normalise(Role.OWNER, {})
            )
        self.client2 = self.user("client2@demo.test", "Sunita Kale", "client", language="mr")
        self.mod = self.user("moderator@demo.test", "Forum Moderator (demo)", "moderator")
        self.mod2 = self.user("moderator2@demo.test", "Second Moderator (demo)", "moderator")

        self.S, self.J, self.J2 = self.api(self.senior), self.api(self.junior), self.api(self.junior2)
        self.K, self.C1, self.C2 = self.api(self.clerk), self.api(self.client1), self.api(self.client2)
        self.A, self.M, self.M2 = self.api(self.admin), self.api(self.mod), self.api(self.mod2)
        self.A2, self.A3, self.A4 = self.api(self.adv2), self.api(self.adv3), self.api(self.adv4)

        # public profiles (directory) - factual fields only
        self.call(self.S, "patch", "advocate-profile/", {
            "bio": "Civil, property and cheque-bounce matters in Pune district courts. (Synthetic demo profile.)",
            "practice_areas": ["civil", "property", "cheque-bounce", "family"], "languages": ["mr", "en", "hi"],
            "consultation_fee": "1000", "listed_in_directory": True, "district": "Pune",
        }, label="senior profile")  # fmt: skip
        self.call(self.A3, "patch", "advocate-profile/", {
            "bio": "Family and matrimonial matters, Mumbai. (Synthetic demo profile.)", "practice_areas": ["family", "civil"],
            "languages": ["mr", "en"], "consultation_fee": "1500", "listed_in_directory": True,
        }, label="advocate3 profile")  # fmt: skip
        self.call(self.A3, "put", "me/availability/", {"rules": [
            {"weekday": w, "start_time": "11:00", "end_time": "13:00", "slot_minutes": 30, "modes": ["online", "in_person"]}
            for w in (0, 2, 4)]}, label="advocate3 availability")  # fmt: skip
        # verification: Anil asks, the admin approves; Kiran's request waits in the admin queue
        cert = scan_pdf(
            "Certificate of Enrolment (synthetic)",
            ["Bar Council - demo certificate", "Enrolment MAH/1187/2009"],
        )
        self.call(self.A2, "post", "advocate-profile/verification/", {"file": up("enrolment.pdf", cert)}, fmt="multipart",
                  label="advocate2 verification")  # fmt: skip
        self.call(self.A4, "patch", "advocate-profile/", {"enrolment_number": "MAH/5521/2019", "enrolment_date": "2019-08-12"},
                  label="advocate4 enrolment")  # fmt: skip
        self.call(self.A4, "post", "advocate-profile/verification/", {"file": up("enrolment.pdf", cert)}, fmt="multipart",
                  label="advocate4 verification")  # fmt: skip
        queue = self.call(self.A, "get", "admin/verifications/") or {}
        rows = queue.get("results", queue) if isinstance(queue, dict) else queue
        for row in rows or []:
            if "Anil" in json.dumps(row):
                self.call(self.A, "post", f"admin/verifications/{row['public_id']}/decide/", {"decision": "approve"},
                          label="approve advocate2")  # fmt: skip
        # log in again: the earlier login still carries the profile as it was before approval
        self.adv2 = type(self.adv2).objects.get(pk=self.adv2.pk)
        self.A2 = self.api(self.adv2)
        self.call(self.A2, "patch", "advocate-profile/", {
            "bio": "Criminal trials and bail, Nagpur. (Synthetic demo profile.)", "practice_areas": ["criminal", "cyber"],
            "languages": ["mr", "hi", "en"], "consultation_fee": "2000", "listed_in_directory": True,
        }, label="advocate2 profile")  # fmt: skip

    # ----------------------------------------------------------------------------- 2. platform + plan

    def platform_and_plan(self):
        self.say("platform billing details and the chamber's plan (simulated payment)")
        self.call(self.A, "put", "admin/billing-settings/", {
            "legal_name": "Advocate Assistant Demo Platform", "gstin": "", "address": "Demo address, Pune",
            "state": "Maharashtra", "sac_code": "", "invoice_prefix": "DEMO"}, label="billing settings")  # fmt: skip
        self.call(self.S, "put", "subscription/billing/", {"legal_name": "Joshi Chambers", "address": "Shivajinagar, Pune",
                  "state": "Maharashtra", "email": "senior@demo.test"}, label="chamber billing")  # fmt: skip
        for plan, period in (("chamber", "yearly"), ("ai_addon", "monthly")):
            r = self.call(
                self.S,
                "post",
                "subscription/checkout/",
                {"plan": plan, "period": period},
                label=f"checkout {plan}",
            )
            if r:
                sid = r["subscription"]["public_id"]
                self.call(
                    self.S,
                    "post",
                    f"subscription/items/{sid}/simulate/",
                    {"outcome": "success"},
                    label=f"pay {plan}",
                )
        # Anil starts a checkout but does not finish it (shows as waiting)
        self.call(self.A2, "put", "subscription/billing/", {"legal_name": "Shinde & Associates", "state": "Maharashtra",
                  "address": "Civil Lines, Nagpur"}, label="advocate2 billing")  # fmt: skip
        self.call(
            self.A2,
            "post",
            "subscription/checkout/",
            {"plan": "solo", "period": "monthly"},
            label="advocate2 checkout",
        )

    # ----------------------------------------------------------------------------- 3. team

    def team(self):
        self.say("team: invite, roles, approval rules, reminder settings")
        self.call(self.S, "post", "chambers/current/invites/", {"email": "new.junior@demo.test", "role": "junior"},
                  label="pending invite")  # fmt: skip
        members = self.call(self.S, "get", "chambers/current/members/") or []
        self.m = {}
        for row in members:
            for who, u in (
                ("junior", self.junior),
                ("junior2", self.junior2),
                ("clerk", self.clerk),
                ("senior", self.senior),
            ):
                if row.get("user", {}).get("email") == u.email or row.get("email") == u.email:
                    self.m[who] = row["public_id"]
        if len(self.m) < 4:
            from apps.chambers.models import Membership

            for who, u in (
                ("junior", self.junior),
                ("junior2", self.junior2),
                ("clerk", self.clerk),
                ("senior", self.senior),
            ):
                self.m[who] = str(Membership.objects.get(user=u, chamber=self.chamber).public_id)
        rules = self.call(self.S, "get", "chamber/approval-rules/") or []
        if rules:
            body = [{"action": r["action"], "requires_approval": r["requires_approval"],
                     "exempt": [self.m["junior2"]] if r["action"] == "note.create" else r.get("exempt", [])} for r in rules]  # fmt: skip
            self.call(self.S, "put", "chamber/approval-rules/", body, label="approval rules")
        self.call(
            self.S,
            "patch",
            "reminder-settings/",
            {"hearing_offsets_days": [3, 1, 0]},
            label="reminder settings",
        )
        self.call(self.S, "put", "message-templates/", {"kind": "hearing_date", "language": "en", "body":
                  "Namaskar {client}. Your matter {case_title} ({case_number}) is listed in {court} on {date} for {purpose}. "
                  "Please be present 30 minutes early. - {advocate}, {chamber}"}, label="message template")  # fmt: skip
        self.call(
            self.S, "patch", "notifications/preferences/", {"email_hearing_reminders": True}, label="notification prefs"
        )

    # ----------------------------------------------------------------------------- 4. clients + cases

    def clients_and_cases(self):
        self.say("clients and cases")
        people = [
            ("श्री. सुरेश गायकवाड", "9800000101", "mr", "Hadapsar, Pune"),
            ("Smt. Anjali Bhosale", "9800000102", "en", "Kothrud, Pune"),
            ("श्री. विठ्ठल जाधव", "9800000103", "mr", "Baramati"),
            ("Mr. Farhan Shaikh", "9800000104", "en", "Camp, Pune"),
            ("सौ. मंगला देशमुख", "9800000105", "mr", "Satara"),
            ("Shree Ganesh Traders (proprietor Mr. Amol Joshi)", "9800000106", "en", "Market Yard, Pune"),
            ("Ms. Neha Pillai", "9800000107", "en", "Aundh, Pune"),
            ("श्री. दत्तात्रय पवार", "9800000108", "mr", "Junnar"),
        ]
        self.clients = []
        for name, phone, lang, city in people:
            r = self.call(self.S, "post", "clients/", {"name": name, "phone": phone, "whatsapp_phone": phone,
                          "preferred_language": lang, "city": city, "email": "", "notes": "Synthetic demo client."},
                          label=f"client {name}")  # fmt: skip
            if r:
                self.clients.append(r["public_id"])
        types = {t["code"]: t for t in (self.call(self.S, "get", "case-types/") or []) if t.get("code")}

        def stage(code, n):
            st = sorted(types.get(code, {}).get("stages", []), key=lambda s: s.get("order", 0))
            return st[min(n, len(st) - 1)]["id"] if st else None

        specs = [  # title, client index, role, type, court, stage index, extra
            (
                "Gaikwad vs. Municipal Corporation (demo)",
                0,
                "Plaintiff",
                "civil-suit",
                "district-pune",
                4,
                {
                    "court_case_number": "RCS 451/2024",
                    "fee_agreed": "60000",
                    "opposite_party": "Pune Municipal Corporation (demo)",
                    "priority": "high",
                    "tags": ["property", "injunction"],
                },
            ),
            (
                "Bhosale vs. Bhosale (demo)",
                1,
                "Petitioner",
                "family",
                "district-pune",
                2,
                {"court_case_number": "PA 88/2025", "fee_agreed": "45000", "tags": ["maintenance"]},
            ),
            (
                "State vs. Jadhav (demo)",
                2,
                "Accused",
                "criminal-case",
                "district-pune",
                4,
                {
                    "court_case_number": "SC 120/2023",
                    "fee_agreed": "75000",
                    "opposite_party": "State of Maharashtra",
                    "tags": ["sessions"],
                    "priority": "urgent",
                },
            ),
            (
                "Shaikh vs. XYZ Finance (demo)",
                3,
                "Complainant",
                "consumer",
                "district-pune",
                3,
                {"court_case_number": "CC 301/2025", "fee_agreed": "25000", "tags": ["consumer"]},
            ),
            (
                "Deshmukh vs. Deshmukh - partition (demo)",
                4,
                "Plaintiff",
                "civil-suit",
                "district-satara",
                2,
                {
                    "court_case_number": "RCS 77/2025",
                    "fee_agreed": "50000",
                    "tags": ["partition", "property"],
                },
            ),
            (
                "Shree Ganesh Traders vs. R. K. Suppliers (demo)",
                5,
                "Complainant",
                "cheque-bounce",
                "district-pune",
                3,
                {"court_case_number": "SCC 1045/2025", "fee_agreed": "30000", "tags": ["cheque"]},
            ),
            (
                "Pillai - bail application (demo)",
                6,
                "Applicant",
                "bail",
                "district-pune",
                1,
                {
                    "court_case_number": "BA 2231/2026",
                    "fee_agreed": "20000",
                    "priority": "urgent",
                    "tags": ["bail"],
                },
            ),
            (
                "Pawar vs. State - writ (demo)",
                7,
                "Petitioner",
                "writ",
                "bombay-hc",
                1,
                {"court_case_number": "WP 5512/2026", "fee_agreed": "90000", "tags": ["writ"]},
            ),
            (
                "Gaikwad - tenancy notice (demo)",
                0,
                "Landlord",
                "other",
                "district-pune",
                2,
                {"fee_agreed": "8000", "status": "pending", "tags": ["notice"]},
            ),
            (
                "Bhosale vs. ABC Insurance (demo)",
                1,
                "Complainant",
                "consumer",
                "district-pune",
                6,
                {"court_case_number": "CC 12/2024", "fee_agreed": "15000", "tags": ["consumer"]},
            ),
        ]
        self.cases = []
        for title, ci, role, code, court, st, extra in specs:
            if ci >= len(self.clients) or code not in types:
                continue
            body = {"title": title, "court": court, "case_type": types[code]["id"], "stage": stage(code, st),
                    "clients": [{"client": self.clients[ci], "role": role}], "source": "own_client",
                    "filing_date": day(-200 - 10 * len(self.cases)), **extra}  # fmt: skip
            r = self.call(self.S, "post", "cases/", body, label=f"case {title}")
            if r:
                self.cases.append(r["public_id"])
        if len(self.cases) < 10:
            return
        c = self.cases
        assign = {
            0: ["junior"],
            1: ["junior2"],
            2: ["junior", "junior2"],
            3: ["junior2"],
            5: ["junior"],
            6: ["junior"],
        }
        for i, who in assign.items():
            self.call(
                self.S,
                "patch",
                f"cases/{c[i]}/",
                {"assigned_members": [self.m[w] for w in who]},
                label="assign",
            )
        self.call(self.S, "patch", f"cases/{c[9]}/", {"status": "disposed", "outcome": "allowed", "disposal_date": day(-20)},
                  label="dispose case")  # fmt: skip
        for i, text in ((0, "Client to bring the 7/12 extract and tax receipts for 2019-2024."),
                        (2, "Two eye-witnesses already examined; next is the investigating officer."),
                        (5, "Bank memo shows 'funds insufficient'. Keep the original cheque in the safe.")):  # fmt: skip
            self.call(
                self.J if i != 5 else self.S, "post", f"cases/{c[i]}/notes/", {"body": text}, label="note"
            )
        self.call(
            self.S,
            "post",
            "saved-filters/",
            {"name": "Urgent matters", "params": {"priority": "urgent"}},
            label="filter",
        )
        self.call(
            self.S,
            "post",
            "saved-filters/",
            {"name": "Pending / stayed", "params": {"status": "pending"}},
            label="filter",
        )

    # ----------------------------------------------------------------------------- 5. hearings + fees

    def hearings_and_fees(self):
        if len(self.cases) < 10:
            return
        self.say("hearing diary, order copy, client messages, fees and receipts")
        c, S = self.cases, self.S
        plan = [  # case, days ago recorded, what happened, next in days, next purpose
            (
                0,
                -30,
                "Plaintiff's evidence affidavit filed; matter adjourned.",
                0,
                "Cross-examination of PW1",
            ),
            (1, -21, "Counselling report awaited.", 1, "Counselling report"),
            (2, -14, "PW3 examined in chief.", 2, "Cross of PW3"),
            (3, -10, "Opponent sought time to file reply.", 6, "Reply of opponent"),
            (4, -40, "Written statement filed by defendant 2.", 9, "Framing of issues"),
            (5, -7, "Accused appeared; plea recorded.", 4, "Complainant's evidence"),
            (6, -2, "Say of prosecution called.", 3, "Hearing on bail"),
            (7, -25, "Notice issued to respondents.", 13, "Admission"),
        ]
        self.hearings = {}
        for i, ago, what, nxt, purpose in plan:
            r = self.call(S, "post", f"cases/{c[i]}/hearings/", {"hearing_date": day(ago), "purpose": "Hearing",
                          "what_happened": what, "next_date": day(nxt), "next_purpose": purpose}, label="hearing")  # fmt: skip
            if r:
                self.hearings[i] = r["public_id"]
        if 2 in self.hearings:
            order = scan_pdf("Roznama / order sheet (synthetic)", ["Sessions Case 120/2023", "PW3 examined in chief.",
                             "Adjourned for cross-examination."])  # fmt: skip
            self.call(S, "post", f"hearings/{self.hearings[2]}/order-copy/", {"file": up("order.pdf", order)},
                      fmt="multipart", label="order copy")  # fmt: skip
            self.call(S, "patch", f"hearings/{self.hearings[2]}/", {"what_happened": "PW3 examined in chief; documents Exh. 21-24 marked.",
                      "change_reason": "Added the exhibit numbers"}, label="edit hearing")  # fmt: skip
        for i in (0, 1, 5):
            if i in self.hearings:
                self.call(S, "post", f"hearings/{self.hearings[i]}/client-message/",
                          {"client": self.clients[i], "channel": "whatsapp_link"}, label="client message")  # fmt: skip

        pays = [(0, "20000", "bank", -150), (0, "15000", "upi", -40), (1, "25000", "upi", -90), (2, "40000", "cash", -120),
                (2, "10000", "upi", -15), (3, "10000", "upi", -60), (4, "20000", "bank", -80), (5, "15000", "upi", -30),
                (6, "20000", "upi", -3), (7, "45000", "bank", -20), (9, "15000", "cash", -100)]  # fmt: skip
        receipts = []
        for i, amount, mode, when in pays:
            ci = {9: 1}.get(i, i)
            r = self.call(S, "post", f"clients/{self.clients[ci]}/payments/", {"date": day(when), "amount": amount, "mode": mode,
                          "reference": f"DEMO-{abs(when):03d}", "case": c[i]}, label="payment")  # fmt: skip
            if r:
                receipts.append(r["public_id"])
        for i, amount, note, when in ((0, "1200", "Court fee stamps", -150), (2, "800", "Certified copies", -60),
                                      (4, "2500", "Travel to Satara", -40), (7, "3000", "Typing and paper book", -20)):  # fmt: skip
            self.call(S, "post", f"clients/{self.clients[i]}/expenses/", {"date": day(when), "amount": amount, "note": note,
                      "case": c[i]}, label="expense")  # fmt: skip
        r = self.call(S, "post", f"clients/{self.clients[3]}/payments/", {"date": day(-5), "amount": "999", "mode": "cash",
                      "reference": "typo", "case": c[3]}, label="payment to void")  # fmt: skip
        if r:
            self.call(
                S,
                "post",
                f"payments/{r['public_id']}/void/",
                {"reason": "Entered twice by mistake"},
                label="void payment",
            )
        self.call(S, "post", f"clients/{self.clients[4]}/payment-reminder/", {"channel": "whatsapp_link", "language": "mr",
                  "case": c[4]}, label="payment reminder")  # fmt: skip

    # ----------------------------------------------------------------------------- 6. tasks + reviews

    def tasks_and_reviews(self):
        if len(self.cases) < 10:
            return
        self.say("tasks board and senior review of junior work")
        c, S, J, J2 = self.cases, self.S, self.J, self.J2
        tasks = [
            ("Prepare cross-examination questions for PW1", 0, "junior", 0, "high"),
            ("Draft reply to the consumer complaint", 3, "junior2", 5, "normal"),
            ("Collect certified copy of the FIR", 2, "junior", -3, "high"),
            ("Brief for bail hearing", 6, "junior", 2, "urgent"),
            ("File vakalatnama in the writ petition", 7, "clerk", 4, "normal"),
            ("Update client on counselling date", 1, "junior2", 1, "low"),
            ("Index the paper book", 7, "junior2", 8, "normal"),
            ("Pay court fee for the partition suit", 4, "clerk", -1, "normal"),
        ]
        made = []
        for title, ci, who, due, prio in tasks:
            r = self.call(S, "post", "tasks/", {"title": title, "case": c[ci], "assignee": self.m[who], "deadline": day(due),
                          "priority": prio, "description": "Synthetic demo task."}, label=f"task {title}")  # fmt: skip
            made.append(r["public_id"] if r else None)

        def move(api, i, status):
            if made[i]:
                self.call(
                    api, "post", f"tasks/{made[i]}/move/", {"status": status}, label=f"move task {i} {status}"
                )

        move(J, 0, "in_progress")
        move(J2, 1, "in_progress")
        if made[1]:
            rv = self.call(J2, "post", f"tasks/{made[1]}/submit/", {"note": "Draft reply ready, please check paras 4-6."},
                           label="submit task")  # fmt: skip
            if rv:
                self.call(S, "post", f"reviews/{rv['public_id']}/decide/", {"decision": "request_changes",
                          "reason": "Add the dates of the two notices sent to the finance company."}, label="request changes")  # fmt: skip
        move(J, 3, "in_progress")
        if made[3]:
            rv = self.call(
                J,
                "post",
                f"tasks/{made[3]}/submit/",
                {"note": "Brief attached in case files."},
                label="submit task 3",
            )
            if rv:
                self.call(
                    S,
                    "post",
                    f"reviews/{rv['public_id']}/decide/",
                    {"decision": "approve"},
                    label="approve task",
                )
                move(J, 3, "done")
        move(J2, 5, "in_progress")
        if made[5]:
            self.call(J2, "post", f"tasks/{made[5]}/submit/", {"note": "Called the client; waiting for confirmation."},
                      label="submit task 5")  # fmt: skip
        if made[2]:
            self.call(J, "post", f"tasks/{made[2]}/comments/", {"body": "Police station says the copy will be ready on Monday."},
                      label="task comment")  # fmt: skip
            self.call(
                S,
                "post",
                f"tasks/{made[2]}/comments/",
                {"body": "Please follow up in person."},
                label="task comment 2",
            )

        # GitHub-style documents: official version, junior copy, review with a comment, merge
        rec = self.call(S, "post", f"cases/{c[0]}/records/", {"title": "Written arguments", "content": blocks(
            "1. The plaintiff is the owner in possession of the suit property since 1998.",
            "2. The defendant corporation issued the demolition notice without hearing the plaintiff.",
            "3. The plaintiff therefore prays for a permanent injunction.")}, label="record")  # fmt: skip
        if rec:
            rid = rec["public_id"]
            cp = self.call(J, "post", f"records/{rid}/copies/", {}, label="junior copy")
            if cp:
                cid = cp["public_id"]
                self.call(J, "post", f"copies/{cid}/commits/", {"message": "Added facts about the 2019 survey", "content": blocks(
                    "1. The plaintiff is the owner in possession of the suit property since 1998.",
                    "2. The defendant corporation issued the demolition notice without hearing the plaintiff.",
                    "2A. The 2019 survey by the corporation itself records the structure as authorised.",
                    "3. The plaintiff therefore prays for a permanent injunction with costs.")}, label="junior commit")  # fmt: skip
                rv = self.call(
                    J,
                    "post",
                    f"copies/{cid}/submit/",
                    {"note": "Added para 2A and costs."},
                    label="submit copy",
                )
                if rv:
                    self.call(S, "post", f"reviews/{rv['public_id']}/comments/", {"block_id": "p3",
                              "body": "Mention the survey number and date."}, label="review comment")  # fmt: skip
        rec2 = self.call(S, "post", f"cases/{c[5]}/records/", {"title": "Complaint under the NI Act - list of dates", "content": blocks(
            "Cheque dated 10-01-2025 for Rs. 1,50,000 presented.", "Returned unpaid on 15-01-2025.",
            "Demand notice sent on 01-02-2025.")}, label="record 2")  # fmt: skip
        if rec2:
            cp = self.call(J, "post", f"records/{rec2['public_id']}/copies/", {}, label="junior copy 2")
            if cp:
                self.call(J, "post", f"copies/{cp['public_id']}/commits/", {"message": "Added notice delivery date", "content": blocks(
                    "Cheque dated 10-01-2025 for Rs. 1,50,000 presented.", "Returned unpaid on 15-01-2025.",
                    "Demand notice sent on 01-02-2025.", "Notice delivered on 05-02-2025 (postal tracking).")}, label="commit 2")  # fmt: skip
                rv = self.call(
                    J,
                    "post",
                    f"copies/{cp['public_id']}/submit/",
                    {"note": "Added delivery"},
                    label="submit 2",
                )
                if rv:
                    self.call(
                        S,
                        "post",
                        f"reviews/{rv['public_id']}/decide/",
                        {"decision": "approve"},
                        label="merge",
                    )
        # a junior hearing entry that needs approval (approval rules)
        self.call(J, "post", f"cases/{c[6]}/notes/", {"body": "Prosecution says the investigation papers are not yet received."},
                  label="junior note")  # fmt: skip

    # ----------------------------------------------------------------------------- 7. documents + tools

    def documents_and_tools(self):
        if len(self.cases) < 10:
            return
        self.say("case files, versions, downloads and PDF/OCR tools")
        c, S, J = self.cases, self.S, self.J
        folders = {}
        for name in ("Pleadings", "Evidence", "Orders"):
            r = self.call(S, "post", f"cases/{c[0]}/folders/", {"name": name}, label=f"folder {name}")
            if r:
                folders[name] = r["public_id"]
        plaint = scan_pdf("PLAINT (synthetic)", ["In the Court of the Civil Judge, Pune", "Regular Civil Suit 451/2024",
                          "Suresh Gaikwad ... Plaintiff", "versus", "Municipal Corporation (demo) ... Defendant",
                          "Suit for permanent injunction."], pages=3)  # fmt: skip
        d1 = self.call(S, "post", f"cases/{c[0]}/documents/", {"file": up("plaint.pdf", plaint), "title": "Plaint (filed copy)",
                       "tags": "plaint, filed", "folder": folders.get("Pleadings", "")}, fmt="multipart", label="doc plaint")  # fmt: skip
        if d1:
            signed = scan_pdf(
                "PLAINT - signed copy (synthetic)", ["Signed by the plaintiff on every page."], pages=3
            )
            self.call(S, "post", f"documents/{d1['public_id']}/versions/", {"file": up("plaint-signed.pdf", signed),
                      "note": "Signed copy"}, fmt="multipart", label="doc version")  # fmt: skip
        self.call(J, "post", f"cases/{c[0]}/documents/", {"file": up("site-photo.jpg", photo_jpg("Site photograph (synthetic)")),
                  "title": "Site photograph", "folder": folders.get("Evidence", "")}, fmt="multipart", label="doc photo")  # fmt: skip
        scan = scan_pdf("VAKALATNAMA (synthetic scan)", ["I, Suresh Gaikwad, appoint Adv. Meera Joshi", "to appear for me in",
                        "RCS 451/2024 before the Civil Judge, Pune."])  # fmt: skip
        d3 = self.call(S, "post", f"cases/{c[0]}/documents/", {"file": up("vakalatnama-scan.pdf", scan), "title": "Vakalatnama (scan)",
                       "folder": folders.get("Pleadings", "")}, fmt="multipart", label="doc scan")  # fmt: skip
        old = self.call(S, "post", f"cases/{c[0]}/documents/", {"file": up("old-draft.pdf", scan_pdf("Old draft", ["Superseded"])),
                        "title": "Old draft (archived)"}, fmt="multipart", label="doc old")  # fmt: skip
        if old:
            self.call(S, "post", f"documents/{old['public_id']}/archive/", {}, label="archive doc")
        cheque = scan_pdf(
            "Cheque return memo (synthetic)", ["Reason: funds insufficient", "Amount Rs. 1,50,000"]
        )
        self.call(S, "post", f"cases/{c[5]}/documents/", {"file": up("return-memo.pdf", cheque), "title": "Cheque return memo"},
                  fmt="multipart", label="doc cheque")  # fmt: skip
        self.call(S, "post", "downloads/", {"file": up("letterhead.pdf", scan_pdf("Joshi Chambers letterhead", ["Shivajinagar, Pune"])),
                  "title": "Chamber letterhead", "kind": "letterhead"}, fmt="multipart", label="download")  # fmt: skip
        self.call(J, "post", "downloads/", {"file": up("court-fee-chart.pdf", scan_pdf("Court fee chart (my notes)", ["Synthetic"])),
                  "title": "My court fee notes", "kind": "other"}, fmt="multipart", label="download 2")  # fmt: skip

        # PDF tools: merge two files, and OCR the scanned vakalatnama (saved as a new version)
        a = scan_pdf("Annexure A (synthetic)", ["Survey record 2019"])
        b = scan_pdf("Annexure B (synthetic)", ["Tax receipts 2019-2024"])
        self.call(J, "post", "tools/jobs/", {"tool": "merge", "params": json.dumps({}),
                  "files": [up("annexure-a.pdf", a), up("annexure-b.pdf", b)]}, fmt="multipart", label="merge job")  # fmt: skip
        if d3:
            ver = (d3.get("current_version") or {}).get("public_id")
            if ver:
                self.ocr_job = self.call(S, "post", "tools/jobs/", {"tool": "ocr", "params": json.dumps({"languages": ["eng"]}),
                                         "versions": ver}, fmt="multipart", label="ocr job")  # fmt: skip

    # ----------------------------------------------------------------------------- 8. drafting

    def drafting(self):
        if len(self.cases) < 10:
            return
        self.say("drafts from templates, letterhead, presets, templates")
        from apps.drafting.models import CourtPreset, Template

        c, S = self.cases, self.S
        self.call(S, "put", "me/letterhead/", {"heading": "Adv. Meera Joshi", "subheading": "B.A., LL.B.",
                  "address": "Joshi Chambers, Shivajinagar, Pune", "contact": "9800000001 · senior@demo.test"}, label="letterhead")  # fmt: skip
        vak = Template.objects.filter(chamber=None, category="vakalatnama", language="mr").first()
        notice = Template.objects.filter(chamber=None, category="notice", language="en").first()
        if vak:
            self.call(S, "post", f"templates/{vak.public_id}/approve/", {}, label="approve template")
            d = self.call(S, "post", f"cases/{c[0]}/drafts/", {"title": "वकीलपत्र - गायकवाड", "template": str(vak.public_id)},
                          label="draft vakalatnama")  # fmt: skip
            if d:
                self.call(S, "patch", f"drafts/{d['public_id']}/", {"page_setup": {"paper": "Legal", "letterhead": True,
                          "font_family": "Mukta"}}, label="page setup")  # fmt: skip
                self.call(
                    S,
                    "post",
                    f"drafts/{d['public_id']}/save-to-downloads/",
                    {"fmt": "docx"},
                    label="draft to downloads",
                )
        if notice:
            d = self.call(S, "post", f"cases/{c[5]}/drafts/", {"title": "Demand notice - cheque return", "template": str(notice.public_id)},
                          label="draft notice")  # fmt: skip
            if d:
                mine = self.call(S, "post", f"drafts/{d['public_id']}/my-copy/", {}, label="my copy")
                if mine:
                    self.call(S, "post", f"copies/{mine['copy']}/doc/", {"doc": pm_doc(
                        "To, R. K. Suppliers (demo), Pune.",
                        "Your cheque dated 10-01-2025 for Rs. 1,50,000 drawn in favour of my client was returned unpaid.",
                        "You are called upon to pay the amount within the time allowed by law, failing which my client will take legal action.",
                        "Adv. Meera Joshi"), "message": "First version"}, label="save draft")  # fmt: skip
                    self.call(
                        S,
                        "post",
                        f"copies/{mine['copy']}/publish/",
                        {"message": "Final notice"},
                        label="publish draft",
                    )
                self.call(S, "post", f"drafts/{d['public_id']}/save-as-template/", {"title": "Our cheque-bounce demand notice",
                          "category": "notice"}, label="save as template")  # fmt: skip
        reply = Template.objects.filter(chamber=None, category="reply", language="en").first()
        if reply:
            d = self.call(S, "post", f"cases/{c[3]}/drafts/", {"title": "Reply to the opponent's say", "template": str(reply.public_id)},
                          label="draft reply")  # fmt: skip
            if d:
                cp = self.call(self.J2, "post", f"drafts/{d['public_id']}/my-copy/", {}, label="junior draft copy")
                if cp:
                    self.call(self.J2, "post", f"copies/{cp['copy']}/doc/", {"doc": pm_doc(
                        "1. The complainant denies every allegation in the say except what is admitted here.",
                        "2. The finance company never sent the foreclosure statement despite two requests.",
                        "3. The complaint is within time and this Commission has jurisdiction."), "message": "Junior's first draft"},
                        label="junior draft save")  # fmt: skip
                    self.call(
                        self.J2,
                        "post",
                        f"copies/{cp['copy']}/submit/",
                        {"note": "Please review the reply."},
                        label="draft review",
                    )
        preset = CourtPreset.objects.filter(chamber=None).first()
        if preset:
            cp = self.call(S, "post", f"presets/{preset.public_id}/copy/", {}, label="copy preset")
            if cp:
                self.call(
                    S, "patch", f"presets/{cp['public_id']}/", {"margin_left_mm": 40}, label="edit preset"
                )
                self.call(S, "post", f"presets/{cp['public_id']}/approve/", {}, label="approve preset")

    # ----------------------------------------------------------------------------- 9. client door

    def client_door(self):
        self.say("directory, problem descriptions, appointments and chat")
        avail = self.call(self.S, "get", "me/availability/") or {}
        rules = [{k: r[k] for k in ("weekday", "start_time", "end_time", "slot_minutes", "modes")} for r in avail.get("rules", [])]
        if rules:
            self.call(self.S, "put", "me/availability/", {"rules": rules, "days_off": [{"date": day(11), "note": "Family function"}]},
                      label="day off")  # fmt: skip

        C1, C2, S = self.C1, self.C2, self.S
        p1 = self.call(C1, "post", "me/problems/", {"text": "My cheque of Rs. 80,000 from a customer bounced. What can I do? Pune",
                       "language": "en", "answers": {"when": "last month"}}, label="problem 1")  # fmt: skip
        self.call(C2, "post", "me/problems/", {"text": "माझ्या भावांसोबत वडिलोपार्जित जमिनीच्या वाटणीचा वाद आहे. सातारा",
                  "language": "mr"}, label="problem 2")  # fmt: skip
        slots = self.call(C1, "get", f"directory/advocates/{self.senior.public_id}/slots/?days=14") or []
        slots = [s for s in slots if isinstance(s, dict)]
        if len(slots) < 8:
            self.problems.append(f"only {len(slots)} free slots for the senior; appointments partly skipped")

        def book(client, slot, note, problem=None):
            h = self.call(client, "post", "appointments/hold/", {"advocate": str(self.senior.public_id), "start": slot["start"],
                          "mode": slot["modes"][0]}, label="hold")  # fmt: skip
            if not h:
                return None
            body = {"note": note, **({"problem": problem} if problem else {})}
            return self.call(
                client, "post", f"appointments/{h['public_id']}/request/", body, label="request appointment"
            )

        picks = slots[::3]
        accepted = (
            book(C1, picks[0], "Cheque bounce - want to file a case.", p1 and p1["public_id"])
            if len(picks) > 0
            else None
        )
        waiting = book(C2, picks[1], "Partition of family land in Satara.") if len(picks) > 1 else None
        proposed = book(C1, picks[2], "Follow-up on documents.") if len(picks) > 2 else None
        declined = book(C2, picks[3], "Question about a traffic challan.") if len(picks) > 3 else None
        cancelled = book(C1, picks[4], "Booked by mistake.") if len(picks) > 4 else None
        if accepted:
            self.call(S, "post", f"appointments/{accepted['public_id']}/accept/", {}, label="accept")
            tid = accepted.get("thread")
            if tid:
                self.call(C1, "post", f"chats/{tid}/messages/", {"body": "Namaskar. I have the return memo and the bank statement."},
                          fmt="multipart", label="chat 1")  # fmt: skip
                self.call(S, "post", f"chats/{tid}/messages/", {"body": "Please bring the original cheque and memo. Checklist attached.",
                          "file": up("checklist.pdf", scan_pdf("Documents checklist (synthetic)", ["Original cheque",
                          "Return memo", "Copy of the notice", "ID proof"]))}, fmt="multipart", label="chat 2")  # fmt: skip
                self.call(C1, "post", f"chats/{tid}/messages/", {"body": "Thank you, I will bring them."}, fmt="multipart",
                          label="chat 3")  # fmt: skip
        if waiting and waiting.get("thread"):
            self.call(C2, "post", f"chats/{waiting['thread']}/messages/", {"body": "नमस्कार, माझ्याकडे ७/१२ उतारा आहे."},
                      fmt="multipart", label="chat 4")  # fmt: skip
        if proposed and len(slots) > 20:
            self.call(S, "post", f"appointments/{proposed['public_id']}/propose/", {"start": slots[20]["start"],
                      "note": "I am in the High Court that morning; can we meet later?"}, label="propose")  # fmt: skip
        if declined:
            self.call(S, "post", f"appointments/{declined['public_id']}/decline/", {"reason": "I do not handle traffic matters."},
                      label="decline")  # fmt: skip
        if cancelled:
            self.call(C1, "post", f"appointments/{cancelled['public_id']}/cancel/", {}, label="cancel")
        # Sunita also books Adv. Priya Deshpande
        s3 = self.call(C2, "get", f"directory/advocates/{self.adv3.public_id}/slots/?days=14") or []
        if s3:
            h = self.call(C2, "post", "appointments/hold/", {"advocate": str(self.adv3.public_id), "start": s3[0]["start"],
                          "mode": s3[0]["modes"][0]}, label="hold adv3")  # fmt: skip
            if h:
                r = self.call(
                    C2,
                    "post",
                    f"appointments/{h['public_id']}/request/",
                    {"note": "Maintenance question."},
                    label="req adv3",
                )
                if r:
                    self.call(
                        self.A3, "post", f"appointments/{r['public_id']}/accept/", {}, label="adv3 accept"
                    )

    # ----------------------------------------------------------------------------- 10. library + AI

    def library_and_ai(self):
        self.say("research library bookmarks, follows; assistant feedback and saved research")
        from apps.ai_assistant.models import ResearchMessage, ResearchSession
        from apps.library.models import Judgment, Section

        S, J = self.S, self.J
        folder = self.call(S, "post", "library/folders/", {"name": "Cheque bounce"}, label="library folder")
        folder2 = self.call(S, "post", "library/folders/", {"name": "Bail"}, label="library folder 2")
        for j in Judgment.objects.order_by("-decision_date")[:3]:
            self.call(S, "post", "library/bookmarks/", {"judgment": str(j.public_id), "paragraph": 1, "note": "Read for the facts.",
                      **({"folder": folder["public_id"]} if folder else {})}, label="bookmark judgment")  # fmt: skip
        sec = Section.objects.select_related("act").first()
        if sec:
            self.call(S, "post", "library/bookmarks/", {"act": sec.act.code, "section": sec.number, "note": "Keep handy.",
                      **({"folder": folder2["public_id"]} if folder2 else {})}, label="bookmark section")  # fmt: skip
        self.call(
            S,
            "post",
            "library/follows/",
            {"query": "cheque dishonour", "frequency": "weekly"},
            label="follow",
        )
        self.call(
            J,
            "post",
            "library/follows/",
            {"query": "anticipatory bail", "frequency": "monthly"},
            label="follow 2",
        )

        self.call(S, "put", "ai/feedback-sharing/", {"enabled": True}, label="feedback sharing")
        session = ResearchSession.objects.filter(user=self.senior).order_by("-created_at").first()
        if session and len(self.cases) > 2:
            self.call(
                S,
                "post",
                f"ai/sessions/{session.public_id}/save-to-case/",
                {"case": self.cases[2]},
                label="save research",
            )
            ans = ResearchMessage.objects.filter(session=session, status="done").exclude(role="user").first() if hasattr(
                ResearchMessage, "role") else ResearchMessage.objects.filter(session=session, status="done").first()  # fmt: skip
            if ans:
                url = f"ai/messages/{ans.public_id}/feedback/"
                from apps.ai_assistant.models import AnswerClaim

                claim = AnswerClaim.objects.filter(message=ans).exclude(label="removed").first()
                if claim:
                    self.call(S, "post", url, {"kind": "useful_source", "part": claim.part, "position": claim.position},
                              label="feedback useful")  # fmt: skip
                self.call(S, "post", url, {"kind": "missing_law", "missing_act": "Bharatiya Nagarik Suraksha Sanhita, 2023",
                          "missing_section": ""}, label="feedback missing")  # fmt: skip

    # ----------------------------------------------------------------------------- 11. forum

    def forum(self):
        self.say("forum: headlines, discussions, reasoned stances, poll, moderation")
        S, A2, A3, J2, M, M2 = self.S, self.A2, self.A3, self.J2, self.M, self.M2
        h = self.call(M, "post", "forum/headlines/", {"title": "High Court issues e-filing guidelines (synthetic headline)",
                      "summary": "A demo headline written by the moderator; the link points to an example site.",
                      "source_url": "https://news.example.test/e-filing", "source_name": "Example News (demo)"}, label="headline")  # fmt: skip
        self.call(M, "post", "forum/headlines/", {"title": "New mediation centre opens in the district court (synthetic)",
                  "summary": "Demo headline for the news feed.", "source_url": "https://news.example.test/mediation",
                  "source_name": "Example News (demo)"}, label="headline 2")  # fmt: skip

        def start(api, topic, title, body, **extra):
            return self.call(api, "post", "forum/discussions/", {"topic": topic, "title": title, "body": body,
                             "confirm_no_confidential": True, **extra}, label=f"discussion {title}")  # fmt: skip

        c1 = None
        d1 = start(
            A2,
            "criminal",
            "Interim protection while an anticipatory bail application is pending?",
            "In my experience the sessions courts differ on granting interim protection at the first hearing. "
            "How do colleagues in Pune and Mumbai see it? (Synthetic demo discussion - no client details.)",
        )
        d2 = start(S, "civil", "Is e-filing of written statements working smoothly in your district?",
                   "Sharing our experience with uploading scanned written statements; the size limit forces us to split files.",
                   poll={"question": "How do you file written statements now?", "options": ["Only e-filing", "Only physical",
                         "Both"]}, **({"headline": h["public_id"]} if h else {}))  # fmt: skip
        d3 = start(
            A3,
            "family",
            "Counselling before maintenance hearings - useful or delay?",
            "Family courts send most matters to counselling first. Has it helped settle maintenance quickly?",
        )
        reason = (
            "Because the settled position protects personal liberty until the application is heard on merits."
        )
        if d1:
            u = f"forum/discussions/{d1['public_id']}/"
            self.call(S, "put", u + "stance/", {"position": "agree", "reason": reason}, label="stance")
            self.call(A3, "put", u + "stance/", {"position": "disagree", "reason": "Interim protection should depend on the "
                      "seriousness of the allegation and cooperation with the investigation."}, label="stance 2")  # fmt: skip
            c1 = self.call(S, "post", u + "comments/", {"body": "In Pune it is usually granted when the applicant appears in person."},
                           label="comment")  # fmt: skip
            if c1:
                self.call(A2, "post", u + "comments/", {"body": "Agreed - and the conditions are often strict.",
                          "parent": c1["public_id"], "mentions": [str(self.senior.public_id)]}, label="reply")  # fmt: skip
            self.call(S, "post", u + "bookmark/", None, label="bookmark discussion")
        if d2:
            u = f"forum/discussions/{d2['public_id']}/"
            opts = [o["id"] for o in (d2.get("poll") or {}).get("options", [])]
            for api, i in ((A2, 2), (A3, 0), (J2, 2)):
                if opts:
                    self.call(api, "post", u + "poll/vote/", {"option": opts[i]}, label="vote")
            self.call(A3, "put", u + "stance/", {"position": "agree", "reason": "We face the same problem; splitting files "
                      "creates confusion in the registry."}, label="stance 3")  # fmt: skip
            self.call(S, "post", u + "pin/", None, label="own pin")
        if d3:
            u = f"forum/discussions/{d3['public_id']}/"
            bad = self.call(A2, "post", u + "comments/", {"body": "My client Mr. X earns Rs. 2 lakh and hides it (example of an "
                            "oversharing comment for the moderation demo)."}, label="comment to report")  # fmt: skip
            self.call(S, "post", u + "comments/", {"body": "Counselling helps when both sides attend the first session."},
                      label="comment 3")  # fmt: skip
            if bad:
                rep = {"target_type": "comment", "target": bad["public_id"], "category": "confidential"}
                self.call(A3, "post", "forum/reports/", rep, label="report")
                self.call(S, "post", "forum/reports/", {**rep, "category": "other", "details": "Looks like client details."},
                          label="report 2")  # fmt: skip
                act = self.call(M, "post", "forum/moderation/actions/", {"action": "remove", "target_type": "comment",
                                "target": bad["public_id"], "reason": "Contains client-identifying details."}, label="remove")  # fmt: skip
                if act:
                    self.call(A2, "post", "forum/appeals/", {"action": act["public_id"],
                              "text": "The person is invented for illustration, not a real client."}, label="appeal")  # fmt: skip
        if d1:
            self.call(M2, "post", "forum/moderation/actions/", {"action": "pin", "target_type": "discussion",
                      "target": d1["public_id"], "reason": "Useful practice question for everyone.", "days": 7}, label="site pin")  # fmt: skip
        if d2:  # a pending report so the moderation queue is not empty
            self.call(A2, "post", "forum/reports/", {"target_type": "discussion", "target": d2["public_id"], "category": "misleading",
                      "details": "Demo report waiting for a moderator."}, label="pending report")  # fmt: skip
        self.call(S, "post", "forum/follows/", {"kind": "topic", "target": "family"}, label="follow topic")
        self.call(
            J2,
            "post",
            "forum/follows/",
            {"kind": "advocate", "target": str(self.adv2.public_id)},
            label="follow advocate",
        )
        if d3:
            self.call(A3, "patch", f"forum/discussions/{d3['public_id']}/", {"body": d3["body"] + " Edited: counselling "
                      "reports in our court now come within four weeks."}, label="edit discussion")  # fmt: skip
        if d1 and c1:
            self.call(S, "patch", f"forum/comments/{c1['public_id']}/", {"body": "In Pune it is usually granted when the "
                      "applicant appears in person and cooperates."}, label="edit comment")  # fmt: skip
        if d2:
            self.call(S, "post", f"forum/discussions/{d2['public_id']}/attachments/", {"file": up("e-filing-checklist.pdf",
                      scan_pdf("E-filing checklist (synthetic)", ["Scan at 300 dpi", "Keep each file under the size limit"]))},
                      fmt="multipart", label="forum attachment")  # fmt: skip

    # ----------------------------------------------------------------------------- 12. support, admin, privacy

    def support_admin_privacy(self):
        self.say("help tickets, support access, admin review, data export")
        S, J, A = self.S, self.J, self.A
        t = self.call(S, "post", "support/tickets/", {"category": "billing", "subject": "GST number on the invoice",
                      "body": "How do I add our GSTIN so it shows on the next invoice?"}, label="ticket")  # fmt: skip
        if t:
            self.call(A, "post", f"admin/tickets/{t['public_id']}/", {"body": "Open Plan & billing > Billing details and add "
                      "the GSTIN; it is printed on invoices from then on.", "assign_to_me": True}, label="admin reply")  # fmt: skip
            self.call(
                S,
                "post",
                f"support/tickets/{t['public_id']}/",
                {"body": "Done, thank you."},
                label="ticket reply",
            )
        self.call(J, "post", "support/tickets/", {"category": "technical", "subject": "Dictation stops after a minute",
                  "body": "In Chrome the dictation stops after about a minute. Is that expected?"}, label="ticket 2")  # fmt: skip
        g = self.call(S, "post", "chamber/support-access/", {"hours": 48, "reason": "Hearing dates look wrong on the calendar",
                      **({"ticket": t["public_id"]} if t else {})}, label="support grant")  # fmt: skip
        if g:
            self.call(A, "get", f"admin/support/{g['public_id']}/cases/", label="admin looks (logged)")
        from apps.drafting.models import Template

        tpl = Template.objects.filter(chamber=None, category="affidavit", language="en").first()
        if tpl:
            self.call(
                A,
                "post",
                f"admin/templates/{tpl.public_id}/review/",
                {"review": "reviewed"},
                label="template review",
            )
        self.call(A, "put", "admin/email-templates/password_reset/en/", {"subject": "Reset your Advocate Assistant password",
                  "body": "Dear {name},\n\nOpen this link to choose a new password:\n{link}\n\n"
                  "If you did not ask for this, ignore this email."}, label="email text")  # fmt: skip
        self.export = self.call(J, "post", "privacy/exports/", {"scope": "personal"}, label="data export")

    # ----------------------------------------------------------------------------- background jobs

    def wait_for_background_jobs(self):
        """PDF tools and exports run in threads in the demo; wait so they finish before the command exits."""
        import threading

        self.say("waiting for background jobs (OCR, merge, export)")
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            others = [t for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon]
            if not others:
                break
            time.sleep(2)
        if getattr(self, "export", None):
            from apps.privacy.models import DataExport

            for _ in range(60):
                status = DataExport.objects.get(public_id=self.export["public_id"]).status
                if status in ("done", "failed"):
                    break
                time.sleep(2)
            if status != "done":
                self.problems.append(f"data export status: {status}")
        if getattr(self, "ocr_job", None):
            job = self.call(self.S, "get", f"tools/jobs/{self.ocr_job['public_id']}/") or {}
            if job.get("status") == "done":
                self.call(
                    self.S,
                    "post",
                    f"tools/jobs/{self.ocr_job['public_id']}/save/",
                    {"target": "version"},
                    label="save OCR",
                )
            else:
                self.problems.append(f"OCR job status: {job.get('status')}")
