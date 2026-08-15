// Конфигурация через Vite env (VITE_*) с дефолтами на текущий сервер.
// Переопредели в dashboard/.env (см. .env.example). Для работы за nginx без
// порта задай VITE_AGENTS_SERVER="" — тогда запросы пойдут на тот же origin.
const stripSlash = (u) => (u || "").replace(/\/+$/, "");

export const DASHBOARD_BFF_ENABLED = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true";
export const DASHBOARD_V3 = import.meta.env.VITE_DASHBOARD_V3 === "true";
// V4 is opt-in and takes precedence over V3 when enabled; V3 stays the rollback.
export const DASHBOARD_V4 = import.meta.env.VITE_DASHBOARD_V4 === "true";
export const EXPANSION_V10 = import.meta.env.VITE_EXPANSION_V10 === "true";
export const API_BASE = stripSlash(import.meta.env.VITE_API_BASE || "/api/v1");
export const SUPABASE_URL = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? ""
  : stripSlash(import.meta.env.VITE_SUPABASE_URL || "https://ricuoztdelapexfpqsux.supabase.co");
export const SUPABASE_ANON_KEY = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? ""
  : import.meta.env.VITE_SUPABASE_ANON_KEY || "sb_publishable_f_z6goLZoPN68j2N71wX6g_r6jNjrJt";
export const AGENTS_SERVER = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? ""
  : import.meta.env.VITE_AGENTS_SERVER !== undefined
    ? stripSlash(import.meta.env.VITE_AGENTS_SERVER)
    : "http://88.218.121.108";
// N8N_URL — прямая ссылка на админку n8n (кнопки "Открыть n8n →", импорт/редактирование
// воркфлоу); порт 5678 не проксируется nginx, должен быть доступен напрямую.
export const N8N_URL = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? ""
  : import.meta.env.VITE_N8N_URL !== undefined
    ? stripSlash(import.meta.env.VITE_N8N_URL)
    : "http://88.218.121.108:5678";
// N8N_API_BASE — для fetch() из дашборда (список/старт-стоп воркфлоу). Идёт через
// nginx-прокси (/n8n-api/*, см. deploy/nginx.conf) на тот же origin — без этого
// браузер бьётся либо в закрытый файрволом порт, либо в CORS от n8n.
export const N8N_API_BASE = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? ""
  : import.meta.env.VITE_N8N_API_BASE !== undefined
    ? stripSlash(import.meta.env.VITE_N8N_API_BASE)
    : "/n8n-api";
// Legacy rollback only. The BFF build cannot read or contain the n8n key.
export const getN8nApiKey = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? () => ""
  : () => localStorage.getItem("n8n_api_key") || "";

// Bearer-токен для защищённого UBT Agents API (совпадает с AGENTS_API_TOKEN на сервере).
// Задать: localStorage.setItem('agents_api_token', 'your-token')
export const getAgentsToken = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? () => ""
  : () => localStorage.getItem("agents_api_token") || "";

// Заголовки авторизации для вызовов UBT Agents API.
export function agentsHeaders(extra = {}) {
  const token = getAgentsToken();
  return token ? { ...extra, Authorization: `Bearer ${token}` } : { ...extra };
}

const headers = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true"
  ? {}
  : {
      apikey: SUPABASE_ANON_KEY,
      Authorization: "Bearer " + SUPABASE_ANON_KEY,
    };

function fetchWithTimeout(url, options = {}, ms = 8000) {
  const ctrl = new AbortController();
  const id = setTimeout(() => ctrl.abort(), ms);
  return fetch(url, { ...options, signal: ctrl.signal }).finally(() => clearTimeout(id));
}

async function responseJson(response) {
  try { return await response.json() } catch { return null }
}

function responseProblem(response, data) {
  const error = new Error(data?.error?.message || `HTTP ${response.status}`);
  error.status = response.status;
  error.code = data?.error?.code || "request_failed";
  return error;
}

async function requireJson(response, acceptedStatuses = []) {
  const data = await responseJson(response);
  if (!response.ok && !acceptedStatuses.includes(response.status)) {
    throw responseProblem(response, data);
  }
  return data;
}

function bffFetch(path, options = {}, ms = 8000) {
  return fetchWithTimeout(
    `${API_BASE}${path}`,
    { ...options, credentials: "include" },
    ms,
  );
}

function notifySessionExpired() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("ubt:session-expired"));
  }
}

