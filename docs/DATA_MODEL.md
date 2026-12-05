# Data Model — Advocate Assistant

Target data model for **all of Part B**. **Built so far (Phase 1):** `accounts_user`, `accounts_advocateprofile`, `accounts_verificationrequest`, `accounts_recoverycode`, `core_practicearea`, `core_court`, `chambers_chamber`, `chambers_membership`, `chambers_invite`, `audit_auditevent`; **Phase 2:** `clients_client`, `clients_payment`, `clients_expense`, `cases_casetype`, `cases_stage`, `cases_tag`, `cases_case`, `cases_caseclient`, `cases_casenote`, `cases_timelineevent`, `cases_savedfilter`, `hearings_hearing`, `hearings_hearingversion`, `reminders_remindersettings`, `reminders_messagetemplate`, `reminders_clientmessagelog`, `notifications_notification`, `notifications_notificationpreference`, `notifications_deliverylog`. Every other table is created by the phase shown. Names are Django `app.Model` (table `app_model`). Field lists show the important columns, not every index.

Conventions used by every table unless noted:

- `id` BigAutoField; public-facing objects also get `public_id` (UUID) used in URLs, so internal sequence numbers are never exposed.
- `created_at`, `updated_at` (TimeStampedModel); `created_by` where a person creates it.
- **`chamber_id` on every chamber-owned row** (tenancy key, indexed, part of most unique constraints). Child rows also carry `chamber_id` (denormalised) so scoping never needs a multi-hop join and a FK to another chamber's row can be rejected by a check.
- Soft delete (`deleted_at`) for user-facing records; hard delete only via data-deletion flow (Phase 11).
- Money as `DecimalField(12, 2)` in INR. Dates of legal events are `DateField`; moments are timezone-aware `DateTimeField` (stored UTC, shown Asia/Kolkata).
- Text that may be Marathi/Hindi is plain Unicode `TextField`; search uses Postgres `simple` config + trigram (no stemming assumptions for Devanagari).

## 1. Accounts, chambers, audit (Phase 1)

```mermaid
erDiagram
    USER ||--o| ADVOCATE_PROFILE : has
    USER ||--o| CLIENT_PROFILE : has
    USER ||--o{ CHAMBER_MEMBERSHIP : "belongs via"
    CHAMBER ||--o{ CHAMBER_MEMBERSHIP : has
    CHAMBER ||--|| USER : "owned by (senior)"
    CHAMBER ||--o{ CHAMBER_INVITE : sends
    ADVOCATE_PROFILE ||--o{ VERIFICATION_REQUEST : submits
    ADVOCATE_PROFILE }o--o{ PRACTICE_AREA : practises
    ADVOCATE_PROFILE }o--o{ COURT : "appears in"
    USER ||--o{ AUDIT_EVENT : "actor of"
```

| Table | Key fields | Notes |
|---|---|---|
| accounts.User | public_id, email (unique, login name), password, full_name, `account_type` (client/advocate/junior/staff/admin/moderator), preferred_language (en/mr/hi), email_verified_at, totp_secret_encrypted, totp_enabled, session_epoch, is_active | Role inside a chamber comes from Membership, not account_type. |
| accounts.RecoveryCode | user, code_hash, used_at | 2FA recovery codes, hashed, single use. |
| accounts.AdvocateProfile | user (1:1), full_name, photo (file), enrolment_number, **enrolment_date**, state_bar_council, bar_association, qualifications, practice_areas (M2M), courts (M2M), languages, office address + city/district/state + lat/lng, contact phone/email, consultation_modes (online/in-person), consultation_fee (info only), `verification_status` (unverified/pending/verified/rejected), verified_at, verified_by | **No experience column**: years of experience = derived from `enrolment_date`. **No rating/review/badge columns at all** (A6.3). |
| accounts.ClientProfile | user (1:1), name, phone, city, language | Client door (Phase 6). |
| accounts.VerificationRequest | public_id, profile, certificate_key (private file), certificate_mime/size, enrolment_number + enrolment_date (snapshot), status (pending/verified/rejected/withdrawn), reviewed_by, reviewed_at, reason | Admin decides in Django admin until Phase 10. |
| core.PracticeArea / core.Court | code, name_en, name_mr; Court adds level (supreme/high/district/other), state, district | Seeded reference data (D-027). Spoken languages are codes on the profile. |
| chambers.Chamber | name, owner (User), address, letterhead (file), settings JSON | One owner (senior advocate). |
| chambers.Membership | chamber, user, role (owner/junior/staff), status (active/suspended/removed), `permissions` (JSON of explicit flags, e.g. `cases.view_all`, `fees.record`), invited_by | **One current (non-removed) membership per user**; one owner per chamber (DB constraints, D-021). Server reads role only from here. |
| chambers.Invite | chamber, email, full_name, role, permissions, token_hash (sha256), expires_at (7 days), status, invited_by, accepted_by/at | Token only in the email; one pending invite per (chamber, email). |
| audit.AuditEvent | chamber (nullable), actor, action (e.g. `case.update`), object_type, object_id, ip, user_agent, metadata JSON (no confidential text), created_at | Append-only; DB permissions/trigger to forbid UPDATE/DELETE in production. |

