# Compliance checklist — DPDP and CERT-In (pilot)

**This is an engineering checklist, not legal advice.** It records what the software does today and
what a person still has to do. Every item marked **⚖ needs lawyer review** must be checked by a
qualified Indian lawyer before real client data is stored. This file deliberately gives **no section
numbers or commencement dates**. The lawyer should add the exact provisions and the dates that
apply on the day of launch.

Laws and directions in scope:

* **Digital Personal Data Protection Act, 2023** ("DPDP Act") and the **DPDP Rules** made under it.
  The Rules phase in obligations over time. ⚖ needs lawyer review: which obligations are in force at
  launch, and which apply later.
* **CERT-In directions of April 2022** under the Information Technology Act, 2000 (incident reporting,
  log retention, clock sync). ⚖ needs lawyer review: current version and any later FAQs or amendments.
* **Advocates Act / Bar Council of India rules** (advertising and solicitation, client confidentiality),
  relevant to the advocate directory and public profiles. ⚖ needs lawyer review.
* **GST law** on keeping invoices and accounts. Needs accountant review.

Who is who (⚖ needs lawyer review for each):

* **For an advocate's account data, the platform is a Data Fiduciary.**
* **For the client data an advocate stores (cases, documents, client contacts)**, the chamber decides
  why and how that data is used. The platform most likely acts as a **Data Processor** for the chamber,
  which is the Data Fiduciary. The Terms of Service and a data-processing agreement must say this.
* **For people who book through the public directory**, the platform collects data directly. It is a
  Data Fiduciary for the booking request.

Status key: ✅ built and tested · 🟡 partly built · ⬜ not built / a person must do it.

## 1. DPDP — what the software does

| # | Duty | Status | How it is met / what remains |
|---|---|---|---|
| 1.1 | **Notice** before collecting personal data, in clear language, in English and Marathi | 🟡 | `/privacy` page and sign-up text exist in en/mr. ⚖ needs lawyer review: the final notice wording, the list of purposes, and how to complain to the Data Protection Board. |
| 1.2 | **Consent** that is free, specific and can be withdrawn as easily as it was given | 🟡 | Sign-up asks the user to accept the terms and privacy notice. Directory listing and booking are opt-in. Account deletion acts as withdrawal. ⚖ needs lawyer review: whether separate consent per purpose is needed (e.g. AI features, directory). Consent Manager integration is **not** built. |
| 1.3 | **Right to access**: a summary of one's data and who it was shared with | ✅ | Account → *Your data* → *Export my data*: a ZIP of JSON with account and profile, memberships, notifications, appointments, chat messages, forum activity, AI research, and the files the person uploaded (D-135). The README in the ZIP lists the processors the data may pass through. |
| 1.4 | **Right to correction and erasure** | ✅ | Profile fields can be edited. *Delete my account*: the account is locked at once and erased after 30 days; the owner can cancel during that time. An owner must export the chamber first (D-136). Erasure anonymises the person ("Former member"), deletes the chamber's records and files, and keeps invoices (GST) and minimal audit logs (180 days, D-137). |
| 1.5 | **Grievance redressal**: a named contact who answers within a set time | 🟡 | Support tickets exist (Phase 7/10). ⬜ The owner must name a grievance officer and publish their contact details on `/privacy`. ⚖ needs lawyer review: the response time required by the Rules. |
| 1.6 | **Reasonable security safeguards** | ✅ | HTTPS only (HSTS), secure cookies, CSRF, per-chamber permission checks on every API, signed short-lived file links, login lockout, optional 2FA (required for admins), sensitive fields encrypted (Fernet), passwords, tokens and case text never logged, encrypted backups (AES-256-GCM). Regression tests: `tests/test_security_regression.py`. |
| 1.7 | **Breach notification** to the Data Protection Board **and** to each affected person | 🟡 | Procedure in section 4. ⬜ Ready-to-send message templates are not built; the platform can email all members of affected chambers. ⚖ needs lawyer review: timelines and contents under the Rules. |
| 1.8 | **Storage limitation**: erase data once its purpose is over | ✅ | Daily job at 02:15: erases accounts after the 30-day grace period, removes data exports after 7 days, deletes audit events of erased accounts after 180 days, and deletes invoices of erased chambers after 8 years (D-137). ⚖ needs lawyer review: inactivity-based erasure (accounts that stop being used) is **not** built. |
| 1.9 | **Children's data**: verifiable consent of a parent | ⬜ | Accounts are for advocates and their staff (adults). A booking may concern a minor; ⚖ needs lawyer review: whether a booking form needs an age check or parental consent text. |
| 1.10 | **Processors under contract** | ⬜ | Processors are listed in the export README: hosting (VM), email (SMTP provider), payments (Razorpay), optional AI (local Ollama by default, so nothing leaves the server). ⬜ Sign data-processing agreements with each provider. |
| 1.11 | **Cross-border transfer** | 🟡 | Deployment guide puts the VM, backups and object storage in Indian regions. ⚖ needs lawyer review: any country restrictions notified by the government; email/payment providers' storage locations. |
| 1.12 | **Significant Data Fiduciary** duties (DPIA, audits, DPO) | ⬜ | Applies only if the government notifies the platform as one. ⚖ needs lawyer review. |
| 1.13 | **Nominee**: a user can name someone to act for them on death or incapacity | ⬜ | Not built. ⚖ needs lawyer review: whether required at launch. |

