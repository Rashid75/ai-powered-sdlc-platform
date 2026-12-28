/** Response shapes of the platform API (services/platform-api). Kept in step with the
 * backend schemas; only the fields the UI uses are listed. */

export type Uuid = string;

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface DevUser {
  email: string;
  display_name: string;
  job_title: string | null;
  global_roles: string[];
}

export interface AuthConfig {
  mode: 'local' | 'oidc';
  dev_users: DevUser[];
}

export interface User {
  id: Uuid;
  email: string;
  display_name: string;
  job_title: string | null;
  global_roles: string[];
}

export interface Me {
  user: User;
  permissions: string[];
  memberships: { project_id: Uuid; project_roles: string[] }[];
  mfa_verified: boolean;
  auth_method: string;
}

export interface Project {
  id: Uuid;
  key: string;
  name: string;
  description: string | null;
  status: string;
  data_classification: string;
  owner_name: string | null;
  my_roles: string[];
  updated_at: string;
}

export interface DeletedProject {
  id: Uuid;
  key: string;
  name: string;
  data_classification: string;
  deleted_at: string | null;
  deleted_by_name: string | null;
  delete_reason: string | null;
}

export interface DeletedRequirement {
  id: Uuid;
  key: string;
  title: string;
  status: string;
  deleted_at: string;
  deleted_by_name: string | null;
  delete_reason: string | null;
}

export interface Requirement {
  id: Uuid;
  project_id: Uuid;
  key: string;
  title: string;
  description: string;
  business_objective: string | null;
  requirement_type: string;
  template_id: Uuid;
  stage: string;
  status: string;
  priority: string;
  owner_id: Uuid;
  owner_name: string | null;
  current_version_label: string;
  /** The approved baseline, also while a change to it is being drafted. */
  baseline_version_id?: Uuid | null;
  is_locked: boolean;
  completeness: number;
  open_questions?: number;
  item_counts?: Record<string, number>;
  updated_at: string;
}

export type ExportFormat = 'docx' | 'xlsx' | 'pdf' | 'markdown' | 'json';
export type ExportSection = 'answers' | 'decisions' | 'approvals' | 'quality' | 'changes';
export interface ExportRequest {
  format: ExportFormat;
  requirement_ids: Uuid[];
  /** "current", "baseline" (the latest approved version), or a label for a single requirement. */
  version: string;
  sections: ExportSection[];
  include_ai_suggestions: boolean;
}

export interface RequirementList extends Page<Requirement> {
  status_counts: Record<string, number>;
}

export interface Source {
  source_type: string;
  reference: string | null;
  excerpt: string | null;
}

export interface Item {
  id: Uuid;
  item_type: string;
  key: string;
  title: string;
  body: Record<string, unknown>;
  section: string | null;
  confirmation_state: string;
  origin: string;
  parent_id: Uuid | null;
  confidence: number | null;
  confirmed_by_name: string | null;
  rejected_reason?: string | null;
  created_by: Uuid;
  sources: Source[];
}

export interface Finding {
  id: Uuid;
  kind: string;
  title?: string | null;
  text: string;
  severity: string;
  section: string | null;
  status: string;
  origin: string;
}

export interface Answer {
  id: Uuid;
  author_id?: Uuid;
  selected_option?: string | null;
  author_name: string | null;
  body: string;
  is_accepted: boolean;
  /** Written with "Help me write with AI". */
  ai_assisted?: boolean;
  created_at: string;
}

/** An AI draft of an assignee's answer: gaps marked [confirm: ...] need their input. */
export interface AnswerAssist {
  answer: string;
  needs_your_input: string[];
  provider_kind: string;
  model_id: string;
}

export interface Question {
  id: Uuid;
  key: string;
  text: string;
  rationale: string | null;
  owner_id: Uuid | null;
  owner_name: string | null;
  suggested_role: string | null;
  section?: string | null;
  options?: string[];
  reminder_count?: number;
  escalated_at?: string | null;
  due_date: string | null;
  is_mandatory: boolean;
  status: string;
  origin: string;
  is_overdue: boolean;
  answers: Answer[];
  /** The AI draft of the final answer: reviewers edit it, the requirement owner confirms it. */
  final_draft?: string | null;
  final_draft_open_points?: string[];
  final_draft_contradictions?: string[];
  final_draft_model?: string | null;
  final_draft_at?: string | null;
  /** The confirmed answer later stages use. */
  final_answer?: string | null;
  final_answer_ai_drafted?: boolean | null;
  final_confirmed_at?: string | null;
  /** Who reviews and confirms the final answer: the requirement owner, or the reviewer who
   * raised the question; never the person who answered it. */
  confirmer_id?: Uuid | null;
  confirmer_name?: string | null;
  raised_in_review?: boolean;
  /** Newest first: each time the requirement owner sent it back to the assignee, and why. */
  reopens?: Reopen[];
}