## 2. Clients, cases, hearings, reminders, notifications (Phase 2)

> As built: fee agreed is a field on `Case` (billed to `Case.billing_client`); `Payment` / `Expense` hold a client and optional case and are voided rather than edited (D-046); opposite party/advocate are text fields on `Case`; assigned juniors are `Case.assigned_members` (M2M to Membership); reminders use `ReminderSettings` per chamber and deduplicate through `Notification.dedupe_key` (D-049).

```mermaid
erDiagram
    CHAMBER ||--o{ CLIENT : has
    CHAMBER ||--o{ CASE : has
    CASE }o--o{ CLIENT : "for (CaseClient)"
    CASE ||--o{ CASE_PARTY : "opposite parties"
    CASE }o--o{ TAG : tagged
    CASE }o--|| CASE_TYPE : "is a"
    CASE_TYPE ||--o{ STAGE : "ordered stages"
    CASE }o--o| STAGE : "current stage"
    CASE ||--o{ CASE_ASSIGNMENT : "assigned juniors"
    CASE ||--o{ HEARING : diary
    HEARING ||--o{ HEARING_VERSION : "versions (never overwritten)"
    CASE ||--o{ CASE_NOTE : notes
    CASE ||--o{ TIMELINE_EVENT : timeline
    CLIENT ||--o{ FEE_AGREEMENT : agreed
    CLIENT ||--o{ PAYMENT : "received (records only)"
    CLIENT ||--o{ EXPENSE : expenses
    CASE ||--o{ REMINDER : reminders
    REMINDER ||--o{ CLIENT_MESSAGE_LOG : "sent messages"
    USER ||--o{ NOTIFICATION : receives
```

