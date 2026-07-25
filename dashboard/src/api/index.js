// Конфигурация через Vite env (VITE_*) с дефолтами на текущий сервер.
// Переопредели в dashboard/.env (см. .env.example). Для работы за nginx без
// порта задай VITE_AGENTS_SERVER="" — тогда запросы пойдут на тот же origin.
const env = import.meta.env;
const stripSlash = (u) => (u || "").replace(/\/+$/, "");

export const DASHBOARD_BFF_ENABLED = import.meta.env.VITE_DASHBOARD_BFF_ENABLED === "true";
export const API_BASE = stripSlash(env.VITE_API_BASE || "/api/v1");
export const SUPABASE_URL = stripSlash(env.VITE_SUPABASE_URL || "https://ricuoztdelapexfpqsux.supabase.co");
export const SUPABASE_ANON_KEY = env.VITE_SUPABASE_ANON_KEY || "sb_publishable_f_z6goLZoPN68j2N71wX6g_r6jNjrJt";
const LEGACY_AGENTS_SERVER = env.VITE_AGENTS_SERVER !== undefined ? stripSlash(env.VITE_AGENTS_SERVER) : "http://88.218.121.108";
export const AGENTS_SERVER = DASHBOARD_BFF_ENABLED ? "" : LEGACY_AGENTS_SERVER;
// N8N_URL — прямая ссылка на админку n8n (кнопки "Открыть n8n →", импорт/редактирование
// воркфлоу); порт 5678 не проксируется nginx, должен быть доступен напрямую.
const LEGACY_N8N_URL = env.VITE_N8N_URL !== undefined ? stripSlash(env.VITE_N8N_URL) : "http://88.218.121.108:5678";
export const N8N_URL = DASHBOARD_BFF_ENABLED ? "" : LEGACY_N8N_URL;
// N8N_API_BASE — для fetch() из дашборда (список/старт-стоп воркфлоу). Идёт через
// nginx-прокси (/n8n-api/*, см. deploy/nginx.conf) на тот же origin — без этого
// браузер бьётся либо в закрытый файрволом порт, либо в CORS от n8n.
export const N8N_API_BASE = env.VITE_N8N_API_BASE !== undefined ? stripSlash(env.VITE_N8N_API_BASE) : "/n8n-api";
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

const headers = {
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

export async function countOf(table, filter = "") {
  try {
    const res = await fetchWithTimeout(
      `${SUPABASE_URL}/rest/v1/${table}?select=id${filter}`,
      { headers: { ...headers, Prefer: "count=exact" } }
    );
    const range = res.headers.get("content-range");
    return range ? parseInt(range.split("/")[1] || "0", 10) : 0;
  } catch (e) { notifyApiError(`count:${table}`, e); return 0; }
}

export async function fetchRows(table, query) {
  try {
    const res = await fetchWithTimeout(`${SUPABASE_URL}/rest/v1/${table}?${query}`, { headers });
    return res.ok ? await res.json() : [];
  } catch (e) { notifyApiError(`fetch:${table}`, e); return []; }
}

// Сумма по столбцу через серверный aggregate PostgREST с fallback на клиентский
// подсчёт (если агрегаты не включены в проекте Supabase).
export async function sumColumn(table, column, filter = "") {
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
  } catch (e) { notifyApiError(`sum:${table}`, e); }
  // Fallback: тянем столбец и суммируем на клиенте (ограничено 10k)
  const rows = await fetchRows(table, `select=${column}&limit=10000${filter}`);
  return (rows || []).reduce((s, r) => s + (parseFloat(r[column]) || 0), 0);
}

export async function checkHealth() {
  try {
    if (DASHBOARD_BFF_ENABLED) {
      const response = await bffFetchWithSession("/dashboard/health", {}, 10000);
      const data = await requireJson(response, [503]);
      return data?.dependencies || null;
    }
    const res = await fetchWithTimeout(
      `${AGENTS_SERVER}/health/check-all`,
      { headers: agentsHeaders() },
      10000
    );
    return res.ok ? await res.json() : null;
  } catch { return null; }
}

export async function getEnvironmentStatus() {
  if (DASHBOARD_BFF_ENABLED) {
    const response = await bffFetchWithSession("/dashboard/environment", {}, 10000);
    const data = await requireJson(response);
    return data.configured;
  }
  const res = await fetchWithTimeout(
    `${AGENTS_SERVER}/health/env`,
    { headers: agentsHeaders() },
    10000
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function runAgentAPI(agent, params) {
  if (DASHBOARD_BFF_ENABLED) {
    return postDashboardAction("agents-run", { agent, params });
  }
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

// Обобщённый POST на защищённый Agents API (для роутов вне /agents/run).
export async function postAgents(path, body, ms = 120000) {
  if (DASHBOARD_BFF_ENABLED) {
    const action = DASHBOARD_ACTIONS[path];
    if (!action) throw new Error("Unsupported dashboard action");
    return postDashboardAction(action, body, ms);
  }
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

export async function fetchN8nWorkflows() {
  if (DASHBOARD_BFF_ENABLED) {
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
  }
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

export async function toggleN8nWorkflow(id, active) {
  if (DASHBOARD_BFF_ENABLED) {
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
  }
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
