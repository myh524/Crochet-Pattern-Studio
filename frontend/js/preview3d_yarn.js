/**
 * Crochet Pattern Studio — Volumetric 3D Yarn Preview Engine (Three.js + XPBD Web Worker)
 * Integrates crochet-3d-preview's sculpted 3D interlocking yarn stitches ('yarn3d') natively,
 * with instant switching to solid / tension / tryon / wireframe / fast 2D-canvas fallback.
 */

// Direct single-source-of-truth imports from standalone `crochet-3d-preview/src` mounted at /crochet3d-sdk/
import { Viewport3D } from '/crochet3d-sdk/viewport/Viewport3D.js';
import { convertStudioPreviewToXPBDProject } from '/js/studioAdapter.js?v=26';
import {
  serializeProjectToCro3d,
  parseAndValidateCro3d,
  downloadCro3dFile,
} from '/crochet3d-sdk/engine/projectFile.js';

const STYLE_ID = 'studio-yarn3d-styles';

function injectStyles() {
  if (document.getElementById(STYLE_ID)) return;
  const style = document.createElement('style');
  style.id = STYLE_ID;
  style.textContent = `
    .y3d-root { display:flex; flex-direction:column; gap:8px; width:100%; font-family:var(--font-sans,'PingFang SC','Microsoft YaHei',sans-serif); }
    .y3d-mode-bar { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px; padding:7px 9px; background:var(--bg-warm,#F4EFE6); border:1px solid var(--border-warm,#E4DACE); border-radius:9px; }
    .y3d-seg { display:inline-flex; flex-wrap:wrap; gap:3px; background:rgba(44,36,30,0.06); padding:3px; border-radius:8px; }
    .y3d-seg-btn { border:none; background:transparent; color:var(--ink-secondary,#5C4E44); font-size:11.5px; font-weight:600; padding:4px 8px; border-radius:6px; cursor:pointer; transition:all .14s ease; white-space:nowrap; }
    .y3d-seg-btn:hover { color:var(--ink-primary,#2C241E); background:rgba(255,255,255,0.6); }
    .y3d-seg-btn.is-active { background:#FFFFFF; color:var(--accent-terracotta,#C85A32); box-shadow:0 1px 3px rgba(44,36,30,0.12); }
    .y3d-export-btn { display:inline-flex; align-items:center; gap:4px; padding:4px 10px; border-radius:7px; border:1px solid rgba(78,122,91,0.48); background:#E8F2EC; color:#3B6046; font-size:11.5px; font-weight:700; cursor:pointer; transition:all .15s ease; white-space:nowrap; }
    .y3d-export-btn:hover { background:#4E7A5B; color:#FFFFFF; border-color:#4E7A5B; }
    .y3d-ctrl-bar { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px 10px; padding:6px 9px; background:#FFFDF9; border:1px solid var(--border-warm,#E4DACE); border-radius:8px; font-size:11.5px; color:var(--ink-secondary,#5C4E44); }
    .y3d-ctrl-left, .y3d-ctrl-right { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
    .y3d-check { display:inline-flex; align-items:center; gap:4px; cursor:pointer; user-select:none; font-weight:500; }
    .y3d-check input { accent-color:var(--accent-terracotta,#C85A32); width:13px; height:13px; margin:0; cursor:pointer; }
    .y3d-cam-btn { padding:2px 7px; border-radius:5px; border:1px solid var(--border-strong,#CFC0AE); background:#FFFFFF; color:var(--ink-secondary,#5C4E44); font-size:11px; font-weight:600; cursor:pointer; }
    .y3d-cam-btn:hover { border-color:var(--accent-terracotta,#C85A32); color:var(--accent-terracotta,#C85A32); }
    .y3d-stage-wrap { position:relative; width:100%; height:440px; min-height:380px; border-radius:10px; overflow:hidden; border:1px solid var(--border-warm,#E4DACE); background:radial-gradient(circle at 50% 25%, #FFFFFF 0%, #F4EFE6 62%, #E6DDD0 100%); transition:background .2s ease; }
    .y3d-stage-wrap.is-dark { background:radial-gradient(circle at 50% 25%, #1E2430 0%, #141821 65%, #0D1017 100%); border-color:#2C3446; }
    .y3d-webgl-host { position:relative; z-index:2; width:100%; height:100%; }
    .y3d-canvas-host { position:relative; z-index:2; width:100%; height:100%; overflow:auto; }
    .y3d-ref-overlay { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; pointer-events:none; z-index:3; overflow:hidden; }
    .y3d-ref-overlay.is-behind { z-index:1; }
    .y3d-ref-overlay img { max-width:88%; max-height:88%; object-fit:contain; user-select:none; transition:opacity .12s ease, transform .12s ease; }
    .y3d-ref-bar { display:flex; flex-wrap:wrap; align-items:center; gap:6px 10px; padding:5px 9px; background:#FAF6EF; border:1px dashed var(--border-strong,#CFC0AE); border-radius:8px; font-size:11px; color:var(--ink-secondary,#5C4E44); }
    .y3d-ref-bar select { font-size:11px; padding:2px 6px; border-radius:5px; border:1px solid var(--border-strong,#CFC0AE); background:#FFFFFF; color:var(--ink-primary,#2C241E); max-width:170px; }
    .y3d-ref-slider { display:inline-flex; align-items:center; gap:4px; }
    .y3d-ref-slider input[type="range"] { width:64px; accent-color:var(--accent-terracotta,#C85A32); cursor:pointer; }
    .y3d-ref-btn { padding:2px 7px; border-radius:5px; border:1px solid var(--border-strong,#CFC0AE); background:#FFFFFF; color:var(--ink-secondary,#5C4E44); font-size:10.5px; font-weight:600; cursor:pointer; }
    .y3d-ref-btn.is-active { background:#F9EAE3; border-color:var(--accent-terracotta,#C85A32); color:var(--accent-terracotta,#C85A32); }
    .y3d-hidden { display:none !important; }
    .y3d-hud-pill { position:absolute; left:10px; top:10px; padding:4px 9px; border-radius:999px; background:rgba(255,253,249,0.9); border:1px solid rgba(207,192,174,0.9); font-size:11px; font-weight:600; color:#2C241E; pointer-events:none; box-shadow:0 2px 8px rgba(44,36,30,0.08); z-index:4; }
    .y3d-stage-wrap.is-dark .y3d-hud-pill { background:rgba(16,20,28,0.85); border-color:rgba(255,255,255,0.16); color:#F3EFEA; }
    .y3d-corner-tip { position:absolute; left:10px; bottom:8px; padding:3px 8px; border-radius:999px; background:rgba(255,253,249,0.82); border:1px solid rgba(228,218,206,0.85); font-size:10.5px; color:#7A6A5E; pointer-events:none; z-index:4; }
    .y3d-stage-wrap.is-dark .y3d-corner-tip { background:rgba(16,20,28,0.72); border-color:rgba(255,255,255,0.12); color:#B8C2D4; }
    .y3d-scrub-bar { display:flex; align-items:center; gap:8px; padding:6px 10px; background:var(--bg-warm,#F4EFE6); border:1px solid var(--border-warm,#E4DACE); border-radius:8px; font-size:11.5px; color:var(--ink-secondary,#5C4E44); }
    .y3d-scrub-bar input[type="range"] { flex:1; accent-color:var(--accent-terracotta,#C85A32); cursor:pointer; }
    .y3d-legend { display:flex; flex-wrap:wrap; gap:5px; }
    .y3d-chip { display:inline-flex; align-items:center; gap:5px; padding:3px 8px; border-radius:999px; border:1px solid var(--border-warm,#E4DACE); background:#FFFFFF; font-size:11px; color:var(--ink-secondary,#5C4E44); cursor:pointer; transition:all .14s ease; }
    .y3d-chip:hover { border-color:var(--accent-terracotta,#C85A32); color:var(--ink-primary,#2C241E); }
    .y3d-chip.is-off { opacity:0.4; text-decoration:line-through; }
    .y3d-dot { width:9px; height:9px; border-radius:50%; border:1px solid rgba(44,36,30,0.28); flex-shrink:0; }
    .y3d-rem-tag { font-size:9.5px; padding:0 4px; border-radius:4px; background:#F9EAE3; color:#C85A32; font-weight:700; }
    .y3d-prop-bar { display:flex; flex-wrap:wrap; align-items:center; gap:6px 10px; padding:5px 9px; background:#F1F6F3; border:1px solid #C8DDD0; border-radius:8px; font-size:11px; color:#2E523A; }
    .y3d-glb-bar { display:flex; flex-wrap:wrap; align-items:center; gap:6px 10px; padding:5px 9px; background:#EEF7FC; border:1px dashed #7CC4E8; border-radius:8px; font-size:11px; color:#1E5270; }
    .y3d-glb-btn { display:inline-flex; align-items:center; gap:4px; padding:4px 9px; border-radius:7px; border:1px solid rgba(14,116,144,0.42); background:#E6F4FA; color:#0E5A75; font-size:11.5px; font-weight:700; cursor:pointer; transition:all .15s ease; white-space:nowrap; }
    .y3d-glb-btn:hover { background:#0E7490; color:#FFFFFF; border-color:#0E7490; }
    .y3d-fit-btn { padding:3px 9px; border-radius:6px; border:1px solid #C85A32; background:#C85A32; color:#FFFFFF; font-size:11px; font-weight:700; cursor:pointer; transition:all .14s ease; white-space:nowrap; }
    .y3d-fit-btn:hover { background:#A94723; }
    .y3d-fit-btn:disabled { opacity:0.55; cursor:wait; }
    .y3d-fit-drawer { display:flex; flex-direction:column; gap:6px; padding:8px 10px; background:#FFF8F2; border:1px solid #EBC7B3; border-radius:8px; font-size:11px; color:#4A372B; }
    .y3d-fit-row { display:flex; flex-wrap:wrap; align-items:center; gap:8px 10px; }
    .y3d-fit-row select, .y3d-fit-row input[type="number"] { font-size:11px; padding:2px 6px; border-radius:5px; border:1px solid #D5C4B2; background:#FFFFFF; color:#2C241E; }
    .y3d-fit-result { padding:5px 8px; border-radius:6px; background:#EBF6EF; border:1px solid #B7DEC5; color:#275338; font-size:11px; line-height:1.45; }
  `;
  document.head.appendChild(style);
}