| Table | Key fields | Notes |
|---|---|---|
| clients.Client | chamber, name, phone, whatsapp, email, address, preferred_language, linked user (nullable, if client has a platform account), notes | |
| cases.CaseType | chamber (null = system default), name_en/mr, category (civil/criminal/family/property/consumer/labour/other) | Configurable per chamber. |
| cases.Stage | case_type, order, name_en/mr, is_terminal | e.g. civil: Filing→…→Decree/Execution. |
| cases.Tag | chamber, name, colour | Custom tags. |
| cases.Case | chamber, internal_ref (unique per chamber), court_case_number, cnr (optional), title, court (FK ref.Court), case_type, tags (M2M), **source** (`platform`/`own_client`), filing_date, current_stage, **status** (active/pending/disposed/archived), **outcome** (allowed/dismissed/settled/withdrawn/other, nullable), priority, next_hearing_date (denormalised from latest hearing), fee_agreed, opposite_advocate, notes, **date_of_offence** (criminal; selects IPC vs BNS mapping), `data_origin` (`entered_by_advocate` / `imported`) | Unique (chamber, internal_ref). |
| cases.CaseClient | case, client, role (petitioner/respondent/accused/complainant/…) | |
| cases.CaseParty | case, name, side, advocate_name | Opposite parties. |
| cases.CaseAssignment | case, membership, assigned_by, assigned_at | Juniors see only assigned cases unless permitted. |
| cases.SavedFilter | chamber, user, name, query JSON | |
| hearings.Hearing | chamber, case, hearing_date, stage, purpose, what_happened, order_outcome, next_date, next_purpose, order_copy (FK documents.Document), `current_version` | Logical hearing row. |
| hearings.HearingVersion | hearing, version_no, snapshot JSON, changed_by, change_reason, created_at | Every edit = new version; old ones read-only → "never silently overwritten". |
| cases.CaseNote | chamber, case, hearing (nullable), body, author, visibility | |
| cases.TimelineEvent | chamber, case, kind (hearing/stage_change/document/reminder_sent/payment/merge…), ref (generic), summary, occurred_at, actor | Read model for the case diary. |
| clients.FeeAgreement | chamber, client, case (nullable), amount, terms | |
| clients.Payment | chamber, client, case, date, amount, mode (cash/UPI/bank/cheque), reference, receipt_no (sequence per chamber), recorded_by | **Records only — no money flows through platform.** Receipt PDF generated from this. |
| clients.Expense | chamber, client, case, date, amount, description | Outstanding = agreed + expenses − payments (computed, not stored). |
| reminders.ReminderRule | chamber, kind (hearing/task/appointment), offsets (e.g. [7d, 1d, morning]) | |
| reminders.Reminder | chamber, target (generic FK), fire_at, channel, status, **dedupe_key (unique)** | Unique key prevents duplicates on job retry. |
| reminders.MessageTemplate | chamber (null = system), kind, language, body with placeholders | Marathi + English. |
| reminders.ClientMessageLog | chamber, case, client, channel (whatsapp_link/sms_link/api/email), language, rendered_text, sent_by, sent_at | Also writes a TimelineEvent. |
| notifications.Notification | user, chamber, kind, payload JSON, read_at, dedupe_key (unique) | In-app. |
| notifications.NotificationPreference | user, kind, channels, reminder offsets | |
| notifications.DeliveryLog | notification, channel, status, provider_id, attempted_at, error | |
| notifications.PushSubscription | user, endpoint, keys | PWA push. |

**Dashboard metrics** are computed queries over these tables (definitions documented in Phase 2), never stored counters.

## 3. Tasks, versioned records & review (Phase 3)

```mermaid
erDiagram
    CHAMBER ||--o{ TASK : has
    TASK }o--o| CASE : "about"
    TASK ||--o{ TASK_COMMENT : comments
    TASK ||--o{ TASK_STATUS_CHANGE : history
    VERSIONED_RECORD ||--o{ COMMIT : history
    VERSIONED_RECORD ||--|| COMMIT : "main head"
    VERSIONED_RECORD ||--o{ WORKING_COPY : branches
    WORKING_COPY ||--o{ COMMIT : "commits"
    WORKING_COPY ||--o| REVIEW_REQUEST : "submitted as"
    REVIEW_REQUEST ||--o{ REVIEW_COMMENT : "paragraph comments"
    REVIEW_REQUEST ||--o{ REVIEW_DECISION : decisions
    CHAMBER ||--o{ APPROVAL_RULE : configures
```

| Table | Key fields | Notes |
|---|---|---|
| tasks.Task | chamber, case (nullable), title, description, assignee (membership), created_by, deadline, priority, **board_status** (todo/in_progress/submitted/changes_requested/approved/done), review_request (nullable) | |
| tasks.TaskComment / TaskStatusChange | task, author, body / from→to, at | |
| reviews.VersionedRecord | chamber, case, kind (draft/hearing_update/case_record/…), target (generic FK), **main_commit** (FK Commit) | The "repository" for one document/record. |
| reviews.Commit | record, working_copy (null = main), parent (FK Commit), author, message, content (JSON — ProseMirror doc or record snapshot), content_hash, created_at, **is_locked** | Immutable once created. |
| reviews.WorkingCopy | record, owner (membership), base_commit, head_commit, status (open/submitted/merged/closed) | "Branch". Conflict = `record.main_commit != base_commit` at merge time. |
| reviews.ReviewRequest | working_copy, author, note, status (open/changes_requested/approved_merged/rejected), merged_commit | **DB check + server rule: decider ≠ author.** |
| reviews.ReviewComment | review_request, commit, paragraph_anchor (stable node id), author, body, resolved | |
| reviews.ReviewDecision | review_request, decided_by, decision, reason, at | |
| reviews.ApprovalRule | chamber, action (draft.finalise / hearing.record_outcome / client.message / fee.record / document.upload / note.create), requires_approval (bool), exempt_memberships (M2M) | Defaults per WORKFLOW.md §5. |

