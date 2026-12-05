export type AccountType = "client" | "advocate" | "junior" | "staff" | "admin" | "moderator";
export type Language = "en" | "mr" | "hi";
export type Role = "owner" | "junior" | "staff";
export type MemberStatus = "active" | "suspended" | "removed";
export type Permissions = Record<string, boolean>;

export interface MembershipSummary {
  public_id: string;
  role: Role;
  status: MemberStatus;
  permissions: Permissions;
  chamber: { public_id: string; name: string; closing_due_at?: string | null };
}

export interface Me {
  public_id: string;
  email: string;
  full_name: string;
  account_type: AccountType;
  preferred_language: Language;
  email_verified: boolean;
  totp_enabled: boolean;
  membership: MembershipSummary | null;
  has_advocate_profile: boolean;
  can_have_advocate_profile: boolean;
  deletion_due_at?: string | null;
}

export interface Chamber {
  public_id: string;
  name: string;
  owner_name: string;
  address: string;
  city: string;
  phone: string;
  email: string;
  created_at: string;
}

export interface Member {
  public_id: string;
  full_name: string;
  email: string;
  role: Role;
  status: MemberStatus;
  permissions: Permissions;
  created_at: string;
}

export interface Invite {
  public_id: string;
  email: string;
  full_name: string;
  role: Exclude<Role, "owner">;
  permissions: Permissions;
  status: string;
  expires_at: string;
  is_expired: boolean;
  invited_by_name: string;
  created_at: string;
}

export interface PermissionInfo {
  code: string;
  description: string;
  junior_default: boolean;
  staff_default: boolean;
}

export interface AuditEvent {
  id: number;
  created_at: string;
  action: string;
  actor_name: string | null;
  object_type: string;
  object_id: string;
  metadata: Record<string, unknown>;
}

export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export type VerificationStatus = "unverified" | "pending" | "verified" | "rejected";

export interface AdvocateProfile {
  full_name: string;
  enrolment_number: string;
  enrolment_date: string | null;
  years_of_experience: number | null;
  state_bar_council: string;
  bar_association: string;
  qualifications: string;
  practice_areas: string[];
  courts: string[];
  other_courts: string;
  languages: string[];
  office_address: string;
  city: string;
  district: string;
  state: string;
  pincode: string;
  contact_phone: string;
  contact_email: string;
  consultation_modes: string[];
  consultation_fee: string | null;
  verification_status: VerificationStatus;
  verified_at: string | null;
  listed_in_directory: boolean;
  listed_at: string | null;
  updated_at: string;
}

export interface VerificationRequest {
  public_id: string;
  status: "pending" | "verified" | "rejected" | "withdrawn";
  enrolment_number: string;
  enrolment_date: string;
  certificate_mime: string;
  certificate_size: number;
  reason: string;
  created_at: string;
  reviewed_at: string | null;
}

export interface PracticeArea {
  code: string;
  name_en: string;
  name_mr: string;
}

export interface Court {
  code: string;
  name_en: string;
  name_mr: string;
  level: "supreme" | "high" | "district" | "other";
  state: string;
  district: string;
}

// --- Phase 2 ------------------------------------------------------------------------
export type CaseStatus = "active" | "pending" | "disposed";
export type CaseOutcome = "allowed" | "dismissed" | "settled" | "withdrawn" | "other";
export type Priority = "low" | "normal" | "high" | "urgent";
export type CaseSource = "platform" | "own_client";

export interface Stage { id: number; order: number; name_en: string; name_mr: string }

export interface CaseType {
  id: number;
  code: string;
  name_en: string;
  name_mr: string;
  category: string;
  is_active: boolean;
  is_system: boolean;
  stages: Stage[];
}

export interface CaseListItem {
  public_id: string;
  internal_ref: string;
  title: string;
  court_case_number: string;
  court_other: string;
  court_name_en: string;
  court_name_mr: string;
  case_type_name_en: string;
  case_type_name_mr: string;
  stage_name_en: string;
  stage_name_mr: string;
  status: CaseStatus;
  outcome: CaseOutcome | "";
  priority: Priority;
  source: CaseSource;
  next_hearing_date: string | null;
  tags: string[];
  client_names: string[];
  assigned_names: string[];
  created_at: string;
}

