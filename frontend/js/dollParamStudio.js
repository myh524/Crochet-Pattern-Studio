/**
 * Crochet Pattern Studio — 素体参数工坊 (Parametric Anatomical Doll Studio)
 * Zero-build native ES Module. Side-by-side live parameter tuning with 3D preview.
 */

const PART_TABS = [
  { key: "leg", label: "腿 leg", desc: "足底 → 脚踝 → 小腿 → 大腿" },
  { key: "body", label: "躯干 body", desc: "双腿合圈 → 臀 → 腰 → 胸肩 → 颈口" },
  { key: "arm", label: "手臂 arm", desc: "手掌 → 手腕 → 上臂" },
  { key: "head", label: "头部 head", desc: "头顶 → 腮部 → 下颌颈口" },
];

const studioState = {
  loaded: false,
  isOpen: false,
  generating: false,
  presets: [],
  presetsById: {},
  schemaByKey: {},
  skinSwatches: [],
  params: null,
  activePartTab: "leg",
  inPlace: true,
  boundOrderId: null,
  lastResult: null,
  lastError: null,
};

function escapeHtml(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

function getHost() {
  return document.getElementById("doll-param-studio-host");
}

function getFieldHelp(key, fallback = "") {
  const s = studioState.schemaByKey[key];
  return (s && s.description) || fallback;
}

function recommendedArmJoinK(armEndSt, style) {
  const n = Math.max(4, Number(armEndSt) || 8);
  if (style === "flat_double") {
    return Math.max(2, Math.floor(n / 2));
  }
  return Math.max(2, Math.min(n - 2, Math.round(n * 0.3)));
}

function interpStationStitches(stations, roundNum) {
  if (!stations || !stations.length) return 0;
  if (roundNum <= Number(stations[0][0])) return Number(stations[0][1]) || 0;
  const last = stations[stations.length - 1];
  if (roundNum >= Number(last[0])) return Number(last[1]) || 0;
  for (let i = 0; i < stations.length - 1; i++) {
    const r0 = Number(stations[i][0]);
    const s0 = Number(stations[i][1]);
    const r1 = Number(stations[i + 1][0]);
    const s1 = Number(stations[i + 1][1]);
    if (r0 === roundNum) return s0;
    if (r1 === roundNum) return s1;
    if (r0 < roundNum && roundNum < r1) {
      const t = (roundNum - r0) / (r1 - r0);
      return Math.round(s0 + (s1 - s0) * t);
    }
  }
  return Number(last[1]) || 0;
}

function syncShoulderStationsForStyle(p) {
  if (!p || !p.auto_sync_shoulder || !p.body || p.body.length < 2 || !p.arm || !p.arm.length) {
    return [];
  }
  const notices = [];
  const shoulder = Number(p.shoulder) || 2;
  const rWrap = shoulder + 1;
  const armEndSt = Number(p.arm[p.arm.length - 1][1]) || 8;
  const k = Number(p.k) || 2;

  if (p.style === "flat_double") {
    const idx = p.body.findIndex((row) => Number(row[0]) === rWrap);
    if (idx > 0 && idx < p.body.length - 1) {
      const mShoulder = interpStationStitches(p.body, shoulder);
      const sWrap = Number(p.body[idx][1]);
      const sNext = Number(p.body[idx + 1][1]);
      if (sWrap > mShoulder && sWrap > sNext) {
        p.body.splice(idx, 1);
        notices.push(`已自动移除躯干 R${rWrap} 残留绕臂峰点（${sWrap} 针）`);
      }
    }
  } else if (p.style === "sleeve_wrap") {
    const bodyLastR = Number(p.body[p.body.length - 1][0]) || 2;
    if (rWrap < bodyLastR) {
      const mShoulder = interpStationStitches(p.body, shoulder);
      const mergedIn = mShoulder + 2 * (armEndSt - 2 * k);
      const idx = p.body.findIndex((row) => Number(row[0]) === rWrap);
      const currWrap = idx >= 0 ? Number(p.body[idx][1]) : interpStationStitches(p.body, rWrap);
      const needsAdapt =
        idx < 0 ||
        currWrap < mShoulder ||
        currWrap < Math.ceil(mergedIn / 2) ||
        currWrap > mergedIn * 2;
      if (mergedIn >= 4 && currWrap !== mergedIn && needsAdapt) {
        if (idx >= 0) {
          p.body[idx][1] = mergedIn;
        } else {
          p.body.push([rWrap, mergedIn]);
          p.body.sort((a, b) => Number(a[0]) - Number(b[0]));
        }
        notices.push(`已按绕臂公式适配躯干 R${rWrap} = ${mergedIn} 针`);
      }
    }
  }
  return notices;
}

function applyArmStyleSwitch(p, newStyle) {
  p.style = newStyle;
  const armEndSt = p.arm && p.arm.length ? Number(p.arm[p.arm.length - 1][1]) || 8 : 8;
  const recK = recommendedArmJoinK(armEndSt, newStyle);
  const notes = [];
  if (Number(p.k) !== recK) {
    notes.push(`k: ${p.k} → ${recK}`);
    p.k = recK;
  }
  const bodyLastR = p.body && p.body.length ? Number(p.body[p.body.length - 1][0]) || 2 : 2;
  if (newStyle === "sleeve_wrap" && Number(p.shoulder) >= bodyLastR) {
    p.shoulder = Math.max(2, bodyLastR - 1);
    notes.push(`shoulder → R${p.shoulder}`);
  }
  if (p.auto_sync_shoulder) {
    notes.push(...syncShoulderStationsForStyle(p));
  }
  return notes;
}

function computeDerivedMetrics(p) {
  const legLast = p.leg && p.leg.length ? p.leg[p.leg.length - 1] : [1, 12];
  const bodyLast = p.body && p.body.length ? p.body[p.body.length - 1] : [1, 12];
  const headLast = p.head && p.head.length ? p.head[p.head.length - 1] : [1, 12];
  const armLast = p.arm && p.arm.length ? p.arm[p.arm.length - 1] : [1, 8];
  const totalHeightRounds = (Number(legLast[0]) || 0) + (Number(bodyLast[0]) || 0) + (Number(headLast[0]) || 0);
  const h = Math.max(4, Number(p.target_height_cm) || 18);
  const autoRpc = Number((totalHeightRounds / h).toFixed(3));
  const autoSpc = Number((autoRpc * 0.92).toFixed(3));
  const expectedBodyR1 = 2 * (Number(legLast[1]) || 0) + 2 * (Number(p.bridge) || 0);
  const currentBodyR1 = p.body && p.body.length ? Number(p.body[0][1]) || 0 : 0;
  const maxShoulder = p.style === "sleeve_wrap" ? Math.max(2, (Number(bodyLast[0]) || 2) - 1) : Math.max(2, Number(bodyLast[0]) || 2);
  const armEndSt = Number(armLast[1]) || 8;
  const maxK = p.style === "sleeve_wrap" ? Math.max(1, armEndSt - 1) : Math.max(1, Math.floor(armEndSt / 2));
  const recK = recommendedArmJoinK(armEndSt, p.style);
  const mShoulder = interpStationStitches(p.body || [], Number(p.shoulder) || 2);
  const wrapMergedIn = mShoulder + 2 * (armEndSt - 2 * (Number(p.k) || recK));
  return {
    totalHeightRounds,
    autoRpc,
    autoSpc,
    expectedBodyR1,
    currentBodyR1,
    bodyR1Diff: currentBodyR1 - expectedBodyR1,
    bodyTotalRounds: Number(bodyLast[0]) || 1,
    maxShoulder,
    armEndSt,
    maxK,
    recK,
    mShoulder,
    wrapMergedIn,
  };
}

function syncAutoFields() {
  const p = studioState.params;
  if (!p) return;
  const d = computeDerivedMetrics(p);
  if (p.auto_gauge) {
    p.rows_per_cm = d.autoRpc;
    p.stitches_per_cm = d.autoSpc;
  }
  if (p.auto_sync_body_r1 && p.body && p.body.length > 0) {
    p.body[0][1] = d.expectedBodyR1;
  }
}

async function fetchPresetsIfNeeded() {
  if (studioState.loaded) return;
  const resp = await fetch("/api/doll-param-studio/presets");
  if (!resp.ok) {
    throw new Error(`加载素体参数预设失败 (HTTP ${resp.status})`);
  }
  const data = await resp.json();
  studioState.presets = data.presets || [];
  studioState.presetsById = {};
  studioState.presets.forEach((pr) => {
    studioState.presetsById[pr.id] = pr;
  });
  studioState.schemaByKey = {};
  (data.schema || []).forEach((s) => {
    studioState.schemaByKey[s.key] = s;
  });
  studioState.skinSwatches = data.skin_swatches || [];
  const defaultPreset = studioState.presetsById["anime_slim_18cm"] || studioState.presets[0];
  if (defaultPreset) {
    studioState.params = deepClone(defaultPreset.params);
    syncAutoFields();
  }
  studioState.loaded = true;
}

function loadPresetIntoForm(presetId) {
  const pr = studioState.presetsById[presetId];
  if (!pr) return;
  studioState.params = deepClone(pr.params);
  studioState.lastError = null;
  syncAutoFields();
  renderStudio();
}

function renderPartStationsEditor(p) {
  const key = studioState.activePartTab;
  const stations = p[key] || [];
  const totalRounds = stations.length ? stations[stations.length - 1][0] : 0;
  const maxStitches = stations.reduce((mx, row) => Math.max(mx, Number(row[1]) || 0), 0);
  const canDelete = stations.length > 2;

  const tabsHtml = PART_TABS.map((t) => {
    const rows = p[t.key] || [];
    const endR = rows.length ? rows[rows.length - 1][0] : 0;
    const isActive = t.key === key;
    return `
      <button type="button" class="dps-part-tab${isActive ? " active" : ""}" data-dps-part-tab="${t.key}" title="${escapeHtml(t.desc)}">
        <span>${escapeHtml(t.label)}</span>
        <span class="dps-tab-meta">R${endR}</span>
      </button>
    `;
  }).join("");

  const activeMeta = PART_TABS.find((t) => t.key === key) || PART_TABS[0];

  const rowsHtml = stations.map((row, idx) => {
    const isR1Locked = idx === 0;
    const isBodyR1Auto = key === "body" && idx === 0 && p.auto_sync_body_r1;
    return `
      <tr data-station-idx="${idx}">
        <td class="dps-col-idx">#${idx + 1}</td>
        <td>
          <input type="number" class="dps-input dps-station-round" data-station-field="round" data-station-idx="${idx}"
            value="${escapeHtml(row[0])}" min="1" max="200" step="1" ${isR1Locked ? "readonly title='首站固定从第 1 圈 (R1) 开始'" : ""} />
        </td>
        <td>
          <input type="number" class="dps-input dps-station-st" data-station-field="stitches" data-station-idx="${idx}"
            value="${escapeHtml(row[1])}" min="4" max="200" step="1" ${isBodyR1Auto ? "readonly title='已开启自动同步躯干首圈，关闭开关后可自由修改'" : ""} />
        </td>
        <td class="dps-col-act">
          <button type="button" class="btn btn-ghost btn-xs dps-del-station" data-del-station="${idx}" ${!canDelete || isR1Locked ? "disabled" : ""} title="${isR1Locked ? "首圈 R1 不可删除" : "删除该控制点"}">删除</button>
        </td>
      </tr>
    `;
  }).join("");

  return `
    <div class="dps-section">
      <div class="dps-section-head">
        <h4>3. 四大部位轮廓控制点</h4>
        <span class="dps-section-hint">${escapeHtml(activeMeta.desc)}</span>
      </div>
      <div class="dps-part-tabs" role="tablist">${tabsHtml}</div>
      <div class="dps-station-summary">
        <span>总圈数 <strong>R1–R${totalRounds}</strong></span>
        <span>最大针数 <strong>${maxStitches} 针</strong></span>
        <span>控制点数 <strong>${stations.length} 个</strong></span>
        <div class="dps-station-tools">
          <button type="button" class="btn btn-secondary btn-xs" id="dps-btn-sort-stations">↑ 按圈号排序</button>
          <button type="button" class="btn btn-secondary btn-xs" id="dps-btn-add-station">+ 添加控制点</button>
        </div>
      </div>
      <div class="dps-station-table-wrap">
        <table class="dps-station-table">
          <thead>
            <tr>
              <th>序号</th>
              <th>圈号 (R)</th>
              <th>目标针数</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    </div>
  `;
}

function renderResultSummary() {
  const err = studioState.lastError;
  const res = studioState.lastResult;
  let html = "";

  if (err) {
    html += `
      <div class="dps-alert dps-alert-error" id="dps-error-box" role="alert">
        <strong>参数校验未通过：</strong>${escapeHtml(err)}
      </div>
    `;
  }

  if (res) {
    const lint = res.lint_summary || {};
    const metrics = (res.proportion_report && res.proportion_report.metrics) || {};
    const notes = (res.proportion_report && res.proportion_report.summary_notes) || [];
    const notices = res.param_notices || [];
    const lintClass = lint.passed ? "badge-sage" : "badge-crimson";
    const lintText = lint.passed
      ? `✓ Linter 0 错误 / ${lint.warning_count || 0} 警告`
      : `✕ Linter ${lint.error_count || 0} 错误 / ${lint.warning_count || 0} 警告`;

    html += `
      <div class="dps-result-card" id="dps-result-box">
        <div class="dps-result-top">
          <span class="badge ${lintClass}">${escapeHtml(lintText)}</span>
          <span class="dps-result-pill">估算身高 <strong>${escapeHtml(res.estimated_height_cm)} cm</strong></span>
          ${metrics.waist_to_hip_ratio !== undefined ? `<span class="dps-result-pill">腰臀比 <strong>${escapeHtml(metrics.waist_to_hip_ratio)}</strong></span>` : ""}
          ${metrics.ankle_to_thigh_ratio !== undefined ? `<span class="dps-result-pill">踝腿比 <strong>${escapeHtml(metrics.ankle_to_thigh_ratio)}</strong></span>` : ""}
          <span class="dps-result-pill">用线 <strong>${escapeHtml(res.total_yarn_grams)} g</strong></span>
          <span class="dps-result-pill mono">${escapeHtml(res.order_id)} · v${escapeHtml(res.version)}</span>
        </div>
        ${notes.length ? `<div class="dps-result-notes">${notes.map((n) => `<span>· ${escapeHtml(n)}</span>`).join("")}</div>` : ""}
        ${notices.length ? `<div class="dps-result-notices">${notices.map((n) => `<div class="dps-notice-item">ℹ ${escapeHtml(n)}</div>`).join("")}</div>` : ""}
      </div>
    `;
  }

  return html;
}

function renderStudio() {
  const host = getHost();
  if (!host) return;
  const openBtn = document.getElementById("btn-open-doll-param-studio");
  if (openBtn) {
    openBtn.classList.toggle("active", studioState.isOpen);
  }

  if (!studioState.isOpen || !studioState.params) {
    host.classList.add("hidden");
    return;
  }

  host.classList.remove("hidden");
  const p = studioState.params;
  const d = computeDerivedMetrics(p);

  const presetBtnsHtml = studioState.presets.map((pr) => {
    const active = pr.id === p.base_preset_id;
    const shortLabel = pr.label.split("·")[0].trim();
    return `
      <button type="button" class="dps-preset-chip${active ? " active" : ""}" data-dps-preset="${escapeHtml(pr.id)}" title="${escapeHtml(pr.highlights)}">
        ${escapeHtml(shortLabel)}
      </button>
    `;
  }).join("");

  const swatchesHtml = studioState.skinSwatches.map((sw) => {
    const active = (p.skin_hex || "").toUpperCase() === sw.hex.toUpperCase();
    return `
      <button type="button" class="dps-swatch${active ? " active" : ""}" data-dps-swatch-hex="${escapeHtml(sw.hex)}" data-dps-swatch-name="${escapeHtml(sw.name)}" title="${escapeHtml(sw.name)} (${escapeHtml(sw.hex)})" style="background:${escapeHtml(sw.hex)}"></button>
    `;
  }).join("");

  const r1StatusClass = d.bodyR1Diff === 0 ? "dps-sync-ok" : "dps-sync-warn";
  const r1StatusText = d.bodyR1Diff === 0
    ? `守恒 ✓ (2×${p.leg[p.leg.length - 1][1]} + 2×${p.bridge} = ${d.expectedBodyR1})`
    : `差异 ${d.bodyR1Diff > 0 ? "+" : ""}${d.bodyR1Diff} 针（理论 ${d.expectedBodyR1}，当前 body.R1=${d.currentBodyR1}）`;

  host.innerHTML = `
    <div class="card dps-card" id="doll-param-studio-panel">
      <div class="dps-header">
        <div>
          <div class="eyebrow">Parametric Doll Workshop · 边试边调</div>
          <h3 class="dps-title">素体参数工坊</h3>
        </div>
        <div class="dps-header-actions">
          <button type="button" class="btn btn-ghost btn-xs" id="dps-btn-reset">↺ 重置当前预设</button>
          <button type="button" class="btn btn-ghost btn-xs" id="dps-btn-close">收起 ✕</button>
        </div>
      </div>

      <div class="dps-preset-bar">
        <span class="dps-preset-label">预设模板：</span>
        <div class="dps-preset-chips">${presetBtnsHtml}</div>
      </div>

      ${renderResultSummary()}

      <div class="dps-body">
        <!-- Section 1: Basic & Dimensions -->
        <div class="dps-section">
          <div class="dps-section-head">
            <h4>1. 基础与尺寸针密</h4>
            <span class="dps-section-hint">总高度圈数 ${d.totalHeightRounds} 圈（腿+躯干+头）</span>
          </div>
          <div class="dps-grid-2">
            <div class="dps-field dps-span-2">
              <label for="dps-title">自定义素体名称</label>
              <input type="text" id="dps-title" class="dps-input" data-dps-field="title" value="${escapeHtml(p.title)}" maxlength="120" />
            </div>

            <div class="dps-field">
              <label for="dps-skin-color">肤色名称与色号</label>
              <div class="dps-skin-row">
                <input type="color" id="dps-skin-picker" class="dps-color-picker" data-dps-field="skin_hex" value="${escapeHtml(p.skin_hex)}" />
                <input type="text" id="dps-skin-color" class="dps-input" data-dps-field="skin_color" value="${escapeHtml(p.skin_color)}" placeholder="奶油肤色" />
                <input type="text" id="dps-skin-hex" class="dps-input dps-hex-input mono" data-dps-field="skin_hex" value="${escapeHtml(p.skin_hex)}" maxlength="7" />
              </div>
              <div class="dps-swatches">${swatchesHtml}</div>
            </div>

            <div class="dps-field">
              <label for="dps-height">目标身高 (cm) <span class="dps-help" title="${escapeHtml(getFieldHelp("target_height_cm"))}">?</span></label>
              <div class="dps-range-row">
                <input type="range" class="dps-range" data-dps-range="target_height_cm" min="8" max="45" step="0.5" value="${escapeHtml(p.target_height_cm)}" />
                <input type="number" id="dps-height" class="dps-input dps-num-sm" data-dps-field="target_height_cm" min="4" max="80" step="0.5" value="${escapeHtml(p.target_height_cm)}" />
              </div>
            </div>

            <div class="dps-field dps-toggle-field">
              <label class="dps-checkbox-label">
                <input type="checkbox" id="dps-auto-gauge" data-dps-bool="auto_gauge" ${p.auto_gauge ? "checked" : ""} />
                <span>自动反推针密</span>
              </label>
              <span class="dps-micro-hint">按 (腿+躯干+头总圈)/身高 自动计算</span>
            </div>

            <div class="dps-field dps-toggle-field">
              <label class="dps-checkbox-label">
                <input type="checkbox" id="dps-joined-rounds" data-dps-bool="joined_rounds" ${p.joined_rounds ? "checked" : ""} />
                <span>引拔齐平 (joined_rounds)</span>
              </label>
              <span class="dps-micro-hint">${p.joined_rounds ? "当前：每圈引拔齐平" : "当前：连续螺旋模式"}</span>
            </div>

            <div class="dps-field">
              <label for="dps-rpc">纵向行密 (rows_per_cm)</label>
              <input type="number" id="dps-rpc" class="dps-input" data-dps-field="rows_per_cm" min="0.55" max="10" step="0.05" value="${escapeHtml(p.rows_per_cm)}" ${p.auto_gauge ? "disabled" : ""} />
            </div>

            <div class="dps-field">
              <label for="dps-spc">横向针密 (stitches_per_cm)</label>
              <input type="number" id="dps-spc" class="dps-input" data-dps-field="stitches_per_cm" min="0.55" max="10" step="0.05" value="${escapeHtml(p.stitches_per_cm)}" ${p.auto_gauge ? "disabled" : ""} />
            </div>
          </div>
        </div>

        <!-- Section 2: Structure & Arm Join Craft -->
        <div class="dps-section">
          <div class="dps-section-head">
            <h4>2. 结构与接臂工艺</h4>
            <span class="dps-section-hint ${r1StatusClass}">${escapeHtml(r1StatusText)}</span>
          </div>
          <div class="dps-grid-3">
            <div class="dps-field">
              <label for="dps-chain">脚底锁针 (chain)</label>
              <input type="number" id="dps-chain" class="dps-input" data-dps-int="chain" min="2" max="20" step="1" value="${escapeHtml(p.chain)}" />
              <span class="dps-micro-hint">椭圆足底起针 CH</span>
            </div>

            <div class="dps-field">
              <label for="dps-sole-ratio">足底长宽比</label>
              <div class="dps-range-row">
                <input type="range" class="dps-range" data-dps-range="sole_aspect_ratio" min="1.0" max="2.8" step="0.05" value="${escapeHtml(p.sole_aspect_ratio)}" />
                <input type="number" id="dps-sole-ratio" class="dps-input dps-num-xs" data-dps-field="sole_aspect_ratio" min="1.0" max="3.0" step="0.05" value="${escapeHtml(p.sole_aspect_ratio)}" />
              </div>
            </div>

            <div class="dps-field">
              <label for="dps-bridge">裆桥锁针 (bridge)</label>
              <input type="number" id="dps-bridge" class="dps-input" data-dps-int="bridge" min="0" max="12" step="1" value="${escapeHtml(p.bridge)}" />
              <span class="dps-micro-hint">双腿连钩中间 CH</span>
            </div>

            <div class="dps-field dps-span-3 dps-toggle-inline">
              <label class="dps-checkbox-label">
                <input type="checkbox" id="dps-auto-sync-r1" data-dps-bool="auto_sync_body_r1" ${p.auto_sync_body_r1 ? "checked" : ""} />
                <span>自动同步躯干首圈 (body.R1 = 2×腿末圈 + 2×裆桥)</span>
              </label>
            </div>

            <div class="dps-field">
              <label for="dps-style">接臂工艺 (style)</label>
              <select id="dps-style" class="dps-input" data-dps-field="style">
                <option value="flat_double"${p.style === "flat_double" ? " selected" : ""}>flat_double · 压扁并钩</option>
                <option value="sleeve_wrap"${p.style === "sleeve_wrap" ? " selected" : ""}>sleeve_wrap · 绕臂袖笼</option>
              </select>
            </div>

            <div class="dps-field">
              <label for="dps-shoulder">接臂圈号 (shoulder)</label>
              <input type="number" id="dps-shoulder" class="dps-input" data-dps-int="shoulder" min="2" max="${d.maxShoulder}" step="1" value="${escapeHtml(p.shoulder)}" />
              <span class="dps-micro-hint">有效范围 R2–R${d.maxShoulder}</span>
            </div>

            <div class="dps-field">
              <label for="dps-k">${p.style === "flat_double" ? "对折并钩针数 (k)" : "腋下并钩针数 (k)"}</label>
              <input type="number" id="dps-k" class="dps-input" data-dps-int="k" min="1" max="${d.maxK}" step="1" value="${escapeHtml(p.k)}" />
              <span class="dps-micro-hint ${p.style === "flat_double" && Number(p.k) < d.recK ? "dps-sync-warn" : ""}">
                ${p.style === "flat_double"
                  ? `臂末 ${d.armEndSt} 针对折推荐 ${d.recK} 针（最多 ${d.maxK}）`
                  : `臂末 ${d.armEndSt} 针推荐 ${d.recK} 针，余 ${Math.max(0, d.armEndSt - Number(p.k))} 针绕外臂`}
              </span>
            </div>

            <div class="dps-field dps-span-3 dps-toggle-inline">
              <label class="dps-checkbox-label">
                <input type="checkbox" id="dps-auto-sync-shoulder" data-dps-bool="auto_sync_shoulder" ${p.auto_sync_shoulder !== false ? "checked" : ""} />
                <span>自动同步肩部控制点（切换工艺时自动消除绕臂峰点 / 按 M-2k+2(N-k) 适配 R${Number(p.shoulder) + 1}）</span>
              </label>
              <span class="dps-micro-hint">
                ${p.style === "sleeve_wrap"
                  ? `绕臂合圈公式：R${Number(p.shoulder) + 1} = ${d.mShoulder} - 2×${p.k} + 2×(${d.armEndSt}-${p.k}) = ${d.wrapMergedIn} 针`
                  : `压扁并钩模式：躯干 R${Number(p.shoulder) + 1} 保持自然平顺收肩，不额外增针`}
              </span>
            </div>
          </div>
        </div>

        <!-- Section 3: 4-Part Contour Station Tables -->
        ${renderPartStationsEditor(p)}
      </div>

      <!-- Sticky Bottom Action Bar -->
      <div class="dps-footer">
        <label class="dps-checkbox-label dps-inplace-toggle" title="勾选后将在同一试调工单原地更新版本，避免产生大量临时工单">
          <input type="checkbox" id="dps-in-place" ${studioState.inPlace ? "checked" : ""} />
          <span>原地迭代当前试调素体</span>
          ${studioState.boundOrderId ? `<span class="badge badge-neutral mono">${escapeHtml(studioState.boundOrderId)}</span>` : ""}
        </label>
        <div class="dps-footer-btns">
          <button type="button" class="btn btn-secondary btn-sm" id="dps-btn-save-new" ${studioState.generating ? "disabled" : ""}>
            另存为新素体
          </button>
          <button type="button" class="btn btn-primary" id="dps-btn-generate" ${studioState.generating ? "disabled" : ""}>
            ${studioState.generating ? "⏳ 正在生成素体..." : "✦ 确认生成新素体"}
          </button>
        </div>
      </div>
    </div>
  `;

  bindStudioPanelEvents(host);
}

function bindStudioPanelEvents(host) {
  const p = studioState.params;
  if (!p) return;

  const btnClose = host.querySelector("#dps-btn-close");
  if (btnClose) {
    btnClose.addEventListener("click", () => {
      studioState.isOpen = false;
      renderStudio();
    });
  }

  const btnReset = host.querySelector("#dps-btn-reset");
  if (btnReset) {
    btnReset.addEventListener("click", () => {
      loadPresetIntoForm(p.base_preset_id);
      if (window.StudioApp && window.StudioApp.showToast) {
        window.StudioApp.showToast("已重置为当前预设默认参数", "info");
      }
    });
  }

  host.querySelectorAll("[data-dps-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      loadPresetIntoForm(btn.getAttribute("data-dps-preset"));
    });
  });

  host.querySelectorAll("[data-dps-swatch-hex]").forEach((btn) => {
    btn.addEventListener("click", () => {
      p.skin_hex = btn.getAttribute("data-dps-swatch-hex");
      p.skin_color = btn.getAttribute("data-dps-swatch-name") || p.skin_color;
      renderStudio();
    });
  });

  // Synced range sliders (update paired number input smoothly without losing focus)
  host.querySelectorAll("[data-dps-range]").forEach((slider) => {
    slider.addEventListener("input", () => {
      const key = slider.getAttribute("data-dps-range");
      const val = parseFloat(slider.value);
      if (Number.isNaN(val)) return;
      p[key] = val;
      const numEl = host.querySelector(`[data-dps-field="${key}"]`);
      if (numEl) numEl.value = String(val);
      if (key === "target_height_cm" && p.auto_gauge) {
        syncAutoFields();
        const rpcEl = host.querySelector("#dps-rpc");
        const spcEl = host.querySelector("#dps-spc");
        if (rpcEl) rpcEl.value = String(p.rows_per_cm);
        if (spcEl) spcEl.value = String(p.stitches_per_cm);
      }
    });
  });

  // Standard string / float / select fields
  host.querySelectorAll("[data-dps-field]").forEach((el) => {
    const evtName = el.tagName === "SELECT" || el.type === "color" ? "change" : "input";
    el.addEventListener(evtName, () => {
      const key = el.getAttribute("data-dps-field");
      if (el.type === "number") {
        const val = parseFloat(el.value);
        if (!Number.isNaN(val)) {
          p[key] = val;
          const rangeEl = host.querySelector(`[data-dps-range="${key}"]`);
          if (rangeEl) rangeEl.value = String(val);
          if (key === "target_height_cm" && p.auto_gauge) {
            syncAutoFields();
            const rpcEl = host.querySelector("#dps-rpc");
            const spcEl = host.querySelector("#dps-spc");
            if (rpcEl) rpcEl.value = String(p.rows_per_cm);
            if (spcEl) spcEl.value = String(p.stitches_per_cm);
          }
        }
      } else {
        p[key] = el.value;
        if (key === "skin_hex") {
          const picker = host.querySelector("#dps-skin-picker");
          const hexInput = host.querySelector("#dps-skin-hex");
          if (picker && /^#[0-9A-Fa-f]{6}$/.test(el.value)) picker.value = el.value;
          if (hexInput && hexInput !== el) hexInput.value = el.value;
        }
        if (key === "style") {
          const notes = applyArmStyleSwitch(p, el.value);
          syncAutoFields();
          renderStudio();
          if (notes.length && window.StudioApp && window.StudioApp.showToast) {
            const styleName = el.value === "flat_double" ? "压扁并钩" : "绕臂袖笼";
            window.StudioApp.showToast(`已切换为${styleName}：${notes.join("，")}`, "info");
          }
          return;
        }
      }
    });
  });

  // Integer fields
  host.querySelectorAll("[data-dps-int]").forEach((el) => {
    el.addEventListener("change", () => {
      const key = el.getAttribute("data-dps-int");
      const val = parseInt(el.value, 10);
      if (!Number.isNaN(val)) {
        p[key] = val;
        if (key === "bridge") {
          syncAutoFields();
          renderStudio();
        }
      }
    });
  });

  // Boolean toggles
  host.querySelectorAll("[data-dps-bool]").forEach((el) => {
    el.addEventListener("change", () => {
      const key = el.getAttribute("data-dps-bool");
      p[key] = !!el.checked;
      if (key === "auto_sync_shoulder" && p.auto_sync_shoulder) {
        syncShoulderStationsForStyle(p);
      }
      syncAutoFields();
      renderStudio();
    });
  });

  // Part tabs
  host.querySelectorAll("[data-dps-part-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      studioState.activePartTab = btn.getAttribute("data-dps-part-tab");
      renderStudio();
    });
  });

  // Station table edits
  host.querySelectorAll("[data-station-field]").forEach((el) => {
    el.addEventListener("change", () => {
      const idx = parseInt(el.getAttribute("data-station-idx"), 10);
      const field = el.getAttribute("data-station-field");
      const val = parseInt(el.value, 10);
      const arr = p[studioState.activePartTab];
      if (!arr || !arr[idx] || Number.isNaN(val)) return;
      if (field === "round") {
        arr[idx][0] = idx === 0 ? 1 : val;
      } else {
        arr[idx][1] = val;
      }
      syncAutoFields();
      renderStudio();
    });
  });

  // Delete station
  host.querySelectorAll("[data-del-station]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = parseInt(btn.getAttribute("data-del-station"), 10);
      const arr = p[studioState.activePartTab];
      if (!arr || arr.length <= 2 || idx === 0) return;
      arr.splice(idx, 1);
      syncAutoFields();
      renderStudio();
    });
  });

  // Add station
  const btnAdd = host.querySelector("#dps-btn-add-station");
  if (btnAdd) {
    btnAdd.addEventListener("click", () => {
      const arr = p[studioState.activePartTab];
      if (!arr) return;
      const last = arr[arr.length - 1] || [1, 12];
      arr.push([Number(last[0]) + 2, Number(last[1])]);
      syncAutoFields();
      renderStudio();
    });
  }

  // Sort stations
  const btnSort = host.querySelector("#dps-btn-sort-stations");
  if (btnSort) {
    btnSort.addEventListener("click", () => {
      const arr = p[studioState.activePartTab];
      if (!arr) return;
      arr.sort((a, b) => Number(a[0]) - Number(b[0]));
      if (arr.length && arr[0][0] !== 1) arr[0][0] = 1;
      syncAutoFields();
      renderStudio();
    });
  }

  // In-place toggle
  const inPlaceEl = host.querySelector("#dps-in-place");
  if (inPlaceEl) {
    inPlaceEl.addEventListener("change", () => {
      studioState.inPlace = !!inPlaceEl.checked;
    });
  }

  // Generate & Save-as-New buttons
  const btnGen = host.querySelector("#dps-btn-generate");
  if (btnGen) {
    btnGen.addEventListener("click", () => handleGenerate(studioState.inPlace));
  }
  const btnSaveNew = host.querySelector("#dps-btn-save-new");
  if (btnSaveNew) {
    btnSaveNew.addEventListener("click", () => handleGenerate(false));
  }
}

