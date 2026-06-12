const BASE = "/api";

function getToken() {
  return localStorage.getItem('token');
}

async function req(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...options.headers,
  };
  const token = getToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const res = await fetch(BASE + path, { ...options, headers });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const j = await res.json();
      msg = j.detail || msg;
    } catch {}
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  health: () => req("/health"),
  diagnostics: () => req("/diagnostics"),
  connect: (body) => req("/connect", { method: "POST", body: JSON.stringify(body) }),
  profiles: () => req("/profiles"),
  makeTriplets: (body) => req("/triplets", { method: "POST", body: JSON.stringify(body) }),
  listTriplets: (tf) => req(`/triplets${tf ? `?timeframe=${tf}` : ''}`),
  atoms: (symbol) => req(`/atoms/${encodeURIComponent(symbol)}`),
  fetchData: (body) => req("/fetch", { method: "POST", body: JSON.stringify(body) }),
  signals: (body) => req("/signals", { method: "POST", body: JSON.stringify(body) }),
  ict: (body) => req("/ict", { method: "POST", body: JSON.stringify(body) }),
  decision: (body) => req("/decision", { method: "POST", body: JSON.stringify(body) }),
  defaultPrompt: () => req("/report/default_prompt"),
  report: (body) => req("/report", { method: "POST", body: JSON.stringify(body) }),
  grok: (body) => req("/grok", { method: "POST", body: JSON.stringify(body) }),
  sessions: () => req("/sessions"),
  providers: () => req("/providers"),
  backtestRange: (body) => req("/backtest/range", { method: "POST", body: JSON.stringify(body) }),
  backtestRun: (body) => req("/backtest/run", { method: "POST", body: JSON.stringify(body) }),
  backtestReport: () => req("/backtest/report", { method: "POST", body: "{}" }),
  getTableData: (tableName, limit = 100, offset = 0) =>
    req(`/db/table/${tableName}?limit=${limit}&offset=${offset}`),
  fetchYahooAtom: (atomId, start, end, interval = '1d') =>
    req(`/data/fetch/yahoo/${atomId}?start=${start}&end=${end}&interval=${interval}`),
  fetchMT5Atom: (atomId, timeframe, start, end) =>
    req(`/data/fetch/mt5/${atomId}?timeframe=${timeframe}&start=${start}&end=${end}`),
  fetchCotAtom: (atomId, start, end) =>
    req(`/data/fetch/cot/${atomId}?start=${start}&end=${end}`),
  fetchTripletData: (tripletId, start, end) =>
    req(`/data/fetch/triplet/${tripletId}?start=${start}&end=${end}`),

  saveWaitingTrade: (body) => req("/waiting-trades", { method: "POST", body: JSON.stringify(body) }),
getWaitingTrades: () => req("/waiting-trades"),
deleteWaitingTrade: (id) => req(`/waiting-trades/${id}`, { method: "DELETE" }),
checkWaitingTrades: () => req("/check-waiting-trades", { method: "POST" }),

localBacktest: (body) => req("/local-backtest", { method: "POST", body: JSON.stringify(body) }),
};