async function refreshForRetry() {
  const response = await bffFetch("/auth/refresh", { method: "POST" }, 10000);
  return response.ok;
}

async function bffFetchWithSession(path, options = {}, ms = 8000) {
  let response = await bffFetch(path, options, ms);
  if (response.status !== 401) return response;

  try {
    if (await refreshForRetry()) {
      response = await bffFetch(path, options, ms);
      if (response.status !== 401) return response;
    }
  } catch {
    // The caller receives the original 401 after the gate is notified.
  }
  notifySessionExpired();
  return response;
}

export async function getDashboardSession() {
  let response = await bffFetch("/auth/session", {}, 10000);
  if (response.status === 401) {
    try {
      if (await refreshForRetry()) {
        response = await bffFetch("/auth/session", {}, 10000);
      }
    } catch {
      return null;
    }
  }
  if (response.status === 401) return null;
  return requireJson(response);
}

export async function loginDashboard(email, password) {
  const response = await bffFetch(
    "/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    },
    15000,
  );
  return requireJson(response);
}

export async function refreshDashboardSession() {
  const response = await bffFetch("/auth/refresh", { method: "POST" }, 10000);
  return requireJson(response);
}

export async function logoutDashboard() {
  const response = await bffFetch("/auth/session", { method: "DELETE" }, 10000);
  if (!response.ok) {
    throw responseProblem(response, await responseJson(response));
  }
}