> As built (Phase 3): `tasks.Task.status` is the board column; `requires_review` decides whether the assignee needs an approved review before Done. `reviews.ReviewRequest` has three kinds — `merge` (working copy → official version), `action` (gated action: stored `action`, `target`, `payload`, display `summary`, and `result` after approval) and `task`. `ReviewDecision` keeps a copy of the author (`review_author`) so the database can enforce "decider ≠ author". `Commit.content` is `{"blocks":[{"id","text"}]}` (D-053); `Commit` refuses update/delete; `Commit.approved_by` records who merged. `ApprovalRule` rows are created only when the owner changes a default (defaults in code, D-056). Membership permission catalogue gained `reviews.approve`.

## 4. Documents & drafting (Phase 4)

| Table | Key fields | Notes |
|---|---|---|
| documents.Folder | chamber, case (nullable), parent, name | |
| documents.Document | chamber, case, folder, title, tags, current_version, uploaded_by | |
| documents.DocumentVersion | document, version_no, storage_key (random), original_filename, mime_type (sniffed), size, sha256, ocr_text (tsvector-indexed), ocr_status, ocr_confidence | Original never modified. |
| documents.DownloadToken | document_version, user, expires_at, used_at | Short-lived signed link, audited. |
| drafting.Draft | chamber, case (nullable), title, language mix, court_preset, versioned_record (FK reviews.VersionedRecord), page_setup JSON | Content lives in reviews.Commit. |
| drafting.CourtPreset | chamber (null = system), court, paper_size, margins, font, line_spacing, cause_title/verification/signature blocks, **approval_status** (`unverified`/`approved_by_advocate`), approved_by | Shown as "Unverified" until approved. |
| drafting.Template | chamber (null = system library), category (vakalatnama/application/affidavit/notice/…), language, body (ProseMirror JSON with placeholders), **approval_status** ("Unverified template"), approved_by | |
| drafting.DownloadItem | chamber, owner, title, document_version | Personal downloads area. |
| drafting.Letterhead | chamber, image/html, default | |

> As built (Phase 4): folders are flat per case (`documents.CaseFolder`); documents are `documents.CaseDocument` (tags as a list + `tags_text` for search, `archived_at` instead of delete) with `documents.DocumentVersion` (storage_key, sniffed mime, size, sha256, sanitised original name, extracted `text_content`; OCR fields come in Phase 5). There is no DownloadToken table: links are signed tokens (D-070). The downloads area is `documents.DownloadItem` (owner user, own files and saved exports). `drafting.Draft` requires a case (D-075) and links one `reviews.VersionedRecord` of kind `draft`; `WorkingCopy` gained `autosave`/`autosaved_at`. `drafting.Letterhead` is per user (text lines, no image yet). Presets and templates have `chamber=null` for the built-in library and `approval_status` unverified/approved_by_advocate.

## 5. Utilities (Phase 5)

| Table | Key fields |
|---|---|
| utilities.ToolJob | chamber, user, tool (merge/split/rotate/compress/ocr/img2pdf/pdf2docx/docx2pdf/extract_text), inputs (FK DocumentVersion list), output (DocumentVersion), status, progress %, warnings (e.g. low OCR confidence, layout change), error, started/finished |
| utilities.UsageCounter | see subscriptions (OCR pages counted) |

Dictation stores **no audio** by default; only resulting text goes into a draft.

