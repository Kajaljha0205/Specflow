export interface ApiProblemDetail {
  type?: string;
  title: string;
  status: number;
  detail?: string;
}

export class ApiError extends Error {
  status: number;
  detail?: string;

  constructor(problem: ApiProblemDetail) {
    super(problem.detail || problem.title || `API Error (${problem.status})`);
    this.name = "ApiError";
    this.status = problem.status;
    this.detail = problem.detail;
  }
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const SESSION_STORAGE_KEY = "specflow_session_token";

export function getStoredSessionToken(): string | null {
  if (typeof window === "undefined") return null;
  // Capture #session=<token> handed off from OAuth callback (enables iOS/mobile login where 3P cookies are blocked)
  const hash = window.location.hash || "";
  if (hash.startsWith("#session=")) {
    const token = decodeURIComponent(hash.slice("#session=".length)).trim();
    if (token) {
      try {
        window.localStorage.setItem(SESSION_STORAGE_KEY, token);
      } catch {
        // ignore storage quota errors
      }
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      return token;
    }
  }
  try {
    return window.localStorage.getItem(SESSION_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function clearStoredSessionToken(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(SESSION_STORAGE_KEY);
  } catch {
    // ignore
  }
}

function withDownloadToken(url: string): string {
  const token = getStoredSessionToken();
  if (!token) return url;
  const sep = url.includes("?") ? "&" : "?";
  return `${url}${sep}token=${encodeURIComponent(token)}`;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getStoredSessionToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let problem: ApiProblemDetail = {
      title: response.statusText || "Request Failed",
      status: response.status,
    };
    try {
      const body = (await response.json()) as Partial<ApiProblemDetail>;
      problem = {
        type: body.type,
        title: body.title || problem.title,
        status: body.status ?? response.status,
        detail: body.detail,
      };
    } catch {
      // Non-JSON error body
    }
    throw new ApiError(problem);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  database: "connected" | "disconnected";
  version: string;
}

export interface UserProfile {
  user_id: string;
  email: string;
  display_name: string;
  theme_preference: "light" | "dark";
  granted_oauth_scopes: string[];
  has_google_docs_scope: boolean;
  has_google_slides_scope: boolean;
}

export interface AuthConfig {
  google_oauth_configured: boolean;
  dev_auth_bypass_enabled: boolean;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/api/health");
}

export function fetchAuthConfig(): Promise<AuthConfig> {
  return apiRequest<AuthConfig>("/api/auth/config");
}

export function fetchCurrentUser(): Promise<UserProfile> {
  return apiRequest<UserProfile>("/api/auth/me");
}

export function devLogin(): Promise<UserProfile> {
  return apiRequest<UserProfile>("/api/auth/dev-login", { method: "POST" });
}

export async function logoutUser(): Promise<void> {
  clearStoredSessionToken();
  return apiRequest<void>("/api/auth/logout", { method: "POST" });
}

export type LLMProviderId = "gemini" | "claude" | "gpt";

export interface ProjectItem {
  project_id: string;
  name: string;
  created_at: string;
  updated_at: string;
}

export interface LLMKeyStatus {
  provider: LLMProviderId;
  configured: boolean;
  masked_key: string | null;
}

export interface JiraCredentialStatus {
  connected: boolean;
  site_url: string | null;
  email: string | null;
  masked_token: string | null;
  last_project_key: string | null;
}

export interface CredentialsSummary {
  llm: Record<LLMProviderId, LLMKeyStatus>;
  jira: JiraCredentialStatus;
}

export interface ProviderUsageSummary {
  provider: string;
  prompts: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
}

export interface UsageSummary {
  range: "month" | "all";
  total_prompts: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cost_usd: number;
  by_provider: Record<string, ProviderUsageSummary>;
}

export function getGoogleLoginUrl(): string {
  return `${API_BASE_URL}/api/auth/google/login`;
}

export function updateUserPreferences(
  theme_preference: "light" | "dark"
): Promise<UserProfile> {
  return apiRequest<UserProfile>("/api/users/me/preferences", {
    method: "PATCH",
    body: JSON.stringify({ theme_preference }),
  });
}

export function listProjects(): Promise<ProjectItem[]> {
  return apiRequest<ProjectItem[]>("/api/projects");
}

export function createProject(name: string): Promise<ProjectItem> {
  return apiRequest<ProjectItem>("/api/projects", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}

export function renameProject(projectId: string, name: string): Promise<ProjectItem> {
  return apiRequest<ProjectItem>(`/api/projects/${projectId}`, {
    method: "PATCH",
    body: JSON.stringify({ name }),
  });
}

export function deleteProject(projectId: string): Promise<void> {
  return apiRequest<void>(`/api/projects/${projectId}`, {
    method: "DELETE",
  });
}

export function createSampleProject(): Promise<ProjectItem> {
  return apiRequest<ProjectItem>("/api/projects/sample", {
    method: "POST",
  });
}

export function fetchCredentialsStatus(): Promise<CredentialsSummary> {
  return apiRequest<CredentialsSummary>("/api/credentials/llm");
}

export function saveLlmKey(provider: LLMProviderId, apiKey: string): Promise<LLMKeyStatus> {
  return apiRequest<LLMKeyStatus>(`/api/credentials/llm/${provider}`, {
    method: "PUT",
    body: JSON.stringify({ api_key: apiKey }),
  });
}

export function removeLlmKey(provider: LLMProviderId): Promise<void> {
  return apiRequest<void>(`/api/credentials/llm/${provider}`, {
    method: "DELETE",
  });
}

export function disconnectJira(): Promise<void> {
  return apiRequest<void>("/api/credentials/jira", {
    method: "DELETE",
  });
}

export interface PRDVersionItem {
  version_id: string;
  project_id: string;
  version_number: number;
  content_markdown: string;
  model_used: string;
  chat_history: Array<{
    role?: string;
    prompt?: string;
    reference_filename?: string | null;
    version?: number;
    model?: string;
    validation_passed?: boolean;
    validation_errors?: string[];
  }>;
  created_at: string;
}

export interface ReferenceUploadResult {
  filename: string;
  extension: string;
  char_count: number;
  truncated: boolean;
  extracted_text: string;
}

export function fetchUsageSummary(range: "month" | "all"): Promise<UsageSummary> {
  return apiRequest<UsageSummary>(`/api/usage?range=${range}`);
}

export function listPrdVersions(projectId: string): Promise<PRDVersionItem[]> {
  return apiRequest<PRDVersionItem[]>(`/api/projects/${projectId}/prds`);
}

export function uploadPrdReference(
  projectId: string,
  file: File
): Promise<ReferenceUploadResult> {
  const form = new FormData();
  form.append("file", file);
  return apiRequest<ReferenceUploadResult>(
    `/api/projects/${projectId}/prds/upload-reference`,
    { method: "POST", body: form }
  );
}

export function getPrdLocalExportUrl(
  projectId: string,
  versionNumber: number,
  format: "md" | "docx" | "pdf"
): string {
  return withDownloadToken(
    `${API_BASE_URL}/api/projects/${projectId}/prds/${versionNumber}/export?format=${format}`
  );
}

export interface MockupVersionItem {
  mockup_id: string;
  project_id: string;
  prd_version_id: string | null;
  uploaded_filename: string | null;
  version_number: number;
  html_content: string;
  sandboxed_html: string;
  screen_list_json: Array<{ id: string; title: string }>;
  chat_history: Array<{
    role?: string;
    prompt?: string;
    version?: number;
    model?: string;
    validation_passed?: boolean;
    validation_errors?: string[];
  }>;
  model_used: string;
  created_at: string;
}

export function listMockupVersions(projectId: string): Promise<MockupVersionItem[]> {
  return apiRequest<MockupVersionItem[]>(`/api/projects/${projectId}/mockups`);
}

export function uploadPrdForMockup(
  projectId: string,
  file: File
): Promise<{ filename: string; extension: string; char_count: number; extracted_text: string }> {
  const form = new FormData();
  form.append("file", file);
  return apiRequest(`/api/projects/${projectId}/mockups/upload-prd`, {
    method: "POST",
    body: form,
  });
}

export function getMockupHtmlExportUrl(projectId: string, versionNumber: number): string {
  return withDownloadToken(
    `${API_BASE_URL}/api/projects/${projectId}/mockups/${versionNumber}/export/html`
  );
}

export interface TaskStorySummary {
  id: string;
  title: string;
  priority: string;
  points: number;
  tag: string;
  tasks_count: number;
  task_summary: string;
}

export interface TaskEpicSummary {
  id: string;
  title: string;
  priority: string;
  stories_count: number;
  tasks_count: number;
  stories: TaskStorySummary[];
}

export interface TaskBatchSummaryItem {
  batch_id: string;
  project_id: string;
  prd_version_id: string | null;
  mockup_id: string | null;
  uploaded_filename: string | null;
  version_number: number;
  model_used: string;
  summary: {
    total_epics: number;
    total_stories: number;
    total_tasks: number;
    total_points: number;
    epics: TaskEpicSummary[];
  };
  jira_sync_metadata: {
    project_key?: string;
    created_count?: number;
    failed_count?: number;
  } | null;
  chat_history: Array<{
    prompt?: string;
    version?: number;
    model?: string;
    validation_passed?: boolean;
    validation_errors?: string[];
  }>;
  created_at: string;
}

export interface JiraProjectOption {
  key: string;
  name: string;
}

export function listTaskBatches(projectId: string): Promise<TaskBatchSummaryItem[]> {
  return apiRequest<TaskBatchSummaryItem[]>(`/api/projects/${projectId}/tasks`);
}

export function uploadPrdForTasks(
  projectId: string,
  file: File
): Promise<{ filename: string; extension: string; char_count: number; extracted_text: string }> {
  const form = new FormData();
  form.append("file", file);
  return apiRequest(`/api/projects/${projectId}/tasks/upload-prd`, {
    method: "POST",
    body: form,
  });
}

export function getTasksXlsxExportUrl(projectId: string, versionNumber: number): string {
  return withDownloadToken(
    `${API_BASE_URL}/api/projects/${projectId}/tasks/${versionNumber}/export/xlsx`
  );
}

export function connectJiraAccount(payload: {
  site_url: string;
  email: string;
  api_token: string;
}): Promise<{ connected: boolean; site_url: string; projects: JiraProjectOption[] }> {
  return apiRequest("/api/integrations/jira/connect", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchCachedJiraProjects(): Promise<{
  site_url: string;
  last_project_key: string | null;
  projects: JiraProjectOption[];
}> {
  return apiRequest("/api/integrations/jira/projects");
}

export interface SlideItem {
  type: "title" | "problem" | "solution" | "roadmap" | "risks" | "custom";
  tag?: string;
  title: string;
  subtitle?: string;
  metrics?: Array<{ label: string; value: string }>;
  bullets?: string[];
  callout?: { value: string; label: string };
  cards?: Array<{ title: string; desc: string }>;
  phases?: Array<{ phase: string; title: string; desc: string }>;
  risks?: Array<{ risk: string; mitigation: string }>;
  ask?: string;
}

export interface PresentationVersionItem {
  presentation_id: string;
  project_id: string;
  prd_version_id: string | null;
  uploaded_filename: string | null;
  version_number: number;
  slides_json: SlideItem[];
  export_status: { google_slides_url?: string } | null;
  chat_history: Array<{
    prompt?: string;
    version?: number;
    model?: string;
    validation_passed?: boolean;
    validation_errors?: string[];
  }>;
  model_used: string;
  created_at: string;
}

export function listPresentations(projectId: string): Promise<PresentationVersionItem[]> {
  return apiRequest<PresentationVersionItem[]>(`/api/projects/${projectId}/presentations`);
}

export function uploadPrdForSlides(
  projectId: string,
  file: File
): Promise<{ filename: string; extension: string; char_count: number; extracted_text: string }> {
  const form = new FormData();
  form.append("file", file);
  return apiRequest(`/api/projects/${projectId}/presentations/upload-prd`, {
    method: "POST",
    body: form,
  });
}

export function getSlidesPptxExportUrl(projectId: string, versionNumber: number): string {
  return withDownloadToken(
    `${API_BASE_URL}/api/projects/${projectId}/presentations/${versionNumber}/export/pptx`
  );
}

export async function exportSlidesGoogleSlides(
  projectId: string,
  versionNumber: number
): Promise<{ slides_url?: string; requires_oauth?: boolean; consent_url?: string; detail?: string }> {
  const resp = await fetch(
    `${API_BASE_URL}/api/projects/${projectId}/presentations/${versionNumber}/export/gslides`,
    { method: "POST", credentials: "include" }
  );
  const data = (await resp.json()) as {
    slides_url?: string;
    requires_oauth?: boolean;
    consent_url?: string;
    detail?: string;
  };
  if (resp.status === 403 && data.requires_oauth && data.consent_url) {
    return {
      requires_oauth: true,
      consent_url: `${API_BASE_URL}${data.consent_url}`,
      detail: data.detail,
    };
  }
  if (!resp.ok) {
    throw new Error(data.detail || "Google Slides export failed");
  }
  return data;
}

export function syncTasksToJira(
  projectId: string,
  versionNumber: number,
  jiraProjectKey: string
): Promise<{
  project_key: string;
  created_count: number;
  failed_count: number;
  errors: string[];
}> {
  return apiRequest(`/api/projects/${projectId}/tasks/${versionNumber}/sync/jira`, {
    method: "POST",
    body: JSON.stringify({ jira_project_key: jiraProjectKey }),
  });
}

export async function downloadMockupPngBundle(
  projectId: string,
  versionNumber: number
): Promise<void> {
  const resp = await fetch(
    `${API_BASE_URL}/api/projects/${projectId}/mockups/${versionNumber}/export/png`,
    { method: "POST", credentials: "include" }
  );
  if (!resp.ok) {
    let detail = `PNG export failed (${resp.status})`;
    try {
      const err = (await resp.json()) as { detail?: string };
      if (err.detail) detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  const blob = await resp.blob();
  const cd = resp.headers.get("content-disposition") || "";
  const match = cd.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : `mockup-v${versionNumber}.png`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function exportPrdGoogleDocs(
  projectId: string,
  versionNumber: number
): Promise<{ doc_url?: string; requires_oauth?: boolean; consent_url?: string; detail?: string }> {
  const resp = await fetch(
    `${API_BASE_URL}/api/projects/${projectId}/prds/${versionNumber}/export/gdocs`,
    { method: "POST", credentials: "include" }
  );
  const data = (await resp.json()) as {
    doc_url?: string;
    requires_oauth?: boolean;
    consent_url?: string;
    detail?: string;
  };
  if (resp.status === 403 && data.requires_oauth && data.consent_url) {
    return {
      requires_oauth: true,
      consent_url: `${API_BASE_URL}${data.consent_url}`,
      detail: data.detail,
    };
  }
  if (!resp.ok) {
    throw new Error(data.detail || "Google Docs export failed");
  }
  return data;
}