export function createIdempotencyKey() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `dashboard-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

async function dashboardDataMutation(path, method, body, ms = 20000) {
  const options = {
    method,
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": createIdempotencyKey(),
    },
  };
  if (body !== undefined) options.body = JSON.stringify(body);
  const response = await bffFetchWithSession(
    `/dashboard/data${path}`,
    options,
    ms,
  );
  return requireJson(response);
}

function workspacePath(workspaceId, suffix = "") {
  return `/workspaces/${encodeURIComponent(workspaceId)}${suffix}`;
}

async function workspaceMutation(path, method, body, ms = 20000) {
  if (!DASHBOARD_BFF_ENABLED) {
    throw new Error("Server workspace API is unavailable in legacy mode");
  }
  const options = {
    method,
    headers: {
      "Idempotency-Key": createIdempotencyKey(),
    },
  };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await bffFetchWithSession(path, options, ms);
  return requireJson(response);
}

export async function fetchWorkspaces(cursor = null, limit = 50) {
  if (!DASHBOARD_BFF_ENABLED) return { items: [], next_cursor: null };
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  const response = await bffFetchWithSession(
    `/workspaces?${params.toString()}`,
    {},
    10000,
  );
  return requireJson(response);
}

export async function fetchWorkspaceTasks(
  workspaceId,
  cursor = null,
  limit = 50,
) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  const response = await bffFetchWithSession(
    `${workspacePath(workspaceId, "/tasks")}?${params.toString()}`,
    {},
    10000,
  );
  return requireJson(response);
}

export function createWorkspaceTask(workspaceId, task) {
  return workspaceMutation(
    workspacePath(workspaceId, "/tasks"),
    "POST",
    task,
  );
}

export function approveWorkspaceTask(workspaceId, taskId, expectedVersion) {
  return workspaceMutation(
    workspacePath(
      workspaceId,
      `/tasks/${encodeURIComponent(taskId)}/approve`,
    ),
    "POST",
    { expected_version: expectedVersion },
  );
}

export function rejectWorkspaceTask(workspaceId, taskId, expectedVersion) {
  return workspaceMutation(
    workspacePath(
      workspaceId,
      `/tasks/${encodeURIComponent(taskId)}/reject`,
    ),
    "POST",
    { expected_version: expectedVersion },
  );
}

export function cancelWorkspaceTask(workspaceId, taskId, expectedVersion) {
  return workspaceMutation(
    workspacePath(
      workspaceId,
      `/tasks/${encodeURIComponent(taskId)}/cancel`,
    ),
    "POST",
    { expected_version: expectedVersion },
  );
}

export function archiveWorkspaceTask(workspaceId, taskId, expectedVersion) {
  const params = new URLSearchParams({
    expected_version: String(expectedVersion),
  });
  return workspaceMutation(
    `${workspacePath(
      workspaceId,
      `/tasks/${encodeURIComponent(taskId)}`,
    )}?${params.toString()}`,
    "DELETE",
  );
}

export async function fetchWorkspaceJobs(
  workspaceId,
  cursor = null,
  limit = 50,
) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  const response = await bffFetchWithSession(
    `${workspacePath(workspaceId, "/jobs")}?${params.toString()}`,
    {},
    10000,
  );
  return requireJson(response);
}

async function dashboardV3Read(path, ms = 10000) {
  if (!DASHBOARD_BFF_ENABLED || !DASHBOARD_V3) {
    throw new Error("Dashboard V3 server API is unavailable");
  }
  const response = await bffFetchWithSession(path, {}, ms);
  return requireJson(response);
}

export function fetchTodayV3(workspaceId) {
  return dashboardV3Read(workspacePath(workspaceId, "/today"));
}

export function fetchProjectsV3(workspaceId, limit = 100) {
  const params = new URLSearchParams({ limit: String(limit) });
  return dashboardV3Read(
    `${workspacePath(workspaceId, "/projects")}?${params.toString()}`,
  );
}

export function fetchProject360V3(workspaceId, projectId) {
  return dashboardV3Read(
    workspacePath(
      workspaceId,
      `/projects/${encodeURIComponent(projectId)}/overview`,
    ),
    15000,
  );
}

export function fetchAlertsV3(
  workspaceId,
  { projectId = null, status = null, cursor = null, limit = 25 } = {},
) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (projectId) params.set("project_id", projectId);
  if (status) params.set("status", status);
  if (cursor) params.set("cursor", cursor);
  return dashboardV3Read(
    `${workspacePath(workspaceId, "/alerts")}?${params.toString()}`,
  );
}

export function acknowledgeAlertV3(
  workspaceId,
  alertId,
  expectedVersion,
) {
  return workspaceMutation(
    workspacePath(
      workspaceId,
      `/alerts/${encodeURIComponent(alertId)}/acknowledge`,
    ),
    "POST",
    { expected_version: expectedVersion },
  );
}

export function resolveAlertV3(workspaceId, alertId, expectedVersion) {
  return workspaceMutation(
    workspacePath(
      workspaceId,
      `/alerts/${encodeURIComponent(alertId)}/resolve`,
    ),
    "POST",
    { expected_version: expectedVersion },
  );
}

export function fetchReportsV3(
  workspaceId,
  { projectId = null, cursor = null, limit = 25 } = {},
) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (projectId) params.set("project_id", projectId);
  if (cursor) params.set("cursor", cursor);
  return dashboardV3Read(
    `${workspacePath(workspaceId, "/reports")}?${params.toString()}`,
  );
}

export function fetchReportV3(workspaceId, reportId) {
  return dashboardV3Read(
    workspacePath(
      workspaceId,
      `/reports/${encodeURIComponent(reportId)}`,
    ),
  );
}

export function scheduleReportV3(workspaceId, request) {
  return workspaceMutation(
    workspacePath(workspaceId, "/reports"),
    "POST",
    request,
  );
}

export async function fetchOrchestratorThreads(
  workspaceId,
  { kind = null, projectId = null, limit = 20 } = {},
) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (kind) params.set("kind", kind);
  if (projectId) params.set("project_id", projectId);
  const response = await bffFetchWithSession(
    `${workspacePath(workspaceId, "/orchestrator/threads")}?${params}`,
    {},
    10000,
  );
  return requireJson(response);
}

export function createOrchestratorThread(workspaceId, request) {
  return workspaceMutation(
    workspacePath(workspaceId, "/orchestrator/threads"),
    "POST",
    request,
  );
}

export async function fetchOrchestratorThread(workspaceId, threadId) {
  const response = await bffFetchWithSession(
    workspacePath(
      workspaceId,
      `/orchestrator/threads/${encodeURIComponent(threadId)}`,
    ),
    {},
    10000,
  );
  return requireJson(response);
}

export function sendOrchestratorTurn(
  workspaceId,
  threadId,
  request,
) {
  return workspaceMutation(
    workspacePath(
      workspaceId,
      `/orchestrator/threads/${encodeURIComponent(threadId)}/turns`,
    ),
    "POST",
    request,
    30000,
  );
}

export function decideOrchestratorAction(
  workspaceId,
  actionId,
  decision,
  reason,
) {
  if (!["approve", "reject"].includes(decision)) {
    throw new Error("Unsupported orchestrator decision");
  }
  return workspaceMutation(
    workspacePath(
      workspaceId,
      `/orchestrator/actions/${encodeURIComponent(actionId)}/${decision}`,
    ),
    "POST",
    { expected_status: "needs_approval", reason },
  );
}

async function expansionV10Read(path, ms = 10000) {
  if (!DASHBOARD_BFF_ENABLED || !DASHBOARD_V3 || !EXPANSION_V10) {
    throw new Error("Expansion V10 server API is unavailable");
  }
  const response = await bffFetchWithSession(path, {}, ms);
  return requireJson(response);
}

export function fetchExpansionV10(workspaceId) {
  return expansionV10Read(workspacePath(workspaceId, "/expansion"), 15000);
}

async function expansionV10Mutation(path, method, body) {
  if (!DASHBOARD_BFF_ENABLED || !DASHBOARD_V3 || !EXPANSION_V10) {
    throw new Error("Expansion V10 server API is unavailable");
  }
  return workspaceMutation(path, method, body);
}

export function manageStaffMemberV10(workspaceId, authUserId, request) {
  return expansionV10Mutation(
    workspacePath(
      workspaceId,
      `/staff/${encodeURIComponent(authUserId)}`,
    ),
    "PUT",
    request,
  );
}

export function configurePlatformV10(workspaceId, platformKey, request) {
  return expansionV10Mutation(
    workspacePath(
      workspaceId,
      `/platforms/${encodeURIComponent(platformKey)}`,
    ),
    "PUT",
    request,
  );
}

export function configureDomainGroupV10(workspaceId, groupKey, request) {
  return expansionV10Mutation(
    workspacePath(
      workspaceId,
      `/domain-groups/${encodeURIComponent(groupKey)}`,
    ),
    "PUT",
    request,
  );
}

export function configureRiskProfileV10(workspaceId, profileKey, request) {
  return expansionV10Mutation(
    workspacePath(
      workspaceId,
      `/risk-profiles/${encodeURIComponent(profileKey)}`,
    ),
    "PUT",
    request,
  );
}

export function assessSaasHardeningV10(workspaceId) {
  return expansionV10Mutation(
    workspacePath(workspaceId, "/saas-hardening-assessments"),
    "POST",
  );
}

export const DASHBOARD_ACTIONS = Object.freeze({
  "/agents/run": "agents-run",
  "/accounts/parse-file": "accounts-parse-file",
  "/accounts/delete-cascade": "accounts-delete-cascade",
  "/video/delete": "video-delete",
  "/video/uniqualize": "video-uniqualize",
  "/orchestrator/chat": "orchestrator-chat",
  "/run/pipeline": "run-pipeline",
  "/run/nutra": "run-nutra",
  "/run/ubt": "run-ubt",
  "/tts": "tts",
  "/caption": "caption",
});

export async function postDashboardAction(action, payload, ms = 120000) {
  if (!Object.values(DASHBOARD_ACTIONS).includes(action)) {
    throw new Error("Unsupported dashboard action");
  }
  const response = await bffFetchWithSession(
    `/dashboard/actions/${action}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": createIdempotencyKey(),
      },
      body: JSON.stringify({ payload }),
    },
    ms,
  );
  const data = await requireJson(response);
  return data.result;
}