**As built (Phase 5):**
- `utilities.ToolJob`: owner (user), chamber, case (set when all inputs came from one case), tool, status (queued/running/done/failed), progress 0–100 (CHECK ≤ 100), params (JSON), warnings (JSON list of `{code, params}`), error_code/error_message, result_key/mime/name/size/pages (CHECK: done ⇒ result_key set), ocr_pages (for plan limits later), engine, started_at/finished_at. Private to the owner.
- `utilities.ToolJobInput`: job, position (unique per job), and **either** a private `storage_key` (an upload copied for the job) **or** `source_version` → `documents.DocumentVersion` (read in place, PROTECT) — enforced by a CHECK constraint; name, mime, size.
- Results are not DocumentVersions until the user saves them (new document, new version of the source document, or a DownloadItem). No usage counter yet (Phase 8).

## 6. Client door: directory, appointments, chat (Phase 6)

| Table | Key fields | Notes |
|---|---|---|
| directory.ProblemDescription | client, text, language, suggested_practice_areas, suggested_location, follow_up_answers JSON, shared_with (M2M advocates chosen by client) | Visible only to the client and advocates they chose. |
| directory.RotationSeed | date, seed | Stable daily random order; **no column links ordering to plan**. |
| appointments.AvailabilityRule | advocate (User), weekday, start, end, slot_minutes, modes | |
| appointments.AvailabilityException | advocate, date, kind (holiday/court_day_blocked), all_day/start/end | |
| appointments.SlotHold | advocate, start, end, client, expires_at | Short hold during booking. |
| appointments.Appointment | advocate, client, start, end, mode, note, status (requested/accepted/declined/proposed/cancelled/completed), proposed_start/end, jitsi_url, fee_display (info only) | **Exclusion constraint** (`btree_gist`, `tstzrange(start,end) &&`) on advocate for accepted/held → no double booking. |
| chat.Thread | kind (appointment/matter), appointment (nullable), case (nullable), chamber (nullable) | |
| chat.ThreadParticipant | thread, user, last_read_at | |
| chat.Message | thread, sender, body (tsvector), attachments (FK DocumentVersion), created_at, edited_at | |

**As built (Phase 6):**
- `accounts.AdvocateProfile` + `listed_in_directory`, `listed_at` (opt-in). No directory table; no RotationSeed table (the rotation is computed from the date).
- `directory.ProblemDescription`: client, text, language, suggested_practice_areas, district, answers, source. Shared through `appointments.Appointment.problem` only (no M2M).
- `appointments.AvailabilityRule` (CHECKs: weekday 0–6, end > start, slot 15–180), `AvailabilityException` (unique advocate+date). No separate SlotHold table: a hold is an Appointment with status `held` and `hold_expires_at`.
- `appointments.Appointment`: statuses held/requested/proposed/accepted/declined/cancelled/expired; `original_start`, `meeting_url`, `fee_display` (info only), `problem`. Constraints: unique (advocate, start) for active statuses, end > start, advocate ≠ client; Postgres exclusion on overlapping ranges.
- `chat.Thread` (one per appointment), `chat.Participant` (last_read_at), `chat.Message` (body or attachment, CHECK not both empty; never edited).

## 7. Research library (Phase 7)

```mermaid
erDiagram
    SOURCE ||--o{ JUDGMENT : provides
    SOURCE ||--o{ ACT : provides
    JUDGMENT ||--o{ JUDGMENT_PARAGRAPH : "numbered paragraphs"
    ACT ||--o{ SECTION : contains
    SECTION ||--o{ SECTION_VERSION : "text versions"
    SECTION }o--o{ SECTION : "CodeMapping (IPC↔BNS…)"
    JUDGMENT_PARAGRAPH ||--o| EMBEDDING : "vector"
    SECTION ||--o| EMBEDDING : "vector"
```