export interface Balance { fee_agreed: string; expenses: string; received: string; outstanding: string }

export interface CaseDetail {
  public_id: string;
  internal_ref: string;
  title: string;
  court_case_number: string;
  cnr: string;
  court: string | null;
  court_other: string;
  case_type: number;
  stage: number | null;
  tags: string[];
  source: CaseSource;
  clients: { client: string; name: string; role: string }[];
  billing_client: string | null;
  opposite_party: string;
  opposite_advocate: string;
  filing_date: string | null;
  date_of_offence: string | null;
  status: CaseStatus;
  outcome: CaseOutcome | "";
  disposal_date: string | null;
  priority: Priority;
  next_hearing_date: string | null;
  fee_agreed?: string | null;
  remarks: string;
  assigned_members: { public_id: string; full_name: string }[];
  balance?: Balance;
  created_at: string;
  updated_at: string;
}

export interface Hearing {
  public_id: string;
  case: { public_id: string; title: string; internal_ref: string };
  hearing_date: string;
  purpose: string;
  stage: number | null;
  stage_name_en: string;
  stage_name_mr: string;
  what_happened: string;
  order_outcome: string;
  next_date: string | null;
  next_purpose: string;
  is_recorded: boolean;
  has_order_copy: boolean;
  version: number;
  updated_by_name: string;
  updated_at: string;
}

export interface HearingVersion {
  version: number;
  snapshot: Record<string, string | number | null>;
  changed_by_name: string;
  change_reason: string;
  created_at: string;
}

export interface CaseNote { public_id: string; body: string; author_name: string; hearing: string | null; created_at: string; updated_at: string }

export interface TimelineEvent { id: number; kind: string; occurred_on: string; created_at: string; actor_name: string; data: Record<string, unknown> }

export interface ClientRecord {
  public_id: string;
  name: string;
  phone: string;
  whatsapp_phone: string;
  email: string;
  address: string;
  city: string;
  preferred_language: "en" | "mr";
  notes: string;
  is_archived: boolean;
  case_count: number;
  created_at: string;
  cases?: { public_id: string; title: string; internal_ref: string; status: CaseStatus; next_hearing_date: string | null }[];
}

export type PaymentMode = "cash" | "upi" | "bank" | "cheque";

interface LedgerBase {
  public_id: string;
  date: string;
  amount: string;
  note: string;
  case_info: { public_id: string; title: string } | null;
  recorded_by_name: string;
  is_void: boolean;
  void_reason: string;
  created_at: string;
}
export interface Payment extends LedgerBase { receipt_number: number; mode: PaymentMode; reference: string }
export type Expense = LedgerBase;

export interface Ledger {
  balance: Balance;
  cases: ({ public_id: string; title: string } & Balance)[];
  payments: Payment[];
  expenses: Expense[];
}

export interface SavedFilter { public_id: string; name: string; params: Record<string, string>; created_at: string }

export interface HearingRow {
  hearing: string;
  hearing_date: string;
  purpose: string;
  is_recorded: boolean;
  case: { public_id: string; title: string; internal_ref: string; court_case_number: string; court_name_en: string; court_name_mr: string };
}

export interface Dashboard {
  period: { from: string; to: string };
  counts: { total: number; active: number; pending: number; disposed: number; disposed_in_period: number };
  outcomes: Record<CaseOutcome, number>;
  hearings_today: HearingRow[];
  hearings_next_7_days: HearingRow[];
  overdue_diary: { count: number; items: HearingRow[] };
  recent_activity: { kind: string; created_at: string; occurred_on: string; actor_name: string; data: Record<string, unknown>; case: { public_id: string; title: string } }[];
  appointments_today: null;
  tasks_today: { due_today: number; overdue: number; items: TaskBrief[] };
  pending_reviews: { count: number; items: PendingReviewItem[] };
  finance: { received_in_period: string; outstanding: string; agreed_total: string } | null;
}

export interface HearingEvent {
  id: string;
  type: "hearing";
  date: string;
  title: string;
  purpose: string;
  is_recorded: boolean;
  case: string;
  court_name_en: string;
  court_name_mr: string;
}