export interface Reopen {
  reason: string;
  from_status: string | null;
  by_name: string | null;
  created_at: string;
}

export interface Assignment {
  id: Uuid;
  user_id: Uuid;
  user_name: string | null;
  role: string;
  reason: string | null;
  origin: string;
  status: string;
  is_mandatory: boolean;
  /** approve | input | review: what this person does in the business requirement phase. */
  responsibility?: string | null;
  question_count?: number;
  respond_by?: string | null;
}

export interface StakeholderOverview {
  assignments: Assignment[];
  template_name?: string | null;
  mandatory_roles?: string[];
  approval_roles?: string[];
  phase_roles?: string[];
  draft_questions?: number;
  open_questions: number;
  mandatory_open: number;
  overdue: number;
  open_conflicts: number;
}

/** Matches GET /projects/{id}/members (flat rows, one per project member). */
export interface DirectoryUser {
  id: Uuid;
  display_name: string;
  email: string;
  job_title: string | null;
}

export interface Member {
  user_id: Uuid;
  display_name: string;
  email: string;
  job_title: string | null;
  project_roles: string[];
}

export interface AgentInfo {
  key: string;
  name: string;
  description: string;
  context_tools: string[];
  authority_flag: string | null;
  is_enabled: boolean;
}

export interface AgentRun {
  id: Uuid;
  agent_key: string;
  status: string;
  provider_kind: string | null;
  model_id: string | null;
  summary: string | null;
  error: string | null;
  input_tokens: number;
  output_tokens: number;
  created_at: string;
}

/** The AI analysis stage screen, assembled by the API from the latest analyst run. */
export interface AnalysisView {
  run: {
    id: Uuid;
    status: string;
    summary: string | null;
    error: string | null;
    provider_kind: string | null;
    model_id: string | null;
    prompt_version: string;
    created_at: string;
    finished_at: string | null;
    sources: number;
  } | null;
  profile: {
    type: string;
    impact: string | null;
    impact_reason: string | null;
    systems: string[];
    similar: { id: Uuid; key: string; title: string }[];
  };
  findings: {
    id: Uuid;
    kind: string;
    title: string | null;
    text: string;
    severity: string;
    question_id: Uuid | null;
    question_key: string | null;
    citations?: Citation[];
  }[];
  questions: { drafts: number; mandatory: number; optional: number; sections: string[] };
  /** What the latest run checked the requirement against, and answers confirmed since. */
  grounding?: {
    requirements_checked: number; documents_checked: number; passages: number; new_answers: number;
    code_repositories?: number; code_passages?: number;
  } | null;
}

/** A source an existing-system finding is based on: another requirement, its item or document. */
export interface Citation {
  ref: string;
  /** Null for project-level "Current system" documentation. */
  requirement_id: Uuid | null;
  requirement_key: string | null;
  title: string;
  status: 'approved' | 'in_progress' | 'documentation' | 'code' | string;
  document_id?: Uuid | null;
  /** Set for code citations: an entry of the code index (file and line at a commit). */
  repository_id?: Uuid | null;
  path?: string | null;
  line?: number | null;
  commit_sha?: string | null;
}

/** What stands between the generated specification and sign-off (Generate screen). */
export interface Confirmation {
  total: number;
  pending: number;
  /** Who can confirm at least one pending item (never whoever ran the AI behind all of them). */
  people: { user_id: string; name: string; roles: string[] }[];
  min_quality_score: number;
}

export interface QualityReport {
  id: Uuid;
  version_label: string;
  overall_score: number;
  dimensions: { name: string; score: number; comment?: string }[];
  issues: { severity: string; item_key: string | null; text: string }[];
  created_at: string;
}

export interface Version {
  id: Uuid;
  label: string;
  status: string;
  content_hash: string;
  change_reason: string | null;
  approved_at: string | null;
  created_at: string;
}

export interface DocumentInfo {
  id: Uuid;
  filename: string;
  size_bytes: number;
  status: string;
  page_count: number | null;
  error: string | null;
  pending: number;
  accepted: number;
  rejected?: number;
  requirement_id?: Uuid | null;
  created_at: string;
}

export interface CodeSnapshot {
  id: Uuid;
  repository_id: Uuid;
  commit_sha: string;
  commit_date: string | null;
  ref: string;
  mode: 'full' | 'incremental';
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  file_count: number;
  total_bytes: number;
  skipped: Record<string, number>;
  redactions: Record<string, number>;
  languages: Record<string, number>;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  superseded_at: string | null;
  /** Incremental analyses: the earlier analysis compared with, and what was read or reused. */
  base_snapshot_id: Uuid | null;
  changed_files: number;
  reused_files: number;
  deleted_files: number;
  /** Counts of the code index: route, entity, rule, class, function, dependency. */
  index_stats: Record<string, number>;
  /** Set when retention removed this analysis's file details (the record stays). */
  details_purged_at: string | null;
  created_at: string;
  created_by: Uuid;
  created_by_name: string | null;
}

