import { api } from './client';
import type {
  AIChangeRequest,
  AIModel,
  AIProvider,
  AITask,
  AITaskSettings,
  AIUsage,
  AgentInfo,
  AgentRun,
  AnalysisView,
  AnswerAssist,
  Assignment,
  AuthConfig,
  ChangeRequest,
  CodeFile,
  CodeRepository,
  CodeDependency,
  CodeSnapshot,
  CodeSymbol,
  GitHubInstallation,
  Comment,
  Confirmation,
  Conflict,
  Dashboard,
  Decision,
  DeletedProject,
  DeletedRequirement,
  DirectoryUser,
  DocumentInfo,
  ExportRequest,
  Finding,
  Gate,
  GitHubStatus,
  InstallationRepository,
  Handoff,
  Item,
  Me,
  Member,
  Notification,
  Page,
  Project,
  QualityReport,
  Question,
  Requirement,
  RequirementList,
  Review,
  StakeholderOverview,
  Statement,
  Task,
  Template,
  Transition,
  Version,
} from './types';

/** Typed calls to the platform API. Authorisation is always decided by the backend. */
const get = async <T>(url: string, params?: Record<string, unknown>) =>
  (await api.get<T>(url, { params })).data;
const post = async <T>(url: string, body?: unknown) => (await api.post<T>(url, body ?? {})).data;
/** For requests that wait for a model: longer than the server's own limit for all its attempts
 * (APP_AI_TOTAL_TIMEOUT_SECONDS), so the server's message arrives instead of a dropped call. */
const AI_TIMEOUT = { timeout: 250_000 };
const postAi = async <T>(url: string, body?: unknown) => (await api.post<T>(url, body ?? {}, AI_TIMEOUT)).data;
const put = async <T>(url: string, body: unknown) => (await api.put<T>(url, body)).data;
const patch = async <T>(url: string, body: unknown) => (await api.patch<T>(url, body)).data;

export interface NotificationQuery { limit?: number; offset?: number; unread_only?: boolean }

const r = (id: string) => `/requirements/${id}`;