## 2. Advocate-specific

| # | Item | Status | Notes |
|---|---|---|---|
| 2.1 | Client confidentiality (privileged material) | ✅ | Chamber isolation tested route by route. Juniors see only cases given to them. Platform admins have no chamber and cannot open documents, notes, client contacts or fees. With time-limited support access granted by the owner, they see only the case list and case details, read-only, and every look is logged for the owner (D-134). |
| 2.2 | Directory and public profile comply with Bar Council rules on advertising | 🟡 | The profile shows only factual information; no ratings or "best lawyer" wording; listing is opt-in. ⚖ needs lawyer review of the full listing and booking flow. |
| 2.3 | AI output is a draft for the advocate, not advice | ✅ | AI answers cite sources or say "no source". Uploaded documents are treated as data, not instructions. ⚖ needs lawyer review: disclaimer wording. |
| 2.4 | Research library: no commercial headnotes; sources are public | ✅ | Recorded in DECISIONS. ⚖ needs lawyer review: copyright status of each imported source. |

## 3. CERT-In directions

| # | Requirement | Status | How it is met / what remains |
|---|---|---|---|
| 3.1 | **Report cyber incidents to CERT-In within 6 hours** of noticing them | ⬜ | Procedure in section 4. ⬜ The owner must register the point of contact and keep CERT-In's current reporting address and form at hand. |
| 3.2 | **Name a Point of Contact** and share it with CERT-In | ⬜ | Owner to do. |
| 3.3 | **Keep logs for 180 days, in India** | ✅ | `prod.py` rotates application logs daily and keeps 190 files. Caddy keeps access logs for 190 days. Both are in named volumes on the Indian VM. ⬜ Copy logs off the VM weekly (DEPLOYMENT.md section 4). |
| 3.4 | **Sync clocks with NIC or NPL time servers** | 🟡 | DEPLOYMENT.md step 1 sets chrony. ⚖ needs lawyer review / ⬜ owner: confirm the current NIC/NPL server names (they are not invented here; confirm them from the official source before relying on them). |
| 3.5 | Provide information to CERT-In when it asks | ⬜ | Logs and the audit trail (Admin console → Audit) can be exported. Owner to answer. |
| 3.6 | VPN/cloud/data-centre subscriber records (applies to those providers) | n/a | ⚖ needs lawyer review: confirm the platform is not such a provider. |

## 4. Incident response (draft)

1. **Notice**: alerts, a user report, unusual logs. Write down the time.
2. **Contain**: put the site into maintenance (stop `web`), change secrets (`DJANGO_SECRET_KEY`, which ends
   every session; database password; Razorpay keys; SMTP), revoke deploy keys.
3. **Report within 6 hours of noticing**: CERT-In (point of contact sends the form). ⚖ needs lawyer
   review: DPDP notice to the Data Protection Board and to affected people. Timelines and content are
   set by the Rules.
4. **Investigate**: keep copies of logs (`applogs`, `caddylogs` volumes), the audit trail and a fresh
   backup. Don't delete anything.
5. **Recover**: restore from the last good backup (DEPLOYMENT.md section 4) if data was changed.
6. **Tell users**: email each affected chamber: what happened, what data, what they should do,
   whom to contact.
7. **Review**: write what happened and what changes; record it in docs/DECISIONS.md.

## 5. Before go-live — owner's list

* ⚖ Lawyer: Terms of Service, privacy notice (en + mr), data-processing agreement with chambers,
  Bar Council review of the directory, the open items above.
* Name a grievance officer and a CERT-In point of contact; publish contacts on `/privacy`.
* Accountant: GSTIN, SAC code, invoice series, the retention period for invoices (8 years is set; D-137),
  refund rule.
* Sign DPAs with the VM, email and payment providers; choose Indian regions.
* Do a restore drill (DEPLOYMENT.md) and keep the backup key off the server.
* Turn on 2FA for every platform admin.
* Switch Razorpay to live keys only after the above.