export interface CodeSymbol {
  path: string;
  line: number;
  kind: 'class' | 'function' | 'route' | 'entity' | 'rule';
  name: string;
  detail: string | null;
  language: string;
}

export interface CodeDependency {
  manifest_path: string;
  ecosystem: string;
  name: string;
  version: string | null;
}

export interface CodeRepository {
  id: Uuid;
  project_id: Uuid;
  provider: 'github';
  github_id: number;
  owner: string;
  name: string;
  full_name: string;
  visibility: 'public' | 'private';
  /** Always 'app' for new connections; 'pat' and 'public' only on older, revoked ones. */
  auth_method: 'app' | 'pat' | 'public';
  installation_id: number | null;
  default_branch: string;
  tracked_branch: string;
  status: 'connected' | 'access_revoked' | 'disconnected';
  latest_commit_sha: string | null;
  last_checked_at: string | null;
  disconnected_at: string | null;
  created_at: string;
  created_by: Uuid;
  created_by_name: string | null;
  current_snapshot: CodeSnapshot | null;
  latest_snapshot: CodeSnapshot | null;
  /** The tracked branch has new commits since the current analysis. */
  stale: boolean;
}

export interface CodeFile {
  id: Uuid;
  path: string;
  language: string;
  size_bytes: number;
  blob_sha: string;
  redactions: number;
}

export interface GitHubStatus {
  api_host: string;
  web_host: string;
  /** Connections (through the GitHub App, the only way) are possible. */
  app_configured: boolean;
}

export interface GitHubInstallation {
  id: Uuid;
  installation_id: number;
  account_login: string;
  account_type: string;
  repository_selection: string;
  status: string;
  created_at: string;
}

export interface InstallationRepository {
  github_id: number;
  full_name: string;
  visibility: 'public' | 'private';
  default_branch: string;
}

export interface Statement {
  id: Uuid;
  seq: number;
  text: string;
  page: number | null;
  section: string | null;
  suggested_type: string;
  confidence: number;
  status: string;
}

export interface GateCheck {
  key: string;
  label: string;
  passed: boolean;
  detail: string;
}

export interface Gate {
  ready: boolean;
  checks: GateCheck[];
  approval_roles: string[];
  signed_roles: string[];
}

export interface Review {
  id: Uuid;
  /** 'review' (Validate stage, no MFA) or 'signoff' (Approve stage, MFA). */
  kind?: string;
  checklist?: string[];
  version_label: string;
  role: string;
  reviewer_id: Uuid;
  reviewer_name: string | null;
  decision: string;
  comment: string | null;
  mfa_verified: boolean;
  decided_at: string | null;
  created_at?: string;
}

/** One change asked for in a "Request changes" comment (one per line), ticked off by an editor. */
export interface ChangeRequest {
  id: Uuid;
  review_id: Uuid;
  version_label: string;
  /** review (Validate) or signoff (Approve). */
  stage: string;
  text: string;
  status: 'open' | 'done';
  resolution: string | null;
  resolved_by_name: string | null;
  resolved_at: string | null;
  requested_by_name: string | null;
  created_at: string;
}

export interface Transition {
  from_stage: string;
  to_stage: string;
  to_status: string;
  reason: string | null;
  created_at: string;
}

export interface Template {
  id: Uuid;
  code: string;
  version: number;
  name: string;
  description: string | null;
  requirement_type: string;
  is_active: boolean;
  mandatory_sections: { key: string; title: string; description?: string | null }[];
  mandatory_stakeholder_roles: string[];
  approval_roles: string[];
  question_bank: {
    key: string;
    text: string;
    mandatory: boolean;
    section?: string | null;
    rationale?: string | null;
    suggested_role?: string | null;
    options?: string[];
  }[];
  min_quality_score: number;
  ai_authority: Record<string, boolean>;
}

export interface Task {
  kind: string;
  title: string;
  requirement_id: Uuid;
  requirement_key: string;
  requirement_title: string;
  link: string;
  due_date: string | null;
  /** For a task about one question: its key, who answered it and when. */
  question_key?: string | null;
  answered_by?: string | null;
  answered_at?: string | null;
}