// Сигнализирует UI об ошибке запроса (App показывает баннер). Не ломает поток —
// функции по-прежнему возвращают безопасные дефолты.
export function notifyApiError(source, err) {
  const message = err?.name === 'AbortError' ? 'таймаут запроса' : (err?.message || String(err));
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('ubt:api-error', { detail: { source, message } }));
  }
}

const DASHBOARD_COUNT_METRICS = Object.freeze({
  "accounts|": "accounts",
  "videos|": "videos",
  "revenue_events|": "revenue-events",
  "kb_entries|&is_current=eq.true": "kb-current",
  "strategy_briefs|": "strategy-briefs",
  "accounts|&platform=eq.tiktok": "accounts-tiktok",
  "accounts|&platform=eq.facebook": "accounts-facebook",
  "accounts|&platform=eq.instagram": "accounts-instagram",
  "accounts|&platform=eq.pinterest": "accounts-pinterest",
  "videos|&parent_video_id=is.null": "videos-original",
});

const DASHBOARD_ROW_VIEWS = new Map([
  [
    "kb_entries|select=entry_key,title,category,vertical,tags,version,changed_by,created_at&is_current=eq.true&order=category.asc,entry_key.asc&limit=200",
    "kb-current-catalog",
  ],
  [
    "videos|select=id,status,storage_url,duration_sec,created_at,content_plan_id,account_id&parent_video_id=is.null&order=created_at.desc&limit=60",
    "videos-original-recent",
  ],
  [
    "content_plans|select=id,title,vertical,format&order=created_at.desc&limit=200",
    "content-plans-recent",
  ],
  [
    "accounts|select=id,platform,project_id",
    "accounts-project-map",
  ],
  [
    "vertical_configs|select=id,name&order=name.asc",
    "project-options",
  ],
  [
    "vertical_configs|select=id,name,category,config_yaml&order=created_at.asc",
    "projects",
  ],
  [
    "v_platform_engagement|select=*&order=total_impressions.desc",
    "platform-engagement",
  ],
  [
    "v_post_metrics_latest|select=*&order=fetched_at.desc&limit=20",
    "post-metrics-recent",
  ],
  [
    "revenue_events|select=net_amount&limit=10000",
    "revenue-net",
  ],
  [
    "accounts|select=id,platform,status,proxy,publer_profile_id,project_id,account_type,warming_day,warming_phase,created_at&order=created_at.desc&limit=50",
    "accounts-recent",
  ],
]);

