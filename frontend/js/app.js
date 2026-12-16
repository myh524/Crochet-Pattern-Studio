/**
 * Crochet Pattern Studio — 7-Step Workflow Workbench Application
 * Integrates with window.StudioAPI, window.StudioPatternView, and window.StudioPreview3D.
 */
(function (global) {
  "use strict";

  const API = global.StudioAPI;

  const PIPELINE_STEPS = [
    { idx: 1, key: "brief_ready", label: "1. 理解需求" },
    { idx: 2, key: "planned_awaiting_gate1", label: "2. 规划部件", gate: "Gate 1" },
    { idx: 3, key: "craft_referenced", label: "3. 查找经验" },
    { idx: 4, key: "pattern_generated", label: "4. 写出针法" },
    { idx: 5, key: "assembled", label: "5. 写出装配" },
    { idx: 6, key: "checked_awaiting_gate2", label: "6. 自动检查", gate: "Gate 2" },
    { idx: 7, key: "verified", label: "7. 实物验证", gate: "Gate 3" },
  ];

  const STAGE_ORDER = {
    created: 0,
    brief_ready: 1,
    planned_awaiting_gate1: 2,
    craft_referenced: 3,
    pattern_generated: 4,
    assembled: 5,
    checked_awaiting_gate2: 6,
    test_feedback_received: 7,
    verified: 8,
  };

  const STAGE_LABELS = {
    created: "已创建",
    brief_ready: "需求已解析",
    planned_awaiting_gate1: "待审 Gate 1",
    craft_referenced: "已查工艺",
    pattern_generated: "针法已生成",
    assembled: "装配已编排",
    checked_awaiting_gate2: "待审 Gate 2",
    test_feedback_received: "试钩修订中",
    verified: "已验证交付",
  };

  const CATEGORY_LABELS = {
    head: "头部",
    body: "身体",
    limb: "四肢",
    ear: "耳朵",
    tail: "尾巴",
    clothes: "服饰",
    accessory: "配饰",
    feature: "五官/细节",
    technique: "通用技法",
  };

  const FLAGSHIP_SAMPLE = {
    title: "18cm 戴可拆卸毛线帽和背带裤的垂耳小兔",
    raw_description:
      "制作一只高约 18cm 的手掌坐姿垂耳小兔玩偶：奶白色主色，浅咖色双层长垂耳带轻微自然下垂弧度，豆豆安全眼配粉颊腮红。配一顶可自由穿脱的砖红色罗纹卷边毛线帽（需预留头围伸缩余量并避让垂耳根部），以及一条可拆卸的鼠尾草绿背带裤（交叉肩带配木扣，可顺利穿过臀部与双腿，并留有小圆尾巴穿出开口）。成品要求站坐稳重、线材柔和、适合手工达人复刻。",
    target_height_cm: 18,
    yarn_preset: "4ply_milk_cotton",
    notation: "CN_LETTER",
    removable_parts: ["毛线帽", "背带裤"],
  };

  const state = {
    health: null,
    yarnPresets: {},
    orders: [],
    currentOrderId: null,
    currentSpec: null,
    activeTab: "plan",
    notation: "CN_LETTER",
    removableSelections: [],
    gate1SelectedOptions: {},
    resolvedAssumptionIds: new Set(),
    snapshots: [],
    latestDiff: null,
    preview3dCache: null,
    eventSource: null,
  };

  // =========================================================================
  // Utility Helpers
  // =========================================================================

  function $(id) {
    return document.getElementById(id);
  }

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatTime(isoStr) {
    if (!isoStr) return "";
    try {
      const d = new Date(isoStr);
      if (isNaN(d.getTime())) return isoStr;
      const pad = function (n) {
        return n < 10 ? "0" + n : String(n);
      };
      return (
        d.getFullYear() +
        "-" +
        pad(d.getMonth() + 1) +
        "-" +
        pad(d.getDate()) +
        " " +
        pad(d.getHours()) +
        ":" +
        pad(d.getMinutes())
      );
    } catch (_e) {
      return isoStr;
    }
  }

  function resolveRefImageUrl(orderId, rawPath) {
    if (!rawPath) return "";
    const str = String(rawPath);
    if (str.startsWith("http://") || str.startsWith("https://") || str.startsWith("/workspace/")) {
      return str;
    }
    const normalized = str.replace(/\\/g, "/");
    const marker = "/images/";
    const idx = normalized.lastIndexOf(marker);
    if (idx !== -1) {
      const filename = normalized.slice(idx + marker.length);
      return "/workspace/orders/" + encodeURIComponent(orderId) + "/images/" + encodeURIComponent(filename);
    }
    const base = normalized.split("/").pop();
    return "/workspace/orders/" + encodeURIComponent(orderId) + "/images/" + encodeURIComponent(base);
  }

  function stageBadgeClass(stage) {
    if (stage === "verified") return "stage-verified";
    if (stage === "planned_awaiting_gate1" || stage === "checked_awaiting_gate2") return "stage-waiting";
    return "";
  }

  function showLoading(title, desc) {
    $("loading-title").textContent = title || "正在处理工作流...";
    $("loading-desc").textContent = desc || "请稍候，系统正在运算";
    $("loading-overlay").classList.remove("hidden");
  }

  function hideLoading() {
    $("loading-overlay").classList.add("hidden");
  }

  function showToast(message, type) {
    const stack = $("toast-stack");
    const el = document.createElement("div");
    el.className = "toast toast-" + (type || "info");
    el.textContent = message;
    stack.appendChild(el);
    setTimeout(function () {
      el.style.opacity = "0";
      el.style.transition = "opacity 0.25s ease";
      setTimeout(function () {
        if (el.parentNode) el.parentNode.removeChild(el);
      }, 260);
    }, 3600);
  }

  function closeEventStream() {
    if (state.eventSource) {
      try {
        state.eventSource.close();
      } catch (_e) {
        // ignore
      }
      state.eventSource = null;
    }
  }

  function openEventStream(orderId) {
    closeEventStream();
    if (!orderId) return;
    state.eventSource = API.subscribeEvents(orderId, function (evt) {
      if (!evt || evt.event === "connected") return;
      if (!$("loading-overlay").classList.contains("hidden") && evt.message) {
        $("loading-desc").textContent = evt.message;
      }
    });
  }

  // =========================================================================
  // Initialization & Health
  // =========================================================================

  async function init() {
    bindStaticEvents();
    try {
      await Promise.all([loadHealth(), loadOrders(), loadAnatomicalExamples()]);
      if (state.orders.length > 0) {
        await openOrder(state.orders[0].order_id);
      } else {
        showNewOrderView();
      }
    } catch (err) {
      showToast(err.message || "初始化失败", "error");
      showNewOrderView();
    }
  }

  async function loadAnatomicalExamples() {
    const response = await fetch('/api/examples/anatomical-dolls');
    if (!response.ok) throw new Error('内置实例加载失败');
    const data = await response.json();
    const container = $('anatomical-examples');
    data.examples.push({id:'melinda-repro', label:'美琳达原版复现（素体+连衣裙）', head_body_ratio:'原针表', highlights:'J356-10 原版素体与主要连衣裙'});
    data.examples.forEach(function (meta) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-secondary btn-block';
      button.dataset.exampleId = meta.id;
      button.textContent = meta.label + ' · ' + meta.head_body_ratio;
      button.title = meta.highlights;
      button.addEventListener('click', async function () {
        button.disabled = true;
        try {
          const response = await fetch((meta.id === 'melinda-repro' ? '/api/examples/melinda-repro/load' : '/api/examples/anatomical-dolls/' + meta.id + '/load'), { method: 'POST' });
          if (!response.ok) throw new Error('实例创建失败');
          const spec = await response.json();
          await loadOrders();
          await loadOrderSpecIntoState(spec, 'pattern');
        } catch (err) { showToast(err.message, 'error'); }
        finally { button.disabled = false; }
      });
      container.appendChild(button);
    });
  }

  async function loadHealth() {
    const data = await API.getHealth();
    state.health = data;
    state.yarnPresets = data.yarn_presets || {};

    const modeBadge = $("llm-mode-badge");
    const isLive = String(data.llm_mode || "mock").toLowerCase() === "live";
    modeBadge.textContent = isLive ? "LIVE" : "MOCK";
    modeBadge.classList.toggle("live", isLive);
    modeBadge.title = "LLM 模式：" + (data.llm_mode || "mock") + " (" + (data.llm_model || "-") + ")";

    $("health-meta").textContent = "模型 " + (data.llm_model || "mock");
    $("kb-count-pill").textContent = String(data.knowledge_primitives_count || 0);

    populateYarnPresets();
  }

  function populateYarnPresets() {
    const select = $("input-yarn-preset");
    const keys = Object.keys(state.yarnPresets);
    if (!keys.length) return;
    select.innerHTML = keys
      .map(function (key) {
        const p = state.yarnPresets[key];
        return (
          '<option value="' +
          escapeHtml(key) +
          '">' +
          escapeHtml(p.yarn_name) +
          " (" +
          escapeHtml(p.hook_size_mm) +
          "mm · " +
          escapeHtml(p.stitches_per_cm) +
          "针/cm)</option>"
        );
      })
      .join("");
    applyYarnPresetToInputs(select.value);
  }

  function applyYarnPresetToInputs(presetKey) {
    const p = state.yarnPresets[presetKey];
    if (!p) return;
    $("input-yarn-name").value = p.yarn_name || "";
    $("input-hook-mm").value = p.hook_size_mm || "";
    $("input-spc").value = p.stitches_per_cm || "";
    $("input-rpc").value = p.rows_per_cm || "";
  }

  // =========================================================================
  // Sidebar & Order List
  // =========================================================================

  async function loadOrders() {
    const res = await API.listOrders();
    state.orders = res.orders || [];
    renderSidebarOrders();
  }

  function renderSidebarOrders() {
    const listEl = $("order-list");
    $("order-count-label").textContent = state.orders.length + " 单";

    if (!state.orders.length) {
      listEl.innerHTML =
        '<div class="sidebar-empty">暂无定制打版单<br/>点击上方「+ 新建定制单」开始</div>';
      return;
    }

    listEl.innerHTML = state.orders
      .map(function (o) {
        const isActive = o.order_id === state.currentOrderId;
        const stageText = STAGE_LABELS[o.stage] || o.stage;
        const sClass = stageBadgeClass(o.stage);
        return (
          '<button type="button" class="order-item' +
          (isActive ? " active" : "") +
          '" data-order-id="' +
          escapeHtml(o.order_id) +
          '">' +
          '<div class="order-item-top">' +
          '<span class="order-item-title">' +
          escapeHtml(o.title) +
          "</span>" +
          '<span class="badge badge-version">v' +
          escapeHtml(o.version) +
          "</span>" +
          "</div>" +
          '<div class="order-item-bottom">' +
          '<span class="badge badge-stage ' +
          sClass +
          '">' +
          escapeHtml(stageText) +
          "</span>" +
          '<span class="order-item-meta">' +
          escapeHtml(o.target_height_cm) +
          "cm · " +
          escapeHtml(o.part_count) +
          " 部件</span>" +
          "</div>" +
          "</button>"
        );
      })
      .join("");
  }

  // =========================================================================
  // View Switching & New Order Form
  // =========================================================================

  function showNewOrderView() {
    closeEventStream();
    state.currentOrderId = null;
    state.currentSpec = null;
    renderSidebarOrders();
    $("view-order-detail").classList.add("hidden");
    $("view-new-order").classList.remove("hidden");
  }

  function showOrderDetailView() {
    $("view-new-order").classList.add("hidden");
    $("view-order-detail").classList.remove("hidden");
  }

  function renderRemovableTags() {
    const presetButtons = $("removable-presets").querySelectorAll(".chip-toggle");
    presetButtons.forEach(function (btn) {
      const val = btn.getAttribute("data-value");
      btn.classList.toggle("selected", state.removableSelections.indexOf(val) !== -1);
    });

    const container = $("selected-removable-tags");
    if (!state.removableSelections.length) {
      container.innerHTML = '<span class="field-hint">当前未选择可拆卸部件（默认全固定缝合结构）</span>';
      return;
    }

    container.innerHTML = state.removableSelections
      .map(function (item) {
        return (
          '<span class="removable-tag">' +
          escapeHtml(item) +
          ' <button type="button" data-remove-chip="' +
          escapeHtml(item) +
          '" aria-label="移除">×</button></span>'
        );
      })
      .join("");
  }

  function addRemovableItem(raw) {
    const val = (raw || "").trim();
    if (!val) return;
    if (state.removableSelections.indexOf(val) === -1) {
      state.removableSelections.push(val);
      renderRemovableTags();
    }
  }

  function toggleRemovableItem(val) {
    const idx = state.removableSelections.indexOf(val);
    if (idx === -1) {
      state.removableSelections.push(val);
    } else {
      state.removableSelections.splice(idx, 1);
    }
    renderRemovableTags();
  }

  function fillFlagshipSample() {
    $("input-title").value = FLAGSHIP_SAMPLE.title;
    $("input-desc").value = FLAGSHIP_SAMPLE.raw_description;
    $("input-height").value = FLAGSHIP_SAMPLE.target_height_cm;
    $("input-notation").value = FLAGSHIP_SAMPLE.notation;
    if (state.yarnPresets[FLAGSHIP_SAMPLE.yarn_preset]) {
      $("input-yarn-preset").value = FLAGSHIP_SAMPLE.yarn_preset;
      applyYarnPresetToInputs(FLAGSHIP_SAMPLE.yarn_preset);
    }
    state.removableSelections = FLAGSHIP_SAMPLE.removable_parts.slice();
    renderRemovableTags();
    showToast("已填入旗舰示例：18cm 垂耳小兔（含可拆卸毛线帽与背带裤）", "success");
  }

  async function handleCreateOrderSubmit(e) {
    e.preventDefault();
    const title = $("input-title").value.trim();
    const rawDesc = $("input-desc").value.trim();
    const targetHeight = parseFloat($("input-height").value);

    if (!title || rawDesc.length < 5) {
      showToast("请填写标题和至少 5 个字的需求描述", "warning");
      return;
    }

    const payload = {
      title: title,
      raw_description: rawDesc,
      target_height_cm: isNaN(targetHeight) ? 18.0 : targetHeight,
      yarn_preset: $("input-yarn-preset").value || "4ply_milk_cotton",
      yarn_name: $("input-yarn-name").value.trim() || null,
      hook_size_mm: parseFloat($("input-hook-mm").value) || null,
      stitches_per_cm: parseFloat($("input-spc").value) || null,
      rows_per_cm: parseFloat($("input-rpc").value) || null,
      removable_parts: state.removableSelections.slice(),
      notation: $("input-notation").value || "CN_LETTER",
    };

    showLoading("Step 1–2 运行中", "正在解析定制需求、色卡核对清单并生成部件规划方案...");
    try {
      const spec = await API.createOrder(payload);
      await loadOrders();
      showToast("定制单创建成功！请审核 Gate 1 部件规划", "success");
      await loadOrderSpecIntoState(spec, "plan");
    } catch (err) {
      showToast(err.message || "创建定制单失败", "error");
    } finally {
      hideLoading();
    }
  }

  // =========================================================================
  // Open Order & State Sync
  // =========================================================================

  async function openOrder(orderId, preferredTab) {
    showLoading("正在加载定制工单", "读取图解 DSL、校验报告与版本历史...");
    try {
      const spec = await API.getOrder(orderId);
      await loadOrderSpecIntoState(spec, preferredTab);
    } catch (err) {
      showToast(err.message || "加载工单失败", "error");
    } finally {
      hideLoading();
    }
  }

  function defaultTabForStage(stage) {
    if (stage === "created" || stage === "brief_ready" || stage === "planned_awaiting_gate1") {
      return "plan";
    }
    if (stage === "test_feedback_received" || stage === "verified") {
      return "feedback";
    }
    return "pattern";
  }

  async function loadOrderSpecIntoState(spec, preferredTab) {
    state.currentOrderId = spec.order_id;
    state.currentSpec = spec;
    state.notation = (spec.gauge && spec.gauge.notation) || state.notation || "CN_LETTER";
    state.preview3dCache = null;
    state.latestDiff = null;

    // Seed Gate 1 selected options from spec.decisions
    state.gate1SelectedOptions = {};
    (spec.decisions || []).forEach(function (d) {
      state.gate1SelectedOptions[d.topic] = d.selected_option_id;
    });

    // Seed resolved assumptions from spec.parts
    state.resolvedAssumptionIds = new Set();
    (spec.parts || []).forEach(function (p) {
      (p.assumptions || []).forEach(function (a) {
        if (a.resolved) state.resolvedAssumptionIds.add(a.id);
      });
    });

    openEventStream(spec.order_id);
    showOrderDetailView();
    renderSidebarOrders();

    // Load snapshots quietly in background
    try {
      const snapRes = await API.listSnapshots(spec.order_id);
      state.snapshots = snapRes.snapshots || [];
    } catch (_err) {
      state.snapshots = [];
    }

    renderOrderChrome();
    const targetTab = preferredTab || defaultTabForStage(spec.stage);
    await switchSubTab(targetTab);
  }

  // =========================================================================
  // Order Header, 7-Step Stepper, Gate Banner & Reference Images
  // =========================================================================

  function renderOrderChrome() {
    const spec = state.currentSpec;
    if (!spec) return;

    $("order-title").textContent = (spec.brief && spec.brief.title) || spec.order_id;
    $("order-version-badge").textContent = "v" + spec.version;

    const stageBadge = $("order-stage-badge");
    stageBadge.textContent = STAGE_LABELS[spec.stage] || spec.stage;
    stageBadge.className = "badge badge-stage " + stageBadgeClass(spec.stage);

    const g = spec.gauge || {};
    const totalGrams = (spec.parts || []).reduce(function (acc, p) {
      return acc + (Number(p.estimated_yarn_grams) || 0);
    }, 0);

    $("order-meta-pills").innerHTML = [
      '<span class="meta-pill">单号 <strong class="mono">' + escapeHtml(spec.order_id) + "</strong></span>",
      '<span class="meta-pill">目标身高 <strong>' + escapeHtml(g.target_height_cm) + " cm</strong></span>",
      '<span class="meta-pill">线材 <strong>' + escapeHtml(g.yarn_name) + " / " + escapeHtml(g.hook_size_mm) + "mm</strong></span>",
      '<span class="meta-pill">密度 <strong>' +
        escapeHtml(g.stitches_per_cm) +
        "针 × " +
        escapeHtml(g.rows_per_cm) +
        "行/cm</strong></span>",
      '<span class="meta-pill">校准系数 <strong class="mono">' +
        Number(g.calibration_factor || 1).toFixed(3) +
        "</strong></span>",
      totalGrams > 0
        ? '<span class="meta-pill">估算总用线 <strong>' + totalGrams.toFixed(1) + " g</strong></span>"
        : "",
    ].join("");

    renderPipelineStepper(spec);
    renderGateBanner(spec);
    renderRefImages(spec);
    updateTabBadges(spec);
  }

  function renderPipelineStepper(spec) {
    const orderNum = STAGE_ORDER[spec.stage] || 0;
    const html = PIPELINE_STEPS.map(function (step) {
      let cls = "step-node";
      let circleText = String(step.idx);

      if (orderNum > step.idx || (spec.stage === "verified" && step.idx === 7)) {
        cls += " completed";
        circleText = "✓";
      } else if (
        orderNum === step.idx ||
        (spec.stage === "test_feedback_received" && step.idx === 7)
      ) {
        cls += step.gate ? " gate" : " active";
      }

      return (
        '<div class="' +
        cls +
        '">' +
        '<div class="step-circle">' +
        circleText +
        "</div>" +
        '<div class="step-label">' +
        escapeHtml(step.label) +
        "</div>" +
        (step.gate ? '<div class="step-gate-tag">' + escapeHtml(step.gate) + "</div>" : "") +
        "</div>"
      );
    }).join("");

    $("pipeline-stepper").innerHTML = html;
  }

  function renderGateBanner(spec) {
    const banner = $("gate-banner");
    const stage = spec.stage;

    if (stage === "planned_awaiting_gate1") {
      banner.className = "gate-banner gate-amber";
      banner.innerHTML =
        '<div class="gate-banner-text">' +
        "<strong>Gate 1 等待人工审核：确认部件拆分、工艺方案与可拆卸清单</strong>" +
        "<p>请在下方核对 DesignBrief 与多方案对比单选卡；确认无误后点击审批通过，系统将并行执行 Step 3–6。</p>" +
        "</div>" +
        '<div class="gate-banner-actions">' +
        '<button type="button" class="btn btn-primary btn-sm" data-jump-tab="plan" data-scroll-to="gate1-box">前往 Gate 1 审批 →</button>' +
        "</div>";
      return;
    }

    if (stage === "checked_awaiting_gate2") {
      const val = spec.validation;
      const errCount = val ? val.error_count : 0;
      const warnCount = val ? val.warning_count : 0;
      const unresolvedCount = countUnresolvedAssumptions(spec);
      const cls = errCount > 0 ? "gate-crimson" : "gate-terracotta";
      banner.className = "gate-banner " + cls;
      banner.innerHTML =
        '<div class="gate-banner-text">' +
        "<strong>Gate 2 等待图解审校：自动检查已完成（" +
        errCount +
        " 错误 / " +
        warnCount +
        " 警告" +
        (unresolvedCount > 0 ? " / " + unresolvedCount + " 项设计假设待核查" : "") +
        "）</strong>" +
        "<p>请结合 3D 预览、逐圈图解和工艺假设进行审校；通过后将导出「试钩校验版」进入 Step 7 实物验证。</p>" +
        "</div>" +
        '<div class="gate-banner-actions">' +
        (unresolvedCount > 0
          ? '<button type="button" class="btn btn-warning-soft btn-sm" data-jump-tab="craft">核查设计假设 (' +
            unresolvedCount +
            ")</button>"
          : "") +
        '<button type="button" class="btn btn-primary btn-sm" data-jump-tab="pattern" data-scroll-to="gate2-action-section">前往 Gate 2 审校 →</button>' +
        "</div>";
      return;
    }

    if (stage === "test_feedback_received") {
      banner.className = "gate-banner gate-amber";
      banner.innerHTML =
        '<div class="gate-banner-text">' +
        "<strong>Gate 3 实物试钩闭环：已应用试钩反馈并完成增量修订（v" +
        escapeHtml(spec.version) +
        "）</strong>" +
        "<p>请查看版本 Diff 与修订后图解；确认实物复核满意后，可正式发布已验证客户交付版并沉淀部件至经验库。</p>" +
        "</div>" +
        '<div class="gate-banner-actions">' +
        '<button type="button" class="btn btn-secondary btn-sm" data-jump-tab="pattern">查看修订后图解</button>' +
        '<button type="button" class="btn btn-sage btn-sm" data-jump-tab="feedback" data-scroll-to="verify-delivery-box">前往发布交付版 →</button>' +
        "</div>";
      return;
    }

    if (stage === "verified") {
      banner.className = "gate-banner gate-sage";
      banner.innerHTML =
        '<div class="gate-banner-text">' +
        "<strong>✓ 已通过实物验证并正式发布客户交付版（" +
        escapeHtml(formatTime(spec.verified_at)) +
        "）</strong>" +
        "<p>图解已锁定校验状态，可直接导出交付版 HTML/Markdown 文档，或继续沉淀优质部件到工艺经验库。</p>" +
        "</div>" +
        '<div class="gate-banner-actions">' +
        '<a class="btn btn-sage btn-sm" href="' +
        escapeHtml(API.getExportUrl(spec.order_id, "delivery", "html", true)) +
        '" target="_blank">下载交付版 HTML</a>' +
        '<a class="btn btn-secondary btn-sm" href="' +
        escapeHtml(API.getExportUrl(spec.order_id, "delivery", "md", true)) +
        '" target="_blank">下载交付版 MD</a>' +
        "</div>";
      return;
    }

    banner.className = "gate-banner hidden";
    banner.innerHTML = "";
  }

  function renderRefImages(spec) {
    const imgs = (spec.brief && spec.brief.reference_images) || [];
    $("ref-image-count").textContent = imgs.length + " 张";
    const container = $("ref-image-thumbs");

    if (!imgs.length) {
      container.innerHTML = '<span class="ref-thumb-empty">暂未上传客户参考图，点击右侧按钮上传</span>';
      return;
    }

    container.innerHTML = imgs
      .map(function (rawPath, idx) {
        const url = resolveRefImageUrl(spec.order_id, rawPath);
        const name = String(rawPath).replace(/\\/g, "/").split("/").pop();
        return (
          '<button type="button" class="ref-thumb" data-lightbox-url="' +
          escapeHtml(url) +
          '" data-lightbox-name="' +
          escapeHtml(name) +
          '" title="查看大图：' +
          escapeHtml(name) +
          '">' +
          '<img src="' +
          escapeHtml(url) +
          '" alt="参考图 ' +
          (idx + 1) +
          '" />' +
          "</button>"
        );
      })
      .join("");
  }

  function countUnresolvedAssumptions(spec) {
    let count = 0;
    (spec.parts || []).forEach(function (p) {
      (p.assumptions || []).forEach(function (a) {
        if (!state.resolvedAssumptionIds.has(a.id)) count += 1;
      });
    });
    return count;
  }

  function updateTabBadges(spec) {
    // Assumptions badge
    const unresolved = countUnresolvedAssumptions(spec);
    const asmBadge = $("tab-badge-assumptions");
    if (unresolved > 0) {
      asmBadge.textContent = String(unresolved);
      asmBadge.className = "tab-badge";
    } else {
      asmBadge.className = "tab-badge hidden";
    }

    // Linter badge
    const lintBadge = $("tab-badge-lint");
    if (spec.validation) {
      if (spec.validation.passed) {
        lintBadge.textContent = "PASS";
        lintBadge.className = "tab-badge badge-ok";
      } else {
        lintBadge.textContent = spec.validation.error_count + " 错";
        lintBadge.className = "tab-badge badge-err";
      }
    } else {
      lintBadge.className = "tab-badge hidden";
    }

    // Feedback badge
    const fbCount = (spec.test_feedbacks || []).length;
    const fbBadge = $("tab-badge-feedback");
    if (fbCount > 0) {
      fbBadge.textContent = String(fbCount);
      fbBadge.className = "tab-badge badge-ok";
    } else {
      fbBadge.className = "tab-badge hidden";
    }
  }

  // =========================================================================
  // Sub-Tab Switching & Rendering
  // =========================================================================

  async function switchSubTab(tabName) {
    state.activeTab = tabName;
    const btns = $("order-tabs").querySelectorAll(".subtab-btn");
    btns.forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-tab") === tabName);
    });

    ["plan", "craft", "pattern", "feedback"].forEach(function (t) {
      const panel = $("panel-" + t);
      panel.classList.toggle("hidden", t !== tabName);
      panel.classList.toggle("active", t === tabName);
    });

    if (tabName === "plan") {
      renderPlanTab();
    } else if (tabName === "craft") {
      renderCraftTab();
    } else if (tabName === "pattern") {
      await renderPatternAnd3DTab();
    } else if (tabName === "feedback") {
      renderFeedbackTab();
    }
  }

  // -------------------------------------------------------------------------
  // Sub-Tab 1: 需求与规划 (Gate 1)
  // -------------------------------------------------------------------------

  function renderPlanTab() {
    const spec = state.currentSpec;
    if (!spec) return;
    const brief = spec.brief || {};
    const swatches = brief.color_palette || [];
    const checklist = brief.checklist || [];
    const decisions = spec.decisions || [];
    const parts = spec.parts || [];

    const briefHtml =
      '<div class="brief-grid">' +
      '<div class="card">' +
      '<div class="card-header"><h2>需求摘要与色卡 (DesignBrief)</h2>' +
      '<span class="badge badge-neutral">Step 1</span></div>' +
      '<div class="summary-kv">' +
      '<div class="summary-block"><div class="summary-block-label">客户原始需求</div><div>' +
      escapeHtml(brief.raw_description || "-") +
      "</div></div>" +
      (brief.appearance_summary
        ? '<div class="summary-block"><div class="summary-block-label">造型轮廓提炼</div><div>' +
          escapeHtml(brief.appearance_summary) +
          "</div></div>"
        : "") +
      (brief.expression_details
        ? '<div class="summary-block"><div class="summary-block-label">表情与五官细节</div><div>' +
          escapeHtml(brief.expression_details) +
          "</div></div>"
        : "") +
      '<div class="summary-block"><div class="summary-block-label">服饰 / 配件 / 可拆卸标记</div><div class="kb-tags">' +
      (brief.removable_parts || [])
        .map(function (r) {
          return '<span class="badge badge-stage">可拆卸：' + escapeHtml(r) + "</span>";
        })
        .join("") +
      (brief.clothing_items || [])
        .map(function (c) {
          return '<span class="kb-tag">服饰：' + escapeHtml(c) + "</span>";
        })
        .join("") +
      (brief.accessory_items || [])
        .map(function (a) {
          return '<span class="kb-tag">配饰：' + escapeHtml(a) + "</span>";
        })
        .join("") +
      "</div></div>" +
      "</div>" +
      (swatches.length
        ? '<div class="swatch-grid">' +
          swatches
            .map(function (s) {
              return (
                '<div class="swatch-card">' +
                '<span class="swatch-dot" style="background:' +
                escapeHtml(s.hex || "#F5EFE6") +
                '"></span>' +
                '<div class="swatch-info">' +
                '<div class="swatch-name">' +
                escapeHtml(s.name) +
                (s.yarn_code ? ' <span class="mono" style="font-weight:400;color:var(--ink-muted)">' + escapeHtml(s.yarn_code) + "</span>" : "") +
                "</div>" +
                '<div class="swatch-usage" title="' +
                escapeHtml(s.usage || "") +
                '">' +
                escapeHtml(s.usage || s.hex || "") +
                "</div>" +
                "</div>" +
                "</div>"
              );
            })
            .join("") +
          "</div>"
        : "") +
      "</div>" +
      '<div class="card">' +
      '<div class="card-header"><h2>需求核对清单</h2>' +
      '<span class="badge badge-neutral">' +
      checklist.length +
      " 项</span></div>" +
      (checklist.length
        ? '<ul class="checklist-list">' +
          checklist
            .map(function (item) {
              return (
                '<li class="checklist-item' +
                (item.verified ? " verified" : "") +
                '">' +
                '<span class="checklist-icon">' +
                (item.verified ? "✓" : "•") +
                "</span>" +
                '<div><div><span class="badge badge-neutral" style="margin-right:6px">' +
                escapeHtml(item.category) +
                "</span><strong>" +
                escapeHtml(item.requirement) +
                "</strong></div>" +
                (item.notes
                  ? '<div style="font-size:12px;color:var(--ink-muted);margin-top:2px">' +
                    escapeHtml(item.notes) +
                    "</div>"
                  : "") +
                "</div></li>"
              );
            })
            .join("") +
          "</ul>"
        : '<div class="field-hint">暂无核对条目</div>') +
      "</div>" +
      "</div>";

    const decisionsHtml =
      '<div class="card">' +
      '<div class="card-header"><h2>多方案工艺对比决策</h2>' +
      '<span class="badge badge-neutral">' +
      decisions.length +
      " 项决策</span></div>" +
      (decisions.length
        ? decisions
            .map(function (d, dIdx) {
              const currentSelected = state.gate1SelectedOptions[d.topic] || d.selected_option_id;
              return (
                '<div class="decision-block">' +
                '<div class="decision-header">' +
                "<h3>" +
                escapeHtml(d.topic) +
                "</h3>" +
                '<div class="kb-tags">' +
                (d.part_ids || [])
                  .map(function (pid) {
                    return '<span class="kb-tag mono">' + escapeHtml(pid) + "</span>";
                  })
                  .join("") +
                "</div></div>" +
                '<p class="decision-rationale">AI 选型依据：' +
                escapeHtml(d.rationale || "-") +
                "</p>" +
                '<div class="options-grid">' +
                (d.options || [])
                  .map(function (opt) {
                    const isSel = opt.option_id === currentSelected;
                    const radioName = "decision_opt_" + dIdx;
                    return (
                      '<label class="option-card' +
                      (isSel ? " selected" : "") +
                      '" data-decision-topic="' +
                      escapeHtml(d.topic) +
                      '" data-option-id="' +
                      escapeHtml(opt.option_id) +
                      '">' +
                      '<div class="option-card-top">' +
                      '<input type="radio" name="' +
                      radioName +
                      '" value="' +
                      escapeHtml(opt.option_id) +
                      '"' +
                      (isSel ? " checked" : "") +
                      " />" +
                      '<div><strong>' +
                      escapeHtml(opt.title) +
                      "</strong> " +
                      (opt.recommended ? '<span class="badge badge-sage">推荐</span>' : "") +
                      "</div></div>" +
                      '<p class="option-approach">' +
                      escapeHtml(opt.approach) +
                      "</p>" +
                      '<ul class="pros-cons-list">' +
                      (opt.pros || [])
                        .map(function (p) {
                          return '<li class="pro">+ ' + escapeHtml(p) + "</li>";
                        })
                        .join("") +
                      (opt.cons || [])
                        .map(function (c) {
                          return '<li class="con">− ' + escapeHtml(c) + "</li>";
                        })
                        .join("") +
                      "</ul></label>"
                    );
                  })
                  .join("") +
                "</div></div>"
              );
            })
            .join("")
        : '<div class="field-hint">当前订单未生成对比决策</div>') +
      "</div>";

    const partsTableHtml =
      '<div class="card">' +
      '<div class="card-header"><h2>部件规划表 (Part Plan)</h2>' +
      '<span class="badge badge-neutral">共 ' +
      parts.length +
      " 个部件</span></div>" +
      '<div class="table-wrap"><table class="studio-table">' +
      "<thead><tr>" +
      "<th>部件名称</th><th>类别</th><th>数量</th><th>装配</th><th>几何原型</th><th>尺寸 (高×最大直径)</th><th>起针方式</th><th>主色</th><th>工艺简述</th>" +
      "</tr></thead><tbody>" +
      parts
        .map(function (p) {
          const prof = p.profile || {};
          return (
            "<tr>" +
            "<td><strong>" +
            escapeHtml(p.name) +
            '</strong><div class="mono" style="color:var(--ink-muted)">' +
            escapeHtml(p.part_id) +
            "</div></td>" +
            '<td><span class="kb-tag">' +
            escapeHtml(CATEGORY_LABELS[p.category] || p.category) +
            "</span></td>" +
            "<td>×" +
            escapeHtml(p.quantity) +
            "</td>" +
            "<td>" +
            (p.removable
              ? '<span class="badge badge-stage">可拆卸</span>'
              : '<span class="badge badge-neutral">固定</span>') +
            "</td>" +
            '<td class="mono">' +
            escapeHtml(prof.shape || "-") +
            "</td>" +
            '<td class="mono">' +
            escapeHtml(prof.target_height_cm) +
            " × " +
            escapeHtml(prof.max_diameter_cm) +
            " cm</td>" +
            '<td class="mono">' +
            escapeHtml(prof.start_method || "MR") +
            " " +
            escapeHtml(prof.start_stitches || 6) +
            (prof.joined_rounds ? " (引拔)" : " (螺旋)") +
            "</td>" +
            '<td><span class="color-inline"><span class="color-dot-sm" style="background:' +
            escapeHtml(prof.primary_hex || "#F5EFE6") +
            '"></span>' +
            escapeHtml(prof.primary_color || "-") +
            "</span></td>" +
            "<td>" +
            escapeHtml(p.description || "-") +
            "</td>" +
            "</tr>"
          );
        })
        .join("") +
      "</tbody></table></div></div>";

    const gate1BoxHtml =
      '<div class="card gate-action-card" id="gate1-box">' +
      '<div class="card-header"><h2>Gate 1 人工审核与规划控制</h2>' +
      '<span class="badge ' +
      (spec.stage === "planned_awaiting_gate1" ? "badge-amber" : "badge-sage") +
      '">' +
      (spec.stage === "planned_awaiting_gate1" ? "等待确认" : "已通过（可重新调整并重算）") +
      "</span></div>" +
      '<div class="form-grid-2">' +
      '<div class="form-group">' +
      '<label for="gate1-height">如需微调目标身高 (cm)</label>' +
      '<input type="number" id="gate1-height" step="0.5" min="4" max="95" value="' +
      escapeHtml((spec.gauge && spec.gauge.target_height_cm) || 18) +
      '" />' +
      "</div>" +
      '<div class="form-group">' +
      '<label for="gate1-removable">可拆卸部件清单（顿号或逗号分隔）</label>' +
      '<input type="text" id="gate1-removable" value="' +
      escapeHtml((brief.removable_parts || []).join("、")) +
      '" />' +
      "</div>" +
      "</div>" +
      '<div class="form-group">' +
      '<label for="gate1-notes">审核意见 / 打回修改要求（可选）</label>' +
      '<textarea id="gate1-notes" rows="2" placeholder="如打回重规划，请填写需要增删的部件、尺寸比例调整或造型偏好..."></textarea>' +
      "</div>" +
      '<div class="gate-action-buttons">' +
      '<button type="button" class="btn btn-warning-soft" id="btn-gate1-reject">打回并重新规划部件</button>' +
      '<button type="button" class="btn btn-primary btn-lg" id="btn-gate1-approve">✓ 审批通过，并行生成 Step 3–6 图解 →</button>' +
      "</div>" +
      "</div>";

    $("plan-content").innerHTML = briefHtml + decisionsHtml + partsTableHtml + gate1BoxHtml;

    // Bind decision radio selection
    $("plan-content")
      .querySelectorAll(".option-card")
      .forEach(function (card) {
        card.addEventListener("click", function () {
          const topic = card.getAttribute("data-decision-topic");
          const optId = card.getAttribute("data-option-id");
          state.gate1SelectedOptions[topic] = optId;
          const group = card.parentElement.querySelectorAll(".option-card");
          group.forEach(function (el) {
            const match = el.getAttribute("data-option-id") === optId;
            el.classList.toggle("selected", match);
            const radio = el.querySelector('input[type="radio"]');
            if (radio) radio.checked = match;
          });
        });
      });

    $("btn-gate1-reject").addEventListener("click", function () {
      submitGate1(false);
    });
    $("btn-gate1-approve").addEventListener("click", function () {
      submitGate1(true);
    });
  }

  async function submitGate1(approved) {
    const spec = state.currentSpec;
    if (!spec) return;

    const rawHeight = parseFloat($("gate1-height").value);
    const rawRemovable = $("gate1-removable").value.trim();
    const removableList = rawRemovable
      ? rawRemovable
          .split(/[,，、;；]+/)
          .map(function (s) {
            return s.trim();
          })
          .filter(Boolean)
      : [];
    const notes = $("gate1-notes").value.trim();

    if (!approved && !notes) {
      showToast("打回重新规划时请先填写修改意见", "warning");
      return;
    }

    const payload = {
      approved: approved,
      selected_options: state.gate1SelectedOptions,
      revision_notes: notes,
      updated_removable_parts: removableList,
      updated_target_height_cm: isNaN(rawHeight) ? null : rawHeight,
    };

    showLoading(
      approved ? "Step 3–6 批量并行生成中" : "正在按人工意见重新规划部件",
      approved
        ? "并行检索工艺经验 → 计算逐圈确定性针法 → 编排装配 → 自动 Linter 校验..."
        : "正在更新部件拆分与备选工艺方案..."
    );

    try {
      const updated = await API.submitGate1(spec.order_id, payload);
      await loadOrders();
      if (approved) {
        showToast("Step 3–6 已完成！请审校逐圈图解、3D 预览与设计假设", "success");
        await loadOrderSpecIntoState(updated, "pattern");
      } else {
        showToast("已按修改意见重新规划，请再次确认 Gate 1", "info");
        await loadOrderSpecIntoState(updated, "plan");
      }
    } catch (err) {
      showToast(err.message || "Gate 1 提交失败", "error");
    } finally {
      hideLoading();
    }
  }

  // -------------------------------------------------------------------------
  // Sub-Tab 2: 工艺依据与假设
  // -------------------------------------------------------------------------

  function renderCraftTab() {
    const spec = state.currentSpec;
    if (!spec) return;

    const parts = spec.parts || [];
    const allRefsCount = parts.reduce(function (acc, p) {
      return acc + ((p.craft_references && p.craft_references.length) || 0);
    }, 0);
    const allAssumptions = [];
    parts.forEach(function (p) {
      (p.assumptions || []).forEach(function (a) {
        allAssumptions.push({ part: p, assumption: a });
      });
    });

    if (allRefsCount === 0 && allAssumptions.length === 0) {
      $("craft-content").innerHTML =
        '<div class="empty-state">' +
        "<h3>尚未执行 Step 3 工艺经验检索</h3>" +
        "<p>请先在「01 需求与规划 (Gate 1)」确认部件拆分并审批通过，系统将自动为每个部件匹配工艺原语并显式标注设计假设。</p>" +
        '<button type="button" class="btn btn-primary" data-jump-tab="plan">返回 Gate 1 审批</button>' +
        "</div>";
      return;
    }

    const unresolvedCount = allAssumptions.filter(function (x) {
      return !state.resolvedAssumptionIds.has(x.assumption.id);
    }).length;

    const riskMap = {
      high: { cls: "badge-crimson", label: "高风险假设" },
      medium: { cls: "badge-amber", label: "中风险假设" },
      low: { cls: "badge-sage", label: "低风险假设" },
    };

    const assumptionsCard =
      '<div class="card assumptions-highlight-card">' +
      '<div class="card-header">' +
      "<div><h2>⚠ 显式设计假设核查清单（共 " +
      allAssumptions.length +
      " 项，待确认 " +
      unresolvedCount +
      " 项）</h2>" +
      '<div class="field-hint" style="margin:4px 0 0">勾选确认已核查的假设将在 Gate 2 审批时一并归档记录。</div></div>' +
      '<button type="button" class="btn btn-secondary btn-sm" id="btn-resolve-all-asm">全部勾选已核查</button>' +
      "</div>" +
      (allAssumptions.length
        ? allAssumptions
            .map(function (entry) {
              const a = entry.assumption;
              const p = entry.part;
              const checked = state.resolvedAssumptionIds.has(a.id);
              const risk = riskMap[a.risk_level] || riskMap.medium;
              return (
                '<label class="assumption-item' +
                (checked ? " resolved" : "") +
                '">' +
                '<input type="checkbox" data-asm-id="' +
                escapeHtml(a.id) +
                '"' +
                (checked ? " checked" : "") +
                " />" +
                '<div class="assumption-body">' +
                '<div class="assumption-meta">' +
                '<span class="badge ' +
                risk.cls +
                '">' +
                escapeHtml(risk.label) +
                "</span>" +
                '<span class="badge badge-neutral">' +
                escapeHtml(p.name) +
                " (" +
                escapeHtml(p.part_id) +
                ")</span>" +
                '<span class="mono" style="font-size:11px;color:var(--ink-muted)">' +
                escapeHtml(a.id) +
                "</span>" +
                (checked ? '<span class="badge badge-sage">✓ 已核查</span>' : "") +
                "</div>" +
                "<div><strong>" +
                escapeHtml(a.description) +
                "</strong></div>" +
                (a.verification_hint
                  ? '<div class="assumption-hint">核查要点：' + escapeHtml(a.verification_hint) + "</div>"
                  : "") +
                "</div></label>"
              );
            })
            .join("")
        : '<div class="field-hint">全部部件均有高置信度工艺参考，无待核查假设。</div>') +
      "</div>";

    const partsCraftHtml = parts
      .map(function (p) {
        const refs = p.craft_references || [];
        return (
          '<div class="card craft-part-card">' +
          '<div class="card-header">' +
          "<div><h3>" +
          escapeHtml(p.name) +
          ' <span class="mono" style="font-weight:400;color:var(--ink-muted)">(' +
          escapeHtml(p.part_id) +
          ")</span></h3></div>" +
          '<span class="badge badge-neutral">匹配 ' +
          refs.length +
          " 条工艺原语</span>" +
          "</div>" +
          (refs.length
            ? '<div class="craft-ref-list">' +
              refs
                .map(function (r) {
                  const pct = Math.round((Number(r.match_score) || 0) * 100);
                  return (
                    '<div class="craft-ref-item">' +
                    '<div class="craft-ref-top">' +
                    "<div><strong>" +
                    escapeHtml(r.title) +
                    '</strong><div class="craft-ref-source">来源：' +
                    escapeHtml(r.source_ref || r.primitive_id) +
                    "</div></div>" +
                    '<span class="badge ' +
                    (pct >= 65 ? "badge-sage" : "badge-amber") +
                    '">匹配度 ' +
                    pct +
                    "%</span>" +
                    "</div>" +
                    '<div class="craft-ref-field"><strong>适用条件：</strong>' +
                    escapeHtml(r.applicable_conditions || "-") +
                    "</div>" +
                    '<div class="craft-ref-field"><strong>差异说明：</strong>' +
                    escapeHtml(r.differences || "-") +
                    "</div>" +
                    '<div class="craft-ref-field"><strong>采纳工艺：</strong>' +
                    escapeHtml(r.adopted_notes || "-") +
                    "</div>" +
                    "</div>"
                  );
                })
                .join("") +
              "</div>"
            : '<div class="field-hint">未检索到直接匹配的工艺原语，已采用基础参数化几何公式生成。</div>') +
          "</div>"
        );
      })
      .join("");

    $("craft-content").innerHTML = assumptionsCard + partsCraftHtml;

    $("craft-content")
      .querySelectorAll("input[data-asm-id]")
      .forEach(function (chk) {
        chk.addEventListener("change", function () {
          const id = chk.getAttribute("data-asm-id");
          if (chk.checked) {
            state.resolvedAssumptionIds.add(id);
          } else {
            state.resolvedAssumptionIds.delete(id);
          }
          renderOrderChrome();
          renderCraftTab();
        });
      });

    const btnAll = $("btn-resolve-all-asm");
    if (btnAll) {
      btnAll.addEventListener("click", function () {
        allAssumptions.forEach(function (entry) {
          state.resolvedAssumptionIds.add(entry.assumption.id);
        });
        renderOrderChrome();
        renderCraftTab();
        showToast("已勾选全部设计假设，Gate 2 审批时将一并提交确认", "success");
      });
    }
  }

  // -------------------------------------------------------------------------
  // Sub-Tab 3: 逐圈图解与 3D 预览 (Gate 2)
  // -------------------------------------------------------------------------

  async function renderPatternAnd3DTab() {
    const spec = state.currentSpec;
    if (!spec) return;

    const hasRounds = (spec.parts || []).some(function (p) {
      return p.rounds && p.rounds.length > 0;
    });

    if (!hasRounds) {
      $("pattern-lint-header").innerHTML = "";
      $("tab-pattern-content").innerHTML =
        '<div class="empty-state">' +
        "<h3>尚未生成逐圈图解</h3>" +
        "<p>你可以在「01 需求与规划 (Gate 1)」审批生成，或直接在右侧 3D 视口点击 <strong>🧊 3D参考壳 → ✨ 切片拟合针法</strong> 从 .glb/.obj 一键拟合首个部件。</p>" +
        '<button type="button" class="btn btn-primary" data-jump-tab="plan">前往 Gate 1 审批</button>' +
        "</div>";
      $("gate2-action-section").innerHTML = "";
      await loadAndMountPreview3D(spec, false);
      return;
    }

    renderLintReportCard(spec);
    mountPatternView(spec);
    renderGate2ActionSection(spec);
    await loadAndMountPreview3D(spec, false);
  }

  function renderLintReportCard(spec) {
    const val = spec.validation;
    if (!val) {
      $("pattern-lint-header").innerHTML = "";
      return;
    }

    const passed = !!val.passed;
    const issues = val.issues || [];
    const aiNotes = val.ai_review_notes || [];

    $("pattern-lint-header").innerHTML =
      '<div class="card lint-report-card">' +
      '<div class="lint-summary-row">' +
      '<div class="lint-stats">' +
      '<span class="badge ' +
      (passed ? "badge-sage" : "badge-crimson") +
      '">' +
      (passed ? "✓ Linter 自动校验通过" : "✕ Linter 拦截错误") +
      "</span>" +
      '<span class="badge ' +
      (val.error_count > 0 ? "badge-crimson" : "badge-neutral") +
      '">错误 ' +
      escapeHtml(val.error_count) +
      "</span>" +
      '<span class="badge ' +
      (val.warning_count > 0 ? "badge-amber" : "badge-neutral") +
      '">警告 ' +
      escapeHtml(val.warning_count) +
      "</span>" +
      '<span style="font-size:12px;color:var(--ink-muted)">校验时间：' +
      escapeHtml(formatTime(val.checked_at)) +
      "</span>" +
      "</div>" +
      '<div class="gate-banner-actions">' +
      '<button type="button" class="btn btn-secondary btn-xs" id="btn-quick-export-trial-html">试钩版 HTML</button>' +
      '<button type="button" class="btn btn-secondary btn-xs" id="btn-quick-export-trial-md">试钩版 MD</button>' +
      "</div>" +
      "</div>" +
      (issues.length
        ? '<div class="lint-issues-list">' +
          issues
            .map(function (iss) {
              const locParts = [];
              if (iss.part_id) locParts.push("部件:" + iss.part_id);
              if (iss.round_num) locParts.push("R" + iss.round_num);
              if (iss.assembly_step) locParts.push("装配#" + iss.assembly_step);
              return (
                '<div class="lint-issue-row sev-' +
                escapeHtml(iss.severity) +
                '">' +
                '<span class="badge ' +
                (iss.severity === "ERROR"
                  ? "badge-crimson"
                  : iss.severity === "WARNING"
                  ? "badge-amber"
                  : "badge-neutral") +
                '">' +
                escapeHtml(iss.severity) +
                "</span>" +
                '<div><div><strong class="mono">' +
                escapeHtml(iss.code) +
                "</strong> " +
                (locParts.length
                  ? '<span class="kb-tag mono">' + escapeHtml(locParts.join(" · ")) + "</span> "
                  : "") +
                escapeHtml(iss.message) +
                "</div>" +
                (iss.suggestion
                  ? '<div style="font-size:12px;color:var(--ink-secondary);margin-top:3px">建议：' +
                    escapeHtml(iss.suggestion) +
                    "</div>"
                  : "") +
                "</div></div>"
              );
            })
            .join("") +
          "</div>"
        : "") +
      (aiNotes.length
        ? '<div class="ai-review-box"><strong>AI 工艺复核建议</strong><ul>' +
          aiNotes
            .map(function (n) {
              return "<li>" + escapeHtml(n) + "</li>";
            })
            .join("") +
          "</ul></div>"
        : "") +
      "</div>";

    $("btn-quick-export-trial-html").addEventListener("click", function () {
      handlePatternExport("trial", "html", true);
    });
    $("btn-quick-export-trial-md").addEventListener("click", function () {
      handlePatternExport("trial", "md", true);
    });
  }

  function handlePatternExport(arg1, arg2, arg3) {
    const spec = state.currentSpec;
    if (!spec) return;
    let edition = spec.stage === "verified" ? "delivery" : "trial";
    let fmt = "html";
    let download = true;

    if (arg1 && typeof arg1 === "object") {
      edition = arg1.edition || edition;
      fmt = arg1.fmt || arg1.format || fmt;
      if (arg1.download !== undefined) download = !!arg1.download;
    } else {
      if (arg1) edition = arg1;
      if (arg2) fmt = arg2;
      if (arg3 !== undefined) download = !!arg3;
    }

    const url = API.getExportUrl(spec.order_id, edition, fmt, download);
    global.open(url, "_blank");
    showToast(
      "已打开导出文件（" + (edition === "delivery" ? "正式交付版" : "试钩校验版") + " · " + fmt.toUpperCase() + "）",
      "success"
    );
  }

  async function handlePromotePart(partArg) {
    const spec = state.currentSpec;
    if (!spec) return;
    let partIds = [];
    if (Array.isArray(partArg)) {
      partIds = partArg;
    } else if (partArg && typeof partArg === "object") {
      partIds = [partArg.part_id || partArg.partId].filter(Boolean);
    } else if (typeof partArg === "string") {
      partIds = [partArg];
    }
    if (!partIds.length) return;

    try {
      const res = await API.promoteToKnowledge(spec.order_id, partIds, "");
      await loadHealth();
      showToast(
        "已沉淀 " + (res.promoted_primitive_ids || partIds).length + " 个部件到工艺经验库！",
        "success"
      );
    } catch (err) {
      showToast(err.message || "沉淀经验库失败", "error");
    }
  }

  async function handleUpdateRound(partId, roundNum, payload) {
    const spec = state.currentSpec;
    if (!spec) return;
    try {
      const updated = await API.updateRound(spec.order_id, partId, roundNum, payload);
      state.currentSpec = updated;
      state.preview3dCache = null;
      renderOrderChrome();
      renderLintReportCard(updated);
      mountPatternView(updated);
      await loadAndMountPreview3D(updated, true);
      await loadOrders();
      const val = updated.validation;
      showToast(
        "已保存 R" +
          roundNum +
          " 修改并完成实时复检（" +
          (val && val.passed ? "0 错误通过" : (val ? val.error_count : 0) + " 项错误需处理") +
          "）",
        val && val.passed ? "success" : "warning"
      );
    } catch (err) {
      showToast(err.message || "单圈保存失败", "error");
      throw err;
    }
  }

  function mountPatternView(spec) {
    const container = $("tab-pattern-content");
    if (global.StudioPatternView && typeof global.StudioPatternView.render === "function") {
      global.StudioPatternView.render(container, spec, {
        notation: state.notation,
        onExport: handlePatternExport,
        onPromotePart: handlePromotePart,
        onUpdateRound: handleUpdateRound,
        onNotationChange: function (nextNotation) {
          state.notation = nextNotation;
        },
      });
    } else {
      container.innerHTML =
        '<div class="card"><div class="empty-state"><h3>图解视图组件未加载</h3>' +
        "<p>等待 /js/pattern_view.js 就绪（window.StudioPatternView.render）。</p></div></div>";
    }
  }

  async function loadAndMountPreview3D(spec, forceReload) {
    const container = $("preview3d-container");
    $("preview3d-meta").textContent =
      "目标身高 " +
      ((spec.gauge && spec.gauge.target_height_cm) || 18) +
      "cm · 校准系数 " +
      Number((spec.gauge && spec.gauge.calibration_factor) || 1).toFixed(3);

    try {
      if (!state.preview3dCache || forceReload) {
        state.preview3dCache = await API.getPreview3D(spec.order_id);
      }
      if (global.StudioPreview3D && typeof global.StudioPreview3D.mount === "function") {
        global.StudioPreview3D.mount(container, state.preview3dCache);
      } else {
        container.innerHTML =
          '<div style="padding:48px 18px;text-align:center;color:var(--ink-muted);font-size:13px">等待 /js/preview3d.js 就绪（window.StudioPreview3D.mount）</div>';
      }
    } catch (err) {
      container.innerHTML =
        '<div style="padding:32px 16px;text-align:center;color:var(--status-crimson);font-size:12.5px">3D 预览数据加载失败：' +
        escapeHtml(err.message) +
        "</div>";
    }
  }

  function renderGate2ActionSection(spec) {
    const resolvedCount = state.resolvedAssumptionIds.size;
    const totalAsm = (spec.parts || []).reduce(function (acc, p) {
      return acc + ((p.assumptions && p.assumptions.length) || 0);
    }, 0);

    $("gate2-action-section").innerHTML =
      '<div class="card gate-action-card">' +
      '<div class="card-header"><h2>Gate 2 图解审校与试钩版导出</h2>' +
      '<span class="badge ' +
      (spec.stage === "checked_awaiting_gate2" ? "badge-amber" : "badge-sage") +
      '">已确认假设 ' +
      resolvedCount +
      " / " +
      totalAsm +
      "</span></div>" +
      '<div class="form-group">' +
      '<label for="gate2-notes">审校打回修订意见（如：毛线帽帽口稍小请放宽、垂耳略长需缩短2圈等）</label>' +
      '<textarea id="gate2-notes" rows="2" placeholder="点击「打回并局部修订」时，系统会自动定位受影响部件并重算针法与重新校验..."></textarea>' +
      "</div>" +
      '<div class="gate-action-buttons">' +
      '<button type="button" class="btn btn-warning-soft" id="btn-gate2-reject">打回并局部修订图解</button>' +
      '<button type="button" class="btn btn-primary btn-lg" id="btn-gate2-approve">✓ Gate 2 审批通过 · 导出试钩校验版 →</button>' +
      "</div>" +
      "</div>";

    $("btn-gate2-reject").addEventListener("click", function () {
      submitGate2(false);
    });
    $("btn-gate2-approve").addEventListener("click", function () {
      submitGate2(true);
    });
  }

  async function submitGate2(approved) {
    const spec = state.currentSpec;
    if (!spec) return;
    const notes = $("gate2-notes").value.trim();

    if (!approved && !notes) {
      showToast("打回局部修订时请填写具体问题部件与修改说明", "warning");
      return;
    }

    const payload = {
      approved: approved,
      revision_notes: notes,
      resolved_assumption_ids: Array.from(state.resolvedAssumptionIds),
    };

    showLoading(
      approved ? "正在导出试钩校验版" : "正在执行局部修订与自动复检",
      approved
        ? "生成试钩版 HTML / Markdown 并记录审校快照..."
        : "定位受影响部件 → 重算确定性针法 → 同步装配与 Linter 复检..."
    );

    try {
      const updated = await API.submitGate2(spec.order_id, payload);
      await loadOrders();
      if (approved) {
        showToast("Gate 2 审批通过！已导出试钩校验版，可进入 Step 7 录入实物试钩反馈", "success");
        await loadOrderSpecIntoState(updated, "feedback");
      } else {
        showToast("局部修订与自动校验完成，请再次核查 Gate 2", "info");
        await loadOrderSpecIntoState(updated, "pattern");
      }
    } catch (err) {
      showToast(err.message || "Gate 2 提交失败", "error");
    } finally {
      hideLoading();
    }
  }

  // -------------------------------------------------------------------------
  // Sub-Tab 4: 试钩反馈与版本 Diff (Step 7)
  // -------------------------------------------------------------------------

  function renderFeedbackTab() {
    const spec = state.currentSpec;
    if (!spec) return;

    const parts = spec.parts || [];
    const g = spec.gauge || {};
    const feedbacks = spec.test_feedbacks || [];
    const revisions = (spec.revisions || []).slice().reverse();
    const snaps = state.snapshots || [];

    const hasRounds = parts.some(function (p) {
      return p.rounds && p.rounds.length > 0;
    });

    if (!hasRounds) {
      $("feedback-content").innerHTML =
        '<div class="empty-state">' +
        "<h3>尚未到达 Step 7 实物试钩阶段</h3>" +
        "<p>完成 Gate 1 部件审批与 Gate 2 试钩版导出后，即可在此录入试钩实测反馈、对比版本差异并发布正式交付版。</p>" +
        '<button type="button" class="btn btn-primary" data-jump-tab="plan">返回需求与规划</button>' +
        "</div>";
      return;
    }

    const scaleGridHtml = parts
      .map(function (p) {
        return (
          '<div class="scale-override-item">' +
          '<label for="scale-' +
          escapeHtml(p.part_id) +
          '">' +
          escapeHtml(p.name) +
          (p.removable ? ' <span class="badge badge-stage">可拆</span>' : "") +
          "</label>" +
          '<div class="scale-override-row">' +
          '<input type="number" class="part-scale-input" data-part-id="' +
          escapeHtml(p.part_id) +
          '" id="scale-' +
          escapeHtml(p.part_id) +
          '" step="0.02" min="0.75" max="1.35" value="1.00" />' +
          '<span style="font-size:11.5px;color:var(--ink-muted)">倍</span>' +
          "</div></div>"
        );
      })
      .join("");

    const leftColHtml =
      '<div class="card">' +
      '<div class="card-header">' +
      "<div><h2>录入试钩员实物反馈 (Step 7)</h2></div>" +
      '<button type="button" class="btn btn-accent-soft btn-xs" id="btn-fill-sample-fb">✦ 填入典型试钩反馈示例</button>' +
      "</div>" +
      '<form id="feedback-form">' +
      '<div class="form-grid-2">' +
      '<div class="form-group"><label for="fb-tester">试钩员姓名</label>' +
      '<input type="text" id="fb-tester" value="林师傅（内部试钩）" /></div>' +
      '<div class="form-group"><label for="fb-measured-height">实测成品总身高 (cm)</label>' +
      '<input type="number" id="fb-measured-height" step="0.1" min="3" max="100" placeholder="目标 ' +
      escapeHtml(g.target_height_cm) +
      ' cm，留空不校准" /></div>' +
      "</div>" +
      '<div class="form-grid-2">' +
      '<div class="form-group"><label for="fb-yarn">实测线材</label>' +
      '<input type="text" id="fb-yarn" value="' +
      escapeHtml(g.yarn_name || "四股牛奶棉") +
      '" /></div>' +
      '<div class="form-group"><label for="fb-hook">实测钩针 (mm)</label>' +
      '<input type="number" id="fb-hook" step="0.25" value="' +
      escapeHtml(g.hook_size_mm || 2.0) +
      '" /></div>' +
      "</div>" +
      '<div class="form-group"><label for="fb-fit">穿脱与松紧说明</label>' +
      '<textarea id="fb-fit" rows="2" placeholder="例如：毛线帽套过垂耳根部时略紧，建议帽口围度放宽；背带裤穿脱顺滑..."></textarea></div>' +
      '<div class="form-group"><label for="fb-stability">稳定性与塞棉备注</label>' +
      '<textarea id="fb-stability" rows="2" placeholder="例如：头部偏重，建议颈部增加定型条或在臀部底部加重珠以稳固坐姿..."></textarea></div>' +
      '<div class="form-group"><label for="fb-appearance">外观与细节备注（可选）</label>' +
      '<input type="text" id="fb-appearance" placeholder="例如：表情比例协调，耳长自然" /></div>' +
      '<div class="form-group"><label for="fb-adjustments">逐条修改需求（每行一条，可选）</label>' +
      '<textarea id="fb-adjustments" rows="2" placeholder="例如：\n毛线帽加宽 10%\n加强颈部塞棉支撑"></textarea></div>' +
      '<div class="form-group"><label>局部部件围度/松紧缩放微调（1.00 = 不变，>1.00 放宽，<1.00 收紧）</label>' +
      '<div class="scale-override-grid">' +
      scaleGridHtml +
      "</div></div>" +
      '<div class="gate-action-buttons">' +
      '<button type="submit" class="btn btn-primary btn-lg">提交试钩反馈并触发增量修订 →</button>' +
      "</div>" +
      "</form></div>" +
      // Past feedback records
      (feedbacks.length
        ? '<div class="card"><div class="card-header"><h2>已录入试钩记录</h2><span class="badge badge-sage">' +
          feedbacks.length +
          " 次</span></div>" +
          feedbacks
            .slice()
            .reverse()
            .map(function (fb) {
              return (
                '<div class="summary-block" style="margin-bottom:10px">' +
                '<div class="timeline-top"><strong>' +
                escapeHtml(fb.tester_name) +
                "</strong>" +
                (fb.measured_height_cm
                  ? '<span class="badge badge-amber">实测 ' + escapeHtml(fb.measured_height_cm) + "cm</span>"
                  : "") +
                '<span class="timeline-time">' +
                escapeHtml(formatTime(fb.submitted_at)) +
                "</span></div>" +
                (fb.fit_and_wear_notes
                  ? '<div style="font-size:12.5px"><strong>穿脱松紧：</strong>' +
                    escapeHtml(fb.fit_and_wear_notes) +
                    "</div>"
                  : "") +
                (fb.stability_notes
                  ? '<div style="font-size:12.5px"><strong>稳定性：</strong>' +
                    escapeHtml(fb.stability_notes) +
                    "</div>"
                  : "") +
                (fb.appearance_notes
                  ? '<div style="font-size:12.5px"><strong>外观备注：</strong>' +
                    escapeHtml(fb.appearance_notes) +
                    "</div>"
                  : "") +
                "</div>"
              );
            })
            .join("") +
          "</div>"
        : "");

    // Right column: Verify & KB promotion + Version Diff + Revision Timeline
    const snapOptions = snaps
      .map(function (s) {
        return (
          '<option value="' +
          escapeHtml(s.id) +
          '">#' +
          escapeHtml(s.id) +
          " · v" +
          escapeHtml(s.version) +
          " · " +
          escapeHtml(s.summary || s.stage) +
          "</option>"
        );
      })
      .join("");

    const canVerify = !(spec.validation && !spec.validation.passed);
    const verifyBoxHtml =
      '<div class="card verify-card" id="verify-delivery-box">' +
      '<div class="card-header"><h2>正式发布已验证交付版 + 沉淀经验库</h2>' +
      (spec.stage === "verified"
        ? '<span class="badge badge-sage">✓ 已发布</span>'
        : '<span class="badge badge-amber">Gate 3</span>') +
      "</div>" +
      '<p class="field-hint">勾选本次实钩表现优秀的部件，发布正式交付版时将自动沉淀为结构化工艺原语，供后续定制单复用。</p>' +
      '<div class="kb-promote-list">' +
      parts
        .map(function (p) {
          return (
            '<label class="kb-promote-chip">' +
            '<input type="checkbox" class="kb-promote-chk" value="' +
            escapeHtml(p.part_id) +
            '" checked />' +
            "<span>" +
            escapeHtml(p.name) +
            "</span></label>"
          );
        })
        .join("") +
      "</div>" +
      (!canVerify
        ? '<div class="lint-issue-row sev-ERROR" style="margin-bottom:10px">当前仍存在 Linter 校验错误，请先完成修订后再发布正式交付版。</div>'
        : "") +
      '<div class="gate-action-buttons">' +
      '<button type="button" class="btn btn-secondary btn-sm" id="btn-promote-only">仅沉淀所选部件至经验库</button>' +
      '<button type="button" class="btn btn-sage btn-lg" id="btn-verify-deliver"' +
      (!canVerify ? " disabled" : "") +
      ">✓ 正式发布已验证交付版</button>" +
      "</div>" +
      (spec.stage === "verified"
        ? '<div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--border-warm);display:flex;gap:10px;flex-wrap:wrap">' +
          '<a class="btn btn-sage btn-sm" href="' +
          escapeHtml(API.getExportUrl(spec.order_id, "delivery", "html", true)) +
          '" target="_blank">下载正式交付版 HTML</a>' +
          '<a class="btn btn-secondary btn-sm" href="' +
          escapeHtml(API.getExportUrl(spec.order_id, "delivery", "md", true)) +
          '" target="_blank">下载正式交付版 Markdown</a>' +
          "</div>"
        : "") +
      "</div>";

    const diffCardHtml =
      '<div class="card">' +
      '<div class="card-header"><h2>版本快照对比 (Version Diff)</h2>' +
      '<span class="badge badge-neutral">' +
      snaps.length +
      " 个快照</span></div>" +
      (snaps.length >= 2
        ? '<div class="diff-controls">' +
          '<div class="form-group"><label for="diff-from">基线快照 (From)</label><select id="diff-from">' +
          snapOptions +
          "</select></div>" +
          '<div class="form-group"><label for="diff-to">目标快照 (To)</label><select id="diff-to">' +
          snapOptions +
          "</select></div>" +
          '<button type="button" class="btn btn-secondary btn-sm" id="btn-run-diff">对比差异</button>' +
          "</div>" +
          '<div id="diff-result-container"></div>'
        : '<div class="field-hint">至少产生 2 个版本快照后可对比密度校准与部件圈数变化。</div>') +
      "</div>";

    const timelineHtml =
      '<div class="card">' +
      '<div class="card-header"><h2>修订时间线</h2>' +
      '<span class="badge badge-neutral">' +
      revisions.length +
      " 条记录</span></div>" +
      '<div class="timeline">' +
      revisions
        .map(function (rev) {
          return (
            '<div class="timeline-item actor-' +
            escapeHtml(rev.actor || "system") +
            '">' +
            '<div class="timeline-top">' +
            '<span class="badge badge-version">v' +
            escapeHtml(rev.version) +
            "</span>" +
            '<span class="badge badge-neutral">' +
            escapeHtml(rev.actor) +
            "</span>" +
            '<span class="timeline-time">' +
            escapeHtml(formatTime(rev.timestamp)) +
            "</span>" +
            "</div>" +
            "<div><strong>" +
            escapeHtml(rev.summary) +
            "</strong></div>" +
            (rev.changes && rev.changes.length
              ? '<ul class="timeline-changes">' +
                rev.changes
                  .map(function (c) {
                    return "<li>" + escapeHtml(c) + "</li>";
                  })
                  .join("") +
                "</ul>"
              : "") +
            "</div>"
          );
        })
        .join("") +
      "</div></div>";

    $("feedback-content").innerHTML =
      '<div class="feedback-layout"><div>' +
      leftColHtml +
      "</div><div>" +
      verifyBoxHtml +
      diffCardHtml +
      timelineHtml +
      "</div></div>";

    // Bind Step 7 handlers
    $("btn-fill-sample-fb").addEventListener("click", function () {
      const targetH = Number(g.target_height_cm || 18);
      $("fb-measured-height").value = (targetH * 0.92).toFixed(1);
      $("fb-fit").value = "毛线帽帽口套过垂耳根部时略紧，建议帽口围度放宽约 10%；背带裤穿脱顺畅。";
      $("fb-stability").value = "头部塞棉较饱满略微前倾，建议颈部加塞支撑条并加固缝合。";
      $("fb-appearance").value = "垂耳弧度和豆豆眼比例非常可爱。";
      $("fb-adjustments").value = "整体按实测高度反推校准密度\n毛线帽围度放宽 1.10 倍";

      // If a hat/beanie/clothes removable part exists, bump its scale input to 1.10
      const inputs = $("feedback-content").querySelectorAll(".part-scale-input");
      inputs.forEach(function (inp) {
        const pid = inp.getAttribute("data-part-id") || "";
        if (/hat|beanie|cap|帽/i.test(pid)) {
          inp.value = "1.10";
        }
      });
      showToast("已填入典型试钩实测反馈，点击下方按钮可触发增量修订", "info");
    });

    $("feedback-form").addEventListener("submit", handleFeedbackSubmit);

    $("btn-verify-deliver").addEventListener("click", handleVerifyDeliver);
    $("btn-promote-only").addEventListener("click", handlePromoteSelectedFromTab);

    if (snaps.length >= 2) {
      // Pick first snapshot with generated rounds (or earliest) vs latest
      const defaultFromIdx = Math.max(0, snaps.length - 2);
      const fromSelect = $("diff-from");
      const toSelect = $("diff-to");
      fromSelect.value = String(snaps[defaultFromIdx].id);
      toSelect.value = String(snaps[snaps.length - 1].id);

      $("btn-run-diff").addEventListener("click", runVersionDiff);
      runVersionDiff();
    }
  }

  function getSelectedKbPromotePartIds() {
    const ids = [];
    $("feedback-content")
      .querySelectorAll(".kb-promote-chk:checked")
      .forEach(function (chk) {
        ids.push(chk.value);
      });
    return ids;
  }

  async function handleFeedbackSubmit(e) {
    e.preventDefault();
    const spec = state.currentSpec;
    if (!spec) return;

    const measuredH = parseFloat($("fb-measured-height").value);
    const adjustments = $("fb-adjustments")
      .value.split(/\r?\n/)
      .map(function (s) {
        return s.trim();
      })
      .filter(Boolean);

    const scaleOverrides = {};
    $("feedback-content")
      .querySelectorAll(".part-scale-input")
      .forEach(function (inp) {
        const val = parseFloat(inp.value);
        const pid = inp.getAttribute("data-part-id");
        if (pid && !isNaN(val) && Math.abs(val - 1.0) >= 0.01) {
          scaleOverrides[pid] = val;
        }
      });

    const payload = {
      tester_name: $("fb-tester").value.trim() || "内部试钩员",
      actual_yarn: $("fb-yarn").value.trim() || (spec.gauge && spec.gauge.yarn_name) || "四股牛奶棉",
      actual_hook_mm: parseFloat($("fb-hook").value) || (spec.gauge && spec.gauge.hook_size_mm) || 2.0,
      measured_height_cm: isNaN(measuredH) ? null : measuredH,
      fit_and_wear_notes: $("fb-fit").value.trim(),
      stability_notes: $("fb-stability").value.trim(),
      appearance_notes: $("fb-appearance").value.trim(),
      requested_adjustments: adjustments,
      part_scale_overrides: scaleOverrides,
      mark_verified: false,
    };

    showLoading("Step 7 试钩增量修订中", "正在反推实测密度系数、重算受影响部件并执行自动 Linter 复检...");
    try {
      const updated = await API.submitFeedback(spec.order_id, payload);
      await loadOrders();
      showToast("试钩反馈已应用并生成新版本 v" + updated.version + "！", "success");
      await loadOrderSpecIntoState(updated, "feedback");
    } catch (err) {
      showToast(err.message || "提交试钩反馈失败", "error");
    } finally {
      hideLoading();
    }
  }

  async function runVersionDiff() {
    const spec = state.currentSpec;
    if (!spec) return;
    const fromId = parseInt($("diff-from").value, 10);
    const toId = parseInt($("diff-to").value, 10);
    const container = $("diff-result-container");
    if (isNaN(fromId) || isNaN(toId)) return;

    container.innerHTML = '<div class="field-hint">正在计算版本差异...</div>';
    try {
      const diff = await API.diffSnapshots(spec.order_id, fromId, toId);
      state.latestDiff = diff;
      renderDiffResult(diff);
    } catch (err) {
      container.innerHTML =
        '<div class="lint-issue-row sev-ERROR">对比失败：' + escapeHtml(err.message) + "</div>";
    }
  }

  function renderDiffResult(diff) {
    const container = $("diff-result-container");
    const partDiffs = diff.part_diffs || [];

    const summaryHtml =
      '<div class="diff-summary-strip">' +
      '<span class="badge badge-version">v' +
      escapeHtml(diff.from_version) +
      " → v" +
      escapeHtml(diff.to_version) +
      "</span>" +
      '<span class="badge ' +
      (diff.gauge_changed ? "badge-amber" : "badge-neutral") +
      '">密度校准 ' +
      Number(diff.calibration_before || 1).toFixed(3) +
      " → " +
      Number(diff.calibration_after || 1).toFixed(3) +
      "</span>" +
      (diff.errors_before !== null || diff.errors_after !== null
        ? '<span class="badge badge-neutral">Linter 错误 ' +
          escapeHtml(diff.errors_before === null ? "-" : diff.errors_before) +
          " → " +
          escapeHtml(diff.errors_after === null ? "-" : diff.errors_after) +
          "</span>"
        : "") +
      "</div>";

    if (!partDiffs.length) {
      container.innerHTML =
        summaryHtml +
        '<div class="field-hint">两个快照之间各部件圈数与直径未发生变化（可能仅阶段流转或文本备注更新）。</div>';
      return;
    }

    const tableHtml =
      '<div class="table-wrap"><table class="studio-table">' +
      "<thead><tr><th>部件</th><th>状态</th><th>圈数变化</th><th>最大针数</th><th>直径 (cm)</th></tr></thead><tbody>" +
      partDiffs
        .map(function (pd) {
          const stBadge =
            pd.status === "added"
              ? '<span class="badge badge-sage">新增</span>'
              : pd.status === "removed"
              ? '<span class="badge badge-crimson">移除</span>'
              : '<span class="badge badge-amber">修订</span>';
          const roundsTxt =
            pd.status === "modified"
              ? pd.rounds_before + " → " + pd.rounds_after
              : pd.rounds_after !== undefined
              ? String(pd.rounds_after)
              : "-";
          const stitchesTxt =
            pd.status === "modified" ? pd.max_stitches_before + " → " + pd.max_stitches_after : "-";
          const diaTxt =
            pd.status === "modified"
              ? Number(pd.diameter_before_cm).toFixed(1) + " → " + Number(pd.diameter_after_cm).toFixed(1)
              : "-";
          return (
            "<tr>" +
            "<td><strong>" +
            escapeHtml(pd.name) +
            "</strong></td>" +
            "<td>" +
            stBadge +
            "</td>" +
            '<td class="mono">' +
            escapeHtml(roundsTxt) +
            "</td>" +
            '<td class="mono">' +
            escapeHtml(stitchesTxt) +
            "</td>" +
            '<td class="mono">' +
            escapeHtml(diaTxt) +
            "</td>" +
            "</tr>"
          );
        })
        .join("") +
      "</tbody></table></div>";

    container.innerHTML = summaryHtml + tableHtml;
  }

  async function handleVerifyDeliver() {
    const spec = state.currentSpec;
    if (!spec) return;
    const partIds = getSelectedKbPromotePartIds();

    showLoading(
      "正在发布正式已验证交付版",
      "执行最终 Linter 校验、生成客户交付版文档并将已选部件沉淀至工艺经验库..."
    );
    try {
      const updated = await API.verifyOrder(spec.order_id, partIds);
      await Promise.all([loadOrders(), loadHealth()]);
      showToast("正式已验证交付版发布成功！已同步沉淀 " + partIds.length + " 个部件至经验库", "success");
      await loadOrderSpecIntoState(updated, "feedback");
    } catch (err) {
      showToast(err.message || "发布交付版失败", "error");
    } finally {
      hideLoading();
    }
  }

  async function handlePromoteSelectedFromTab() {
    const partIds = getSelectedKbPromotePartIds();
    if (!partIds.length) {
      showToast("请先至少勾选一个要沉淀的部件", "warning");
      return;
    }
    await handlePromotePart(partIds);
  }

  // =========================================================================
  // Knowledge Base Modal
  // =========================================================================

  async function openKnowledgeModal() {
    $("kb-modal").classList.remove("hidden");
    await fetchAndRenderKnowledge();
  }

  function closeKnowledgeModal() {
    $("kb-modal").classList.add("hidden");
  }

  async function fetchAndRenderKnowledge() {
    const q = $("kb-search-input").value.trim();
    const category = $("kb-filter-category").value;
    const removableVal = $("kb-filter-removable").value;

    const params = { top_k: 50 };
    if (q) params.q = q;
    if (category) params.category = category;
    if (removableVal === "true") params.removable = true;
    if (removableVal === "false") params.removable = false;

    $("kb-summary-line").textContent = "正在检索工艺经验库...";
    try {
      const res = await API.listKnowledge(params);
      const items = res.items || [];
      $("kb-summary-line").textContent =
        (res.mode === "search" ? "检索模式" : "全量浏览") + " · 共找到 " + items.length + " 条工艺原语";
      renderKnowledgeCards(items, res.mode === "search");
    } catch (err) {
      $("kb-list").innerHTML =
        '<div class="lint-issue-row sev-ERROR">加载工艺经验库失败：' + escapeHtml(err.message) + "</div>";
    }
  }

  function renderKnowledgeCards(items, isSearch) {
    const listEl = $("kb-list");
    if (!items.length) {
      listEl.innerHTML =
        '<div class="empty-state" style="grid-column:1/-1"><h3>未匹配到工艺原语</h3><p>请尝试更换关键词或清除筛选条件。</p></div>';
      return;
    }

    listEl.innerHTML = items
      .map(function (entry) {
        const p = entry.primitive || {};
        const scorePct = Math.round((Number(entry.score) || 0) * 100);
        const paramsObj = p.recommended_params || {};
        const paramKeys = Object.keys(paramsObj).slice(0, 6);

        return (
          '<article class="kb-card">' +
          '<div class="kb-card-top">' +
          "<div><h3>" +
          escapeHtml(p.title) +
          '</h3><div class="mono" style="font-size:11px;color:var(--ink-muted)">' +
          escapeHtml(p.primitive_id) +
          " · " +
          escapeHtml(p.source_ref || "工作室标准库") +
          "</div></div>" +
          '<div style="display:flex;gap:5px;flex-wrap:wrap;justify-content:flex-end">' +
          '<span class="badge badge-sage">验证 ×' +
          escapeHtml(p.verified_count || 1) +
          "</span>" +
          (isSearch ? '<span class="badge badge-amber">' + scorePct + "%</span>" : "") +
          "</div></div>" +
          '<div class="kb-tags">' +
          '<span class="badge badge-neutral">' +
          escapeHtml(CATEGORY_LABELS[p.category] || p.category) +
          "</span>" +
          (p.removable_applicable ? '<span class="badge badge-stage">支持可拆卸</span>' : "") +
          (p.tags || [])
            .map(function (t) {
              return '<span class="kb-tag">#' + escapeHtml(t) + "</span>";
            })
            .join("") +
          "</div>" +
          '<div class="craft-ref-field"><strong>适用条件：</strong>' +
          escapeHtml(p.applicable_conditions || "-") +
          "</div>" +
          '<div class="craft-ref-field"><strong>工艺要点：</strong>' +
          escapeHtml(p.craft_notes || "-") +
          "</div>" +
          (paramKeys.length
            ? '<div class="kb-tags">' +
              paramKeys
                .map(function (k) {
                  return (
                    '<span class="kb-tag mono">' +
                    escapeHtml(k) +
                    ": " +
                    escapeHtml(
                      typeof paramsObj[k] === "object" ? JSON.stringify(paramsObj[k]) : paramsObj[k]
                    ) +
                    "</span>"
                  );
                })
                .join("") +
              "</div>"
            : "") +
          (p.pitfalls && p.pitfalls.length
            ? '<div class="kb-pitfalls"><strong>⚠ 避坑提示</strong><ul>' +
              p.pitfalls
                .map(function (pf) {
                  return "<li>" + escapeHtml(pf) + "</li>";
                })
                .join("") +
              "</ul></div>"
            : "") +
          "</article>"
        );
      })
      .join("");
  }

  // =========================================================================
  // Reference Image Upload & Lightbox
  // =========================================================================

  async function handleImageFileSelected(e) {
    const file = e.target.files && e.target.files[0];
    e.target.value = "";
    if (!file || !state.currentOrderId) return;

    showLoading("正在上传参考图", file.name);
    try {
      await API.uploadImage(state.currentOrderId, file);
      const updated = await API.getOrder(state.currentOrderId);
      state.currentSpec = updated;
      renderRefImages(updated);
      showToast("参考图已上传：" + file.name, "success");
    } catch (err) {
      showToast(err.message || "上传参考图失败", "error");
    } finally {
      hideLoading();
    }
  }

  function openLightbox(url, caption) {
    $("lightbox-img").src = url;
    $("lightbox-caption").textContent = caption || "";
    $("lightbox-modal").classList.remove("hidden");
  }

  function closeLightbox() {
    $("lightbox-modal").classList.add("hidden");
    $("lightbox-img").src = "";
  }

  // =========================================================================
  // Static Event Bindings
  // =========================================================================

  function bindStaticEvents() {
    // Sidebar actions
    $("btn-new-order").addEventListener("click", showNewOrderView);
    $("btn-open-kb").addEventListener("click", openKnowledgeModal);

    // Order list delegation
    $("order-list").addEventListener("click", function (e) {
      const item = e.target.closest(".order-item[data-order-id]");
      if (!item) return;
      const oid = item.getAttribute("data-order-id");
      if (oid) openOrder(oid);
    });

    // New order form
    $("btn-fill-flagship").addEventListener("click", fillFlagshipSample);
    $("input-yarn-preset").addEventListener("change", function (e) {
      applyYarnPresetToInputs(e.target.value);
    });

    $("removable-presets").addEventListener("click", function (e) {
      const btn = e.target.closest(".chip-toggle[data-value]");
      if (!btn) return;
      toggleRemovableItem(btn.getAttribute("data-value"));
    });

    $("btn-add-removable").addEventListener("click", function () {
      addRemovableItem($("input-custom-removable").value);
      $("input-custom-removable").value = "";
    });

    $("input-custom-removable").addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        addRemovableItem(e.target.value);
        e.target.value = "";
      }
    });

    $("selected-removable-tags").addEventListener("click", function (e) {
      const btn = e.target.closest("button[data-remove-chip]");
      if (!btn) return;
      toggleRemovableItem(btn.getAttribute("data-remove-chip"));
    });

    $("btn-reset-order-form").addEventListener("click", function () {
      state.removableSelections = [];
      setTimeout(function () {
        applyYarnPresetToInputs($("input-yarn-preset").value);
        renderRemovableTags();
      }, 0);
    });

    $("new-order-form").addEventListener("submit", handleCreateOrderSubmit);

    // Order detail actions
    const btnCopyBlueprint = $("btn-copy-blueprint");
    if (btnCopyBlueprint) {
      btnCopyBlueprint.addEventListener("click", async function () {
        if (!state.currentOrderId) return;
        try {
          const bp = await API.exportBlueprint(state.currentOrderId);
          const text = JSON.stringify(bp, null, 2);
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(text);
            showToast("已复制当前工单蓝图 JSON，可直接粘贴发给 Agent 大脑继续优化", "success");
          } else {
            const blob = new Blob([text], { type: "application/json" });
            const a = document.createElement("a");
            a.href = URL.createObjectURL(blob);
            a.download = state.currentOrderId + "_blueprint.json";
            a.click();
            showToast("已下载当前工单蓝图 JSON", "success");
          }
        } catch (err) {
          showToast(err.message || "导出蓝图 JSON 失败", "error");
        }
      });
    }

    $("btn-refresh-order").addEventListener("click", function () {
      if (state.currentOrderId) openOrder(state.currentOrderId, state.activeTab);
    });

    $("btn-delete-order").addEventListener("click", async function () {
      if (!state.currentOrderId) return;
      if (!global.confirm("确定删除当前定制单及其全部版本快照吗？此操作不可撤销。")) return;
      showLoading("正在删除工单", state.currentOrderId);
      try {
        await API.deleteOrder(state.currentOrderId);
        await loadOrders();
        showToast("已删除定制单", "info");
        if (state.orders.length > 0) {
          await openOrder(state.orders[0].order_id);
        } else {
          showNewOrderView();
        }
      } catch (err) {
        showToast(err.message || "删除工单失败", "error");
      } finally {
        hideLoading();
      }
    });

    // Reference image upload & lightbox
    $("btn-upload-image").addEventListener("click", function () {
      $("input-ref-image").click();
    });
    $("input-ref-image").addEventListener("change", handleImageFileSelected);
    $("ref-image-thumbs").addEventListener("click", function (e) {
      const btn = e.target.closest(".ref-thumb[data-lightbox-url]");
      if (!btn) return;
      openLightbox(btn.getAttribute("data-lightbox-url"), btn.getAttribute("data-lightbox-name"));
    });

    // Sub-tabs switching
    $("order-tabs").addEventListener("click", function (e) {
      const btn = e.target.closest(".subtab-btn[data-tab]");
      if (!btn) return;
      switchSubTab(btn.getAttribute("data-tab"));
    });

    // Reload 3D button
    $("btn-reload-3d").addEventListener("click", function () {
      if (state.currentSpec) {
        loadAndMountPreview3D(state.currentSpec, true);
      }
    });

    // Delegated quick-jump buttons (from Gate Banner / Empty states)
    $("view-order-detail").addEventListener("click", async function (e) {
      const btn = e.target.closest("[data-jump-tab]");
      if (!btn) return;
      const tab = btn.getAttribute("data-jump-tab");
      const scrollId = btn.getAttribute("data-scroll-to");
      if (tab) {
        await switchSubTab(tab);
        if (scrollId) {
          const targetEl = $(scrollId);
          if (targetEl) targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }
    });

    // Knowledge Base modal
    $("btn-close-kb").addEventListener("click", closeKnowledgeModal);
    $("kb-modal").addEventListener("click", function (e) {
      if (e.target === $("kb-modal")) closeKnowledgeModal();
    });
    $("btn-kb-search").addEventListener("click", fetchAndRenderKnowledge);
    $("kb-search-input").addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        e.preventDefault();
        fetchAndRenderKnowledge();
      }
    });
    $("kb-filter-category").addEventListener("change", fetchAndRenderKnowledge);
    $("kb-filter-removable").addEventListener("change", fetchAndRenderKnowledge);

    // Lightbox modal
    $("btn-close-lightbox").addEventListener("click", closeLightbox);
    $("lightbox-modal").addEventListener("click", function (e) {
      if (e.target === $("lightbox-modal")) closeLightbox();
    });

    // Escape key closes modals
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        closeKnowledgeModal();
        closeLightbox();
      }
    });

    renderRemovableTags();
  }

  // Expose minimal debug/integration hook on window
  global.StudioApp = {
    openOrder: openOrder,
    switchSubTab: switchSubTab,
    showToast: showToast,
    getCurrentOrderId: function () {
      return state.currentOrderId;
    },
    getCurrentSpec: function () {
      return state.currentSpec;
    },
    openPatternWorkspaceForStudio: async function () {
      showOrderDetailView();
      await switchSubTab("pattern");
    },
    applyUpdatedSpec: async function (spec) {
      if (!spec) return;
      await loadOrders();
      await loadOrderSpecIntoState(spec, "pattern");
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})(window);