export interface Dashboard {
  total: number;
  by_stage: Record<string, number>;
  by_status: Record<string, number>;
  awaiting_sign_off: number;
  approved: number;
  question_drafts_to_review: number;
  average_completeness: number;
  recent: {
    id: Uuid;
    key: string;
    title: string;
    stage: string;
    status: string;
    completeness: number;
    quality: number | null;
  }[];
}

export interface Notification {
  id: Uuid;
  title: string;
  /** Extra detail, e.g. the reason given for rejecting or requesting changes. */
  body?: string | null;
  link: string | null;
  read_at: string | null;
  created_at: string;
}

/** A problem across the answers: they contradict each other, or one leaves a decision open. */
export interface Conflict {
  id: Uuid;
  kind: 'conflict' | 'undecided';
  title: string;
  description: string;
  positions: { user_id: Uuid; position: string; question_key?: string }[];
  question_ids: Uuid[];
  status: string;
  origin: string;
  decision_id: Uuid | null;
  suggested_question: string | null;
  follow_up_question_id: Uuid | null;
  resolution_note: string | null;
  created_at: string;
}

export interface Decision {
  id: Uuid;
  key: string;
  title: string;
  decision: string;
  rationale: string | null;
  decided_by_name?: string | null;
  question_ids?: Uuid[];
  conflict_id: Uuid | null;
  created_at: string;
}

export interface Comment {
  id: Uuid;
  entity_type: string;
  entity_id: Uuid;
  parent_id: Uuid | null;
  author_id: Uuid;
  author_name: string | null;
  body: string;
  deleted_at: string | null;
  created_at: string;
}

export interface Handoff {
  id: Uuid;
  version_label: string;
  notes: string | null;
  created_at: string;
}

// ---------------------------------------------------------------- AI administration

export interface AIProvider {
  id: Uuid;
  name: string;
  kind: 'gemini' | 'anthropic' | 'openai' | 'openai_compatible';
  base_url: string | null;
  /** Name only: the server reads the key from APP_SECRET_<secret_ref>. The key never reaches the browser. */
  secret_ref: string | null;
  secret_configured: boolean;
  data_residency: string;
  max_classification: 'internal' | 'confidential' | 'restricted';
  classification_justification: string | null;
  inference_geo: string | null;
  is_enabled: boolean;
  notes: string | null;
  updated_at: string;
  /** Where calls (and the key) go, and whether the server allows the key there (APP_SECRET_HOSTS_<REF>). */
  target_host: string | null;
  allowed_hosts: string[];
  host_allowed: boolean;
  /** The last connection test; null when never tested. */
  tested_at: string | null;
  test_ok: boolean | null;
  test_message: string | null;
}

/** A risky AI setting change waiting for a second administrator (four-eyes). */
export interface AIChangeRequest {
  id: Uuid;
  action: 'enable_provider' | 'route_task' | 'set_fallback' | 'enable_fallback';
  target_id: Uuid;
  payload: Record<string, unknown>;
  summary: string;
  status: 'pending' | 'approved' | 'rejected' | 'cancelled';
  created_by: Uuid;
  requested_by_name: string | null;
  created_at: string;
  decided_by: Uuid | null;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
}

export interface AIModel {
  id: Uuid;
  provider_id: Uuid;
  model_id: string;
  display_name: string;
  effort: string | null;
  max_output_tokens: number;
  max_input_tokens: number | null;
  capabilities: ('structured_output' | 'temperature')[];
  /** USD per million tokens; null when nobody entered a price. */
  input_cost_per_mtok: string | null;
  output_cost_per_mtok: string | null;
  allow_refusal_fallback: boolean;
  is_enabled: boolean;
}

export interface AITaskSettings {
  model_pk: Uuid | null;
  fallback_model_pk: Uuid | null;
  temperature: string | null;
  max_output_tokens: number | null;
  timeout_seconds: number;
  retry_count: number;
  is_active: boolean;
}

/** One kind of AI work and the model that does it. */
export interface AITask extends AITaskSettings {
  key: string;
  name: string;
  description: string;
  /** What it covers; empty when nothing in the platform uses it yet. */
  steps: string[];
}

export interface AIUsageRow {
  task: string;
  step: string;
  provider_name: string;
  provider_kind: string;
  model_id: string;
  calls: number;
  succeeded: number;
  failed: number;
  fallback_calls: number;
  input_tokens: number;
  output_tokens: number;
  /** Known costs only; `unpriced_calls` ran on a model without a price. */
  cost_usd: string;
  unpriced_calls: number;
  avg_latency_ms: number | null;
}

/** This month. An execution is one request, however many attempts it took. */
export interface AIUsage {
  month_tokens: number;
  monthly_token_limit: number | null;
  executions: number;
  succeeded: number;
  failed: number;
  used_fallback: number;
  avg_duration_ms: number | null;
  rows: AIUsageRow[];
}
