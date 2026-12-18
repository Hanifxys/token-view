const fmtNum = (n) => Number(n || 0).toLocaleString("en-US");
const fmtCost = (c) => `$${Number(c || 0).toFixed(4)}`;
const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString() : "—");

let currentData = null;
let currentFilter = "all";

async function loadData(preferLive = false) {
  const url = preferLive ? "/api/refresh" : `data/usage.json?t=${Date.now()}`;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    currentData = await res.json();
    render();
  } catch (err) {
    if (preferLive) return loadData(false);
    document.getElementById("updatedAt").textContent = `Load error: ${err.message}`;
  }
}

function render() {
  if (!currentData) return;
  const d = currentData;
  document.getElementById("updatedAt").textContent = `Updated ${fmtDate(d.generatedAt)}`;

  const t = d.totals || {};
  document.getElementById("kpiTotal").textContent = fmtNum(t.totalTokens);
  document.getElementById("kpiSplit").textContent = `${fmtNum(t.promptTokens)} / ${fmtNum(t.completionTokens)}`;
  document.getElementById("kpiReqs").textContent = fmtNum(t.requests);
  document.getElementById("kpiCost").textContent = fmtCost(t.cost);
  document.getElementById("kpiAccts").textContent = String((d.accounts || []).filter((a) => a.active).length);

  renderAccounts();
  renderBars("modelsList", d.models || [], (m) => `${m.model} (${m.provider})`, (m) => `${fmtNum(m.totalTokens)} tok · ${m.requests} req`);
  renderBars("dailyList", d.daily || [], (x) => x.date, (x) => `${fmtNum(x.totalTokens)} tok · ${fmtCost(x.cost)}`);
  renderIdeStatus(d);
}

function renderAccounts() {
  const body = document.getElementById("accountsBody");
  const rows = (currentData.accounts || []).filter(
    (a) => currentFilter === "all" || a.client === currentFilter
  );
  body.innerHTML = rows
    .map(
      (a) => `
      <tr>
        <td><span class="pill">${a.client}</span></td>
        <td>${a.account}</td>
        <td><span class="pill ${a.active ? "ok" : "warn"}">${a.status}</span></td>
        <td class="num">${fmtNum(a.requests)}</td>
        <td class="num">${fmtNum(a.promptTokens)}</td>
        <td class="num">${fmtNum(a.completionTokens)}</td>
        <td class="num"><strong>${fmtNum(a.totalTokens)}</strong></td>
        <td class="num">${fmtCost(a.cost)}</td>
        <td>${fmtDate(a.lastUsed)}</td>
      </tr>`
    )
    .join("");
}

function renderBars(elId, items, labelFn, metaFn) {
  const el = document.getElementById(elId);
  if (!items.length) {
    el.innerHTML = '<div class="subtitle">No usage recorded yet.</div>';
    return;
  }
  const max = Math.max(...items.map((x) => x.totalTokens || 0), 1);
  el.innerHTML = items
    .map((x) => {
      const pct = Math.max(2, Math.round(((x.totalTokens || 0) / max) * 100));
      return `
        <div class="bar-row">
          <div class="bar-meta"><span>${labelFn(x)}</span><span>${metaFn(x)}</span></div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
        </div>`;
    })
    .join("");
}

function renderIdeStatus(d) {
  const agy = d.antigravity || {};
  const trae = d.trae || {};
  const gate = d.mcpGate || {};
  const cards = [
    ["AGY Conversations", fmtNum(agy.conversations)],
    ["AGY Total Steps", fmtNum(agy.steps)],
    ["Trae Plan", `${trae.plan || "—"} (v${trae.version || "?"})`],
    ["Trae Skills / MCP", `${trae.skillsCount || 0} skills · ${trae.mcpConfigured ? "MCP Ready" : "No MCP"}`],
  ];
  for (const c of gate.clients || []) {
    cards.push([`mcp-gate (${c.client})`, `${fmtNum(c.calls)} calls · ${fmtNum(c.compressedTokens)} tok`]);
  }
  document.getElementById("ideStatus").innerHTML = cards
    .map(([k, v]) => `<div class="stat-box"><div class="k">${k}</div><div class="v">${v}</div></div>`)
    .join("");
}

document.getElementById("refreshBtn").addEventListener("click", () => {
  const isLocal = location.hostname === "localhost" || location.hostname === "127.0.0.1";
  loadData(isLocal);
});

document.getElementById("clientFilters").addEventListener("click", (e) => {
  const btn = e.target.closest(".chip");
  if (!btn) return;
  document.querySelectorAll(".chip").forEach((b) => b.classList.remove("active"));
  btn.classList.add("active");
  currentFilter = btn.dataset.filter;
  renderAccounts();
});

loadData(false);
