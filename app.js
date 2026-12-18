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
  const an = d.analytics || {};
  const t = d.totals || {};
  const agy = d.antigravity || {};

  document.getElementById("updatedAt").textContent = `Updated ${fmtDate(d.generatedAt)}`;

  const gradeEl = document.getElementById("gradeBox");
  gradeEl.textContent = an.grade || "—";
  gradeEl.className = `grade-box ${an.grade || ""}`;
  document.getElementById("verdictTitle").textContent = `${an.verdict || "—"}`;
  document.getElementById("verdictDetail").textContent = an.detail || "";

  document.getElementById("kpiTotal").textContent = fmtNum(t.totalTokens);
  document.getElementById("kpiRatio").textContent = `${an.promptRatio || 0} : 1`;
  document.getElementById("kpiAvg").textContent = fmtNum(an.avgTokensPerRequest);
  document.getElementById("kpiAgyEst").textContent = `~${fmtNum(agy.estimatedTokens)}`;
  document.getElementById("kpiCost").textContent = fmtCost(t.cost);

  renderCompare(an);
  renderAccounts();
  renderBars("modelsList", d.models || [], (m) => `${m.model} (${m.provider})`, (m) => `${fmtNum(m.totalTokens)} tok · ${m.requests} req`);
  renderBars("dailyList", d.daily || [], (x) => x.date, (x) => `${fmtNum(x.totalTokens)} tok · ${fmtCost(x.cost)}`);
  renderSources(an.sources || []);
}

function renderCompare(an) {
  const opt = an.optimizerConfig || {};
  const ba = an.beforeAfter || {};
  const before = ba.before || {};
  const after = ba.after || {};
  const cards = [
    ["Skills Overhead (AGY / Trae)", `${opt.skillsBefore || 88} → ${opt.skillsAfterAgy || 15} / ${opt.skillsAfterTrae || 13}`, "−85% system prompt bloat"],
    ["MCP Response Cap (mcp-gate)", `${fmtNum(opt.mcpCapBefore || 2500)} → ${fmtNum(opt.mcpCapAfter || 1800)} tok`, "Lazy-load 24 MCP servers"],
    ["Baseline Usage (< 19 Dec)", `${fmtNum(before.totalTokens)} tok (${fmtNum(before.requests)} req)`, `Cost ${fmtCost(before.cost)}`],
    ["Post-Optimizer Usage (≥ 19 Dec)", `${fmtNum(after.totalTokens)} tok (${fmtNum(after.requests)} req)`, after.requests ? `Cost ${fmtCost(after.cost)}` : "Menunggu request baru setelah restart IDE"],
  ];
  document.getElementById("compareGrid").innerHTML = cards
    .map(([k, v, delta]) => `<div class="cmp-card"><div class="k">${k}</div><div class="v">${v}</div><div class="delta">${delta}</div></div>`)
    .join("");
}

function renderAccounts() {
  const body = document.getElementById("accountsBody");
  const rows = (currentData.accounts || []).filter((a) => currentFilter === "all" || a.client === currentFilter);
  body.innerHTML = rows
    .map(
      (a) => `
      <tr>
        <td><span class="pill">${a.client}</span></td>
        <td>${a.account}</td>
        <td><span class="pill">${a.sourceType || "—"}</span></td>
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

function renderSources(sources) {
  document.getElementById("sourcesList").innerHTML = sources
    .map(
      (s) => `
      <div class="src-item">
        <div class="src-head">
          <span>${s.name} · <span class="pill">${s.type}</span></span>
          <span class="pill ${s.status === "LIVE" ? "ok" : "warn"}">${s.status}</span>
        </div>
        <div class="src-path">${s.path}</div>
        <div class="src-note">${s.note}</div>
      </div>`
    )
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