async function handleGenerate(useInPlace) {
  if (studioState.generating || !studioState.params) return;
  studioState.generating = true;
  studioState.lastError = null;
  renderStudio();

  try {
    syncAutoFields();
    const payload = Object.assign({}, deepClone(studioState.params), {
      in_place: !!useInPlace,
      order_id: useInPlace ? studioState.boundOrderId : null,
    });

    const resp = await fetch("/api/doll-param-studio/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await resp.json();
    if (!resp.ok) {
      const msg = typeof data.detail === "string" ? data.detail : `生成失败 (HTTP ${resp.status})`;
      studioState.lastError = msg;
      if (window.StudioApp && window.StudioApp.showToast) {
        window.StudioApp.showToast(msg, "error");
      }
      return;
    }

    studioState.boundOrderId = data.order_id;
    studioState.params = deepClone(data.effective_params);
    studioState.lastResult = data;
    studioState.lastError = null;

    if (window.StudioApp && window.StudioApp.applyUpdatedSpec && data.spec) {
      await window.StudioApp.applyUpdatedSpec(data.spec);
    }
    if (window.StudioApp && window.StudioApp.showToast) {
      const tag = data.created_new ? "已生成新素体" : `已原地更新至 v${data.version}`;
      window.StudioApp.showToast(`${tag}：${data.effective_params.title}`, "success");
    }
  } catch (err) {
    studioState.lastError = err.message || "网络异常，生成素体失败";
    if (window.StudioApp && window.StudioApp.showToast) {
      window.StudioApp.showToast(studioState.lastError, "error");
    }
  } finally {
    studioState.generating = false;
    renderStudio();
  }
}

async function openDollParamStudio() {
  try {
    await fetchPresetsIfNeeded();
  } catch (err) {
    if (window.StudioApp && window.StudioApp.showToast) {
      window.StudioApp.showToast(err.message || "参数工坊初始化失败", "error");
    }
    return;
  }

  studioState.isOpen = true;
  if (window.StudioApp && window.StudioApp.openPatternWorkspaceForStudio) {
    await window.StudioApp.openPatternWorkspaceForStudio();
  }
  renderStudio();

  // If no order is currently open, auto-generate the default preset once so 3D preview is immediately visible side-by-side
  const currentId = window.StudioApp && window.StudioApp.getCurrentOrderId ? window.StudioApp.getCurrentOrderId() : null;
  if (!currentId && !studioState.boundOrderId) {
    await handleGenerate(false);
  }

  const host = getHost();
  if (host) {
    host.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function initDollParamStudio() {
  const triggerBtn = document.getElementById("btn-open-doll-param-studio");
  if (triggerBtn) {
    triggerBtn.addEventListener("click", () => {
      if (studioState.isOpen) {
        studioState.isOpen = false;
        renderStudio();
      } else {
        openDollParamStudio();
      }
    });
  }

  window.DollParamStudio = {
    open: openDollParamStudio,
    close: () => {
      studioState.isOpen = false;
      renderStudio();
    },
    getState: () => studioState,
    generate: handleGenerate,
    loadPreset: loadPresetIntoForm,
  };
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initDollParamStudio);
} else {
  initDollParamStudio();
}