function dashboardRowsRequest(table, query) {
  const fixed = DASHBOARD_ROW_VIEWS.get(`${table}|${query}`);
  if (fixed) return { view: fixed, params: new URLSearchParams() };

  let match = query.match(
    /^select=id,platform,status&project_id=eq\.([^&]+)&order=created_at\.asc$/,
  );
  if (table === "accounts" && match) {
    return {
      view: "accounts-by-project",
      params: new URLSearchParams({ project_id: match[1] }),
    };
  }

  match = query.match(
    /^select=id,status,storage_url,duration_sec,account_id,parent_video_id,expires_at,created_at&account_id=in\.\((.*)\)&order=created_at\.desc&limit=200$/,
  );
  if (table === "videos" && match) {
    const params = new URLSearchParams();
    for (const value of match[1].split(",")) {
      const identifier = value.match(/^"([^"]+)"$/)?.[1];
      if (!identifier) throw new Error("Unsupported dashboard data query");
      params.append("account_id", identifier);
    }
    return { view: "videos-by-accounts", params };
  }

  match = query.match(
    /^select=entry_key,title,category,vertical&is_current=eq\.true&vertical=eq\.([^&]+)&order=category\.asc,entry_key\.asc&limit=100$/,
  );
  if (table === "kb_entries" && match) {
    return {
      view: "kb-by-vertical",
      params: new URLSearchParams({ vertical: match[1] }),
    };
  }

  if (
    table === "kb_entries"
    && query === "select=entry_key,title,category,vertical&is_current=eq.true&order=created_at.desc&limit=30"
  ) {
    return { view: "kb-recent", params: new URLSearchParams() };
  }

  match = query.match(
    /^select=role,content,created_at&vertical_id=eq\.([^&]+)&order=created_at\.asc&limit=30$/,
  );
  if (table === "chat_messages" && match) {
    return {
      view: "chat-by-project",
      params: new URLSearchParams({ project_id: match[1] }),
    };
  }

  throw new Error("Unsupported dashboard data query");
}

function dashboardDataPath(kind, name, params = new URLSearchParams()) {
  const query = params.toString();
  return `/dashboard/data/${kind}/${name}${query ? `?${query}` : ""}`;
}

export async function countOf(table, filter = "") {
  try {
    if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
      const metric = DASHBOARD_COUNT_METRICS[`${table}|${filter}`];
      if (!metric) throw new Error("Unsupported dashboard count query");
      const response = await bffFetchWithSession(
        dashboardDataPath("counts", metric),
        {},
        10000,
      );
      const data = await requireJson(response);
      return data.count;
    } else {
      const res = await fetchWithTimeout(
        `${SUPABASE_URL}/rest/v1/${table}?select=id${filter}`,
        { headers: { ...headers, Prefer: "count=exact" } }
      );
      const range = res.headers.get("content-range");
      return range ? parseInt(range.split("/")[1] || "0", 10) : 0;
    }
  } catch (e) { notifyApiError(`count:${table}`, e); return 0; }
}