| Table | Key fields | Notes |
|---|---|---|
| library.Source | name, url, licence, attribution_text, retrieved_at | e.g. HC judgments open dataset (CC-BY-4.0), India Code. |
| library.IngestionJob | source, status, counts, errors, started/finished | |
| library.Judgment | source, court, bench/judges, case_name, citation(s), neutral citation, decision_date, **date_added**, url, licence, version | Original date and date added are separate (B6.3). |
| library.JudgmentParagraph | judgment, para_no, text, search_vector, embedding (vector(1024)) | Every AI citation points here. |
| library.Act | short_title, year, act_number, source, version | |
| library.Section | act, number, heading, text, valid_from, valid_to, search_vector, embedding | |
| library.CodeMapping | from_section, to_section, relation (equivalent/partial/split/merged/new/omitted), mapping_source, notes | **Many-to-many**; picked by `date_of_offence` vs 01-07-2024. |
| library.Bookmark / Highlight / LibraryNote / LibraryFolder | user (+ chamber), target, range, body | |
| library.TopicFollow / Digest | user, topic/court/act; digest period, items, sent_at | |
| library.Commentary | — | Slot only, "not available yet". |

Indexes: GIN on `search_vector`, trigram on names/citations, HNSW on `embedding` (pgvector).

**As built (Phase 7):**
- `library.Source` (code, name, URL, licence, attribution) and `library.IngestRun` (kind, params, status, added/updated/skipped/failed counts, message).
- Abstract provenance on `Judgment` and `Act`: source, source_key (unique per source), source_url, licence, retrieved_at, version, content_hash, ingest_run, added_at.
- `library.Judgment`: court level/name/bench (+ optional FK to `core.Court`), case name/number, CNR, neutral + reported citation, judges (JSON), decision_date, disposal, language, text_status, page_count, search_text. Indexes on (court_level, decision_date), (court_name, decision_date), neutral_citation, added_at.
- `library.JudgmentParagraph` (judgment, number unique per judgment, printed label, page, text, embedding bytes). Postgres: GIN full-text index + `vec vector(384)` HNSW index (migration 0002).
- `library.Act` (code, short title, act number, year, status in force/repealed + note, text_as_on) and `library.Section` (act, number unique per act, order, heading, chapter, text, embedding; same Postgres indexes).
- `library.SectionMapping` (old_section, new_section — either may be empty for new/dropped; relation; note; source_name required; source_url). CHECK at least one side; unique pair.
- Private: `library.Folder` (owner, unique name), `library.Bookmark` (owner, folder, judgment [+ paragraph] **or** section — CHECK, note), `library.TopicFollow` (owner, query, court level, weekly/monthly, email, last_sent_at).

**Added in Phase 7b:**
- Provenance also has `origin_note`, `country` (ISO, default IN), `state`; `Judgment.court_code`; `Act.level` (central/state/other) and `Act.language`.
- `library.Document` (+ `DocumentParagraph`): uploaded official material — title, doc_type, authority, reference, issued_date, language, original file key; unique (source, source_key). `Bookmark.document` (CHECK: exactly one target).
- `library.Feed`: name (unique), kind (sc_judgments / hc_judgments / act), config JSON, schedule (manual/daily/weekly), mode (new_only/full_check), per_run_limit, enabled, state JSON (archive parts done per year), last_synced_at. `IngestRun.feed`, `IngestRun.trigger`, kind `upload`.
- `library.LibrarySettings` (one row): auto_sync, daily_hour (0–23), weekly_weekday (0–6), with CHECKs.
- `ai_assistant.AISettings` (one row): embeddings engine (hashing/ollama/openai), Ollama URL/models, embedding dims, chat provider (none/ollama/sarvam/openai/anthropic/bedrock), per-provider model names, OpenAI-compatible address, Bedrock region, chat context size and temperature (migration 0003, D-118). No secrets: keys are environment-only.
- PostgreSQL: GIN + vector column/HNSW also on `library_documentparagraph` (migration 0004).

## 8. AI assistant (Phase 8)

| Table | Key fields | Notes |
|---|---|---|
| ai_assistant.ResearchSession | public_id, chamber, user, case (nullable), case_documents (public_ids), title, facts, court, state, incident_date, language (CHECK en/mr/hi), saved_to_case_at, saved_by | Private to `user`; readable by case viewers once saved to the case. |
| ai_assistant.ResearchMessage | public_id, session, question, status (pending/running/done/failed), mode (ai/sources), model, answer JSON (sources by database key + text hash, notes, stats), error, prompt_tokens, output_tokens, seconds | |
| ai_assistant.AnswerClaim | message, part, position, text, label (`verified_source`/`ai_summary`/`no_source_found`/`removed`), one of section / judgment_paragraph / document_paragraph / case_document_version (+case_chunk), source_hash | CHECK: at most one source. Re-checked against the database before display; `removed` is never shown. |
| ai_assistant.EvalCase | code, question, language, kind (normal/no_source/injection), expected JSON, case_text, incident_date | Loaded from `eval/questions.json`. |
| ai_assistant.EvalRun | public_id, status, mode, model, embedding_model, metrics JSON, results JSON | |

