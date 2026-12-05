/**
 * Crochet Pattern Studio — Round-by-Round Pattern Viewer & Assembly Card
 * Exports: window.StudioPatternView = { render(containerEl, spec, options) }
 */
(function (global) {
  "use strict";

  const STYLE_ID = "studio-pattern-view-styles";

  const CATEGORY_LABELS = {
    head: "头部",
    body: "身体",
    limb: "四肢",
    ear: "耳朵",
    tail: "尾巴",
    clothes: "服饰",
    accessory: "配饰",
    feature: "五官/细节",
  };

  const SHAPE_LABELS = {
    sphere: "球体",
    ellipsoid: "椭球体",
    pear: "梨形躯干",
    cylinder: "圆柱体",
    cone: "圆锥体",
    oval_flat: "扁椭圆片",
    tube_curved: "弯曲管状",
    garment_tube: "套筒服饰",
    garment_flat: "片钩服饰",
    strap: "织带/围巾",
    hair_wig: "动漫假发帽底+发片",
    joined_tubes: "双腿锁针连体",
    raglan_top: "插肩袖上衣",
    pleated_skirt: "放量百褶裙",
    shoe_boot: "鞋靴(椭圆底+BLO立边)",
    freeform_sculpt: "自由截面雕塑",
  };

  const COLOR_HEX_FALLBACK = {
    奶白色: "#F7F1E3",
    米白色: "#F5EFE6",
    米白: "#F5EFE6",
    白色: "#FFFFFF",
    燕麦卡其: "#D8C3A5",
    卡其色: "#CBB292",
    雾霾牛仔蓝: "#6D8EA0",
    牛仔蓝: "#5B7D95",
    焦糖棕: "#A46B48",
    深棕: "#6B442A",
    樱花粉: "#F2C6CE",
    豆沙粉: "#D89A9E",
    暖姜黄: "#DDA448",
    森林绿: "#4A6E52",
    鼠尾草绿: "#7F9C84",
    炭黑: "#383431",
    浅灰: "#C9C4BC",
  };

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = [
      ".pv-root{display:flex;flex-direction:column;gap:14px;font-family:var(--font-sans,'PingFang SC','Microsoft YaHei',sans-serif);color:var(--ink-primary,#2C241E);}",
      ".pv-card{background:var(--bg-surface,#FFFFFF);border:1px solid var(--border-warm,#E4DACE);border-radius:var(--radius-lg,14px);box-shadow:var(--shadow-xs,0 1px 2px rgba(44,36,30,0.05));overflow:hidden;}",
      ".pv-toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 14px;padding:12px 16px;background:var(--bg-surface,#FFFFFF);border:1px solid var(--border-warm,#E4DACE);border-radius:var(--radius-lg,14px);}",
      ".pv-notation-group{display:inline-flex;align-items:center;padding:3px;border-radius:9px;background:var(--bg-warm,#F4EFE6);border:1px solid var(--border-warm,#E4DACE);gap:2px;}",
      ".pv-not-btn{border:none;background:transparent;color:var(--ink-secondary,#5C4E44);font-size:12px;font-weight:600;padding:5px 11px;border-radius:7px;cursor:pointer;transition:all .15s ease;white-space:nowrap;}",
      ".pv-not-btn.is-active{background:var(--bg-surface,#FFFFFF);color:var(--accent-terracotta,#C85A32);box-shadow:0 1px 3px rgba(44,36,30,0.1);}",
      ".pv-export-bar{display:flex;flex-wrap:wrap;align-items:center;gap:6px;}",
      ".pv-export-group{display:inline-flex;align-items:center;gap:4px;padding:3px 6px;border-radius:8px;background:var(--bg-warm,#F4EFE6);border:1px solid var(--border-warm,#E4DACE);}",
      ".pv-export-label{font-size:11px;font-weight:700;color:var(--ink-muted,#8A7A6E);padding:0 4px;}",
      ".pv-exp-btn{border:1px solid var(--border-strong,#CFC0AE);background:var(--bg-surface,#FFFFFF);color:var(--ink-primary,#2C241E);font-size:11.5px;font-weight:600;padding:4px 8px;border-radius:6px;cursor:pointer;transition:all .14s ease;}",
      ".pv-exp-btn:hover{border-color:var(--accent-terracotta,#C85A32);color:var(--accent-terracotta,#C85A32);background:var(--accent-terracotta-soft,#F9EAE3);}",
      ".pv-exp-btn.is-delivery{border-color:rgba(78,122,91,0.45);color:var(--status-sage-dark,#3B6046);}",
      ".pv-exp-btn.is-delivery:hover{border-color:var(--status-sage,#4E7A5B);background:var(--status-sage-soft,#E8F2EC);color:var(--status-sage-dark,#3B6046);}",

      ".pv-summary-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;}",
      "@media (max-width:960px){.pv-summary-grid{grid-template-columns:repeat(2,minmax(0,1fr));}}",
      ".pv-stat{background:var(--bg-surface,#FFFFFF);border:1px solid var(--border-warm,#E4DACE);border-radius:11px;padding:10px 12px;display:flex;flex-direction:column;gap:3px;}",
      ".pv-stat-label{font-size:11px;font-weight:600;color:var(--ink-muted,#8A7A6E);letter-spacing:0.02em;}",
      ".pv-stat-value{font-size:16px;font-weight:700;color:var(--ink-primary,#2C241E);line-height:1.25;}",
      ".pv-stat-sub{font-size:11px;color:var(--ink-secondary,#5C4E44);}",
      ".pv-stat-status-ok{color:var(--status-sage,#4E7A5B);}",
      ".pv-stat-status-err{color:var(--status-crimson,#C0392B);}",
      ".pv-stat-status-warn{color:var(--status-amber-dark,#A96018);}",

      ".pv-filter-bar{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:10px 14px;background:var(--bg-warm,#F4EFE6);border:1px solid var(--border-warm,#E4DACE);border-radius:11px;}",
      ".pv-pill{display:inline-flex;align-items:center;gap:5px;padding:5px 10px;border-radius:999px;border:1px solid var(--border-warm,#E4DACE);background:var(--bg-surface,#FFFFFF);color:var(--ink-secondary,#5C4E44);font-size:12px;font-weight:500;cursor:pointer;transition:all .14s ease;}",
      ".pv-pill:hover{border-color:var(--accent-terracotta,#C85A32);color:var(--ink-primary,#2C241E);}",
      ".pv-pill.is-active{background:var(--accent-terracotta,#C85A32);border-color:var(--accent-terracotta,#C85A32);color:#FFFFFF;font-weight:600;}",
      ".pv-pill.is-active .pv-pill-rem{background:rgba(255,255,255,0.22);color:#FFFFFF;}",
      ".pv-dot{width:10px;height:10px;border-radius:50%;border:1px solid rgba(44,36,30,0.25);flex-shrink:0;display:inline-block;}",
      ".pv-pill-rem{font-size:10px;padding:1px 5px;border-radius:999px;background:var(--accent-terracotta-soft,#F9EAE3);color:var(--accent-terracotta,#C85A32);font-weight:700;}",
      ".pv-pill-issue{font-size:10px;font-weight:700;padding:0 5px;border-radius:999px;background:var(--status-crimson,#C0392B);color:#FFFFFF;}",
      ".pv-pill-issue.is-warn{background:var(--status-amber,#D9822B);}",

      ".pv-part-header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;padding:13px 16px;background:linear-gradient(180deg,#FDFBF7 0%,#F7F2E9 100%);border-bottom:1px solid var(--border-warm,#E4DACE);}",
      ".pv-part-title-wrap{display:flex;flex-wrap:wrap;align-items:center;gap:8px;}",
      ".pv-part-name{margin:0;font-size:15.5px;font-weight:700;color:var(--ink-primary,#2C241E);}",
      ".pv-code-tag{font-family:var(--font-mono,Consolas,monospace);font-size:11px;padding:1px 6px;border-radius:5px;background:rgba(44,36,30,0.06);color:var(--ink-secondary,#5C4E44);}",
      ".pv-badge{display:inline-flex;align-items:center;gap:4px;font-size:11px;font-weight:600;padding:2px 8px;border-radius:999px;}",
      ".pv-badge-rem{background:var(--accent-terracotta-soft,#F9EAE3);color:var(--accent-terracotta,#C85A32);}",
      ".pv-badge-cat{background:var(--bg-subtle,#ECE4D7);color:var(--ink-secondary,#5C4E44);}",
      ".pv-badge-qty{background:var(--status-sage-soft,#E8F2EC);color:var(--status-sage-dark,#3B6046);}",
      ".pv-promote-btn{display:inline-flex;align-items:center;gap:5px;padding:5px 11px;border-radius:7px;border:1px solid rgba(78,122,91,0.45);background:var(--status-sage-soft,#E8F2EC);color:var(--status-sage-dark,#3B6046);font-size:12px;font-weight:600;cursor:pointer;transition:all .15s ease;}",
      ".pv-promote-btn:hover:not(:disabled){background:var(--status-sage,#4E7A5B);color:#FFFFFF;border-color:var(--status-sage,#4E7A5B);}",
      ".pv-promote-btn.is-done{background:var(--status-sage,#4E7A5B);color:#FFFFFF;border-color:var(--status-sage,#4E7A5B);}",
      ".pv-promote-btn:disabled{opacity:0.6;cursor:not-allowed;}",

      ".pv-meta-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px 12px;padding:11px 16px;background:var(--bg-surface,#FFFFFF);border-bottom:1px solid var(--border-warm,#E4DACE);font-size:12px;}",
      "@media (max-width:860px){.pv-meta-grid{grid-template-columns:repeat(2,minmax(0,1fr));}}",
      ".pv-meta-item{display:flex;flex-direction:column;gap:2px;}",
      ".pv-meta-item.is-wide{grid-column:span 2;}",
      ".pv-meta-k{font-size:10.5px;font-weight:600;color:var(--ink-muted,#8A7A6E);}",
      ".pv-meta-v{color:var(--ink-primary,#2C241E);line-height:1.45;}",

      ".pv-part-issues{padding:8px 16px;display:flex;flex-direction:column;gap:6px;background:#FFFDFB;border-bottom:1px solid var(--border-warm,#E4DACE);}",
      ".pv-inline-issue{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px;padding:6px 10px;border-radius:7px;font-size:12px;line-height:1.45;}",
      ".pv-inline-issue.is-error{background:var(--status-crimson-soft,#FBEAE8);border-left:3px solid var(--status-crimson,#C0392B);color:var(--status-crimson-dark,#96291E);}",
      ".pv-inline-issue.is-warning{background:var(--status-amber-soft,#FDF3E6);border-left:3px solid var(--status-amber,#D9822B);color:var(--status-amber-dark,#A96018);}",
      ".pv-inline-issue.is-info{background:var(--bg-warm,#F4EFE6);border-left:3px solid var(--ink-muted,#8A7A6E);color:var(--ink-secondary,#5C4E44);}",
      ".pv-issue-code{font-family:var(--font-mono,Consolas,monospace);font-size:10.5px;font-weight:700;padding:1px 5px;border-radius:4px;background:rgba(0,0,0,0.07);}",
      ".pv-issue-tip{font-size:11.5px;opacity:0.92;margin-left:auto;}",

      ".pv-table-wrap{overflow-x:auto;}",
      ".pv-table{width:100%;border-collapse:collapse;font-size:12.5px;}",
      ".pv-table th{text-align:left;padding:8px 12px;font-size:11px;font-weight:700;color:var(--ink-muted,#8A7A6E);background:#FAF7F2;border-bottom:1px solid var(--border-warm,#E4DACE);white-space:nowrap;}",
      ".pv-table td{padding:8px 12px;border-bottom:1px solid #F0E8DC;vertical-align:top;line-height:1.45;}",
      ".pv-table tbody tr:last-child td{border-bottom:none;}",
      ".pv-table tbody tr:hover{background:#FCF9F4;}",
      ".pv-table tbody tr.pv-row-error{background:var(--status-crimson-soft,#FBEAE8) !important;}",
      ".pv-table tbody tr.pv-row-error td:first-child{box-shadow:inset 4px 0 0 var(--status-crimson,#C0392B);}",
      ".pv-table tbody tr.pv-row-warning{background:var(--status-amber-soft,#FDF3E6) !important;}",
      ".pv-table tbody tr.pv-row-warning td:first-child{box-shadow:inset 4px 0 0 var(--status-amber,#D9822B);}",
      ".pv-rnum{font-family:var(--font-mono,Consolas,monospace);font-weight:700;color:var(--ink-primary,#2C241E);white-space:nowrap;}",
      ".pv-color-cell{display:inline-flex;align-items:center;gap:5px;white-space:nowrap;font-size:12px;color:var(--ink-secondary,#5C4E44);}",
      ".pv-instr{font-family:var(--font-mono,Consolas,monospace);font-size:12.5px;font-weight:600;color:var(--ink-primary,#2C241E);word-break:break-word;}",
      ".pv-io-cell{font-family:var(--font-mono,Consolas,monospace);font-size:12px;white-space:nowrap;color:var(--ink-secondary,#5C4E44);}",
      ".pv-delta{display:inline-block;margin-left:4px;font-size:10.5px;font-weight:700;padding:0 5px;border-radius:4px;}",
      ".pv-delta.is-inc{background:#E8F2EC;color:#3B6046;}",
      ".pv-delta.is-dec{background:#F9EAE3;color:#A64622;}",
      ".pv-delta.is-eq{background:#F1ECE4;color:#8A7A6E;}",
      ".pv-tags-cell{display:flex;flex-wrap:wrap;gap:4px;}",
      ".pv-tag{display:inline-flex;align-items:center;font-size:10.5px;font-weight:700;padding:1px 6px;border-radius:5px;white-space:nowrap;}",
      ".pv-tag-stagger{background:#EAEAF9;color:#424899;}",
      ".pv-tag-loop{background:#E8F2EC;color:#3B6046;}",
      ".pv-tag-expose{background:#FDF3E6;color:#A96018;border:1px dashed rgba(217,130,43,0.55);}",
      ".pv-note-cell{font-size:12px;color:var(--ink-secondary,#5C4E44);max-width:260px;}",
      ".pv-row-issue-list{margin-top:6px;display:flex;flex-direction:column;gap:4px;}",
      ".pv-edit-btn{padding:2px 7px;border-radius:5px;border:1px solid var(--border-strong,#CFC0AE);background:#FFFFFF;color:var(--ink-secondary,#5C4E44);font-size:11px;font-weight:600;cursor:pointer;white-space:nowrap;}",
      ".pv-edit-btn:hover{border-color:var(--accent-terracotta,#C85A32);color:var(--accent-terracotta,#C85A32);background:var(--accent-terracotta-soft,#F9EAE3);}",
      ".pv-edit-row td{background:#FBF6EE !important;padding:10px 12px !important;}",
      ".pv-edit-grid{display:grid;grid-template-columns:2fr 1fr 0.8fr 1.6fr auto;gap:8px;align-items:end;}",
      "@media (max-width:860px){.pv-edit-grid{grid-template-columns:1fr;}}",
      ".pv-edit-field{display:flex;flex-direction:column;gap:3px;font-size:11px;color:var(--ink-muted,#8A7A6E);font-weight:600;}",
      ".pv-edit-field input,.pv-edit-field select{padding:5px 8px;border:1px solid var(--border-strong,#CFC0AE);border-radius:6px;font-size:12px;color:var(--ink-primary,#2C241E);background:#FFFFFF;}",
      ".pv-edit-actions{display:flex;gap:5px;}",
      ".pv-save-btn{padding:5px 10px;border-radius:6px;border:none;background:var(--accent-terracotta,#C85A32);color:#FFFFFF;font-size:11.5px;font-weight:600;cursor:pointer;}",
      ".pv-cancel-btn{padding:5px 8px;border-radius:6px;border:1px solid var(--border-strong,#CFC0AE);background:#FFFFFF;color:var(--ink-secondary,#5C4E44);font-size:11.5px;cursor:pointer;}",

      ".pv-assembly-header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;padding:13px 16px;background:linear-gradient(180deg,#FDFBF7 0%,#F5EFE6 100%);border-bottom:1px solid var(--border-warm,#E4DACE);}",
      ".pv-assembly-header h3{margin:0;font-size:15px;font-weight:700;color:var(--ink-primary,#2C241E);}",
      ".pv-assembly-list{display:flex;flex-direction:column;padding:12px 16px;gap:10px;}",
      ".pv-step-item{display:grid;grid-template-columns:40px minmax(0,1fr);gap:12px;padding:11px 13px;border-radius:10px;border:1px solid var(--border-warm,#E4DACE);background:#FFFDF9;}",
      ".pv-step-item.is-removable{border-color:rgba(200,90,50,0.4);background:#FFF9F6;}",
      ".pv-step-item.is-error{border-color:var(--status-crimson,#C0392B);background:var(--status-crimson-soft,#FBEAE8);}",
      ".pv-step-item.is-warning{border-color:var(--status-amber,#D9822B);background:var(--status-amber-soft,#FDF3E6);}",
      ".pv-step-num{width:34px;height:34px;border-radius:50%;display:grid;place-items:center;font-family:var(--font-mono,Consolas,monospace);font-weight:700;font-size:13px;background:var(--bg-warm,#F4EFE6);color:var(--ink-primary,#2C241E);border:1px solid var(--border-strong,#CFC0AE);}",
      ".pv-step-item.is-removable .pv-step-num{background:var(--accent-terracotta,#C85A32);color:#FFFFFF;border-color:var(--accent-terracotta,#C85A32);}",
      ".pv-step-top{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin-bottom:5px;}",
      ".pv-anchor-flow{font-weight:700;font-size:13px;color:var(--ink-primary,#2C241E);}",
      ".pv-anchor-code{font-family:var(--font-mono,Consolas,monospace);font-size:11px;padding:1px 6px;border-radius:4px;background:rgba(44,36,30,0.07);color:var(--ink-secondary,#5C4E44);}",
      ".pv-method-badge{font-size:11px;font-weight:600;padding:2px 8px;border-radius:999px;background:var(--status-sage-soft,#E8F2EC);color:var(--status-sage-dark,#3B6046);}",
      ".pv-dep-badge{font-size:11px;color:var(--ink-muted,#8A7A6E);margin-left:auto;}",
      ".pv-step-instr{font-size:12.5px;color:var(--ink-primary,#2C241E);line-height:1.55;margin-bottom:6px;}",
      ".pv-wear-box{display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px;padding:4px 9px;border-radius:7px;background:var(--accent-terracotta-soft,#F9EAE3);color:var(--accent-terracotta-dark,#A64622);font-size:11.5px;font-weight:600;margin-right:6px;margin-top:2px;}",
      ".pv-clearance-box{margin-top:6px;padding:6px 10px;border-radius:7px;background:#F3F7F4;border:1px solid rgba(78,122,91,0.28);font-size:11.5px;color:var(--status-sage-dark,#3B6046);display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;}",
      ".pv-empty{padding:28px 18px;text-align:center;color:var(--ink-muted,#8A7A6E);font-size:13px;}",
    ].join("\n");
    document.head.appendChild(style);
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function buildPaletteColorMap(spec) {
    const map = Object.assign({}, COLOR_HEX_FALLBACK);
    const palette = (spec && spec.brief && spec.brief.color_palette) || [];
    for (let i = 0; i < palette.length; i++) {
      if (palette[i].name && palette[i].hex) {
        map[palette[i].name] = palette[i].hex;
      }
    }
    const parts = (spec && spec.parts) || [];
    for (let i = 0; i < parts.length; i++) {
      const prof = parts[i].profile;
      if (prof && prof.primary_color && prof.primary_hex) {
        map[prof.primary_color] = prof.primary_hex;
      }
    }
    return map;
  }

  function resolveColorHex(colorName, part, colorMap) {
    if (!colorName) return (part && part.profile && part.profile.primary_hex) || "#E8DED0";
    if (colorMap[colorName]) return colorMap[colorName];
    if (part && part.profile && colorName === part.profile.primary_color && part.profile.primary_hex) {
      return part.profile.primary_hex;
    }
    const keys = Object.keys(colorMap);
    for (let i = 0; i < keys.length; i++) {
      if (colorName.indexOf(keys[i]) !== -1) return colorMap[keys[i]];
    }
    return (part && part.profile && part.profile.primary_hex) || "#D8C3A5";
  }

  function indexValidationIssues(validation) {
    const byPartRound = {};
    const byPartGeneral = {};
    const byAssemblyStep = {};
    const partIssueStats = {};
    const issues = (validation && Array.isArray(validation.issues) && validation.issues) || [];

    for (let i = 0; i < issues.length; i++) {
      const iss = issues[i];
      const sev = String(iss.severity || "INFO").toUpperCase();
      if (iss.part_id) {
        if (!partIssueStats[iss.part_id]) {
          partIssueStats[iss.part_id] = { errors: 0, warnings: 0 };
        }
        if (sev === "ERROR") partIssueStats[iss.part_id].errors += 1;
        else if (sev === "WARNING") partIssueStats[iss.part_id].warnings += 1;

        if (iss.round_num != null) {
          const key = iss.part_id + "::" + iss.round_num;
          if (!byPartRound[key]) byPartRound[key] = [];
          byPartRound[key].push(iss);
        } else {
          if (!byPartGeneral[iss.part_id]) byPartGeneral[iss.part_id] = [];
          byPartGeneral[iss.part_id].push(iss);
        }
      }
      if (iss.assembly_step != null) {
        const sKey = String(iss.assembly_step);
        if (!byAssemblyStep[sKey]) byAssemblyStep[sKey] = [];
        byAssemblyStep[sKey].push(iss);
      }
    }

    return {
      byPartRound: byPartRound,
      byPartGeneral: byPartGeneral,
      byAssemblyStep: byAssemblyStep,
      partIssueStats: partIssueStats,
    };
  }

  function renderIssueBadgeBlock(issue) {
    const sev = String(issue.severity || "INFO").toUpperCase();
    const cls = sev === "ERROR" ? "is-error" : sev === "WARNING" ? "is-warning" : "is-info";
    const tipAttr = issue.suggestion ? ' title="修复建议：' + escapeHtml(issue.suggestion) + '"' : "";
    return (
      '<div class="pv-inline-issue ' +
      cls +
      '"' +
      tipAttr +
      ">" +
      '<span class="pv-issue-code">' +
      escapeHtml(sev) +
      (issue.code ? " · " + escapeHtml(issue.code) : "") +
      "</span>" +
      "<span>" +
      escapeHtml(issue.message || "") +
      "</span>" +
      (issue.suggestion
        ? '<span class="pv-issue-tip">💡 建议：' + escapeHtml(issue.suggestion) + "</span>"
        : "") +
      "</div>"
    );
  }

  function render(containerEl, spec, options) {
    if (!containerEl) return;
    injectStyles();

    const opts = options || {};
    if (!spec) {
      containerEl.innerHTML =
        '<div class="pv-card"><div class="pv-empty">尚未加载工单图解数据。</div></div>';
      return;
    }

    const parts = Array.isArray(spec.parts) ? spec.parts : [];
    const assembly = Array.isArray(spec.assembly)
      ? spec.assembly.slice().sort(function (a, b) {
          return (a.step_num || 0) - (b.step_num || 0);
        })
      : [];
    const gauge = spec.gauge || {};
    const validation = spec.validation || null;
    const colorMap = buildPaletteColorMap(spec);
    const issueIdx = indexValidationIssues(validation);
    const partNameById = {};
    for (let i = 0; i < parts.length; i++) {
      partNameById[parts[i].part_id] = parts[i].name || parts[i].part_id;
    }

    // Preserve local UI state across re-renders if same order
    const prevState =
      containerEl._pvState && containerEl._pvState.orderId === spec.order_id
        ? containerEl._pvState
        : null;

    const viewState = {
      orderId: spec.order_id,
      notation:
        opts.notation ||
        (prevState && prevState.notation) ||
        gauge.notation ||
        "CN_LETTER",
      activePartId:
        prevState &&
        (prevState.activePartId === "ALL" || partNameById[prevState.activePartId])
          ? prevState.activePartId
          : "ALL",
      promotedIds: prevState ? prevState.promotedIds : new Set(),
    };
    containerEl._pvState = viewState;

    const totalRounds = parts.reduce(function (sum, p) {
      return sum + ((p.rounds && p.rounds.length) || 0);
    }, 0);
    const totalGrams = parts.reduce(function (sum, p) {
      return sum + (Number(p.estimated_yarn_grams) || 0);
    }, 0);
    const removableCount = parts.filter(function (p) {
      return !!p.removable;
    }).length;
    const calFactor = Number(gauge.calibration_factor != null ? gauge.calibration_factor : 1.0);
    const canPromote =
      totalRounds > 0 &&
      (spec.stage === "verified" ||
        spec.stage === "checked_awaiting_gate2" ||
        spec.stage === "test_feedback_received" ||
        (validation && validation.passed));

    function triggerExport(edition, fmt, download) {
      if (typeof opts.onExport === "function") {
        opts.onExport(edition, fmt, !!download);
        return;
      }
      const url =
        "/api/orders/" +
        encodeURIComponent(spec.order_id) +
        "/export?edition=" +
        encodeURIComponent(edition) +
        "&fmt=" +
        encodeURIComponent(fmt) +
        "&download=" +
        (download ? "true" : "false");
      global.open(url, "_blank");
    }

    function buildHtml() {
      const isUS = viewState.notation === "US_TERM";

      // Validation summary stat
      let valValueHtml = '<span class="pv-stat-status-warn">待校验</span>';
      let valSubText = "尚未执行 Step 6 校验";
      if (validation) {
        const errCnt = Number(validation.error_count || 0);
        const warnCnt = Number(validation.warning_count || 0);
        if (validation.passed && errCnt === 0) {
          valValueHtml = '<span class="pv-stat-status-ok">✓ 校验通过</span>';
          valSubText = "0 错误 · " + warnCnt + " 警告";
        } else {
          valValueHtml =
            '<span class="pv-stat-status-err">✕ ' + errCnt + " 项错误</span>";
          valSubText = warnCnt + " 项警告 · 需修正红标圈行";
        }
      }

      // 1. Top Toolbar
      const toolbarHtml = [
        '<div class="pv-toolbar">',
        '  <div class="pv-notation-group" role="group" aria-label="图解针法术语切换">',
        '    <button type="button" class="pv-not-btn' +
          (!isUS ? " is-active" : "") +
          '" data-action="notation" data-value="CN_LETTER">中式字母 (X / V / A / T / F)</button>',
        '    <button type="button" class="pv-not-btn' +
          (isUS ? " is-active" : "") +
          '" data-action="notation" data-value="US_TERM">美式术语 (sc / inc / dec)</button>',
        "  </div>",
        '  <div class="pv-export-bar">',
        '    <div class="pv-export-group">',
        '      <span class="pv-export-label">试钩版</span>',
        '      <button type="button" class="pv-exp-btn" data-action="export" data-edition="trial" data-fmt="html" data-download="false" title="在新窗口预览试钩校验版 HTML">HTML 预览</button>',
        '      <button type="button" class="pv-exp-btn" data-action="export" data-edition="trial" data-fmt="md" data-download="true" title="下载试钩校验版 Markdown">MD 下载</button>',
        "    </div>",
        '    <div class="pv-export-group">',
        '      <span class="pv-export-label">客户交付版</span>',
        '      <button type="button" class="pv-exp-btn is-delivery" data-action="export" data-edition="delivery" data-fmt="html" data-download="false" title="在新窗口预览客户交付版 HTML">HTML 预览</button>',
        '      <button type="button" class="pv-exp-btn is-delivery" data-action="export" data-edition="delivery" data-fmt="md" data-download="true" title="下载客户交付版 Markdown">MD 下载</button>',
        "    </div>",
        "  </div>",
        "</div>",
      ].join("");

      // 2. Summary Bar
      const summaryHtml = [
        '<div class="pv-summary-grid">',
        '  <div class="pv-stat">',
        '    <span class="pv-stat-label">总部件数</span>',
        '    <span class="pv-stat-value">' + parts.length + " 个</span>",
        '    <span class="pv-stat-sub">含可拆卸 ' + removableCount + " 个</span>",
        "  </div>",
        '  <div class="pv-stat">',
        '    <span class="pv-stat-label">总圈 / 行数</span>',
        '    <span class="pv-stat-value">' + totalRounds + " 圈</span>",
        '    <span class="pv-stat-sub">目标总高 ' + (gauge.target_height_cm || 18) + " cm</span>",
        "  </div>",
        '  <div class="pv-stat">',
        '    <span class="pv-stat-label">估算总用线</span>',
        '    <span class="pv-stat-value">' + totalGrams.toFixed(1) + " g</span>",
        '    <span class="pv-stat-sub">' +
          escapeHtml(gauge.yarn_name || "四股牛奶棉") +
          " · " +
          (gauge.hook_size_mm || 2.0) +
          "mm</span>",
        "  </div>",
        '  <div class="pv-stat">',
        '    <span class="pv-stat-label">密度基准（含修正）</span>',
        '    <span class="pv-stat-value">' +
          (gauge.stitches_per_cm || 2.4) +
          "针 × " +
          (gauge.rows_per_cm || 2.6) +
          "行</span>",
        '    <span class="pv-stat-sub">修正系数 ×' +
          calFactor.toFixed(3) +
          (Math.abs(calFactor - 1) > 0.005 ? "（已校准）" : "（标准）") +
          "</span>",
        "  </div>",
        '  <div class="pv-stat">',
        '    <span class="pv-stat-label">Linter 校验状态</span>',
        '    <span class="pv-stat-value">' + valValueHtml + "</span>",
        '    <span class="pv-stat-sub">' + valSubText + "</span>",
        "  </div>",
        "</div>",
      ].join("");

      // 3. Part Filter Pills
      const filterPills = [
        '<button type="button" class="pv-pill' +
          (viewState.activePartId === "ALL" ? " is-active" : "") +
          '" data-action="filter-part" data-part-id="ALL">全部部件 (' +
          parts.length +
          ")</button>",
      ];
      for (let i = 0; i < parts.length; i++) {
        const p = parts[i];
        const hex = (p.profile && p.profile.primary_hex) || "#E8DED0";
        const stats = issueIdx.partIssueStats[p.part_id];
        let issueBadge = "";
        if (stats && stats.errors > 0) {
          issueBadge = '<span class="pv-pill-issue">' + stats.errors + "</span>";
        } else if (stats && stats.warnings > 0) {
          issueBadge =
            '<span class="pv-pill-issue is-warn">' + stats.warnings + "</span>";
        }
        filterPills.push(
          '<button type="button" class="pv-pill' +
            (viewState.activePartId === p.part_id ? " is-active" : "") +
            '" data-action="filter-part" data-part-id="' +
            escapeHtml(p.part_id) +
            '">' +
            '<span class="pv-dot" style="background:' +
            escapeHtml(hex) +
            '"></span>' +
            "<span>" +
            escapeHtml(p.name) +
            (p.quantity > 1 ? " ×" + p.quantity : "") +
            "</span>" +
            (p.removable ? '<span class="pv-pill-rem">可拆卸</span>' : "") +
            issueBadge +
            "</button>"
        );
      }
      const filterBarHtml = '<div class="pv-filter-bar">' + filterPills.join("") + "</div>";

      // 4. Part-by-Part Round Tables
      const visibleParts =
        viewState.activePartId === "ALL"
          ? parts
          : parts.filter(function (p) {
              return p.part_id === viewState.activePartId;
            });

      const partCardsHtml = visibleParts
        .map(function (part) {
          const prof = part.profile || {};
          const rounds = Array.isArray(part.rounds) ? part.rounds : [];
          const hex = prof.primary_hex || "#E8DED0";
          const catText = CATEGORY_LABELS[part.category] || part.category || "";
          const shapeText = SHAPE_LABELS[prof.shape] || prof.shape || "--";
          const startText =
            (prof.start_method || "MR") === "CH"
              ? "锁针起针 (CH)"
              : "环形起针 (MR)";
          const joinText = prof.joined_rounds ? "每圈引拔起立" : "螺旋连续钩织";
          const dimText =
            "高 " +
            (prof.target_height_cm != null ? prof.target_height_cm : "--") +
            "cm · 最大径 " +
            (prof.max_diameter_cm != null ? prof.max_diameter_cm : "--") +
            "cm" +
            (prof.open_end_diameter_cm != null
              ? " · 开口径 " + prof.open_end_diameter_cm + "cm"
              : prof.closed_end
                ? " · 收口"
                : "");
          const isPromoted = viewState.promotedIds.has(part.part_id);
          const partGeneralIssues = issueIdx.byPartGeneral[part.part_id] || [];

          let tableSection = "";
          if (!rounds.length) {
            tableSection =
              '<div class="pv-empty">当前阶段尚未生成该部件的逐圈针法表（通过 Gate 1 后由 Step 4 确定性数学引擎自动生成）。</div>';
          } else {
            const rowsHtml = rounds
              .map(function (rnd) {
                const key = part.part_id + "::" + rnd.round_num;
                const rowIssues = issueIdx.byPartRound[key] || [];
                const hasError = rowIssues.some(function (it) {
                  return String(it.severity).toUpperCase() === "ERROR";
                });
                const hasWarn = rowIssues.some(function (it) {
                  return String(it.severity).toUpperCase() === "WARNING";
                });
                const rowClass = hasError
                  ? "pv-row-error"
                  : hasWarn
                    ? "pv-row-warning"
                    : "";

                const roundLabel = (rnd.is_row ? "Row " : "R") + rnd.round_num;
                const rHex = resolveColorHex(rnd.color, part, colorMap);
                const instrText = isUS
                  ? rnd.instruction_us || rnd.instruction_cn || "--"
                  : rnd.instruction_cn || rnd.instruction_us || "--";

                const stIn = Number(rnd.stitches_in_consumed || 0);
                const stOut = Number(rnd.stitches_out || 0);
                const delta = stIn === 0 ? 0 : stOut - stIn;
                const deltaHtml =
                  stIn === 0
                    ? '<span class="pv-delta is-eq">起针</span>'
                    : delta > 0
                      ? '<span class="pv-delta is-inc">+' + delta + "</span>"
                      : delta < 0
                        ? '<span class="pv-delta is-dec">' + delta + "</span>"
                        : '<span class="pv-delta is-eq">=</span>';

                const tags = [];
                if (rnd.staggered) {
                  tags.push(
                    '<span class="pv-tag pv-tag-stagger" title="偶数倍加减针已自动错开，避免棱角六边形">错开</span>'
                  );
                }
                if (rnd.loop_mode && rnd.loop_mode !== "BOTH") {
                  tags.push(
                    '<span class="pv-tag pv-tag-loop" title="仅钩织单半针形成折边或肌理">' +
                      escapeHtml(rnd.loop_mode) +
                      "</span>"
                  );
                }
                if (rnd.exposes_unused_loops) {
                  tags.push(
                    '<span class="pv-tag pv-tag-expose" title="本圈保留了未钩织的 ' +
                      escapeHtml(rnd.exposes_unused_loops) +
                      ' 针位，可用于后续部件挑针连接">暴露 ' +
                      escapeHtml(rnd.exposes_unused_loops) +
                      "</span>"
                  );
                }

                const issuesHtml = rowIssues.length
                  ? '<div class="pv-row-issue-list">' +
                    rowIssues.map(renderIssueBadgeBlock).join("") +
                    "</div>"
                  : "";

                return (
                  '<tr class="' +
                  rowClass +
                  '" data-part-id="' +
                  escapeHtml(part.part_id) +
                  '" data-round="' +
                  rnd.round_num +
                  '">' +
                  '<td class="pv-rnum">' +
                  escapeHtml(roundLabel) +
                  "</td>" +
                  '<td><span class="pv-color-cell"><span class="pv-dot" style="background:' +
                  escapeHtml(rHex) +
                  '"></span>' +
                  escapeHtml(rnd.color || prof.primary_color || "--") +
                  "</span></td>" +
                  '<td><div class="pv-instr">' +
                  escapeHtml(instrText) +
                  "</div>" +
                  issuesHtml +
                  "</td>" +
                  '<td class="pv-io-cell">' +
                  stIn +
                  " → " +
                  stOut +
                  deltaHtml +
                  "</td>" +
                  '<td><div class="pv-tags-cell">' +
                  (tags.length ? tags.join("") : '<span style="color:var(--ink-muted,#8A7A6E)">—</span>') +
                  "</div></td>" +
                  '<td class="pv-note-cell">' +
                  (rnd.note ? escapeHtml(rnd.note) : '<span style="color:var(--ink-muted,#8A7A6E)">—</span>') +
                  "</td>" +
                  '<td><button type="button" class="pv-edit-btn" data-action="edit-round" data-part-id="' +
                  escapeHtml(part.part_id) +
                  '" data-round="' +
                  rnd.round_num +
                  '">微调</button></td>' +
                  "</tr>" +
                  (viewState.editingKey === part.part_id + ":" + rnd.round_num
                    ? '<tr class="pv-edit-row"><td colspan="7"><div class="pv-edit-grid">' +
                      '<label class="pv-edit-field">针法表达式（如 (2X, V)*6 / 6X, 3V, 6X）<input type="text" data-edit-field="expression" value="' +
                      escapeHtml((rnd.instruction_cn || "").replace(/\s*\(\d+\)\s*$/, "")) +
                      '" /></label>' +
                      '<label class="pv-edit-field">线色<input type="text" data-edit-field="color" value="' +
                      escapeHtml(rnd.color || prof.primary_color || "") +
                      '" /></label>' +
                      '<label class="pv-edit-field">半针模式<select data-edit-field="loop_mode">' +
                      '<option value="BOTH"' + (rnd.loop_mode === "BOTH" ? " selected" : "") + ">BOTH (全针)</option>" +
                      '<option value="BLO"' + (rnd.loop_mode === "BLO" ? " selected" : "") + ">BLO (内半针)</option>" +
                      '<option value="FLO"' + (rnd.loop_mode === "FLO" ? " selected" : "") + ">FLO (外半针)</option>" +
                      "</select></label>" +
                      '<label class="pv-edit-field">备注<input type="text" data-edit-field="note" value="' +
                      escapeHtml(rnd.note || "") +
                      '" /></label>' +
                      '<div class="pv-edit-actions">' +
                      '<button type="button" class="pv-save-btn" data-action="save-round" data-part-id="' +
                      escapeHtml(part.part_id) +
                      '" data-round="' +
                      rnd.round_num +
                      '">保存并复检</button>' +
                      '<button type="button" class="pv-cancel-btn" data-action="cancel-edit">取消</button>' +
                      "</div></div></td></tr>"
                    : "")
                );
              })
              .join("");

            tableSection = [
              '<div class="pv-table-wrap">',
              '  <table class="pv-table">',
              "    <thead>",
              "      <tr>",
              "        <th>圈/行号</th>",
              "        <th>线色</th>",
              "        <th>本圈针法指令（" + (isUS ? "美式术语" : "中式字母") + "）</th>",
              "        <th>进针 → 出针</th>",
              "        <th>工艺标签</th>",
              "        <th>备注</th>",
              "        <th>操作</th>",
              "      </tr>",
              "    </thead>",
              "    <tbody>" + rowsHtml + "</tbody>",
              "  </table>",
              "</div>",
            ].join("");
          }

          return [
            '<section class="pv-card" id="pv-part-' + escapeHtml(part.part_id) + '">',
            '  <div class="pv-part-header">',
            '    <div class="pv-part-title-wrap">',
            '      <span class="pv-dot" style="width:13px;height:13px;background:' + escapeHtml(hex) + '"></span>',
            '      <h3 class="pv-part-name">' + escapeHtml(part.name) + "</h3>",
            '      <span class="pv-code-tag">' + escapeHtml(part.part_id) + "</span>",
            catText ? '<span class="pv-badge pv-badge-cat">' + escapeHtml(catText) + "</span>" : "",
            part.quantity > 1
              ? '<span class="pv-badge pv-badge-qty">需钩 ×' + part.quantity + "</span>"
              : "",
            part.removable
              ? '<span class="pv-badge pv-badge-rem">可拆卸穿脱</span>'
              : "",
            "    </div>",
            canPromote
              ? '<button type="button" class="pv-promote-btn' +
                (isPromoted ? " is-done" : "") +
                '" data-action="promote-part" data-part-id="' +
                escapeHtml(part.part_id) +
                '"' +
                (isPromoted ? " disabled" : "") +
                ">" +
                (isPromoted ? "✓ 已沉淀至工艺库" : "◈ 沉淀到工艺库") +
                "</button>"
              : "",
            "  </div>",
            '  <div class="pv-meta-grid">',
            '    <div class="pv-meta-item"><span class="pv-meta-k">基础形态与钩法</span><span class="pv-meta-v">' +
              escapeHtml(shapeText) +
              " · " +
              escapeHtml(startText) +
              " · " +
              escapeHtml(joinText) +
              "</span></div>",
            '    <div class="pv-meta-item"><span class="pv-meta-k">目标尺寸</span><span class="pv-meta-v">' +
              escapeHtml(dimText) +
              "</span></div>",
            '    <div class="pv-meta-item"><span class="pv-meta-k">数量与圈数</span><span class="pv-meta-v">' +
              (part.quantity || 1) +
              " 件 · 共 " +
              rounds.length +
              " 圈/行</span></div>",
            '    <div class="pv-meta-item"><span class="pv-meta-k">估算用线量</span><span class="pv-meta-v">' +
              Number(part.estimated_yarn_grams || 0).toFixed(2) +
              " g（" +
              escapeHtml(prof.primary_color || "--") +
              "）</span></div>",
            '    <div class="pv-meta-item is-wide"><span class="pv-meta-k">收尾方式</span><span class="pv-meta-v">' +
              escapeHtml(part.finish_off || "断线藏线") +
              "</span></div>",
            '    <div class="pv-meta-item is-wide"><span class="pv-meta-k">塞棉与定型说明</span><span class="pv-meta-v">' +
              escapeHtml(part.stuffing_note || "无需塞棉") +
              "</span></div>",
            "  </div>",
            partGeneralIssues.length
              ? '<div class="pv-part-issues">' +
                partGeneralIssues.map(renderIssueBadgeBlock).join("") +
                "</div>"
              : "",
            tableSection,
            "</section>",
          ].join("");
        })
        .join("");

      // 5. Assembly & Removable Wear Sequence Card
      let assemblyBodyHtml = "";
      if (!assembly.length) {
        assemblyBodyHtml =
          '<div class="pv-empty">暂无装配与穿脱步骤（Step 5 完成后将展示逐针锚点、连接方式与可拆卸通过性校核）。</div>';
      } else {
        assemblyBodyHtml =
          '<div class="pv-assembly-list">' +
          assembly
            .map(function (step) {
              const stepIssues = issueIdx.byAssemblyStep[String(step.step_num)] || [];
              const hasErr = stepIssues.some(function (it) {
                return String(it.severity).toUpperCase() === "ERROR";
              });
              const hasWarn = stepIssues.some(function (it) {
                return String(it.severity).toUpperCase() === "WARNING";
              });
              const isRem = !!step.removable_action || !!step.clearance_rule;
              const itemCls = hasErr
                ? "is-error"
                : hasWarn
                  ? "is-warning"
                  : isRem
                    ? "is-removable"
                    : "";

              const srcName = partNameById[step.source_part_id] || step.source_part_id;
              const tgtName = partNameById[step.target_part_id] || step.target_part_id;
              const deps =
                Array.isArray(step.depends_on_steps) && step.depends_on_steps.length
                  ? "前置步骤：" +
                    step.depends_on_steps
                      .map(function (d) {
                        return "Step " + d;
                      })
                      .join("、")
                  : "无前置依赖";

              let clearanceHtml = "";
              if (step.clearance_rule) {
                const cr = step.clearance_rule;
                const openName = partNameById[cr.opening_part_id] || cr.opening_part_id;
                const passName =
                  partNameById[cr.pass_through_part_id] || cr.pass_through_part_id;
                clearanceHtml = [
                  '<div class="pv-clearance-box">',
                  "  <strong>通过性校核：</strong>",
                  "  <span>开口 <b>" +
                    escapeHtml(openName) +
                    " · R" +
                    cr.opening_round +
                    "</b> 需顺畅通过 <b>" +
                    escapeHtml(passName) +
                    "</b></span>",
                  "  <span>最小弹性倍率 ≥ <b>" +
                    Number(cr.min_stretch_ratio || 1.05).toFixed(2) +
                    "×</b></span>",
                  "  <span>结构：<b>" +
                    (cr.has_opening_closure
                      ? "含纽扣/系带/后背开口（已解除紧领口约束）"
                      : "全闭环套穿（严格校验周长余量）") +
                    "</b></span>",
                  "</div>",
                ].join("");
              }

              return [
                '<div class="pv-step-item ' + itemCls + '">',
                '  <div class="pv-step-num">' + step.step_num + "</div>",
                "  <div>",
                '    <div class="pv-step-top">',
                '      <span class="pv-anchor-flow">' +
                  escapeHtml(srcName) +
                  ' <span class="pv-anchor-code">' +
                  escapeHtml(step.source_anchor || "") +
                  "</span> → " +
                  escapeHtml(tgtName) +
                  ' <span class="pv-anchor-code">' +
                  escapeHtml(step.target_anchor || "") +
                  "</span></span>",
                '      <span class="pv-method-badge">' + escapeHtml(step.method || "装配") + "</span>",
                step.uses_exposed_loops
                  ? '<span class="pv-tag pv-tag-expose">占用针位：' +
                    escapeHtml(step.uses_exposed_loops) +
                    "</span>"
                  : "",
                '      <span class="pv-dep-badge">' + escapeHtml(deps) + "</span>",
                "    </div>",
                '    <div class="pv-step-instr">' + escapeHtml(step.instruction || "") + "</div>",
                step.removable_action
                  ? '<div class="pv-wear-box">✦ 可拆卸穿脱动作：' +
                    escapeHtml(step.removable_action) +
                    "</div>"
                  : "",
                clearanceHtml,
                stepIssues.length
                  ? '<div class="pv-row-issue-list">' +
                    stepIssues.map(renderIssueBadgeBlock).join("") +
                    "</div>"
                  : "",
                "  </div>",
                "</div>",
              ].join("");
            })
            .join("") +
          "</div>";
      }

      const assemblyCardHtml = [
        '<section class="pv-card">',
        '  <div class="pv-assembly-header">',
        "    <h3>装配顺序与可拆卸穿脱指南</h3>",
        '    <span class="pv-badge pv-badge-cat">共 ' + assembly.length + " 步</span>",
        "  </div>",
        assemblyBodyHtml,
        "</section>",
      ].join("");

      return (
        '<div class="pv-root">' +
        toolbarHtml +
        summaryHtml +
        filterBarHtml +
        partCardsHtml +
        assemblyCardHtml +
        "</div>"
      );
    }

    function paint() {
      containerEl.innerHTML = buildHtml();
    }

    // Event delegation bound once per container
    if (containerEl._pvClickHandler) {
      containerEl.removeEventListener("click", containerEl._pvClickHandler);
    }
    const clickHandler = async function (evt) {
      const target = evt.target.closest("[data-action]");
      if (!target || !containerEl.contains(target)) return;
      const action = target.getAttribute("data-action");

      if (action === "notation") {
        const nextNot = target.getAttribute("data-value");
        if (nextNot && nextNot !== viewState.notation) {
          viewState.notation = nextNot;
          if (typeof opts.onNotationChange === "function") {
            opts.onNotationChange(nextNot);
          }
          paint();
        }
        return;
      }

      if (action === "filter-part") {
        const pid = target.getAttribute("data-part-id") || "ALL";
        if (pid !== viewState.activePartId) {
          viewState.activePartId = pid;
          paint();
        }
        return;
      }

      if (action === "export") {
        const edition = target.getAttribute("data-edition") || "delivery";
        const fmt = target.getAttribute("data-fmt") || "html";
        const download = target.getAttribute("data-download") === "true";
        triggerExport(edition, fmt, download);
        return;
      }

      if (action === "edit-round") {
        const pid = target.getAttribute("data-part-id");
        const rnum = target.getAttribute("data-round");
        viewState.editingKey = pid + ":" + rnum;
        paint();
        return;
      }

      if (action === "cancel-edit") {
        viewState.editingKey = null;
        paint();
        return;
      }

      if (action === "save-round") {
        const pid = target.getAttribute("data-part-id");
        const rnum = Number(target.getAttribute("data-round"));
        const row = target.closest(".pv-edit-row");
        if (!row || !pid || !rnum) return;
        const payload = {
          expression: (row.querySelector('[data-edit-field="expression"]') || {}).value || "",
          color: (row.querySelector('[data-edit-field="color"]') || {}).value || "",
          loop_mode: (row.querySelector('[data-edit-field="loop_mode"]') || {}).value || "BOTH",
          note: (row.querySelector('[data-edit-field="note"]') || {}).value || "",
        };
        target.disabled = true;
        target.textContent = "复检中...";
        try {
          if (typeof opts.onUpdateRound === "function") {
            await opts.onUpdateRound(pid, rnum, payload);
          } else if (global.StudioAPI && typeof global.StudioAPI.updateRound === "function") {
            await global.StudioAPI.updateRound(spec.order_id, pid, rnum, payload);
          }
          viewState.editingKey = null;
        } catch (err) {
          target.disabled = false;
          target.textContent = "保存并复检";
          alert("单圈保存失败：" + (err && err.message ? err.message : String(err)));
        }
        return;
      }

      if (action === "promote-part") {
        const pid = target.getAttribute("data-part-id");
        if (!pid || viewState.promotedIds.has(pid)) return;
        target.disabled = true;
        target.textContent = "沉淀中...";
        try {
          if (typeof opts.onPromotePart === "function") {
            await opts.onPromotePart(pid);
          } else if (global.StudioAPI && typeof global.StudioAPI.promoteToKnowledge === "function") {
            await global.StudioAPI.promoteToKnowledge(spec.order_id, [pid], "");
          } else {
            const resp = await fetch(
              "/api/orders/" + encodeURIComponent(spec.order_id) + "/knowledge/promote",
              {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ part_ids: [pid], notes: "" }),
              }
            );
            if (!resp.ok) throw new Error("HTTP " + resp.status);
          }
          viewState.promotedIds.add(pid);
          paint();
        } catch (_err) {
          target.disabled = false;
          target.textContent = "◈ 沉淀到工艺库";
        }
      }
    };

    containerEl._pvClickHandler = clickHandler;
    containerEl.addEventListener("click", clickHandler);

    paint();
  }

  global.StudioPatternView = {
    render: render,
  };
})(window);