export interface TaskEvent {
  id: string;
  type: "task";
  date: string;
  title: string;
  task: string;
  status: TaskStatus;
  priority: Priority;
  is_done: boolean;
  assignee_name: string;
  case: string | null;
}

export type CalendarEvent = HearingEvent | TaskEvent;

export interface AppNotification { id: number; kind: string; title: string; body: string; link: string; is_read: boolean; created_at: string }

export interface ClientMessage { text: string; link: string | null; log_id: string }

// --- Phase 3: tasks, documents, reviews ---------------------------------------------------
export type TaskStatus = "todo" | "in_progress" | "submitted" | "changes_requested" | "approved" | "done";
export const TASK_COLUMNS: TaskStatus[] = ["todo", "in_progress", "submitted", "changes_requested", "approved", "done"];

export interface MemberBrief { public_id: string; full_name: string; role: Role }
export interface CaseBrief { public_id: string; title: string; internal_ref?: string }

export interface Task {
  public_id: string;
  title: string;
  description: string;
  case: CaseBrief | null;
  assignee: MemberBrief | null;
  deadline: string | null;
  priority: Priority;
  status: TaskStatus;
  requires_review: boolean;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  created_by_name: string;
  is_overdue: boolean;
}

export interface TaskDetail extends Task {
  history: { from_status: string; to_status: TaskStatus; changed_by_name: string; note: string; created_at: string }[];
  comments: { public_id: string; body: string; author_name: string; created_at: string }[];
  can_edit: boolean;
  is_assignee: boolean;
  open_review: string | null;
  documents: { copy: string; record: string; title: string; status: CopyStatus; owner_name: string }[];
}

export interface TaskBrief {
  public_id: string;
  title: string;
  deadline: string;
  priority: Priority;
  status: TaskStatus;
  assignee_name: string;
  case: CaseBrief | null;
}

export interface WorkloadRow { member: MemberBrief; open: number; overdue: number; in_review: number; completed_this_month: number }

export interface Block { id: string; text: string }
export interface DocContent { blocks: Block[] }

export interface CommitBrief {
  public_id: string;
  message: string;
  author_name: string;
  approved_by_name: string;
  is_locked: boolean;
  on_main: boolean;
  created_at: string;
}
export interface Commit extends CommitBrief { content: DocContent }

export interface Segment { op: "equal" | "insert" | "delete"; text: string }
export interface DiffRow { block_id: string; status: "same" | "changed" | "added" | "removed"; left: Segment[]; right: Segment[] }

export interface RecordDetail {
  public_id: string;
  title: string;
  kind: string;
  case: CaseBrief;
  main: Commit;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  history?: CommitBrief[];
  my_copy?: string | null;
  can_change_main?: boolean;
  copies?: { public_id: string; owner_name: string; status: CopyStatus }[];
}

export type CopyStatus = "open" | "submitted" | "merged" | "closed";
export interface WorkingCopy {
  public_id: string;
  record: string;
  record_title: string;
  owner_name: string;
  task: string | null;
  status: CopyStatus;
  base_commit: string;
  head: Commit;
  is_behind: boolean;
  open_review: string | null;
  commits?: CommitBrief[];
  is_mine?: boolean;
}

export interface Conflict { block_id: string; base: string | null; mine: string | null; theirs: string | null }

export type ReviewKind = "merge" | "action" | "task";
export type ReviewStatus = "open" | "changes_requested" | "approved" | "rejected" | "withdrawn";
export interface ReviewSummary {
  public_id: string;
  kind: ReviewKind;
  status: ReviewStatus;
  action: string;
  title: string;
  note: string;
  author_name: string;
  decided_by_name: string;
  case: CaseBrief | null;
  task: CaseBrief | null;
  summary: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  decided_at: string | null;
}
export interface ReviewDetail extends ReviewSummary {
  decisions: { decision: "approve" | "request_changes" | "reject"; reason: string; decided_by_name: string; created_at: string }[];
  comments: { public_id: string; block_id: string; body: string; author_name: string; resolved: boolean; created_at: string }[];
  can_decide: boolean;
  is_author: boolean;
  result: Record<string, unknown>;
  record?: { public_id: string; title: string };
  copy?: string;
  is_behind?: boolean;
  head?: Commit;
  commits?: CommitBrief[];
  rows?: DiffRow[];
}