Chamber permission `ai.use` added to the catalogue (JSON flags; no migration).

## 9. Forum (Phase 9)

| Table | Key fields | Notes |
|---|---|---|
| forum.ForumSettings | read_access (advocates/verified), own_pin_hours (48), own_pin_limit (1), site_pin_max_days (30) | Single row; admin-editable. |
| forum.Topic | slug, name_en/mr, order, active | 12 seeded (migration 0002). |
| forum.HeadlineFeed | name, url (https, public address), enabled, last_fetched_at, last_error | RSS/Atom; refreshed every 3 h. |
| forum.Headline | title, source_name, source_url (unique), summary (own words), published_at, feed, added_by, hidden | Never stores article body. |
| forum.Discussion | public_id, author, topic, title, body, court, tags, headline/judgment link, status (visible/removed/deleted), removed_reason, pin_scope (own/site), pinned_until, pinned_by, edited_at, last_activity_at | Own-pin limit checked server-side. |
| forum.DiscussionEdit / CommentEdit | editor, previous_title/previous_body, created_at | Edit history. |
| forum.Attachment | discussion, uploaded_by, storage_key (private storage), name, mime, size | ≤ 3 per discussion, 10 MB. |
| forum.Comment | discussion, parent, depth (≤ 4), author, body, status | Threaded. |
| forum.Stance | discussion, author, position (agree/disagree), **reason (≥ 20 chars)**, status | Unique (discussion, author). |
| forum.Poll / PollOption / PollVote | question, closes_at; text, order; option, voter | Unique (poll, voter). |
| forum.Follow | user, kind (topic/advocate/discussion), target | Conditional unique per kind. |
| forum.Bookmark | user, discussion | Private. |
| forum.Report | reporter, target_type + discussion/comment/stance, category, details, state (open/actioned/dismissed), handled_by/at | One per reporter per target. |
| forum.ModerationAction | moderator, action (remove/restore/warn/dismiss/pin/unpin), target, target_user, reason | Reason required; author told. |
| forum.Appeal | action (one-to-one), appellant, text, state (pending/upheld/reversed), decided_by, decision_reason, decided_at | Within 30 days; a different moderator decides. |

## 10. Subscriptions (Phase 10)

| Table | Key fields | Notes |
|---|---|---|
| subscriptions.Plan | code (free/solo/pro/chamber/ai_addon), kind (base/addon), name_en/mr, description_en/mr, price_monthly, price_yearly, gst_rate, **limits JSON** (active_cases, juniors, storage_mb, ai_queries_month, ocr_pages_month; null = no limit), is_active, sort_order, provider_plan_monthly/yearly | Stored in DB (seeded by migration 0002 with sample prices), edited in the admin console. |
| subscriptions.BillingProfile | chamber (one-to-one), legal_name, gstin (validated), address, state, email | Buyer details for invoices; owner only. |
| subscriptions.BillingSettings | legal_name, gstin, address, state, sac_code, invoice_prefix | Single row: the platform as supplier. No secrets. |
| subscriptions.Subscription | public_id, chamber, plan, kind, period (monthly/yearly), status (created/authenticated/active/past_due/halted/cancelled/expired/abandoned), provider, provider_subscription_id (**unique**), replaces, starts_at, current_period_start/end, cancel_at_period_end, activated_at, ended_at, last_event_at, created_by | Activated **only** by a verified webhook. One live subscription per chamber and kind (constraint). |
| subscriptions.PaymentEvent | provider, event_id (**unique** → idempotency), event_type, signature_valid, payload (slim: ids, status, amounts only), subscription, result (applied/duplicate/late/ignored/rejected/error), message, occurred_at, received_at, processed_at | Forged events are not stored. |
| subscriptions.InvoiceSequence | financial_year (unique, e.g. 2026-27), last_number | Row-locked when numbering. |
| subscriptions.Invoice | public_id, number (unique, PREFIX/FY/000001), subscription, chamber, provider_payment_id (**unique**: one invoice per charge), plan_name, period, period_start/end, taxable_amount, gst_rate, cgst, sgst, igst, total, buyer JSON, supplier JSON, test_mode, issued_at | PDF made on demand from the row. |
| subscriptions.UsageCounter | chamber, metric, period (YYYY-MM), count | Unique (chamber, metric, period); monthly AI and OCR counts. Other limits are counted live from the records. |

