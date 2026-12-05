/**
 * Crochet Pattern Studio — Interactive 3D Crochet Contour Previewer
 * Pure HTML5 Canvas 3D perspective lathe/ring renderer (zero external CDN / Three.js dependency).
 * Exports: window.StudioPreview3D = { mount(containerEl, previewData) }
 */
(function (global) {
  "use strict";

  const STYLE_ID = "studio-preview3d-styles";

  // Chinese & English yarn color name -> hex fallback dictionary (for multi-color stripe rings)
  const YARN_COLOR_MAP = {
    奶白色: "#F7F1E3",
    米白色: "#F5EFE6",
    米白: "#F5EFE6",
    纯白: "#FFFFFF",
    白色: "#FAFAFA",
    象牙白: "#FBF6EA",
    燕麦卡其: "#D8C3A5",
    燕麦色: "#DECBB1",
    卡其色: "#CBB292",
    卡其: "#CBB292",
    浅卡其: "#E0CEB5",
    雾霾牛仔蓝: "#6D8EA0",
    牛仔蓝: "#5B7D95",
    雾霾蓝: "#7E9BAE",
    浅蓝: "#A8C6DC",
    天蓝: "#87B5D6",
    藏青: "#34495E",
    焦糖棕: "#A46B48",
    焦糖色: "#B06D43",
    深棕: "#6B442A",
    浅棕: "#B98B68",
    可可棕: "#7D563C",
    巧克力色: "#5C3A21",
    棕色: "#8C5B3C",
    樱花粉: "#F2C6CE",
    豆沙粉: "#D89A9E",
    浅粉: "#F4CED6",
    粉色: "#EEB7C2",
    腮红粉: "#EA9FA8",
    珊瑚红: "#D96B52",
    砖红: "#B84A39",
    酒红: "#8B2E3B",
    正红: "#C93B3B",
    暖姜黄: "#DDA448",
    姜黄: "#D69C3A",
    鹅黄: "#F2DC8D",
    浅黄: "#F5E4A4",
    柠檬黄: "#EBD36B",
    牛油果绿: "#88A878",
    鼠尾草绿: "#7F9C84",
    森林绿: "#4A6E52",
    浅绿: "#A8C7A1",
    薄荷绿: "#A7D3C5",
    薰衣草紫: "#B4A2CC",
    浅紫: "#C7B8DC",
    炭黑: "#383431",
    黑色: "#2E2B29",
    深灰: "#5E5A56",
    浅灰: "#C9C4BC",
    银灰: "#B7B2AA",
    暖灰: "#A69E95",
  };

  const CATEGORY_LABELS = {
    head: "头部",
    body: "身体",
    limb: "四肢",
    ear: "耳朵",
    tail: "尾巴",
    clothes: "服饰",
    accessory: "配饰",
    feature: "五官",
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
    shoe_boot: "鞋靴(椭圆底+BLO)",
    freeform_sculpt: "自由截面雕塑",
  };

  function injectStyles() {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = [
      ".p3d-root{display:flex;flex-direction:column;gap:8px;width:100%;font-family:var(--font-sans,'PingFang SC','Microsoft YaHei',sans-serif);color:var(--ink-primary,#2C241E);}",
      ".p3d-toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px 10px;padding:8px 10px;background:var(--bg-warm,#F4EFE6);border:1px solid var(--border-warm,#E4DACE);border-radius:8px;font-size:12px;}",
      ".p3d-controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;}",
      ".p3d-toggle{display:inline-flex;align-items:center;gap:5px;cursor:pointer;user-select:none;color:var(--ink-secondary,#5C4E44);font-weight:500;white-space:nowrap;}",
      ".p3d-toggle input{accent-color:var(--accent-terracotta,#C85A32);width:14px;height:14px;margin:0;cursor:pointer;}",
      ".p3d-toggle:hover{color:var(--ink-primary,#2C241E);}",
      ".p3d-pill-count{display:inline-flex;align-items:center;justify-content:center;padding:0 5px;min-width:17px;height:17px;border-radius:999px;background:var(--accent-terracotta-soft,#F9EAE3);color:var(--accent-terracotta,#C85A32);font-size:10.5px;font-weight:700;}",
      ".p3d-reset-btn{padding:4px 9px;border-radius:6px;border:1px solid var(--border-strong,#CFC0AE);background:var(--bg-surface,#FFFFFF);color:var(--ink-secondary,#5C4E44);font-size:11.5px;font-weight:600;cursor:pointer;transition:all .15s ease;}",
      ".p3d-reset-btn:hover{border-color:var(--accent-terracotta,#C85A32);color:var(--accent-terracotta,#C85A32);background:var(--accent-terracotta-soft,#F9EAE3);}",
      ".p3d-canvas-wrap{position:relative;width:100%;height:400px;min-height:340px;border-radius:10px;overflow:hidden;border:1px solid var(--border-warm,#E4DACE);background:radial-gradient(circle at 50% 35%,#FFFDF9 0%,#F5EFE5 62%,#EBE1D2 100%);touch-action:none;user-select:none;}",
      ".p3d-canvas{display:block;width:100%;height:100%;cursor:grab;}",
      ".p3d-canvas.p3d-dragging{cursor:grabbing;}",
      ".p3d-canvas.p3d-pointer{cursor:pointer;}",
      ".p3d-hud{position:absolute;top:10px;right:10px;max-width:228px;padding:9px 11px;border-radius:9px;background:rgba(255,253,249,0.94);border:1px solid var(--border-strong,#CFC0AE);box-shadow:0 6px 18px rgba(44,36,30,0.12);backdrop-filter:blur(6px);pointer-events:none;transition:opacity .15s ease,transform .15s ease;z-index:4;}",
      ".p3d-hud.p3d-hidden{opacity:0;transform:translateY(-4px);}",
      ".p3d-hud-title{display:flex;align-items:center;gap:6px;font-weight:700;font-size:13px;color:var(--ink-primary,#2C241E);margin-bottom:5px;}",
      ".p3d-swatch{width:11px;height:11px;border-radius:50%;border:1px solid rgba(44,36,30,0.28);flex-shrink:0;display:inline-block;}",
      ".p3d-hud-badge{margin-left:auto;padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700;}",
      ".p3d-hud-badge.is-rem{background:var(--accent-terracotta-soft,#F9EAE3);color:var(--accent-terracotta,#C85A32);}",
      ".p3d-hud-badge.is-fix{background:var(--status-sage-soft,#E8F2EC);color:var(--status-sage,#4E7A5B);}",
      ".p3d-hud-grid{display:grid;grid-template-columns:1fr 1fr;gap:3px 10px;font-size:11.5px;color:var(--ink-secondary,#5C4E44);}",
      ".p3d-hud-grid b{color:var(--ink-primary,#2C241E);font-weight:600;}",
      ".p3d-hud-foot{margin-top:5px;padding-top:4px;border-top:1px dashed var(--border-warm,#E4DACE);font-size:10.5px;color:var(--ink-muted,#8A7A6E);}",
      ".p3d-corner-hint{position:absolute;left:10px;bottom:8px;padding:3px 8px;border-radius:999px;background:rgba(255,253,249,0.82);border:1px solid rgba(228,218,206,0.9);font-size:10.5px;color:var(--ink-muted,#8A7A6E);pointer-events:none;}",
      ".p3d-mode-pill{position:absolute;right:10px;bottom:8px;padding:3px 8px;border-radius:999px;background:rgba(44,36,30,0.72);color:#FAF7F2;font-size:10.5px;font-weight:600;pointer-events:none;}",
      ".p3d-legend{display:flex;flex-wrap:wrap;gap:5px;padding:2px 0 0;}",
      ".p3d-chip{display:inline-flex;align-items:center;gap:5px;padding:3px 8px;border-radius:999px;border:1px solid var(--border-warm,#E4DACE);background:var(--bg-surface,#FFFFFF);font-size:11.5px;color:var(--ink-secondary,#5C4E44);cursor:pointer;transition:all .14s ease;}",
      ".p3d-chip:hover{border-color:var(--accent-terracotta,#C85A32);color:var(--ink-primary,#2C241E);}",
      ".p3d-chip.is-active{border-color:var(--accent-terracotta,#C85A32);background:var(--accent-terracotta-soft,#F9EAE3);color:var(--accent-terracotta-dark,#A64622);font-weight:600;}",
      ".p3d-chip.is-hidden-part{opacity:0.42;text-decoration:line-through;}",
      ".p3d-chip-tag{font-size:9.5px;padding:0 4px;border-radius:4px;background:rgba(200,90,50,0.14);color:var(--accent-terracotta,#C85A32);}",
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

  function parseHexToRgb(hex) {
    if (typeof hex !== "string") return [232, 222, 208];
    let h = hex.trim().replace(/^#/, "");
    if (h.length === 3) {
      h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    }
    if (!/^[0-9a-fA-F]{6}$/.test(h)) return [232, 222, 208];
    return [
      parseInt(h.slice(0, 2), 16),
      parseInt(h.slice(2, 4), 16),
      parseInt(h.slice(4, 6), 16),
    ];
  }

  function resolveRingHex(part, ringColorName) {
    if (!ringColorName || ringColorName === part.primary_color) {
      return part.primary_hex || "#F5EFE6";
    }
    if (/^#[0-9a-fA-F]{3,6}$/.test(ringColorName.trim())) {
      return ringColorName.trim();
    }
    if (YARN_COLOR_MAP[ringColorName]) {
      return YARN_COLOR_MAP[ringColorName];
    }
    const keys = Object.keys(YARN_COLOR_MAP);
    for (let i = 0; i < keys.length; i++) {
      if (ringColorName.indexOf(keys[i]) !== -1) {
        return YARN_COLOR_MAP[keys[i]];
      }
    }
    return part.primary_hex || "#D8C3A5";
  }

  function shadeRgb(rgb, factor) {
    const r = Math.max(0, Math.min(255, Math.round(rgb[0] * factor)));
    const g = Math.max(0, Math.min(255, Math.round(rgb[1] * factor)));
    const b = Math.max(0, Math.min(255, Math.round(rgb[2] * factor)));
    return [r, g, b];
  }

  function mixRgb(a, b, t) {
    return [
      Math.round(a[0] + (b[0] - a[0]) * t),
      Math.round(a[1] + (b[1] - a[1]) * t),
      Math.round(a[2] + (b[2] - a[2]) * t),
    ];
  }

  function rgbaStr(rgb, alpha) {
    return "rgba(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + "," + alpha.toFixed(3) + ")";
  }

  function synthesizeFallbackRings(part) {
    const h = Math.max(0.8, Number(part.target_height_cm) || 3.0);
    const maxR = Math.max(0.3, (Number(part.max_diameter_cm) || 2.5) / 2);
    const shape = part.shape || "ellipsoid";
    const steps = 11;
    const rings = [];
    for (let i = 0; i < steps; i++) {
      const t = i / (steps - 1);
      let r = maxR;
      if (shape === "sphere" || shape === "ellipsoid") {
        r = maxR * Math.max(0.18, Math.sin(Math.PI * (0.08 + 0.84 * t)));
      } else if (shape === "pear") {
        const belly = Math.sin(Math.PI * Math.pow(t, 0.72));
        const taper = 1.0 - 0.42 * t;
        r = maxR * Math.max(0.22, belly * taper * 1.18);
      } else if (shape === "cone") {
        r = maxR * Math.max(0.14, 0.15 + 0.85 * t);
      } else if (shape === "garment_tube") {
        const isHat = /hat|帽/i.test((part.part_id || "") + (part.name || ""));
        r = isHat ? maxR * (0.25 + 0.75 * Math.pow(t, 0.45)) : maxR * (0.94 + 0.06 * Math.sin(t * Math.PI));
      } else if (shape === "cylinder" || shape === "tube_curved") {
        r = maxR * (t < 0.15 ? 0.45 + 3.6 * t : 1.0 - 0.12 * t);
      } else {
        r = maxR * (0.85 + 0.15 * Math.sin(t * Math.PI));
      }
      rings.push({
        round_num: i + 1,
        radius_cm: Number(r.toFixed(3)),
        y_cm: Number((t * h).toFixed(3)),
        stitches: Math.max(6, Math.round(2 * Math.PI * r * 2.4)),
        color: part.primary_color || "",
        loop_mode: "BOTH",
        _synthetic: true,
      });
    }
    return rings;
  }

  function rotateEulerXYZ(x, y, z, rx, ry, rz) {
    // Rotate X
    let y1 = y * Math.cos(rx) - z * Math.sin(rx);
    let z1 = y * Math.sin(rx) + z * Math.cos(rx);
    let x1 = x;
    // Rotate Y
    let x2 = x1 * Math.cos(ry) + z1 * Math.sin(ry);
    let z2 = -x1 * Math.sin(ry) + z1 * Math.cos(ry);
    let y2 = y1;
    // Rotate Z
    let x3 = x2 * Math.cos(rz) - y2 * Math.sin(rz);
    let y3 = x2 * Math.sin(rz) + y2 * Math.cos(rz);
    return [x3, y3, z2];
  }

  function buildPreparedParts(previewData) {
    const rawParts = Array.isArray(previewData && previewData.parts) ? previewData.parts : [];
    const N_SEG = 20;
    const prepared = [];

    for (let pIdx = 0; pIdx < rawParts.length; pIdx++) {
      const part = rawParts[pIdx];
      const hasRealRings = Array.isArray(part.rings) && part.rings.length > 0;
      const rings = hasRealRings ? part.rings : synthesizeFallbackRings(part);
      const pos = Array.isArray(part.position_3d) ? part.position_3d : [0, 0, 0];
      const rot = Array.isArray(part.rotation_3d) ? part.rotation_3d : [0, 0, 0];
      const px = Number(pos[0]) || 0;
      const py = Number(pos[1]) || 0;
      const pz = Number(pos[2]) || 0;
      const rx = Number(rot[0]) || 0;
      const ry = Number(rot[1]) || 0;
      const rz = Number(rot[2]) || 0;

      let minY = Infinity;
      let maxY = -Infinity;
      let maxR = 0;
      let maxStitches = 0;
      for (let i = 0; i < rings.length; i++) {
        const yc = Number(rings[i].y_cm) || 0;
        const rc = Number(rings[i].radius_cm) || 0;
        if (yc < minY) minY = yc;
        if (yc > maxY) maxY = yc;
        if (rc > maxR) maxR = rc;
        if ((rings[i].stitches || 0) > maxStitches) maxStitches = rings[i].stitches || 0;
      }
      if (!isFinite(minY)) {
        minY = 0;
        maxY = Number(part.target_height_cm) || 2;
      }
      const spanY = Math.max(0.2, maxY - minY);
      const midY = (minY + maxY) / 2;

      // Top-down parts (beanie hat, upward cone ears) start narrow at R1 (crown/tip) and open wide at last round
      const isHat = /hat|帽/i.test((part.part_id || "") + " " + (part.name || ""));
      const firstR = Number(rings[0] && rings[0].radius_cm) || 0;
      const lastR = Number(rings[rings.length - 1] && rings[rings.length - 1].radius_cm) || 0;
      const flipY = isHat || (part.shape === "cone" && firstR < lastR * 0.65);

      const isFlat = part.shape === "strap" || part.shape === "garment_flat";
      const isOvalFlat = part.shape === "oval_flat";
      const isCurvedTube = part.shape === "tube_curved";
      const zScale = isFlat ? 0.24 : isOvalFlat ? 0.45 : 1.0;

      const worldRings = [];
      const roundIndexMap = {};

      for (let i = 0; i < rings.length; i++) {
        const ring = rings[i];
        const rawY = Number(ring.y_cm) || 0;
        const localY = flipY ? (maxY - rawY) - (spanY / 2) : (rawY - midY);
        const radius = Math.max(0.08, Number(ring.radius_cm) || 0.12);
        const t = rings.length > 1 ? i / (rings.length - 1) : 0.5;
        const curveZ = isCurvedTube ? Math.sin(t * Math.PI) * radius * 0.35 : 0;
        const ringHex = resolveRingHex(part, ring.color);
        const ringRgb = parseHexToRgb(ringHex);

        const pts = [];
        for (let j = 0; j < N_SEG; j++) {
          const theta = (j / N_SEG) * Math.PI * 2;
          const lx = Math.cos(theta) * radius;
          const lz = Math.sin(theta) * radius * zScale + curveZ;
          const rotated = rotateEulerXYZ(lx, localY, lz, rx, ry, rz);
          pts.push([rotated[0] + px, rotated[1] + py, rotated[2] + pz]);
        }

        const centerRot = rotateEulerXYZ(0, localY, curveZ, rx, ry, rz);
        const centerWorld = [centerRot[0] + px, centerRot[1] + py, centerRot[2] + pz];

        const wr = {
          round_num: ring.round_num,
          radius_cm: radius,
          y_cm: rawY,
          stitches: ring.stitches || 0,
          color: ring.color || part.primary_color || "",
          loop_mode: ring.loop_mode || "BOTH",
          hex: ringHex,
          rgb: ringRgb,
          pts: pts,
          center: centerWorld,
        };
        worldRings.push(wr);
        roundIndexMap[ring.round_num] = wr;
      }

      prepared.push({
        raw: part,
        part_id: part.part_id,
        name: part.name || part.part_id,
        category: part.category || "",
        shape: part.shape || "",
        removable: !!part.removable,
        quantity: Number(part.quantity) || 1,
        primary_color: part.primary_color || "",
        primary_hex: part.primary_hex || "#F5EFE6",
        primary_rgb: parseHexToRgb(part.primary_hex || "#F5EFE6"),
        target_height_cm: Number(part.target_height_cm) || Number(spanY.toFixed(1)),
        computed_height_cm: Number(spanY.toFixed(1)),
        max_diameter_cm: Number(part.max_diameter_cm) || Number((maxR * 2).toFixed(1)),
        actual_max_diameter_cm: Number((maxR * 2).toFixed(1)),
        round_count: hasRealRings ? part.rings.length : 0,
        max_stitches: maxStitches,
        hasRealRings: hasRealRings,
        center: [px, py, pz],
        worldRings: worldRings,
        roundIndexMap: roundIndexMap,
      });
    }

    return prepared;
  }

  function parseAnchorRoundNum(anchorStr) {
    if (!anchorStr || typeof anchorStr !== "string") return null;
    const m = anchorStr.match(/\.R(\d+)/i);
    return m ? parseInt(m[1], 10) : null;
  }

  function getAnchorWorldPoint(partMap, partId, anchorStr) {
    const p = partMap[partId];
    if (!p) return null;
    const rNum = parseAnchorRoundNum(anchorStr);
    if (rNum != null && p.roundIndexMap[rNum]) {
      return p.roundIndexMap[rNum].center;
    }
    return p.center;
  }

  function computeSceneBounds(preparedParts, targetHeightCm) {
    let minX = Infinity, maxX = -Infinity;
    let minY = 0, maxY = Math.max(4, Number(targetHeightCm) || 18);
    let minZ = Infinity, maxZ = -Infinity;

    for (let i = 0; i < preparedParts.length; i++) {
      const rings = preparedParts[i].worldRings;
      for (let r = 0; r < rings.length; r++) {
        const pts = rings[r].pts;
        for (let j = 0; j < pts.length; j++) {
          const pt = pts[j];
          if (pt[0] < minX) minX = pt[0];
          if (pt[0] > maxX) maxX = pt[0];
          if (pt[1] < minY) minY = pt[1];
          if (pt[1] > maxY) maxY = pt[1];
          if (pt[2] < minZ) minZ = pt[2];
          if (pt[2] > maxZ) maxZ = pt[2];
        }
      }
    }

    if (!isFinite(minX)) {
      minX = -5; maxX = 5; minZ = -5; maxZ = 5;
    }

    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    const cz = (minZ + maxZ) / 2;
    const spanX = Math.max(4, maxX - minX);
    const spanY = Math.max(4, maxY - minY);
    const spanZ = Math.max(4, maxZ - minZ);
    const maxSpan = Math.max(spanX, spanY, spanZ);

    return {
      minX: minX, maxX: maxX,
      minY: minY, maxY: maxY,
      minZ: minZ, maxZ: maxZ,
      center: [cx, cy, cz],
      maxSpan: maxSpan,
    };
  }

  function pointInQuad(px, py, q) {
    // q = [[x0,y0], [x1,y1], [x2,y2], [x3,y3]]
    let inside = false;
    for (let i = 0, j = q.length - 1; i < q.length; j = i++) {
      const xi = q[i][0], yi = q[i][1];
      const xj = q[j][0], yj = q[j][1];
      const intersect =
        yi > py !== yj > py &&
        px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-9) + xi;
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function mount(containerEl, previewData) {
    if (!containerEl) return null;
    injectStyles();

    // Clean up previous instance on the same container if any
    if (containerEl._p3dCleanup && typeof containerEl._p3dCleanup === "function") {
      containerEl._p3dCleanup();
    }

    const data = previewData || { parts: [], anchors: [], target_height_cm: 18 };
    const preparedParts = buildPreparedParts(data);
    const partMap = {};
    for (let i = 0; i < preparedParts.length; i++) {
      partMap[preparedParts[i].part_id] = preparedParts[i];
    }

    const removableCount = preparedParts.filter(function (p) {
      return p.removable;
    }).length;
    const targetHeightCm = Number(data.target_height_cm) || 18;
    const bounds = computeSceneBounds(preparedParts, targetHeightCm);

    // Build DOM
    containerEl.innerHTML = "";
    const root = document.createElement("div");
    root.className = "p3d-root";

    const toolbar = document.createElement("div");
    toolbar.className = "p3d-toolbar";
    toolbar.innerHTML = [
      '<div class="p3d-controls">',
      '  <label class="p3d-toggle" title="快速切换可拆卸衣物/帽子的显示，便于检查内部玩偶主体结构">',
      '    <input type="checkbox" data-role="toggle-removable" checked />',
      '    <span>显示可拆卸衣物与配件</span>',
      removableCount > 0 ? '<span class="p3d-pill-count">' + removableCount + "</span>" : "",
      "  </label>",
      '  <label class="p3d-toggle" title="显示部件间的装配锚点虚线与连接点">',
      '    <input type="checkbox" data-role="toggle-anchors" checked />',
      "    <span>装配锚点连线</span>",
      "  </label>",
      '  <label class="p3d-toggle" title="在线框网格模式与实体光照着色模式间切换">',
      '    <input type="checkbox" data-role="toggle-wireframe" />',
      "    <span>线框/实体模式</span>",
      "  </label>",
      "</div>",
      '<button type="button" class="p3d-reset-btn" data-role="reset-cam" title="重置相机角度与缩放">↺ 重置视角</button>',
    ].join("");

    const canvasWrap = document.createElement("div");
    canvasWrap.className = "p3d-canvas-wrap";

    const canvas = document.createElement("canvas");
    canvas.className = "p3d-canvas";
    canvasWrap.appendChild(canvas);

    const hud = document.createElement("div");
    hud.className = "p3d-hud p3d-hidden";
    canvasWrap.appendChild(hud);

    const hint = document.createElement("div");
    hint.className = "p3d-corner-hint";
    hint.textContent = "拖拽旋转 · 滚轮缩放 · 点击/悬停部件检视";
    canvasWrap.appendChild(hint);

    const modePill = document.createElement("div");
    modePill.className = "p3d-mode-pill";
    modePill.textContent = "实体着色";
    canvasWrap.appendChild(modePill);

    const legend = document.createElement("div");
    legend.className = "p3d-legend";

    root.appendChild(toolbar);
    root.appendChild(canvasWrap);
    root.appendChild(legend);
    containerEl.appendChild(root);

    // Render state
    const DEFAULT_CAM = { yaw: 0.44, pitch: 0.18, zoom: 1.0 };
    const st = {
      yaw: DEFAULT_CAM.yaw,
      pitch: DEFAULT_CAM.pitch,
      zoom: DEFAULT_CAM.zoom,
      showRemovable: true,
      showAnchors: true,
      wireframeOnly: false,
      hoveredPartId: null,
      selectedPartId: null,
      isDragging: false,
      dragMoved: false,
      lastX: 0,
      lastY: 0,
      width: 360,
      height: 400,
      dpr: Math.min(window.devicePixelRatio || 1, 2.5),
      hitPolys: [], // front-to-back or back-to-front screen quads for accurate picking
      destroyed: false,
      rafPending: false,
    };

    const chkRemovable = toolbar.querySelector('[data-role="toggle-removable"]');
    const chkAnchors = toolbar.querySelector('[data-role="toggle-anchors"]');
    const chkWireframe = toolbar.querySelector('[data-role="toggle-wireframe"]');
    const btnReset = toolbar.querySelector('[data-role="reset-cam"]');

    function renderLegend() {
      const activeId = st.selectedPartId || st.hoveredPartId;
      legend.innerHTML = preparedParts
        .map(function (p) {
          const isHidden = p.removable && !st.showRemovable;
          const isActive = activeId === p.part_id;
          return (
            '<button type="button" class="p3d-chip' +
            (isActive ? " is-active" : "") +
            (isHidden ? " is-hidden-part" : "") +
            '" data-part-id="' +
            escapeHtml(p.part_id) +
            '" title="点击聚焦高亮：' +
            escapeHtml(p.name) +
            '">' +
            '<span class="p3d-swatch" style="background:' +
            escapeHtml(p.primary_hex) +
            '"></span>' +
            "<span>" +
            escapeHtml(p.name) +
            "</span>" +
            (p.removable ? '<span class="p3d-chip-tag">可拆</span>' : "") +
            "</button>"
          );
        })
        .join("");
    }

    function updateHud() {
      const activeId = st.hoveredPartId || st.selectedPartId;
      const p = activeId ? partMap[activeId] : null;
      if (!p || (p.removable && !st.showRemovable)) {
        hud.classList.add("p3d-hidden");
        return;
      }
      const isPinned = st.selectedPartId === p.part_id;
      const shapeText = SHAPE_LABELS[p.shape] || p.shape || "自定义";
      const catText = CATEGORY_LABELS[p.category] || p.category || "";
      const roundText = p.hasRealRings ? p.round_count + " 圈" : "规划轮廓";

      hud.innerHTML = [
        '<div class="p3d-hud-title">',
        '  <span class="p3d-swatch" style="background:' + escapeHtml(p.primary_hex) + '"></span>',
        "  <span>" + escapeHtml(p.name) + (p.quantity > 1 ? " ×" + p.quantity : "") + "</span>",
        '  <span class="p3d-hud-badge ' + (p.removable ? "is-rem" : "is-fix") + '">' + (p.removable ? "可拆卸" : "固定部件") + "</span>",
        "</div>",
        '<div class="p3d-hud-grid">',
        "  <div>高度：<b>" + p.target_height_cm + " cm</b></div>",
        "  <div>最大径：<b>" + p.max_diameter_cm + " cm</b></div>",
        "  <div>圈数：<b>" + roundText + "</b></div>",
        "  <div>最大针数：<b>" + (p.max_stitches ? p.max_stitches + " 针" : "--") + "</b></div>",
        "  <div>形态：<b>" + escapeHtml(shapeText) + "</b></div>",
        "  <div>分类：<b>" + escapeHtml(catText || "--") + "</b></div>",
        "</div>",
        '<div class="p3d-hud-foot">' +
          (p.primary_color ? "主色：" + escapeHtml(p.primary_color) + " · " : "") +
          (isPinned ? "已固定选中（再次点击取消）" : "点击可固定此部件") +
          "</div>",
      ].join("");
      hud.classList.remove("p3d-hidden");
    }

    // 3D Camera Transform: world -> camera space
    function worldToCam(wx, wy, wz) {
      const dx = wx - bounds.center[0];
      const dy = wy - bounds.center[1];
      const dz = wz - bounds.center[2];

      const cy = Math.cos(st.yaw);
      const sy = Math.sin(st.yaw);
      const x1 = dx * cy - dz * sy;
      const z1 = dx * sy + dz * cy;

      const cp = Math.cos(st.pitch);
      const sp = Math.sin(st.pitch);
      const y2 = dy * cp - z1 * sp;
      const z2 = dy * sp + z1 * cp;

      return [x1, y2, z2];
    }

    function projectCam(camPt) {
      const w = st.width;
      const h = st.height;
      const fovDist = bounds.maxSpan * 2.75;
      const baseScale = Math.min(w * 0.84, h * 0.82) / (bounds.maxSpan * 1.18);
      const depth = Math.max(1.0, fovDist - camPt[2]);
      const persp = (fovDist / depth) * baseScale * st.zoom;
      return [
        w * 0.54 + camPt[0] * persp,
        h * 0.52 - camPt[1] * persp,
        camPt[2],
        persp,
      ];
    }

    function projectWorld(wx, wy, wz) {
      return projectCam(worldToCam(wx, wy, wz));
    }

    function drawStudioFloor(ctx) {
      const floorY = Math.min(0, bounds.minY);
      const radius = Math.max(5.5, bounds.maxSpan * 0.45);
      const cx = bounds.center[0];
      const cz = bounds.center[2];

      ctx.save();
      // Concentric turntable circles on the floor
      const rings = [radius * 0.52, radius];
      for (let k = 0; k < rings.length; k++) {
        const rad = rings[k];
        ctx.beginPath();
        for (let i = 0; i <= 48; i++) {
          const a = (i / 48) * Math.PI * 2;
          const p = projectWorld(cx + Math.cos(a) * rad, floorY, cz + Math.sin(a) * rad);
          if (i === 0) ctx.moveTo(p[0], p[1]);
          else ctx.lineTo(p[0], p[1]);
        }
        ctx.strokeStyle = k === 1 ? "rgba(176,158,136,0.45)" : "rgba(176,158,136,0.24)";
        ctx.lineWidth = k === 1 ? 1.1 : 0.85;
        ctx.stroke();
        if (k === 1) {
          ctx.fillStyle = "rgba(218,205,187,0.16)";
          ctx.fill();
        }
      }

      // Cross axes on floor
      const axes = [
        [
          [cx - radius, floorY, cz],
          [cx + radius, floorY, cz],
        ],
        [
          [cx, floorY, cz - radius],
          [cx, floorY, cz + radius],
        ],
      ];
      ctx.strokeStyle = "rgba(176,158,136,0.28)";
      ctx.lineWidth = 0.8;
      ctx.setLineDash([4, 4]);
      for (let i = 0; i < axes.length; i++) {
        const a = projectWorld(axes[i][0][0], axes[i][0][1], axes[i][0][2]);
        const b = projectWorld(axes[i][1][0], axes[i][1][1], axes[i][1][2]);
        ctx.beginPath();
        ctx.moveTo(a[0], a[1]);
        ctx.lineTo(b[0], b[1]);
        ctx.stroke();
      }
      ctx.restore();
    }

    function drawHeightRuler(ctx) {
      const p0 = projectWorld(bounds.center[0], 0, bounds.center[2]);
      const pTop = projectWorld(bounds.center[0], targetHeightCm, bounds.center[2]);
      const yBottom = p0[1];
      const yTop = pTop[1];
      const rulerX = 34;

      if (!isFinite(yBottom) || !isFinite(yTop) || Math.abs(yBottom - yTop) < 12) return;

      ctx.save();
      // Main vertical line
      ctx.strokeStyle = "rgba(138, 122, 110, 0.72)";
      ctx.lineWidth = 1.25;
      ctx.beginPath();
      ctx.moveTo(rulerX, yBottom);
      ctx.lineTo(rulerX, yTop);
      ctx.stroke();

      // Top & bottom cap ticks
      ctx.beginPath();
      ctx.moveTo(rulerX - 6, yBottom);
      ctx.lineTo(rulerX + 7, yBottom);
      ctx.moveTo(rulerX - 6, yTop);
      ctx.lineTo(rulerX + 7, yTop);
      ctx.stroke();

      // Intermediate ticks
      const stepCm = targetHeightCm > 30 ? 5 : targetHeightCm > 12 ? 3 : 2;
      ctx.font = '10px "JetBrains Mono", Consolas, monospace';
      ctx.fillStyle = "#6F5F53";
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";

      for (let cm = 0; cm <= targetHeightCm; cm += stepCm) {
        const pt = projectWorld(bounds.center[0], cm, bounds.center[2]);
        ctx.beginPath();
        ctx.moveTo(rulerX - 4, pt[1]);
        ctx.lineTo(rulerX + 2, pt[1]);
        ctx.strokeStyle = "rgba(138, 122, 110, 0.5)";
        ctx.stroke();
        ctx.fillText(String(cm), rulerX - 7, pt[1]);
      }

      // Target height callout pill near top of ruler
      const labelText = "目标总高 " + targetHeightCm + " cm";
      ctx.font = '600 11px "PingFang SC", "Microsoft YaHei", sans-serif';
      const tw = ctx.measureText(labelText).width;
      const bx = 10;
      const by = Math.max(10, Math.min(st.height - 48, yTop - 26));
      const bw = tw + 14;
      const bh = 20;

      ctx.fillStyle = "rgba(255, 253, 249, 0.92)";
      ctx.strokeStyle = "rgba(200, 90, 50, 0.45)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      if (ctx.roundRect) {
        ctx.roundRect(bx, by, bw, bh, 6);
      } else {
        ctx.rect(bx, by, bw, bh);
      }
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = "#A64622";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(labelText, bx + 7, by + bh / 2 + 0.5);

      // Subtle dashed guide line from top tick toward the model
      ctx.strokeStyle = "rgba(200, 90, 50, 0.25)";
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(rulerX + 7, yTop);
      ctx.lineTo(Math.min(st.width - 14, pTop[0] + 10), yTop);
      ctx.stroke();
      ctx.restore();
    }

    function drawScene() {
      st.rafPending = false;
      if (st.destroyed) return;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const w = st.width;
      const h = st.height;
      ctx.save();
      ctx.scale(st.dpr, st.dpr);
      ctx.clearRect(0, 0, w, h);

      if (!preparedParts.length) {
        ctx.fillStyle = "#8A7A6E";
        ctx.font = '13px "PingFang SC", "Microsoft YaHei", sans-serif';
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("暂无可渲染的 3D 部件轮廓数据", w / 2, h / 2);
        ctx.restore();
        return;
      }

      drawStudioFloor(ctx);

      // Light direction in camera space (upper-front-right)
      const lightDir = [0.38, 0.68, 0.62];
      const lightLen = Math.hypot(lightDir[0], lightDir[1], lightDir[2]);
      const lx = lightDir[0] / lightLen;
      const ly = lightDir[1] / lightLen;
      const lz = lightDir[2] / lightLen;

      const activeId = st.hoveredPartId || st.selectedPartId;
      const quads = [];
      const wireParts = [];

      // Collect geometry for all visible parts
      for (let pIdx = 0; pIdx < preparedParts.length; pIdx++) {
        const part = preparedParts[pIdx];
        if (part.removable && !st.showRemovable) continue;

        const isHighlighted = activeId === part.part_id;
        const isDimmed = activeId != null && !isHighlighted;
        const rings = part.worldRings;
        const projRings = [];
        const camRings = [];

        for (let r = 0; r < rings.length; r++) {
          const pts = rings[r].pts;
          const pArr = new Array(pts.length);
          const cArr = new Array(pts.length);
          for (let j = 0; j < pts.length; j++) {
            const c = worldToCam(pts[j][0], pts[j][1], pts[j][2]);
            cArr[j] = c;
            pArr[j] = projectCam(c);
          }
          camRings.push(cArr);
          projRings.push(pArr);
        }

        wireParts.push({
          part: part,
          projRings: projRings,
          isHighlighted: isHighlighted,
          isDimmed: isDimmed,
        });

        // Build side quad bands between adjacent rings
        for (let r = 0; r < rings.length - 1; r++) {
          const c0 = camRings[r];
          const c1 = camRings[r + 1];
          const p0 = projRings[r];
          const p1 = projRings[r + 1];
          const segCount = c0.length;
          const baseRgb = mixRgb(rings[r].rgb, rings[r + 1].rgb, 0.5);
          const isBloBand = rings[r].loop_mode === "BLO" || rings[r + 1].loop_mode === "BLO";

          for (let j = 0; j < segCount; j++) {
            const jn = (j + 1) % segCount;
            const v00 = c0[j];
            const v01 = c0[jn];
            const v11 = c1[jn];
            const v10 = c1[j];

            // Compute face normal in camera space
            const ux = v01[0] - v00[0];
            const uy = v01[1] - v00[1];
            const uz = v01[2] - v00[2];
            const vx = v10[0] - v00[0];
            const vy = v10[1] - v00[1];
            const vz = v10[2] - v00[2];
            let nx = uy * vz - uz * vy;
            let ny = uz * vx - ux * vz;
            let nz = ux * vy - uy * vx;
            const nLen = Math.hypot(nx, ny, nz) || 1;
            nx /= nLen;
            ny /= nLen;
            nz /= nLen;

            // Backface check: camera looks along -Z, front faces have nz > 0
            // For flipped-Y parts (hats/cones), winding flips so check outward from ring center
            const quadCx = (v00[0] + v01[0] + v11[0] + v10[0]) * 0.25;
            const quadCy = (v00[1] + v01[1] + v11[1] + v10[1]) * 0.25;
            const quadCz = (v00[2] + v01[2] + v11[2] + v10[2]) * 0.25;

            const rc0 = worldToCam(rings[r].center[0], rings[r].center[1], rings[r].center[2]);
            const rc1 = worldToCam(rings[r + 1].center[0], rings[r + 1].center[1], rings[r + 1].center[2]);
            const outX = quadCx - (rc0[0] + rc1[0]) * 0.5;
            const outY = quadCy - (rc0[1] + rc1[1]) * 0.5;
            const outZ = quadCz - (rc0[2] + rc1[2]) * 0.5;
            if (nx * outX + ny * outY + nz * outZ < 0) {
              nx = -nx;
              ny = -ny;
              nz = -nz;
            }

            const isFront = nz > -0.14;
            if (!isFront && !part.removable) continue;

            // Simple warm Lambert + hemisphere lighting
            const ndotl = Math.max(0, nx * lx + ny * ly + nz * lz);
            const hemi = 0.5 + 0.5 * ny;
            let light = 0.44 + 0.48 * ndotl + 0.14 * hemi;
            if (!isFront) light *= 0.62; // interior of hollow removable hat/overalls
            if (isBloBand) light *= 0.94; // subtle rib crease for BLO rows
            if (isHighlighted) light = Math.min(1.16, light * 1.1);

            let shaded = shadeRgb(baseRgb, light);
            if (isHighlighted) {
              shaded = mixRgb(shaded, [255, 224, 206], 0.14);
            }

            const alpha = st.wireframeOnly
              ? isHighlighted
                ? 0.22
                : 0.08
              : part.removable
                ? isDimmed
                  ? 0.52
                  : 0.86
                : isDimmed
                  ? 0.68
                  : 0.95;

            quads.push({
              part_id: part.part_id,
              depth: quadCz,
              pts: [
                [p0[j][0], p0[j][1]],
                [p0[jn][0], p0[jn][1]],
                [p1[jn][0], p1[jn][1]],
                [p1[j][0], p1[j][1]],
              ],
              fill: rgbaStr(shaded, alpha),
              stroke: st.wireframeOnly
                ? rgbaStr(shadeRgb(baseRgb, isHighlighted ? 0.65 : 0.72), isHighlighted ? 0.78 : 0.34)
                : rgbaStr(shadeRgb(baseRgb, 0.76), isHighlighted ? 0.38 : 0.16),
              isHighlighted: isHighlighted,
              isRemovable: part.removable,
              ringIdx: r,
              segIdx: j,
            });
          }
        }
      }

      // Painter's algorithm: sort back-to-front (smaller zCam is farther away)
      quads.sort(function (a, b) {
        return a.depth - b.depth;
      });

      // Draw quads & store screen quads for picking
      st.hitPolys = quads;

      for (let i = 0; i < quads.length; i++) {
        const q = quads[i];
        ctx.beginPath();
        ctx.moveTo(q.pts[0][0], q.pts[0][1]);
        ctx.lineTo(q.pts[1][0], q.pts[1][1]);
        ctx.lineTo(q.pts[2][0], q.pts[2][1]);
        ctx.lineTo(q.pts[3][0], q.pts[3][1]);
        ctx.closePath();
        ctx.fillStyle = q.fill;
        ctx.fill();
        ctx.strokeStyle = q.stroke;
        ctx.lineWidth = st.wireframeOnly ? (q.isHighlighted ? 1.1 : 0.7) : 0.55;
        ctx.stroke();
      }

      // Overlay crisp lathe rings & vertical meridian ribs
      for (let k = 0; k < wireParts.length; k++) {
        const wp = wireParts[k];
        const part = wp.part;
        const projRings = wp.projRings;
        if (!projRings.length) continue;

        const baseStrokeRgb = wp.isHighlighted
          ? [200, 90, 50]
          : shadeRgb(part.primary_rgb, 0.58);
        const ringStep = st.wireframeOnly ? 1 : Math.max(1, Math.floor(projRings.length / 10));

        ctx.save();
        // Horizontal crochet round rings
        for (let r = 0; r < projRings.length; r++) {
          const isEdge = r === 0 || r === projRings.length - 1;
          if (!st.wireframeOnly && !isEdge && r % ringStep !== 0 && !wp.isHighlighted) continue;
          const pts = projRings[r];
          ctx.beginPath();
          for (let j = 0; j < pts.length; j++) {
            if (j === 0) ctx.moveTo(pts[j][0], pts[j][1]);
            else ctx.lineTo(pts[j][0], pts[j][1]);
          }
          ctx.closePath();
          ctx.strokeStyle = rgbaStr(
            baseStrokeRgb,
            st.wireframeOnly
              ? wp.isHighlighted
                ? 0.9
                : 0.52
              : wp.isHighlighted
                ? 0.65
                : isEdge
                  ? 0.42
                  : 0.18
          );
          ctx.lineWidth = wp.isHighlighted ? (isEdge ? 1.6 : 1.0) : isEdge ? 1.1 : 0.7;
          ctx.stroke();
        }

        // Vertical ribs (meridians)
        const segCount = projRings[0].length;
        const ribStride = st.wireframeOnly ? 2 : 5;
        ctx.strokeStyle = rgbaStr(
          baseStrokeRgb,
          st.wireframeOnly ? (wp.isHighlighted ? 0.68 : 0.32) : wp.isHighlighted ? 0.35 : 0.14
        );
        ctx.lineWidth = st.wireframeOnly ? 0.85 : 0.6;
        for (let j = 0; j < segCount; j += ribStride) {
          ctx.beginPath();
          for (let r = 0; r < projRings.length; r++) {
            const pt = projRings[r][j];
            if (r === 0) ctx.moveTo(pt[0], pt[1]);
            else ctx.lineTo(pt[0], pt[1]);
          }
          ctx.stroke();
        }
        ctx.restore();
      }

      // Draw assembly anchor lines & joint dots
      if (st.showAnchors && Array.isArray(data.anchors) && data.anchors.length > 0) {
        ctx.save();
        for (let i = 0; i < data.anchors.length; i++) {
          const anc = data.anchors[i];
          const srcPart = partMap[anc.source_part_id];
          const tgtPart = partMap[anc.target_part_id];
          if (!srcPart || !tgtPart) continue;
          if ((srcPart.removable || tgtPart.removable) && !st.showRemovable) continue;

          const pAWorld = getAnchorWorldPoint(partMap, anc.source_part_id, anc.source_anchor);
          const pBWorld = getAnchorWorldPoint(partMap, anc.target_part_id, anc.target_anchor);
          if (!pAWorld || !pBWorld) continue;

          const pA = projectWorld(pAWorld[0], pAWorld[1], pAWorld[2]);
          const pB = projectWorld(pBWorld[0], pBWorld[1], pBWorld[2]);
          const isRemAnchor = !!anc.removable || srcPart.removable || tgtPart.removable;
          const color = isRemAnchor ? "#C85A32" : "#3E7A56";

          // Slight arc midpoint for clarity
          const mx = (pA[0] + pB[0]) * 0.5;
          const my = (pA[1] + pB[1]) * 0.5 - 10;

          ctx.strokeStyle = color;
          ctx.lineWidth = 1.65;
          ctx.setLineDash(isRemAnchor ? [6, 4] : [3, 3]);
          ctx.beginPath();
          ctx.moveTo(pA[0], pA[1]);
          ctx.quadraticCurveTo(mx, my, pB[0], pB[1]);
          ctx.stroke();

          ctx.setLineDash([]);
          // Endpoint dots
          const pts = [pA, pB];
          for (let d = 0; d < 2; d++) {
            ctx.beginPath();
            ctx.arc(pts[d][0], pts[d][1], 3.4, 0, Math.PI * 2);
            ctx.fillStyle = "#FFFDF9";
            ctx.fill();
            ctx.lineWidth = 1.8;
            ctx.strokeStyle = color;
            ctx.stroke();
          }

          // Mini step number badge at midpoint
          const label = String(anc.step_num || i + 1);
          ctx.beginPath();
          ctx.arc(mx, my, 7.5, 0, Math.PI * 2);
          ctx.fillStyle = color;
          ctx.fill();
          ctx.fillStyle = "#FFFFFF";
          ctx.font = '700 9px "JetBrains Mono", Consolas, monospace';
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(label, mx, my + 0.5);
        }
        ctx.restore();
      }

      // Draw height scale ruler on top so it's always crisp and readable
      drawHeightRuler(ctx);

      ctx.restore();
    }

    function scheduleDraw() {
      if (st.rafPending || st.destroyed) return;
      st.rafPending = true;
      requestAnimationFrame(drawScene);
    }

    function resizeCanvas() {
      if (st.destroyed) return;
      const rect = canvasWrap.getBoundingClientRect();
      if (rect.width < 10 || rect.height < 10) return;
      st.width = rect.width;
      st.height = rect.height;
      st.dpr = Math.min(window.devicePixelRatio || 1, 2.5);
      canvas.width = Math.round(st.width * st.dpr);
      canvas.height = Math.round(st.height * st.dpr);
      scheduleDraw();
    }

    function hitTest(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const x = clientX - rect.left;
      const y = clientY - rect.top;
      // Iterate front-to-back (end of sorted array to start)
      for (let i = st.hitPolys.length - 1; i >= 0; i--) {
        const q = st.hitPolys[i];
        if (pointInQuad(x, y, q.pts)) {
          return q.part_id;
        }
      }
      return null;
    }

    // Pointer / Mouse drag rotation & hover picking
    function onPointerDown(evt) {
      if (evt.button !== 0 && evt.pointerType === "mouse") return;
      st.isDragging = true;
      st.dragMoved = false;
      st.lastX = evt.clientX;
      st.lastY = evt.clientY;
      canvas.classList.add("p3d-dragging");
      if (canvas.setPointerCapture && evt.pointerId !== undefined) {
        try {
          canvas.setPointerCapture(evt.pointerId);
        } catch (_e) {
          // Ignore capture errors
        }
      }
    }

    function onPointerMove(evt) {
      if (st.isDragging) {
        const dx = evt.clientX - st.lastX;
        const dy = evt.clientY - st.lastY;
        if (Math.abs(dx) + Math.abs(dy) > 2) {
          st.dragMoved = true;
        }
        st.lastX = evt.clientX;
        st.lastY = evt.clientY;
        st.yaw += dx * 0.011;
        st.pitch = Math.max(-1.25, Math.min(1.25, st.pitch + dy * 0.011));
        scheduleDraw();
        return;
      }

      const hit = hitTest(evt.clientX, evt.clientY);
      if (hit !== st.hoveredPartId) {
        st.hoveredPartId = hit;
        canvas.classList.toggle("p3d-pointer", !!hit);
        updateHud();
        renderLegend();
        scheduleDraw();
      }
    }

    function onPointerUp(evt) {
      if (!st.isDragging) return;
      st.isDragging = false;
      canvas.classList.remove("p3d-dragging");
      if (!st.dragMoved) {
        const hit = hitTest(evt.clientX, evt.clientY);
        if (hit) {
          st.selectedPartId = st.selectedPartId === hit ? null : hit;
        } else {
          st.selectedPartId = null;
        }
        updateHud();
        renderLegend();
        scheduleDraw();
      }
    }

    function onPointerLeave() {
      if (st.isDragging) return;
      if (st.hoveredPartId !== null) {
        st.hoveredPartId = null;
        canvas.classList.remove("p3d-pointer");
        updateHud();
        renderLegend();
        scheduleDraw();
      }
    }

    function onWheel(evt) {
      evt.preventDefault();
      const factor = evt.deltaY < 0 ? 1.1 : 0.91;
      st.zoom = Math.max(0.45, Math.min(2.8, st.zoom * factor));
      scheduleDraw();
    }

    function onRemovableChange() {
      st.showRemovable = chkRemovable.checked;
      if (!st.showRemovable) {
        const sel = st.selectedPartId ? partMap[st.selectedPartId] : null;
        if (sel && sel.removable) st.selectedPartId = null;
      }
      updateHud();
      renderLegend();
      scheduleDraw();
    }

    function onAnchorsChange() {
      st.showAnchors = chkAnchors.checked;
      scheduleDraw();
    }

    function onWireframeChange() {
      st.wireframeOnly = chkWireframe.checked;
      modePill.textContent = st.wireframeOnly ? "线框网格" : "实体着色";
      scheduleDraw();
    }

    function resetCamera() {
      st.yaw = DEFAULT_CAM.yaw;
      st.pitch = DEFAULT_CAM.pitch;
      st.zoom = DEFAULT_CAM.zoom;
      st.selectedPartId = null;
      st.hoveredPartId = null;
      updateHud();
      renderLegend();
      scheduleDraw();
    }

    function onLegendClick(evt) {
      const btn = evt.target.closest(".p3d-chip");
      if (!btn) return;
      const pid = btn.getAttribute("data-part-id");
      const p = partMap[pid];
      if (!p) return;
      if (p.removable && !st.showRemovable) {
        st.showRemovable = true;
        chkRemovable.checked = true;
      }
      st.selectedPartId = st.selectedPartId === pid ? null : pid;
      updateHud();
      renderLegend();
      scheduleDraw();
    }

    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("pointercancel", onPointerUp);
    canvas.addEventListener("pointerleave", onPointerLeave);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    chkRemovable.addEventListener("change", onRemovableChange);
    chkAnchors.addEventListener("change", onAnchorsChange);
    chkWireframe.addEventListener("change", onWireframeChange);
    btnReset.addEventListener("click", resetCamera);
    legend.addEventListener("click", onLegendClick);

    let resizeObserver = null;
    if (typeof ResizeObserver !== "undefined") {
      resizeObserver = new ResizeObserver(function () {
        resizeCanvas();
      });
      resizeObserver.observe(canvasWrap);
    }
    window.addEventListener("resize", resizeCanvas);

    // Initial render
    renderLegend();
    resizeCanvas();
    // Extra deferred pass in case parent tab becomes visible right after mount
    setTimeout(resizeCanvas, 60);

    function destroy() {
      st.destroyed = true;
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("pointercancel", onPointerUp);
      canvas.removeEventListener("pointerleave", onPointerLeave);
      canvas.removeEventListener("wheel", onWheel);
      chkRemovable.removeEventListener("change", onRemovableChange);
      chkAnchors.removeEventListener("change", onAnchorsChange);
      chkWireframe.removeEventListener("change", onWireframeChange);
      btnReset.removeEventListener("click", resetCamera);
      legend.removeEventListener("click", onLegendClick);
      window.removeEventListener("resize", resizeCanvas);
      if (resizeObserver) resizeObserver.disconnect();
    }

    containerEl._p3dCleanup = destroy;

    return {
      destroy: destroy,
      resetCamera: resetCamera,
      highlightPart: function (partId) {
        st.selectedPartId = partId || null;
        updateHud();
        renderLegend();
        scheduleDraw();
      },
    };
  }

  global.StudioPreview3D = {
    mount: mount,
  };
})(window);