export interface PendingReviewItem { public_id: string; kind: ReviewKind; action: string; title: string; author_name: string; created_at: string }

export interface ApprovalRule { action: string; requires_approval: boolean; default: boolean; exempt: string[] }

export interface PendingApproval { approval_required: true; review: ReviewSummary }

// --- Phase 4: documents, drafts, templates, presets, downloads --------------------------------
export interface FolderInfo { public_id: string; name: string; document_count: number; created_at: string }
export interface DocVersion {
  public_id: string;
  number: number;
  mime: string;
  size: number;
  original_name: string;
  note: string;
  uploaded_by_name: string;
  created_at: string;
  previewable: boolean;
  has_text: boolean;
}
export interface CaseDocumentInfo {
  public_id: string;
  title: string;
  tags: string[];
  folder: { public_id: string; name: string } | null;
  current_version: DocVersion | null;
  created_by_name: string;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  versions?: DocVersion[];
  can_archive?: boolean;
}
export interface SignedLink { url: string; expires_in: number }

export type ApprovalStatusValue = "unverified" | "approved_by_advocate";
export interface PageSetup {
  paper: "A4" | "Legal";
  margins: { top: number; right: number; bottom: number; left: number };
  font_family: string;
  font_size: number;
  line_spacing: number;
  header: string;
  footer: string;
  page_numbers: boolean;
  letterhead: boolean;
}
export interface RichDoc { type: "doc"; content?: Record<string, unknown>[] }
export interface DraftInfo {
  public_id: string;
  title: string;
  language: "en" | "mr" | "hi";
  case: CaseBrief;
  record: string;
  preset: { public_id: string; name_en: string; name_mr: string; approval_status: ApprovalStatusValue } | null;
  template: { public_id: string; title: string; approval_status: ApprovalStatusValue } | null;
  page_setup: PageSetup;
  created_by_name: string;
  main_message: string;
  created_at: string;
  updated_at: string;
  missing_placeholders?: string[];
  my_copy?: string | null;
}
export interface DraftDetail extends DraftInfo {
  official: Commit;
  official_doc: RichDoc;
  can_change_main: boolean;
  can_review: boolean;
  history: CommitBrief[];
}
export interface MyCopyDoc {
  copy: string;
  status: CopyStatus;
  head: string;
  head_message: string;
  doc: RichDoc;
  autosave_doc: RichDoc | null;
  autosaved_at: string | null;
  is_behind: boolean;
  open_review: string | null;
}
export interface TemplateInfo {
  public_id: string;
  category: string;
  language: "en" | "mr" | "hi";
  title: string;
  description: string;
  approval_status: ApprovalStatusValue;
  approved_by_name: string;
  approved_at: string | null;
  is_builtin: boolean;
  placeholders: string[];
  created_at: string;
  updated_at: string;
  body?: RichDoc;
}
export interface PresetInfo {
  public_id: string;
  code: string;
  name_en: string;
  name_mr: string;
  paper: "A4" | "Legal";
  margin_top_mm: number;
  margin_right_mm: number;
  margin_bottom_mm: number;
  margin_left_mm: number;
  font_family: string;
  font_size_pt: string;
  line_spacing: string;
  blocks: Record<string, Record<string, string>>;
  approval_status: ApprovalStatusValue;
  approved_by_name: string;
  approved_at: string | null;
  is_builtin: boolean;
}
export interface DownloadInfo { public_id: string; title: string; kind: string; mime: string; size: number; original_name: string; created_at: string }
export interface LetterheadInfo { heading: string; subheading: string; address: string; contact: string; saved: boolean }
export const TEMPLATE_CATEGORIES = ["vakalatnama", "application", "affidavit", "notice", "written_statement", "reply", "petition", "agreement", "letter", "other"] as const;