export async function fetchRows(table, query) {
  try {
    if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
      const request = dashboardRowsRequest(table, query);
      const response = await bffFetchWithSession(
        dashboardDataPath("rows", request.view, request.params),
        {},
        15000,
      );
      const data = await requireJson(response);
      return data.rows || [];
    } else {
      const res = await fetchWithTimeout(`${SUPABASE_URL}/rest/v1/${table}?${query}`, { headers });
      return res.ok ? await res.json() : [];
    }
  } catch (e) { notifyApiError(`fetch:${table}`, e); return []; }
}

// Сумма по столбцу через серверный aggregate PostgREST с fallback на клиентский
// подсчёт (если агрегаты не включены в проекте Supabase).
export async function sumColumn(table, column, filter = "") {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    try {
      if (table !== "revenue_events" || column !== "net_amount" || filter) {
        throw new Error("Unsupported dashboard sum query");
      }
      const response = await bffFetchWithSession(
        dashboardDataPath("sums", "revenue-net"),
        {},
        15000,
      );
      const data = await requireJson(response);
      return Number(data.total) || 0;
    } catch (e) {
      notifyApiError(`sum:${table}`, e);
      return 0;
    }
  } else {
    try {
      const res = await fetchWithTimeout(
        `${SUPABASE_URL}/rest/v1/${table}?select=total:${column}.sum()${filter}`,
        { headers }
      );
      if (res.ok) {
        const data = await res.json();
        const total = data?.[0]?.total;
        if (total !== undefined && total !== null) return parseFloat(total) || 0;
      }
    } catch (e) {
      notifyApiError(`sum:${table}`, e);
    }
    // Legacy rollback: aggregate may be disabled, so sum the bounded row set.
    const rows = await fetchRows(table, `select=${column}&limit=10000${filter}`);
    return (rows || []).reduce((s, r) => s + (parseFloat(r[column]) || 0), 0);
  }
}

export async function checkHealth() {
  try {
    if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
      const response = await bffFetchWithSession("/dashboard/health", {}, 10000);
      const data = await requireJson(response, [503]);
      return data?.dependencies || null;
    } else {
      const res = await fetchWithTimeout(
        `${AGENTS_SERVER}/health/check-all`,
        { headers: agentsHeaders() },
        10000
      );
      return res.ok ? await res.json() : null;
    }
  } catch { return null; }
}

export async function getEnvironmentStatus() {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    const response = await bffFetchWithSession("/dashboard/environment", {}, 10000);
    const data = await requireJson(response);
    return data.configured;
  } else {
    const res = await fetchWithTimeout(
      `${AGENTS_SERVER}/health/env`,
      { headers: agentsHeaders() },
      10000
    );
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }
}

export async function runAgentAPI(agent, params) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return postDashboardAction("agents-run", { agent, params });
  } else {
    const res = await fetchWithTimeout(
      `${AGENTS_SERVER}/agents/run`,
      {
        method: "POST",
        headers: agentsHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ agent, params }),
      },
      120000
    );
    if (!res.ok) {
      const text = await res.text().catch(() => `HTTP ${res.status}`);
      throw new Error(text || `HTTP ${res.status}`);
    }
    return res.json();
  }
}

// Обобщённый POST на защищённый Agents API (для роутов вне /agents/run).
export async function postAgents(path, body, ms = 120000) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    const action = DASHBOARD_ACTIONS[path];
    if (!action) throw new Error("Unsupported dashboard action");
    return postDashboardAction(action, body, ms);
  } else {
    const res = await fetchWithTimeout(
      `${AGENTS_SERVER}${path}`,
      {
        method: "POST",
        headers: agentsHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(body),
      },
      ms
    );
    if (!res.ok) {
      const text = await res.text().catch(() => `HTTP ${res.status}`);
      throw new Error(text || `HTTP ${res.status}`);
    }
    return res.json();
  }
}

export async function fetchN8nWorkflows() {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    try {
      const response = await bffFetchWithSession(
        "/dashboard/n8n/workflows",
        {},
        10000,
      );
      const data = await requireJson(response);
      return { error: null, workflows: data.workflows || [] };
    } catch (error) {
      return { error: error.message, workflows: [] };
    }
  } else {
    const key = getN8nApiKey();
    if (!key) return { error: 'no_key', workflows: [] };
    try {
      const res = await fetchWithTimeout(
        `${N8N_API_BASE}/api/v1/workflows`,
        { headers: { 'X-N8N-API-KEY': key } },
        8000
      );
      if (!res.ok) return { error: `HTTP ${res.status}`, workflows: [] };
      const data = await res.json();
      return { error: null, workflows: data.data || [] };
    } catch (e) {
      return { error: e.message, workflows: [] };
    }
  }
}