function escapeHtml(str) {
  return String(str == null ? '' : str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Keep reference to the zero-WebGL Canvas fallback built in preview3d.js
const FallbackCanvasPreview = window.StudioPreview3D || null;
window.StudioCanvasPreview3D = FallbackCanvasPreview;

class VolumetricYarnController {
  constructor(containerEl) {
    this.containerEl = containerEl;
    this.renderMode = 'yarn3d'; // Default to volumetric 3D yarn!
    this.studioTheme = 'light';
    this.showRemovable = true;
    this.showRuler = true;
    this.showAnchors = true;
    this.showFaceDecor = true;
    this.refUrl = '';
    this.refOpacity = 0.35;
    this.refScale = 1.0;
    this.refFlipX = false;
    this.refBehind = false;
    this.hiddenPartIds = new Set();
    this.previewData = null;
    this.project = null;
    this.lastRefMeshFile = null;
    this.jobSeq = 0;
    this.lastOrderId = null;

    this._buildDOM();
    this._initWebGLAndWorker();
  }

  _buildDOM() {
    this.containerEl.innerHTML = `
      <div class="y3d-root">
        <div class="y3d-mode-bar">
          <div class="y3d-seg" data-role="modes">
            <button type="button" class="y3d-seg-btn is-active" data-mode="yarn3d" title="3D 立体拧绳毛线针目 + 缝隙 AO">立体毛线 ✨</button>
            <button type="button" class="y3d-seg-btn" data-mode="solid" title="平滑轮廓实体网格">轮廓实体</button>
            <button type="button" class="y3d-seg-btn" data-mode="tension" title="张力与曲率热力图（蓝松/绿匀/红紧）">张力热力</button>
            <button type="button" class="y3d-seg-btn" data-mode="tryon" title="素体半透明透视 + 娃衣试穿检查">娃衣试穿</button>
            <button type="button" class="y3d-seg-btn" data-mode="wireframe" title="针目拓扑线框">拓扑线框</button>
            <button type="button" class="y3d-seg-btn" data-mode="canvas2d" title="极速轻量级 2D Canvas 简模">极速简模</button>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <input type="file" accept=".glb,.obj" data-role="import-glb-input" class="y3d-hidden" />
            <button type="button" class="y3d-glb-btn" data-role="import-glb-btn" title="导入外部 AI/Blender 3D 模型(.glb/.obj)作为 360° 半透明玻璃参考壳套壳核对">
              🧊 3D参考壳
            </button>
            <button type="button" class="y3d-export-btn" data-role="export-cro3d" title="导出标准 Crochet3D v1.0.0 (.cro3d) 工程文件，可直接拖入钩织 3D 轮廓模拟工坊 1:1 还原">
              ⬇ 导出 .cro3d
            </button>
          </div>
        </div>

        <div class="y3d-ctrl-bar">
          <div class="y3d-ctrl-left">
            <label class="y3d-check">
              <input type="checkbox" data-role="toggle-rem" checked />
              <span>显示可拆卸娃衣</span>
            </label>
            <label class="y3d-check">
              <input type="checkbox" data-role="toggle-face" checked />
              <span>显示五官</span>
            </label>
            <label class="y3d-check">
              <input type="checkbox" data-role="toggle-light" checked />
              <span>棚拍浅色</span>
            </label>
            <label class="y3d-check">
              <input type="checkbox" data-role="toggle-ruler" checked />
              <span>尺寸标尺</span>
            </label>
            <label class="y3d-check">
              <input type="checkbox" data-role="toggle-anchors" checked />
              <span>缝合锚点</span>
            </label>
          </div>
          <div class="y3d-ctrl-right">
            <button type="button" class="y3d-cam-btn" data-cam="front">正</button>
            <button type="button" class="y3d-cam-btn" data-cam="side">侧</button>
            <button type="button" class="y3d-cam-btn" data-cam="top">顶</button>
            <button type="button" class="y3d-cam-btn" data-cam="iso">重置</button>
          </div>
        </div>

        <div class="y3d-prop-bar y3d-hidden" data-role="prop-bar"></div>

        <div class="y3d-glb-bar y3d-hidden" data-role="glb-bar">
          <span data-role="glb-name">🧊 3D参考壳</span>
          <label class="y3d-ref-slider" title="玻璃外壳透明度">
            <span>透明</span>
            <input type="range" min="8" max="75" value="28" data-role="glb-opacity" />
          </label>
          <label class="y3d-ref-slider" title="外壳缩放比例">
            <span>缩放</span>
            <input type="range" min="50" max="160" value="100" data-role="glb-scale" />
          </label>
          <label class="y3d-ref-slider" title="水平旋转对齐朝向">
            <span>转角</span>
            <input type="range" min="-180" max="180" value="0" data-role="glb-rot" />
          </label>
          <button type="button" class="y3d-fit-btn" data-role="fit-toggle" title="沿指定轴按毛线行高切片该 3D 参考壳，自动反推拟合逐圈钩织针法">✨ 切片拟合针法</button>
          <button type="button" class="y3d-ref-btn" data-role="glb-clear">✕ 移除</button>
        </div>

        <div class="y3d-fit-drawer y3d-hidden" data-role="fit-drawer">
          <div class="y3d-fit-row">
            <label>
              <span>写入目标：</span>
              <select data-role="fit-part-select">
                <option value="__new__">➕ 作为新部件加入当前订单</option>
              </select>
            </label>
            <label>
              <span>切片轴：</span>
              <select data-role="fit-axis">
                <option value="Y">Y 竖直（人偶/四肢/花瓶）</option>
                <option value="Z">Z 横趴（刺猬/四足动物）</option>
                <option value="X">X 横向</option>
              </select>
            </label>
            <label title="拟合目标总高（厘米），默认与 3D 玻璃壳高度一致">
              <span>高度(cm)：</span>
              <input type="number" step="0.5" min="3" max="60" value="16" style="width:54px;" data-role="fit-height" />
            </label>
          </div>
          <div class="y3d-fit-row">
            <label title="沿切片轴截取起止百分比（例如 0-40% 仅切下半身/脚部）">
              <span>轴向范围(%)：</span>
              <input type="number" min="0" max="95" value="0" style="width:44px;" data-role="fit-roi-min" />
              <span>~</span>
              <input type="number" min="5" max="100" value="100" style="width:48px;" data-role="fit-roi-max" />
            </label>
            <label title="左右 X 截取范围（用于从多部件模型里单独切出左腿或右腿）">
              <span>左右(%)：</span>
              <input type="number" min="0" max="95" value="0" style="width:44px;" data-role="fit-roix-min" />
              <span>~</span>
              <input type="number" min="5" max="100" value="100" style="width:48px;" data-role="fit-roix-max" />
            </label>
            <label class="y3d-check"><input type="checkbox" data-role="fit-closed-start" checked /><span>起针封口</span></label>
            <label class="y3d-check"><input type="checkbox" data-role="fit-closed-end" checked /><span>收尾封口</span></label>
            <button type="button" class="y3d-fit-btn" data-role="fit-run">🧶 一键拟合生成图解</button>
          </div>
          <div class="y3d-fit-result y3d-hidden" data-role="fit-result"></div>
        </div>

        <div class="y3d-ref-bar y3d-hidden" data-role="ref-bar">
          <span>🖼 参考图轮廓叠底:</span>
          <select data-role="ref-select" title="选择本订单参考图叠加到 3D 视口做正/侧视轮廓核对">
            <option value="">关闭叠底</option>
          </select>
          <label class="y3d-ref-slider" title="参考图透明度">
            <span>透明</span>
            <input type="range" min="10" max="75" value="35" data-role="ref-opacity" />
          </label>
          <label class="y3d-ref-slider" title="参考图缩放比例">
            <span>缩放</span>
            <input type="range" min="50" max="150" value="100" data-role="ref-scale" />
          </label>
          <button type="button" class="y3d-ref-btn" data-role="ref-flip" title="水平镜像翻转参考图（便于对齐左右朝向）">⇄ 镜像</button>
          <button type="button" class="y3d-ref-btn" data-role="ref-layer" title="切换参考图置于 3D 模型前方(半透明对比)或后方(纯底图)">置于底层</button>
        </div>

        <div class="y3d-stage-wrap" data-role="stage-wrap">
          <div class="y3d-hud-pill" data-role="hud">🧶 初始化立体毛线引擎...</div>
          <div class="y3d-ref-overlay y3d-hidden" data-role="ref-overlay">
            <img data-role="ref-img" alt="参考图叠底" />
          </div>
          <div class="y3d-webgl-host" data-role="webgl-host"></div>
          <div class="y3d-canvas-host y3d-hidden" data-role="canvas-host"></div>
          <div class="y3d-corner-tip">左键拖拽旋转 · 滚轮缩放 · 右键平移</div>
        </div>

        <div class="y3d-scrub-bar" data-role="scrub-bar">
          <span>逐圈生长预览</span>
          <input type="range" min="1" max="30" value="30" data-role="round-slider" />
          <strong data-role="round-label">全部圈</strong>
        </div>

        <div class="y3d-legend" data-role="legend"></div>
      </div>
    `;

    this.stageWrap = this.containerEl.querySelector('[data-role="stage-wrap"]');
    this.webglHost = this.containerEl.querySelector('[data-role="webgl-host"]');
    this.canvasHost = this.containerEl.querySelector('[data-role="canvas-host"]');
    this.hudEl = this.containerEl.querySelector('[data-role="hud"]');
    this.sliderEl = this.containerEl.querySelector('[data-role="round-slider"]');
    this.sliderLabelEl = this.containerEl.querySelector('[data-role="round-label"]');
    this.scrubBarEl = this.containerEl.querySelector('[data-role="scrub-bar"]');
    this.legendEl = this.containerEl.querySelector('[data-role="legend"]');
    this.refBarEl = this.containerEl.querySelector('[data-role="ref-bar"]');
    this.refSelectEl = this.containerEl.querySelector('[data-role="ref-select"]');
    this.refOpacityEl = this.containerEl.querySelector('[data-role="ref-opacity"]');
    this.refScaleEl = this.containerEl.querySelector('[data-role="ref-scale"]');
    this.refFlipBtn = this.containerEl.querySelector('[data-role="ref-flip"]');
    this.refLayerBtn = this.containerEl.querySelector('[data-role="ref-layer"]');
    this.refOverlayEl = this.containerEl.querySelector('[data-role="ref-overlay"]');
    this.refImgEl = this.containerEl.querySelector('[data-role="ref-img"]');
    this.propBarEl = this.containerEl.querySelector('[data-role="prop-bar"]');
    this.glbBarEl = this.containerEl.querySelector('[data-role="glb-bar"]');
    this.glbNameEl = this.containerEl.querySelector('[data-role="glb-name"]');
    this.glbInputEl = this.containerEl.querySelector('[data-role="import-glb-input"]');
    this.glbOpacityEl = this.containerEl.querySelector('[data-role="glb-opacity"]');
    this.glbScaleEl = this.containerEl.querySelector('[data-role="glb-scale"]');
    this.glbRotEl = this.containerEl.querySelector('[data-role="glb-rot"]');
    this.fitDrawerEl = this.containerEl.querySelector('[data-role="fit-drawer"]');
    this.fitPartSelectEl = this.containerEl.querySelector('[data-role="fit-part-select"]');
    this.fitAxisEl = this.containerEl.querySelector('[data-role="fit-axis"]');
    this.fitHeightEl = this.containerEl.querySelector('[data-role="fit-height"]');
    this.fitRoiMinEl = this.containerEl.querySelector('[data-role="fit-roi-min"]');
    this.fitRoiMaxEl = this.containerEl.querySelector('[data-role="fit-roi-max"]');
    this.fitRoiXMinEl = this.containerEl.querySelector('[data-role="fit-roix-min"]');
    this.fitRoiXMaxEl = this.containerEl.querySelector('[data-role="fit-roix-max"]');
    this.fitClosedStartEl = this.containerEl.querySelector('[data-role="fit-closed-start"]');
    this.fitClosedEndEl = this.containerEl.querySelector('[data-role="fit-closed-end"]');
    this.fitRunBtn = this.containerEl.querySelector('[data-role="fit-run"]');
    this.fitResultEl = this.containerEl.querySelector('[data-role="fit-result"]');

    this._bindEvents();
  }

  _initWebGLAndWorker() {
    try {
      this.viewport = new Viewport3D(this.webglHost);
      this.viewport.setStudioTheme(this.studioTheme);
      this.viewport.setRenderMode(this.renderMode);
      this.viewport.setOverlayOptions({ showRuler: this.showRuler, showAnchors: this.showAnchors, showPassRing: true });
      this.webglAvailable = true;
    } catch (err) {
      console.warn('[StudioYarnPreview3D] WebGL init failed, falling back to 2D Canvas:', err);
      this.webglAvailable = false;
      this.renderMode = 'canvas2d';
      this._syncModeButtons();
    }

    if (this.webglAvailable) {
      this.worker = new Worker('/crochet3d-sdk/engine/simWorker.js', { type: 'module' });
      this.worker.onmessage = (evt) => this._handleWorkerResult(evt.data);
      this.worker.onerror = (err) => {
        console.error('[StudioYarnPreview3D] Worker error:', err);
        this.hudEl.textContent = '⚠ 物理求解异常，已自动切换极速简模';
        this._switchMode('canvas2d');
      };
    }
  }

  _bindEvents() {
    this.containerEl.querySelector('[data-role="modes"]').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-mode]');
      if (!btn) return;
      this._switchMode(btn.getAttribute('data-mode'));
    });

    this.containerEl.querySelector('[data-role="export-cro3d"]').addEventListener('click', () => {
      this.exportCro3d();
    });

    this.containerEl.querySelector('[data-role="import-glb-btn"]').addEventListener('click', () => {
      this.glbInputEl.click();
    });

    this.glbInputEl.addEventListener('change', async (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file || !this.viewport) return;
      try {
        const buf = await file.arrayBuffer();
        const targetH = Number(this.previewData?.target_height_cm) || 16.0;
        const info = this.viewport.loadReferenceModelBuffer(buf, file.name, targetH);
        const boundaryForm = new FormData();
        boundaryForm.append('file',file);
        boundaryForm.append('target_height_cm',String(targetH));
        const boundaryResponse = await fetch('/api/mesh/preflight',{method:'POST',body:boundaryForm});
        if(boundaryResponse.ok) {
          const boundaryReport = await boundaryResponse.json();
          const topology = boundaryReport.checks?.find(c=>c.name==='topology')?.value;
          if(topology) {
            this.fitClosedStartEl.checked = topology.closed_start;
            this.fitClosedEndEl.checked = topology.closed_end;
          }
        }
        this.lastRefMeshFile = file;
        this.glbNameEl.textContent = `🧊 ${file.name} (${info.normalizedHeightCm}cm)`;
        this.glbOpacityEl.value = '28';
        this.glbScaleEl.value = '100';
        this.glbRotEl.value = '0';
        this.fitHeightEl.value = String(info.normalizedHeightCm || targetH);
        this._populateFitParts();
        this.fitResultEl.classList.add('y3d-hidden');
        this.glbBarEl.classList.remove('y3d-hidden');
        if (!this.viewport.hasFramedOnce) {
          const h = info.normalizedHeightCm || targetH || 12;
          this.viewport.frameBounds({
            size: { x: h, y: h, z: h },
            center: { x: 0, y: h * 0.5, z: 0 },
          });
          this.viewport.hasFramedOnce = true;
        }
        if (window.StudioApp && typeof window.StudioApp.showToast === 'function') {
          window.StudioApp.showToast(`已加载 3D 透明参考壳：${file.name}（可点击「✨ 切片拟合针法」自动生成图解）`, 'success');
        }
      } catch (err) {
        console.error('[StudioYarnPreview3D] Reference 3D model load failed:', err);
        if (window.StudioApp && typeof window.StudioApp.showToast === 'function') {
          window.StudioApp.showToast('3D 参考壳加载失败：' + (err.message || err), 'error');
        }
      } finally {
        this.glbInputEl.value = '';
      }
    });

    this.glbOpacityEl.addEventListener('input', () => {
      if (this.viewport) this.viewport.setReferenceModelOptions({ opacity: Number(this.glbOpacityEl.value) / 100 });
    });
    this.glbScaleEl.addEventListener('input', () => {
      if (this.viewport) this.viewport.setReferenceModelOptions({ scale: Number(this.glbScaleEl.value) / 100 });
    });
    this.glbRotEl.addEventListener('input', () => {
      if (this.viewport) this.viewport.setReferenceModelOptions({ rotYDeg: Number(this.glbRotEl.value) });
    });
    this.containerEl.querySelector('[data-role="fit-toggle"]').addEventListener('click', () => {
      this._populateFitParts();
      this.fitDrawerEl.classList.toggle('y3d-hidden');
    });

    this.fitRunBtn.addEventListener('click', () => {
      this._runMeshSliceFit();
    });

    this.containerEl.querySelector('[data-role="glb-clear"]').addEventListener('click', () => {
      if (this.viewport) this.viewport.clearReferenceModel();
      this.lastRefMeshFile = null;
      this.glbBarEl.classList.add('y3d-hidden');
      this.fitDrawerEl.classList.add('y3d-hidden');
      this.fitResultEl.classList.add('y3d-hidden');
    });

    this.containerEl.querySelector('[data-role="toggle-rem"]').addEventListener('change', (e) => {
      this.showRemovable = Boolean(e.target.checked);
      this._applyVisibilityAndRebuild();
    });

    this.containerEl.querySelector('[data-role="toggle-face"]').addEventListener('change', (e) => {
      this.showFaceDecor = Boolean(e.target.checked);
      if (this.viewport) this.viewport.setShowFaceDecor(this.showFaceDecor);
    });

    this.containerEl.querySelector('[data-role="toggle-light"]').addEventListener('change', (e) => {
      this.studioTheme = e.target.checked ? 'light' : 'dark';
      this.stageWrap.classList.toggle('is-dark', this.studioTheme === 'dark');
      if (this.viewport) this.viewport.setStudioTheme(this.studioTheme);
    });

    this.containerEl.querySelector('[data-role="toggle-ruler"]').addEventListener('change', (e) => {
      this.showRuler = Boolean(e.target.checked);
      if (this.viewport) this.viewport.setOverlayOptions({ showRuler: this.showRuler });
    });

    this.containerEl.querySelector('[data-role="toggle-anchors"]').addEventListener('change', (e) => {
      this.showAnchors = Boolean(e.target.checked);
      if (this.viewport) this.viewport.setOverlayOptions({ showAnchors: this.showAnchors });
    });

    this.refSelectEl.addEventListener('change', () => {
      this.refUrl = this.refSelectEl.value || '';
      this._syncRefOverlay();
    });

    this.refOpacityEl.addEventListener('input', () => {
      this.refOpacity = Number(this.refOpacityEl.value) / 100;
      this._syncRefOverlay();
    });

    this.refScaleEl.addEventListener('input', () => {
      this.refScale = Number(this.refScaleEl.value) / 100;
      this._syncRefOverlay();
    });

    this.refFlipBtn.addEventListener('click', () => {
      this.refFlipX = !this.refFlipX;
      this.refFlipBtn.classList.toggle('is-active', this.refFlipX);
      this._syncRefOverlay();
    });

    this.refLayerBtn.addEventListener('click', () => {
      this.refBehind = !this.refBehind;
      this.refLayerBtn.classList.toggle('is-active', this.refBehind);
      this._syncRefOverlay();
    });

    this.containerEl.querySelectorAll('[data-cam]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (!this.viewport) return;
        const preset = btn.getAttribute('data-cam');
        if (preset === 'iso' && this.lastBounds) {
          this.viewport.frameBounds(this.lastBounds);
        } else {
          this.viewport.setCameraPreset(preset);
        }
      });
    });

    this.sliderEl.addEventListener('input', () => {
      const val = Number(this.sliderEl.value);
      const max = Number(this.sliderEl.max);
      this.sliderLabelEl.textContent = val >= max ? '全部圈' : `R1–R${val}`;
      if (this.viewport) this.viewport.setMaxVisibleRound(val >= max ? 999 : val);
    });

    this.legendEl.addEventListener('click', (e) => {
      const chip = e.target.closest('[data-part-id]');
      if (!chip) return;
      const pid = chip.getAttribute('data-part-id');
      if (this.hiddenPartIds.has(pid)) {
        this.hiddenPartIds.delete(pid);
      } else {
        this.hiddenPartIds.add(pid);
      }
      this._applyVisibilityAndRebuild();
    });
  }

  _syncModeButtons() {
    this.containerEl.querySelectorAll('[data-mode]').forEach((b) => {
      b.classList.toggle('is-active', b.getAttribute('data-mode') === this.renderMode);
    });
  }

  _switchMode(mode) {
    if (mode !== 'canvas2d' && !this.webglAvailable) {
      mode = 'canvas2d';
    }
    this.renderMode = mode;
    this._syncModeButtons();

    if (mode === 'canvas2d') {
      this.webglHost.classList.add('y3d-hidden');
      this.scrubBarEl.classList.add('y3d-hidden');
      this.canvasHost.classList.remove('y3d-hidden');
      this.hudEl.textContent = '极速简模 (Canvas 2D)';
      if (FallbackCanvasPreview && this.previewData) {
        FallbackCanvasPreview.mount(this.canvasHost, this.previewData);
      }
    } else {
      this.canvasHost.classList.add('y3d-hidden');
      this.webglHost.classList.remove('y3d-hidden');
      this.scrubBarEl.classList.remove('y3d-hidden');
      if (this.viewport) {
        this.viewport.resize();
        this.viewport.setRenderMode(mode);
      }
    }
  }

  _renderLegend() {
    const parts = (this.previewData && this.previewData.parts) || [];
    this.legendEl.innerHTML = parts
      .map((p) => {
        const hiddenByToggle = p.removable && !this.showRemovable;
        const hiddenByUser = this.hiddenPartIds.has(p.part_id);
        const off = hiddenByToggle || hiddenByUser;
        return `
          <button type="button" class="y3d-chip${off ? ' is-off' : ''}" data-part-id="${escapeHtml(p.part_id)}" title="点击显示/隐藏该部件">
            <span class="y3d-dot" style="background:${escapeHtml(p.primary_hex || '#E8DED0')}"></span>
            <span>${escapeHtml(p.name)}</span>
            ${p.removable ? '<span class="y3d-rem-tag">可拆</span>' : ''}
          </button>
        `;
      })
      .join('');
  }

  _applyVisibilityAndRebuild() {
    this._renderLegend();
    if (!this.project || !this.viewport || !this.lastResult) return;

    for (const part of this.project.parts) {
      const srcId = part.sourcePartId || part.id;
      const hiddenByRem = part.removable && !this.showRemovable;
      const hiddenByUser = this.hiddenPartIds.has(srcId);
      part.visible = !(hiddenByRem || hiddenByUser);
    }
    this.lastBounds = this.viewport.updateSimulation(this.lastResult, this.project.parts);
  }

  _syncRefOverlay() {
    if (!this.refUrl) {
      this.refOverlayEl.classList.add('y3d-hidden');
      this.refImgEl.removeAttribute('src');
      return;
    }
    this.refOverlayEl.classList.remove('y3d-hidden');
    this.refOverlayEl.classList.toggle('is-behind', this.refBehind);
    if (this.refImgEl.getAttribute('src') !== this.refUrl) {
      this.refImgEl.src = this.refUrl;
    }
    this.refImgEl.style.opacity = String(this.refOpacity);
    const sx = this.refFlipX ? -this.refScale : this.refScale;
    this.refImgEl.style.transform = `scale(${sx}, ${this.refScale})`;
  }

  _populateFitParts() {
    const parts = (this.previewData && this.previewData.parts) || [];
    const prevVal = this.fitPartSelectEl.value || '__new__';
    this.fitPartSelectEl.innerHTML =
      '<option value="__new__">➕ 作为新部件加入当前订单</option>' +
      parts
        .map((p) => `<option value="${escapeHtml(p.part_id)}">覆盖拟合：${escapeHtml(p.name)} (${escapeHtml(p.part_id)})</option>`)
        .join('');
    if (prevVal === '__new__' || parts.some((p) => p.part_id === prevVal)) {
      this.fitPartSelectEl.value = prevVal;
    }
  }

  async _runMeshSliceFit() {
    if (!this.lastRefMeshFile || !this.previewData?.order_id) {
      if (window.StudioApp && typeof window.StudioApp.showToast === 'function') {
        window.StudioApp.showToast('请先点击「🧊 3D参考壳」导入一个 .glb 或 .obj 模型', 'error');
      }
      return;
    }
    const orderId = this.previewData.order_id;
    const axis = this.fitAxisEl.value || 'Y';
    const scaleFactor = (Number(this.glbScaleEl.value) || 100) / 100;
    const targetH = (Number(this.fitHeightEl.value) || Number(this.previewData.target_height_cm) || 16.0) * scaleFactor;
    const rotY = Number(this.glbRotEl.value) || 0;
    const roiLo = Math.max(0, Math.min(95, Number(this.fitRoiMinEl.value) || 0)) / 100;
    const roiHi = Math.max(roiLo + 0.05, Math.min(1, (Number(this.fitRoiMaxEl.value) || 100) / 100));
    const roixLo = Math.max(0, Math.min(95, Number(this.fitRoiXMinEl.value) || 0)) / 100;
    const roixHi = Math.max(roixLo + 0.05, Math.min(1, (Number(this.fitRoiXMaxEl.value) || 100) / 100));

    const fd = new FormData();
    fd.append('file', this.lastRefMeshFile);
    fd.append('target_part_id', this.fitPartSelectEl.value || '__new__');
    fd.append('slice_axis', axis);
    fd.append('target_height_cm', String(targetH.toFixed(2)));
    fd.append('rot_y_deg', String(rotY));
    if (axis === 'Y') {
      fd.append('roi_y_min', String(roiLo));
      fd.append('roi_y_max', String(roiHi));
      fd.append('roi_x_min', String(roixLo));
      fd.append('roi_x_max', String(roixHi));
    } else if (axis === 'Z') {
      fd.append('roi_z_min', String(roiLo));
      fd.append('roi_z_max', String(roiHi));
      fd.append('roi_x_min', String(roixLo));
      fd.append('roi_x_max', String(roixHi));
    } else {
      fd.append('roi_x_min', String(roiLo));
      fd.append('roi_x_max', String(roiHi));
    }
    fd.append('closed_start', String(Boolean(this.fitClosedStartEl.checked)));
    fd.append('closed_end', String(Boolean(this.fitClosedEndEl.checked)));

    const prevText = this.fitRunBtn.textContent;
    this.fitRunBtn.disabled = true;
    this.fitRunBtn.textContent = '⏳ 切片拟合中...';
    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}/fit-mesh`, {
        method: 'POST',
        body: fd,
      });
      const payload = await resp.json();
      if (!resp.ok) {
        throw new Error(payload.detail || `HTTP ${resp.status}`);
      }
      const rep = payload.fit_report || {};
      const feats = (rep.detected_features || []).map((f) => `• ${escapeHtml(f)}`).join('<br/>');
      this.fitResultEl.innerHTML = `<strong>✅ 沿 ${escapeHtml(axis)} 轴切片拟合完成（贴合度 ${rep.fit_score_pct}% · 平均误差 ±${rep.mean_radius_error_mm}mm）</strong><br/>${feats}`;
      this.fitResultEl.classList.remove('y3d-hidden');

      if (payload.preview_3d) {
        this.update(payload.preview_3d);
      }
      if (window.StudioApp && typeof window.StudioApp.applyUpdatedSpec === 'function' && payload.spec) {
        await window.StudioApp.applyUpdatedSpec(payload.spec);
      }
      if (window.StudioApp && typeof window.StudioApp.showToast === 'function') {
        window.StudioApp.showToast(
          `3D 切片拟合完成：共 ${rep.compiled_rounds} 圈，贴合度 ${rep.fit_score_pct}%`,
          'success'
        );
      }
    } catch (err) {
      console.error('[StudioYarnPreview3D] Slice-fit failed:', err);
      this.fitResultEl.innerHTML = `<strong>⚠ 切片拟合失败：</strong>${escapeHtml(err.message || err)}`;
      this.fitResultEl.classList.remove('y3d-hidden');
      if (window.StudioApp && typeof window.StudioApp.showToast === 'function') {
        window.StudioApp.showToast('切片拟合失败：' + (err.message || err), 'error');
      }
    } finally {
      this.fitRunBtn.disabled = false;
      this.fitRunBtn.textContent = prevText;
    }
  }

  _populateRefImages(refImages) {
    const list = Array.isArray(refImages) ? refImages : [];
    if (!list.length) {
      this.refBarEl.classList.add('y3d-hidden');
      this.refUrl = '';
      this._syncRefOverlay();
      return;
    }
    this.refBarEl.classList.remove('y3d-hidden');
    const prev = this.refUrl;
    this.refSelectEl.innerHTML =
      '<option value="">关闭叠底</option>' +
      list
        .map(
          (item) =>
            `<option value="${escapeHtml(item.url)}">${escapeHtml(item.name || item.url)}</option>`
        )
        .join('');
    if (prev && list.some((i) => i.url === prev)) {
      this.refSelectEl.value = prev;
    } else {
      this.refUrl = '';
      this.refSelectEl.value = '';
    }
    this._syncRefOverlay();
  }

  update(previewData) {
    this.previewData = previewData;
    const isNewOrder = previewData.order_id !== this.lastOrderId;
    if (isNewOrder) {
      this.hiddenPartIds.clear();
      this.refUrl = '';
      this.lastOrderId = previewData.order_id;
      if (this.viewport) this.viewport.hasFramedOnce = false;
    }

    this._populateRefImages(previewData.reference_images);
    this._renderLegend();

    // Update anatomical proportion diagnostics badge
    const propNotes = previewData?.proportion_report?.summary_notes || [];
    if (propNotes.length > 0) {
      this.propBarEl.innerHTML = `<strong>📐 解剖比例体检：</strong>${propNotes.map((n) => `<span>${escapeHtml(n)}</span>`).join(' · ')}`;
      this.propBarEl.classList.remove('y3d-hidden');
    } else {
      this.propBarEl.classList.add('y3d-hidden');
    }

    // Pass 3D facial landmarks to the decoration layer
    if (this.viewport) {
      this.viewport.setFaceLandmarks(previewData.face_landmarks || null);
      this.viewport.setShowFaceDecor(this.showFaceDecor);
    }

    if (this.renderMode === 'canvas2d' || !this.webglAvailable) {
      this._switchMode('canvas2d');
      return;
    }

    this.project = convertStudioPreviewToXPBDProject(previewData, {
      showRemovable: this.showRemovable,
    });
    if (!this.project.parts || this.project.parts.length === 0) {
      if (this.viewport) {
        this.viewport.clearGroup(this.viewport.meshGroup);
        this.viewport.clearGroup(this.viewport.rulerGroup);
        this.viewport.clearGroup(this.viewport.anchorGroup);
        this.viewport.clearGroup(this.viewport.garmentOverlayGroup);
        this.viewport.clearGroup(this.viewport.decorGroup);
      }
      this.hudEl.textContent = '🧊 空画布 · 可点右上角「3D参考壳」导入 .glb/.obj 一键切片拟合针法';
      return;
    }
    for (const part of this.project.parts) {
      const srcId = part.sourcePartId || part.id;
      if (this.hiddenPartIds.has(srcId)) part.visible = false;
    }

    this.hudEl.textContent = `🧶 正在 XPBD 松弛求解 ${this.project.parts.length} 个立体毛线部件...`;
    const jobId = ++this.jobSeq;
    this.worker.postMessage({ jobId, project: this.project });
  }

  _handleWorkerResult(msg) {
    if (msg.jobId !== this.jobSeq) return;
    if (!msg.ok) {
      console.error('[StudioYarnPreview3D] Solve failed:', msg.error);
      this.hudEl.textContent = '⚠ 立体毛线求解失败，已切换极速简模';
      this._switchMode('canvas2d');
      return;
    }

    this.lastResult = msg;
    const maxR = Math.max(1, msg.maxRounds || 1);
    this.sliderEl.max = String(maxR);
    this.sliderEl.value = String(maxR);
    this.sliderLabelEl.textContent = '全部圈';
    this.viewport.setMaxVisibleRound(999);

    this.lastBounds = this.viewport.updateSimulation(msg, this.project.parts);
    const totalSt = (msg.totalStitches || 0).toLocaleString();
    const ms = Math.round(msg.elapsedMs || 0);
    this.hudEl.textContent = `🧶 立体毛线 · ${totalSt} 针 · XPBD ${ms}ms`;
  }

  exportCro3d() {
    if (!this.previewData) return;

    const project = this.project || convertStudioPreviewToXPBDProject(this.previewData, {
      showRemovable: this.showRemovable,
    });

    const cameraState =
      this.viewport && this.viewport.camera && this.viewport.controls
        ? {
            position: [
              this.viewport.camera.position.x,
              this.viewport.camera.position.y,
              this.viewport.camera.position.z,
            ],
            target: [
              this.viewport.controls.target.x,
              this.viewport.controls.target.y,
              this.viewport.controls.target.z,
            ],
          }
        : null;

    const effectiveRenderMode = this.renderMode === 'canvas2d' ? 'yarn3d' : this.renderMode;
    const dimensionsCm =
      this.lastBounds && this.lastBounds.size
        ? {
            height: Number(this.lastBounds.size.y.toFixed(1)),
            width: Number(this.lastBounds.size.x.toFixed(1)),
            depth: Number(this.lastBounds.size.z.toFixed(1)),
          }
        : null;

    const doc = serializeProjectToCro3d({
      project,
      viewportState: {
        renderMode: effectiveRenderMode,
        studioTheme: this.studioTheme,
        flipVertical: false,
        showRuler: this.showRuler,
        showAnchors: this.showAnchors,
        showPassRing: true,
        showFaceDecor: this.showFaceDecor,
        camera: cameraState,
      },
      stats: {
        totalStitches: (this.lastResult && this.lastResult.totalStitches) || 0,
        dimensionsCm,
      },
    });
    doc.meta.exportedBy = 'Crochet Pattern Studio (Crochet3D v1.0.0)';

    const check = parseAndValidateCro3d(JSON.stringify(doc));
    if (!check.ok) {
      if (window.StudioApp && typeof window.StudioApp.showToast === 'function') {
        window.StudioApp.showToast('导出 .cro3d 校验失败：' + check.error, 'error');
      }
      return;
    }

    const verSuffix = this.previewData.version ? `_v${this.previewData.version}` : '';
    const baseName = `${this.previewData.title || this.previewData.order_id || 'crochet_doll'}${verSuffix}`;
    const { filename } = downloadCro3dFile(doc, baseName);
    if (window.StudioApp && typeof window.StudioApp.showToast === 'function') {
      window.StudioApp.showToast(
        `已导出标准工程文件 ${filename}（含当前视角与 ${doc.parts.length} 个部件）`,
        'success'
      );
    }
  }
}

function mount(containerEl, previewData) {
  if (!containerEl) return;
  injectStyles();

  // Reuse existing WebGL controller on the same container to avoid leaking WebGL contexts
  let ctrl = containerEl._yarn3dController;
  if (!ctrl || !containerEl.querySelector('.y3d-root')) {
    if (ctrl && ctrl.viewport) ctrl.viewport.dispose();
    if (ctrl && ctrl.worker) ctrl.worker.terminate();
    ctrl = new VolumetricYarnController(containerEl);
    containerEl._yarn3dController = ctrl;
  }

  ctrl.update(previewData || { parts: [], anchors: [] });
}

window.StudioYarnPreview3D = { mount };
window.StudioPreview3D = { mount };