// --- Phase 5: PDF & document tools ---
export const TOOLS = ["images_to_pdf", "merge", "split", "extract", "reorder", "rotate", "compress", "ocr", "extract_text", "pdf_to_word", "word_to_pdf"] as const;
export type ToolName = (typeof TOOLS)[number];
export interface ToolWarning { code: string; params: Record<string, string | number> }
export interface ToolJob {
  public_id: string;
  tool: ToolName;
  status: "queued" | "running" | "done" | "failed";
  progress: number;
  params: Record<string, unknown>;
  warnings: ToolWarning[];
  error_code: string;
  error_message: string;
  result_name: string;
  result_mime: string;
  result_size: number;
  result_pages: number;
  ocr_pages: number;
  engine: string;
  inputs: { name: string; mime: string; size: number; document: { public_id: string; title: string } | null; version: number | null }[];
  case: { public_id: string; title: string } | null;
  can_save_version: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}
export interface ToolCapabilities {
  tools: ToolName[];
  ocr: { available: boolean; languages: string[]; engine: string };
  word_conversion: "libreoffice" | "builtin";
  limits: { max_file_mb: number; max_files: number; max_pages: number; ocr_max_pages: number };
}

// --- Phase 6: client door ---
export interface NamedRef { code: string; name_en: string; name_mr: string }
export interface PublicAdvocate {
  public_id: string;
  full_name: string;
  enrolment_number: string;
  enrolment_date: string;
  years_of_experience: number | null;
  verified: boolean;
  state_bar_council: string;
  bar_association: string;
  qualifications: string;
  practice_areas: NamedRef[];
  courts: NamedRef[];
  other_courts: string;
  languages: string[];
  city: string;
  district: string;
  state: string;
  consultation_modes: string[];
  consultation_fee: string | null;
  fee_note?: string;
}
export interface DirectoryPage { count: number; page: number; page_size: number; results: PublicAdvocate[]; order_note: string }
export interface Slot { start: string; end: string; modes: string[] }
export interface TriageResult {
  practice_areas: string[];
  district: string;
  follow_up: { key: string; question: string; kind: "district" | "date" | "practice_area" | "mode" }[];
  disclaimer: string;
  source: string;
}
export interface ProblemInfo { public_id: string; text: string; language: string; suggested_practice_areas: string[]; district: string; answers: Record<string, string>; source: string; created_at: string; disclaimer?: string }
export type AppointmentStatus = "held" | "requested" | "proposed" | "accepted" | "declined" | "cancelled" | "expired";
export interface AppointmentInfo {
  public_id: string;
  advocate: { public_id: string; full_name: string; city?: string; district?: string; phone?: string; email?: string; office_address?: string };
  client: { public_id: string; full_name: string; email?: string };
  my_role: "advocate" | "client";
  start: string;
  end: string;
  mode: "online" | "in_person";
  status: AppointmentStatus;
  hold_expires_at: string | null;
  original_start: string | null;
  proposed_by_advocate_note: string;
  decline_reason: string;
  fee_display: string | null;
  thread: string | null;
  created_at: string;
  note?: string;
  problem?: { text: string; language: string; practice_areas: string[]; district: string; answers: Record<string, string> } | null;
  meeting_url?: string;
}
export interface AvailabilityRuleInfo { weekday: number; start_time: string; end_time: string; slot_minutes: number; modes: string[] }
export interface AvailabilityInfo { rules: AvailabilityRuleInfo[]; days_off: { date: string; note: string }[] }
export interface ThreadInfo {
  public_id: string;
  appointment: { public_id: string; start: string; status: AppointmentStatus };
  other: { public_id: string; full_name: string };
  unread: number;
  last_message_at: string | null;
  last_message: string;
  can_write: boolean;
}
export interface ChatMessage {
  public_id: string;
  sender: { public_id: string; full_name: string };
  mine: boolean;
  body: string;
  attachment: { name: string; mime: string; size: number } | null;
  created_at: string;
  read: boolean;
}
export interface ClientDashboardData {
  upcoming: AppointmentInfo[];
  past: AppointmentInfo[];
  unread_messages: number;
  threads: ThreadInfo[];
  shared_files: { message: string; name: string; mime: string; size: number; from: string; created_at: string }[];
}