**There is deliberately no relation from Plan/Subscription to anything in `directory`.** A test asserts directory ordering is independent of plan.

## 11. Admin console and feedback (Phase 10)

| Table | Key fields | Notes |
|---|---|---|
| adminconsole.SupportTicket | public_id, user, chamber, category, subject, status (open/waiting/closed), assignee, last_activity_at | |
| adminconsole.TicketMessage | ticket, author, from_support, body | |
| adminconsole.SupportAccessGrant | public_id, chamber, granted_by (owner), ticket, scope (cases), reason, expires_at (≤ 72 h), revoked_at, revoked_by, first_used_at, uses | Every use audited in the chamber's log. |
| notifications.EmailTemplate | key, language, subject, body, updated_by | Unique (key, language); overrides of built-in system emails. |
| drafting.Template (new fields) | platform_review (not_reviewed/reviewed/needs_changes), platform_review_note, platform_reviewed_by, platform_reviewed_at | Built-in templates only. |
| ai_assistant.FeedbackSharing | chamber (one-to-one), enabled, agreed_at, agreed_by, stopped_at | Owner's one-time agreement (D-120 2b). |
| ai_assistant.AnswerFeedback | public_id, message, chamber, user, kind (useful_source/wrong_source/wrong_statement/missing_law), part, position, sources (library ids), missing_act, missing_section, note (never shared), **shared** (copied from FeedbackSharing at the time), language, mode, model_name, review (new/eval_case/glossary/library_gap/retrieval/no_action), review_note, reviewed_by/at, eval_case | One mark per user per statement. Admins see shared rows only, without note or text. |

## 12. Privacy: exports, deletion, retention (Phase 11)

| Table | Key fields | Notes |
|---|---|---|
| privacy.DataExport | public_id, user, chamber, scope (personal/chamber), status (pending/running/done/failed), storage_key, size, file_count, error, created_at, finished_at, downloaded_at, expires_at (7 days) | ZIP in private storage; file deleted when expired (D-135). |
| privacy.DeletionRequest | public_id, user, chamber (SET_NULL), status (pending/cancelled/done), requested_at, due_at (30 days), cancelled_at, completed_at, was_listed | One pending request per user (unique constraint). Kept after erasure as the record that erasure happened (D-136). |
| accounts.User (new fields) | deletion_due_at, erased_at | Set while waiting / after anonymising ("Former member"). |
| chambers.Chamber (new fields) | closing_due_at, erased_at | Closing chamber refuses all member access; erased chamber stays as "Closed chamber" so invoices keep their buyer (D-136, D-137). |

## 13. Relationship summary

```mermaid
flowchart TB
    U[User] --> M[ChamberMembership] --> CH[Chamber]
    CH --> CL[Client] & CA[Case] & T[Task] & D[Document] & DR[Draft] & SUB[Subscription]
    CA --> H[Hearing] & N[Note] & TL[TimelineEvent] & R[Reminder]
    CL --> P[Payment / Expense / FeeAgreement]
    DR --> VR[VersionedRecord] --> C[Commit] & WC[WorkingCopy] --> RR[ReviewRequest]
    U --> AP[AdvocateProfile] --> DIR[(Directory read model)]
    U --> AppT[Appointment] --> TH[Chat Thread]
    LIB[(Library: Judgment, Section, CodeMapping)] --> AI[AI ResearchSession]
    CA -.-> AI
```