export async function toggleN8nWorkflow(id, active) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    const operation = active ? "activate" : "deactivate";
    const response = await bffFetchWithSession(
      `/dashboard/n8n/workflows/${encodeURIComponent(id)}/${operation}`,
      {
        method: "POST",
        headers: { "Idempotency-Key": createIdempotencyKey() },
      },
      10000,
    );
    return requireJson(response);
  } else {
    const key = getN8nApiKey();
    if (!key) throw new Error('no_key');
    const res = await fetchWithTimeout(
      `${N8N_API_BASE}/api/v1/workflows/${id}/${active ? 'activate' : 'deactivate'}`,
      { method: 'POST', headers: { 'X-N8N-API-KEY': key } },
      8000
    );
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }
}

export async function insertRows(table, body, prefer = "return=minimal") {
  const res = await fetchWithTimeout(
    `${SUPABASE_URL}/rest/v1/${table}`,
    {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json", Prefer: prefer },
      body: JSON.stringify(body),
    },
    20000
  );
  if (!res.ok) throw new Error(await res.text());
  return res;
}

// Удаляет строку по id (PK-колонка по умолчанию "id" — переопредели для
// таблиц с текстовым PK другого имени через idColumn).
export async function deleteRow(table, id, idColumn = "id") {
  const res = await fetchWithTimeout(
    `${SUPABASE_URL}/rest/v1/${table}?${idColumn}=eq.${encodeURIComponent(id)}`,
    { method: "DELETE", headers },
    20000
  );
  if (!res.ok) throw new Error(await res.text());
  return res;
}

// Массовое обновление: PATCH по произвольному PostgREST-фильтру
// (напр. `id=in.("a","b","c")`).
export async function patchWhere(table, filterQuery, body) {
  const res = await fetchWithTimeout(
    `${SUPABASE_URL}/rest/v1/${table}?${filterQuery}`,
    {
      method: "PATCH",
      headers: { ...headers, "Content-Type": "application/json", Prefer: "return=minimal" },
      body: JSON.stringify(body),
    },
    20000
  );
  if (!res.ok) throw new Error(await res.text());
  return res;
}

export async function createDashboardAccount(account) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return dashboardDataMutation("/accounts", "POST", account);
  } else {
    return insertRows("accounts", account);
  }
}

export async function importDashboardAccounts(accounts) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return dashboardDataMutation("/accounts/import", "POST", { accounts });
  } else {
    return insertRows(
      "accounts",
      accounts,
      "return=minimal,resolution=ignore-duplicates",
    );
  }
}

export async function assignDashboardAccounts(accountIds, projectId) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return dashboardDataMutation("/accounts/assignment", "PATCH", {
      account_ids: accountIds,
      project_id: projectId || null,
    });
  } else {
    const ids = accountIds.map(id => `"${id}"`).join(",");
    return patchWhere(
      "accounts",
      `id=in.(${ids})`,
      { project_id: projectId || null },
    );
  }
}

export async function deleteDashboardAccount(accountId) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return dashboardDataMutation(
      `/accounts/${encodeURIComponent(accountId)}`,
      "DELETE",
    );
  } else {
    return deleteRow("accounts", accountId);
  }
}

export async function createDashboardProject(project) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return dashboardDataMutation("/projects", "POST", {
      name: project.name,
      category: project.category,
    });
  } else {
    return insertRows("vertical_configs", {
      ...project,
      config_yaml: project.config_yaml || {},
    });
  }
}

export async function renameDashboardProject(projectId, name) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return dashboardDataMutation(
      `/projects/${encodeURIComponent(projectId)}`,
      "PATCH",
      { name },
    );
  } else {
    return patchWhere(
      "vertical_configs",
      `id=eq.${encodeURIComponent(projectId)}`,
      { name },
    );
  }
}

export async function deleteDashboardProject(projectId) {
  if (import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true") {
    return dashboardDataMutation(
      `/projects/${encodeURIComponent(projectId)}`,
      "DELETE",
    );
  } else {
    return deleteRow("vertical_configs", projectId);
  }
}