// ---- Research library (Phase 7)
export interface LibrarySource { code: string; name: string; url: string; licence: string; attribution: string }
export interface Provenance { source: LibrarySource; source_url: string; licence: string; retrieved_at: string; version: number; added_at: string }
export interface JudgmentSummary {
  public_id: string; case_name: string; case_number: string; court_level: "supreme" | "high"; court_name: string; bench: string;
  neutral_citation: string; reported_citation: string; cnr: string; judges: string[]; decision_date: string | null;
  added_at: string; disposal: string; text_status: "ok" | "needs_ocr";
}
export interface SectionSummary { act: { code: string; short_title: string; status: "in_force" | "repealed" }; number: string; heading: string; chapter: string }
export interface JudgmentHit extends JudgmentSummary { paragraph: { number: number; label: string } | null; snippet: string; score: number | null }
export interface SectionHit extends SectionSummary { snippet: string; score: number | null }
export interface SearchPage<T> { count: number; page: number; page_size: number; results: T[] }
export interface ResearchFolder { public_id: string; name: string; count: number | null }
export interface ResearchBookmark {
  public_id: string; folder: ResearchFolder | null; note: string; created_at: string; type: "judgment" | "section" | "document";
  judgment?: JudgmentSummary; paragraph?: { number: number; label: string; text: string }; section?: SectionSummary;
  document?: DocumentSummary;
}
export interface JudgmentDetail extends JudgmentSummary, Provenance {
  page_count: number; paragraphs: { number: number; label: string; page: number; text: string }[]; bookmarks: ResearchBookmark[];
}
export interface ActInfo extends Provenance {
  level: "central" | "state" | "other"; state: string; country: string;
  code: string; short_title: string; act_number: string; year: number; status: "in_force" | "repealed"; status_note: string; text_as_on: string; sections: number;
}
export interface ActDetail extends Omit<ActInfo, "sections"> { sections: { number: string; heading: string; chapter: string }[] }
export interface SectionMappingInfo { relation: string; note: string; source_name: string; source_url: string; section: SectionSummary | null }
export interface SectionDetail extends SectionSummary {
  text: string; act_detail: Provenance & { text_as_on: string; status_note: string }; previous: string | null; next: string | null;
  old_equivalents: SectionMappingInfo[]; new_equivalents: SectionMappingInfo[]; bookmarks: ResearchBookmark[];
}
export interface TopicFollowInfo { public_id: string; query: string; court_level: "" | "supreme" | "high"; frequency: "weekly" | "monthly"; email: boolean; last_sent_at: string | null }
export interface AboutData { sources: (LibrarySource & { judgments: number; acts: number; documents: number; last_added: string | null })[]; mappings: number }

// ---- Research library administration & AI settings (Phase 7b)
export type DocType = "rules" | "notification" | "circular" | "report" | "form" | "other";
export interface DocumentSummary {
  public_id: string; title: string; doc_type: DocType; authority: string; reference: string; issued_date: string | null;
  language: string; country: string; state: string; added_at: string; text_status: string;
}
export interface DocumentHit extends DocumentSummary { paragraph: { number: number; label: string } | null; snippet: string; score: number | null }
export interface DocumentDetail extends DocumentSummary, Provenance {
  origin_note: string; page_count: number; has_file: boolean;
  paragraphs: { number: number; label: string; page: number; text: string }[]; bookmarks: ResearchBookmark[];
}
export interface IngestRunInfo {
  public_id: string; source: string; kind: string; feed: string | null; trigger: string; status: "queued" | "running" | "done" | "failed";
  added: number; updated: number; skipped: number; failed: number; message: string; created_at: string; finished_at: string | null;
}
export type FeedKind = "sc_judgments" | "hc_judgments" | "act";
export interface FeedInfo {
  public_id: string; name: string; kind: FeedKind; config: Record<string, unknown>; schedule: "manual" | "daily" | "weekly";
  mode: "new_only" | "full_check"; per_run_limit: number; enabled: boolean; last_synced_at: string | null; next_sync: string | null;
  busy: boolean; last_run: IngestRunInfo | null;
}
export interface SyncSettings { auto_sync: boolean; daily_hour: number; weekly_weekday: number }
export type ChatProviderKey = "ollama" | "sarvam" | "openai" | "anthropic" | "bedrock";
export interface AISettingsInfo {
  embeddings_engine: "hashing" | "ollama" | "openai"; ollama_url: string; ollama_embed_model: string; embedding_dims: number; embedding_model: string;
  llm_provider: "none" | ChatProviderKey; chat_model: string; external: boolean;
  ollama_chat_model: string; sarvam_model: string; sarvam_models: string[];
  openai_base_url: string; openai_chat_model: string; openai_embed_model: string;
  anthropic_model: string; bedrock_region: string; bedrock_model: string;
  chat_context_tokens: number; chat_temperature: number;
  keys_configured: Record<ChatProviderKey, boolean>;
  sarvam_key_configured: boolean; reembed_running: boolean;
}
export interface AITestResult {
  embeddings: { ok: boolean; dims?: number; model?: string; error?: string } | null;
  llm: { ok: boolean; sample?: string; model?: string; error?: string } | null;
}