export const endpoints = {
  authConfig: () => get<AuthConfig>('/auth/config'),
  me: () => get<Me>('/me'),
  dashboard: () => get<Dashboard>('/dashboard'),
  tasks: () => get<{ total: number; items: Task[] }>('/me/tasks'),
  notifications: (query: NotificationQuery = {}) =>
    get<Page<Notification> & { unread: number }>('/me/notifications', { limit: 20, ...query }),
  readNotification: (id: string) => post(`/me/notifications/${id}/read`),
  readAllNotifications: () => post('/me/notifications/read-all'),

  projects: () => get<Page<Project>>('/projects', { limit: 200 }),
  project: (id: string) => get<Project>(`/projects/${id}`),
  /** Soft delete: hidden and closed to everyone, records kept; an administrator can restore it. */
  deleteProject: (id: string, confirmKey: string, reason: string) =>
    post<Project>(`/projects/${id}/delete`, { confirm_key: confirmKey, reason }),
  deletedProjects: () => get<DeletedProject[]>('/projects/deleted'),
  restoreProject: (id: string) => post<Project>(`/projects/${id}/restore`),
  deleteRequirement: (id: string, confirmKey: string, reason: string) =>
    post<null>(`/requirements/${id}/delete`, { confirm_key: confirmKey, reason }),
  deletedRequirements: (projectId: string) => get<DeletedRequirement[]>(`/projects/${projectId}/requirements/deleted`),
  restoreRequirement: (id: string) => post<Requirement>(`/requirements/${id}/restore`),
  createProject: (body: { key: string; name: string; description?: string; data_classification: string }) =>
    post<Project>('/projects', body),
  /** The caller's effective permissions in one project (global roles plus project roles). */
  projectPermissions: (projectId: string) => get<string[]>(`/me/projects/${projectId}/permissions`),
  members: (projectId: string) => get<Member[]>(`/projects/${projectId}/members`),
  /** Add a person to a project, or change their project roles (needs project.manage). */
  saveMember: (projectId: string, userId: string, projectRoles: string[]) =>
    put<Member[]>(`/projects/${projectId}/members`, { user_id: userId, project_roles: projectRoles }),
  /** Adds several people at once: all of them, or none if one cannot be added. */
  addMembers: (projectId: string, members: { user_id: string; project_roles: string[] }[]) =>
    post<Member[]>(`/projects/${projectId}/members`, { members }),
  removeMember: async (projectId: string, userId: string) =>
    (await api.delete<Member[]>(`/projects/${projectId}/members/${userId}`)).data,
  // AI administration (needs ai.configure; every change is audited by the API).
  aiProviders: () => get<AIProvider[]>('/admin/ai/providers'),
  createAiProvider: (body: Record<string, unknown>) => post<AIProvider>('/admin/ai/providers', body),
  /** Switching a provider on returns a change request for a second administrator. */
  updateAiProvider: (id: string, body: Record<string, unknown>) =>
    patch<AIProvider | AIChangeRequest>(`/admin/ai/providers/${id}`, body),
  aiModels: () => get<AIModel[]>('/admin/ai/models'),
  createAiModel: (body: Record<string, unknown>) => post<AIModel>('/admin/ai/models', body),
  updateAiModel: (id: string, body: Record<string, unknown>) => patch<AIModel | AIChangeRequest>(`/admin/ai/models/${id}`, body),
  /** Refused (409) while a task uses the model, or any model of the provider. */
  deleteAiProvider: async (id: string) => { await api.delete(`/admin/ai/providers/${id}`); },
  deleteAiModel: async (id: string) => { await api.delete(`/admin/ai/models/${id}`); },
  /** Checks the address and key without sending content; a failed test is a normal answer. */
  testAiProvider: (id: string) => post<AIProvider>(`/admin/ai/providers/${id}/test`),
  aiTasks: () => get<AITask[]>('/admin/ai/tasks'),
  /** Limits apply at once; a new model or fallback comes back in `pending`. */
  setAiTask: (key: string, body: AITaskSettings) =>
    put<{ task: AITask; pending: AIChangeRequest[] }>(`/admin/ai/tasks/${key}`, body),
  aiChanges: () => get<AIChangeRequest[]>('/admin/ai/changes'),
  approveAiChange: (id: string, note?: string) => post<AIChangeRequest>(`/admin/ai/changes/${id}/approve`, { note: note || undefined }),
  rejectAiChange: (id: string, note: string) => post<AIChangeRequest>(`/admin/ai/changes/${id}/reject`, { note }),
  cancelAiChange: (id: string) => post<AIChangeRequest>(`/admin/ai/changes/${id}/cancel`),
  aiUsage: () => get<AIUsage>('/admin/ai/usage'),
  setAiBudget: (monthlyTokenLimit: number) => put('/admin/ai/budgets', { monthly_token_limit: monthlyTokenLimit }),
  /** Active people who can be added to a project (name, email, job title only). */
  directory: (q?: string) => get<Page<DirectoryUser>>('/users/directory', { q: q || undefined, limit: 200 }),
  requirements: (projectId: string, params: Record<string, unknown>) =>
    get<RequirementList>(`/projects/${projectId}/requirements`, params),
  createRequirement: (projectId: string, body: Record<string, unknown>) =>
    post<Requirement>(`/projects/${projectId}/requirements`, body),
  templates: () => get<Template[]>('/templates'),
  /** A new version of a template (template managers); the old version is retired. */
  publishTemplateVersion: (template: Template, changes: Partial<Template>, changeNote: string) => {
    const { name, description, requirement_type, mandatory_sections, mandatory_stakeholder_roles, approval_roles,
      question_bank, min_quality_score, ai_authority } = { ...template, ...changes };
    return post<Template>(`/templates/${template.id}/versions`, {
      name, description, requirement_type, mandatory_sections, mandatory_stakeholder_roles, approval_roles,
      question_bank, min_quality_score, ai_authority, change_note: changeNote,
    });
  },

  requirement: (id: string) => get<Requirement>(r(id)),
  updateRequirement: (id: string, body: Record<string, unknown>) => patch<Requirement>(r(id), body),
  items: (id: string) => get<Item[]>(`${r(id)}/items`),
  confirmation: (id: string) => get<Confirmation>(`${r(id)}/confirmation`),
  createItem: (id: string, body: Record<string, unknown>) => post<Item>(`${r(id)}/items`, body),
  updateItem: (id: string, itemId: string, body: Record<string, unknown>) => patch<Item>(`${r(id)}/items/${itemId}`, body),
  confirmItems: (id: string, itemIds: string[], note?: string) =>
    post(`${r(id)}/items/confirm`, { item_ids: itemIds, note }),
  rejectItems: (id: string, itemIds: string[], reason: string) =>
    post(`${r(id)}/items/reject`, { item_ids: itemIds, reason }),
  findings: (id: string) => get<Finding[]>(`${r(id)}/findings`),
  updateFinding: (id: string, findingId: string, body: Record<string, unknown>) =>
    patch(`${r(id)}/findings/${findingId}`, body),

  stakeholders: (id: string) => get<StakeholderOverview>(`${r(id)}/stakeholders`),
  applySuggestions: (id: string) => post<Assignment[]>(`${r(id)}/stakeholders/suggestions/apply`),
  assign: (id: string, body: { user_id: string; role: string; reason?: string }) =>
    post<Assignment>(`${r(id)}/stakeholders`, body),
  removeAssignment: (id: string, assignmentId: string) =>
    api.delete(`${r(id)}/stakeholders/${assignmentId}`),
  /** Keep mandatory + ticked stakeholders, give each draft question an owner and send them. */
  sendPlan: (id: string, includeIds: string[]) =>
    post<{ sent: number; recipients: number; unassigned: string[] }>(
      `${r(id)}/stakeholders/send-questions`, { include_ids: includeIds }),
  /** In-app reminders (email and Teams come later); escalate notifies the owner and PMs. */
  remind: (id: string, questionIds: string[], escalate = false) =>
    post<{ notified: number }>(`${r(id)}/questions/remind`, { question_ids: questionIds, escalate }),

  questions: (id: string) => get<Question[]>(`${r(id)}/questions`),
  createQuestion: (id: string, body: Record<string, unknown>) => post<Question>(`${r(id)}/questions`, body),
  questionsFromTemplate: (id: string) => post<Question[]>(`${r(id)}/questions/from-template`),
  updateQuestion: (id: string, qid: string, body: Record<string, unknown>) =>
    patch<Question>(`${r(id)}/questions/${qid}`, body),
  sendQuestions: (id: string, ids: string[]) => post(`${r(id)}/questions/send`, { question_ids: ids }),
  answer: (id: string, qid: string, body: string, selectedOption?: string, aiAssisted = false) =>
    post(`${r(id)}/questions/${qid}/answers`, { body, selected_option: selectedOption || undefined, ai_assisted: aiAssisted }),
  /** Requirement owner answering their own question: saved and confirmed in one step. */
  answerAsFinal: (id: string, qid: string, body: string, selectedOption?: string, aiAssisted = false) =>
    post<Question>(`${r(id)}/questions/${qid}/answers/final`, { body, selected_option: selectedOption || undefined, ai_assisted: aiAssisted }),
  /** Assignee: an AI draft of their answer from their notes and the requirement (not saved). */
  assistAnswer: (id: string, qid: string, notes: string) =>
    postAi<AnswerAssist>(`${r(id)}/questions/${qid}/answers/assist`, { notes }),
  /** Requirement owner: send a question back to its assignee, saying why. */
  reopenQuestion: (id: string, qid: string, reason: string) =>
    post<Question>(`${r(id)}/questions/${qid}/reopen`, { reason }),
  conflicts: (id: string) => get<Conflict[]>(`${r(id)}/conflicts`),
  createConflict: (id: string, body: Record<string, unknown>) => post<Conflict>(`${r(id)}/conflicts`, body),
  dismissConflict: (id: string, conflictId: string, reason: string) =>
    post<Conflict>(`${r(id)}/conflicts/${conflictId}/dismiss`, { reason }),
  askFollowUp: (id: string, conflictId: string, body: { text: string; owner_id: string }) =>
    post<Conflict>(`${r(id)}/conflicts/${conflictId}/follow-up`, body),
  decisions: (id: string) => get<Decision[]>(`${r(id)}/decisions`),
  recordDecision: (id: string, body: Record<string, unknown>) => post<Decision>(`${r(id)}/decisions`, body),
  comments: (id: string, entityType: string, entityId: string) =>
    get<Comment[]>(`${r(id)}/comments`, { entity_type: entityType, entity_id: entityId }),
  addComment: (id: string, body: Record<string, unknown>) => post<Comment>(`${r(id)}/comments`, body),
  /** The assignee is done answering: the question goes to the requirement owner for review. */
  sendQuestionForReview: (id: string, qid: string) => post<Question>(`${r(id)}/questions/${qid}/send-for-review`),
  /** Requirement owner: AI draft of the final answer from the answers, replies and discussion. */
  draftFinalAnswer: (id: string, qid: string) =>
    postAi<Question>(`${r(id)}/questions/${qid}/final-answer/draft`),
  /** Reviewers add their input to the AI draft. */
  editFinalDraft: (id: string, qid: string, finalAnswer: string) =>
    patch<Question>(`${r(id)}/questions/${qid}/final-answer/draft`, { final_answer: finalAnswer }),
  /** Requirement owner: confirm the whole question with the (edited) AI draft. */
  confirmQuestion: (id: string, qid: string, finalAnswer: string) =>
    post<Question>(`${r(id)}/questions/${qid}/confirm-question`, { final_answer: finalAnswer }),

  agents: () => get<AgentInfo[]>('/agents'),
  runAgent: (id: string, agentKey: string) => post<AgentRun>(`${r(id)}/agent-runs`, { agent_key: agentKey }),
  agentRuns: (id: string) => get<AgentRun[]>(`${r(id)}/agent-runs`),
  agentRun: (runId: string) => get<AgentRun>(`/agent-runs/${runId}`),
  analysis: (id: string) => get<AnalysisView>(`${r(id)}/analysis`),
  askAboutFinding: (id: string, findingId: string) => post<Question>(`${r(id)}/findings/${findingId}/ask`),
  rateRun: (runId: string, rating: number) => post(`/agent-runs/${runId}/evaluations`, { rating }),

  documents: (id: string) => get<DocumentInfo[]>(`${r(id)}/documents`),
  uploadDocument: (id: string, file: File) => {
    const form = new FormData();
    form.append('file', file);
    return postAi<DocumentInfo>(`${r(id)}/documents`, form);
  },
  /** Read the stored file again after its first reading failed. */
  /** Project-level "Current system" documentation (not attached to a requirement). */
  projectDocuments: (projectId: string) => get<DocumentInfo[]>(`/projects/${projectId}/documents`),
  uploadProjectDocument: async (projectId: string, file: File, onProgress?: (percent: number) => void) => {
    const form = new FormData();
    form.append('file', file);
    const response = await api.post<DocumentInfo>(`/projects/${projectId}/documents`, form, {
      ...AI_TIMEOUT,
      onUploadProgress: (e) => { if (onProgress && e.total) onProgress(Math.round((e.loaded / e.total) * 100)); },
    });
    return response.data;
  },
  deleteDocument: async (docId: string) => { await api.delete(`/documents/${docId}`); },
  repositories: (projectId: string) => get<CodeRepository[]>(`/projects/${projectId}/repositories`),
  githubStatus: (projectId: string) => get<GitHubStatus>(`/projects/${projectId}/repositories/github`),
  /** Connects through a GitHub App installation linked to the project (the only way). */
  connectRepository: (projectId: string, body: { installation_id: number; repository: string; branch: string }) =>
    post<CodeRepository>(`/projects/${projectId}/repositories`, {
      ...body, auth_method: 'app', branch: body.branch || null, authorised: true,
    }),
  githubInstallations: (projectId: string) => get<GitHubInstallation[]>(`/projects/${projectId}/github/installations`),
  startGitHubInstallation: (projectId: string) =>
    post<{ url: string; state: string }>(`/projects/${projectId}/github/installations/start`),
  /** Sign in to GitHub to link installations of the App that already exist. */
  signInToLinkGitHub: (projectId: string) =>
    post<{ url: string; state: string }>(`/projects/${projectId}/github/installations/sign-in`),
  /** With an installation id: the one GitHub returned from installing. Without: every
   * installation of the App the person can use (404 when there is none). */
  linkGitHubInstallation: (projectId: string, body: { installation_id?: number; code: string; state: string }) =>
    post<GitHubInstallation[]>(`/projects/${projectId}/github/installations`, body),
  installationRepositories: (projectId: string, installationId: number) =>
    get<InstallationRepository[]>(`/projects/${projectId}/github/installations/${installationId}/repositories`),
  unlinkGitHubInstallation: (projectId: string, linkId: string) =>
    post<GitHubInstallation>(`/projects/${projectId}/github/installations/${linkId}/unlink`),
  analyseRepository: (repositoryId: string) => post<CodeSnapshot>(`/repositories/${repositoryId}/analyse`),
  checkRepository: (repositoryId: string) => post<CodeRepository>(`/repositories/${repositoryId}/check`),
  snapshotSymbols: (snapshotId: string, kind: string, q: string, offset: number, limit: number) =>
    get<{ items: CodeSymbol[]; total: number }>(`/snapshots/${snapshotId}/symbols`, { kind: kind || undefined, q, offset, limit }),
  snapshotDependencies: (snapshotId: string, q: string, offset: number, limit: number) =>
    get<{ items: CodeDependency[]; total: number }>(`/snapshots/${snapshotId}/dependencies`, { q, offset, limit }),
  disconnectRepository: (repositoryId: string, reason: string) =>
    post<CodeRepository>(`/repositories/${repositoryId}/disconnect`, { reason }),
  repositorySnapshots: (repositoryId: string) => get<CodeSnapshot[]>(`/repositories/${repositoryId}/snapshots`),
  snapshotFiles: (snapshotId: string, q: string, offset: number, limit: number) =>
    get<{ items: CodeFile[]; total: number }>(`/snapshots/${snapshotId}/files`, { q, offset, limit }),
  retryDocument: (docId: string) => postAi<DocumentInfo>(`/documents/${docId}/retry`),
  statements: (docId: string) => get<Statement[]>(`/documents/${docId}/statements`),
  acceptStatements: (docId: string, ids: string[]) =>
    post<{ accepted: number }>(`/documents/${docId}/statements/accept`, { statement_ids: ids }),
  rejectStatements: (docId: string, ids: string[]) =>
    post<{ rejected: number }>(`/documents/${docId}/statements/reject`, { statement_ids: ids }),

  quality: (id: string) => get<QualityReport[]>(`${r(id)}/quality`),
  versions: (id: string) => get<Version[]>(`${r(id)}/versions`),
  startChange: (id: string, reason: string) => post(`${r(id)}/changes`, { reason }),
  /** The file and the name the server gave it. Large exports may take a while. */
  exportRequirements: async (projectId: string, body: ExportRequest): Promise<{ blob: Blob; filename: string }> => {
    const res = await api.post<Blob>(`/projects/${projectId}/exports`, body, { responseType: 'blob', timeout: 120_000 });
    const name = /filename="([^"]+)"/.exec(String(res.headers['content-disposition'] ?? ''))?.[1];
    return { blob: res.data, filename: name ?? `requirements.${body.format === 'markdown' ? 'md' : body.format}` };
  },

  gate: (id: string) => get<Gate>(`${r(id)}/gate`),
  move: (id: string, toStage: string, reason: string) =>
    post<{ stage: string; status: string }>(`${r(id)}/transitions`, { to_stage: toStage, reason }),
  transitions: (id: string) => get<Transition[]>(`${r(id)}/transitions`),
  submit: (id: string, note?: string) => post<Review[]>(`${r(id)}/submit`, { note }),
  reviews: (id: string) => get<Review[]>(`${r(id)}/reviews`),
  sendForReview: (id: string, note?: string) => post<Review[]>(`${r(id)}/send-for-review`, { note }),
  decide: (id: string, reviewId: string, decision: string, comment?: string, checklist?: string[]) =>
    post<Review>(`${r(id)}/reviews/${reviewId}/decision`, { decision, comment, checklist }),
  reportMissing: (id: string, reviewId: string, body: Record<string, unknown>) =>
    post<Review>(`${r(id)}/reviews/${reviewId}/missing`, body),
  changeRequests: (id: string) => get<ChangeRequest[]>(`${r(id)}/change-requests`),
  resolveChange: (id: string, changeId: string, done: boolean, resolution?: string) =>
    post<ChangeRequest>(`${r(id)}/change-requests/${changeId}`, { done, resolution }),
  handoff: (id: string, notes?: string) => post(`${r(id)}/handoff`, { notes }),
  handoffs: (id: string) => get<Handoff[]>(`${r(id)}/handoffs`),
};