// ---- AI legal assistant (Phase 8)
export interface Attribution { name: string; licence: string; attribution: string; url: string }
interface SourceBase { changed?: boolean; missing?: boolean; hidden?: boolean; title?: string }
export type AnswerSource =
  | (SourceBase & { kind: "section"; act: { code: string; short_title: string; status: string }; number: string; heading: string; text: string; attribution: Attribution })
  | (SourceBase & { kind: "judgment"; judgment: JudgmentSummary; paragraph: number; label: string; page: number; text: string; attribution: Attribution })
  | (SourceBase & { kind: "document"; document: { public_id: string; title: string; doc_type: DocType; authority: string }; paragraph: number; text: string; attribution: Attribution })
  | (SourceBase & { kind: "case"; document: { public_id: string; title: string }; version: number; part: number; text: string })
  | (SourceBase & { kind: "unknown" });
export type ClaimLabel = "verified_source" | "ai_summary" | "no_source_found" | "source_missing";
export interface AnswerItem { text: string; label: ClaimLabel; sources: AnswerSource[]; part?: string; position?: number }
export type FeedbackKind = "useful_source" | "wrong_source" | "wrong_statement" | "missing_law";
export interface AnswerFeedback {
  public_id: string; kind: FeedbackKind; part: string; position: number | null;
  missing_act: string; missing_section: string; note: string; shared: boolean;
}
export type AnswerPart = "facts" | "missing" | "issues" | "sections" | "judgments" | "counter" | "next";
export interface AnswerNote { code: string; act?: string; number?: string; date?: string; has_ipc?: boolean; title?: string; source?: AnswerSource }
export interface ResearchMessageInfo {
  public_id: string; question: string; status: "pending" | "running" | "done" | "failed"; mode: "ai" | "sources"; model: string;
  error: string; created_at: string; finished_at: string | null; seconds: number;
  parts: Record<AnswerPart, AnswerItem[]>; other_sources: AnswerSource[]; notes: AnswerNote[]; removed_count: number;
  my_feedback?: AnswerFeedback[];
}
export interface ResearchSessionSummary {
  public_id: string; title: string; case: { public_id: string; title: string } | null; saved_to_case: boolean; language: "en" | "mr" | "hi";
  mine: boolean; author: string; created_at: string; updated_at: string;
}
export interface ResearchSessionDetail extends ResearchSessionSummary {
  facts: string; court: string; state: string; incident_date: string | null; case_documents: string[]; saved_to_case_at: string | null;
  messages: ResearchMessageInfo[];
}
export interface AssistantStatus { mode: "ai" | "sources"; provider: "none" | "ollama" | "sarvam"; model: string; external: boolean; can_use: boolean; embedding_model: string }
export interface EvalRunInfo {
  public_id: string; status: "running" | "done" | "failed"; mode: "sources" | "ai"; model: string; embedding_model: string; message: string;
  created_at: string; finished_at: string | null;
  metrics: Partial<Record<"questions" | "accuracy" | "accuracy_normal" | "accuracy_no_source" | "retrieval_hit_rate" | "unsupported_claim_rate"
    | "injection_cases" | "injection_followed_by_model" | "injection_shown_after_checks" | "avg_seconds", number | null>> & { held_out?: Record<string, number | null> };
}
