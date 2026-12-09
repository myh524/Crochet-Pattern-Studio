import { Viewport3D } from '/crochet3d-sdk/viewport/Viewport3D.js';
import { parseAndValidateCro3d } from '/crochet3d-sdk/engine/projectFile.js';
import * as THREE from 'three';
import { countFoundationYarn } from './mesh-visual-audit.js?v=1';

const $ = (id) => document.getElementById(id);
const escape = (v) => String(v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const names = {topology:'连通与水密',scale:'最小截面尺度',slope:'收放与悬挑',curvature:'锐棱与折角',flatness:'截面扁平度',bend:'中轴偏移'};
const reference = new Viewport3D($('reference'));
const fitted = new Viewport3D($('fitted'));
for (const view of [reference, fitted]) {
  view.setStudioTheme('light');
  view.setOverlayOptions({showRuler:true,showAnchors:false,showPassRing:false});
}
fitted.setRenderMode('yarn3d');
let job = 0, worker = null, project = null, syncing = false, previewHeight = 10;
let boundaryOverlay=null,bottomActive=false;
function floorVisible(visible) {
  bottomActive=!visible;
  for(const view of [reference,fitted]) {view.gridGroup.visible=visible;view.shadowPlane.visible=visible;view.rulerGroup.visible=visible;}
}
function measure(result, bounds) {
  const mesh = result.partResults[0].mesh, p = mesh.positions;
  const lo = [Infinity,Infinity,Infinity], hi = [-Infinity,-Infinity,-Infinity];
  for(let i=0;i<p.length;i+=3) for(let k=0;k<3;k++){lo[k]=Math.min(lo[k],p[i+k]);hi[k]=Math.max(hi[k],p[i+k]);}
  const rings = (mesh.logicalRoundVertexIds || []).map(ids => {
    const low=[Infinity,Infinity,Infinity], high=[-Infinity,-Infinity,-Infinity];
    for(const id of ids) for(let k=0;k<3;k++){low[k]=Math.min(low[k],p[id*3+k]);high[k]=Math.max(high[k],p[id*3+k]);}
    return {center:low.map((v,k)=>(v+high[k])/2),width:high[0]-low[0],depth:high[2]-low[2]};
  });
  const middle=rings.filter(r=>r.center[1]>lo[1]+(hi[1]-lo[1])*.25 && r.center[1]<lo[1]+(hi[1]-lo[1])*.75);
  const ratios=middle.map(r=>Math.max(r.width,r.depth)/Math.max(.001,Math.min(r.width,r.depth))).sort((a,b)=>a-b);
  const edges=new Map();
  for(let i=0;i<mesh.triangles.length;i+=3) {
    const t=Array.from(mesh.triangles.slice(i,i+3));
    for(let k=0;k<3;k++){const a=Math.min(t[k],t[(k+1)%3]),b=Math.max(t[k],t[(k+1)%3]),key=a+'_'+b;const e=edges.get(key)||{a,b,count:0};e.count++;edges.set(key,e);}
  }
  const boundary=Array.from(edges.values()).filter(e=>e.count===1);
  const first=new Set(mesh.logicalRoundVertexIds[0]),last=new Set(mesh.logicalRoundVertexIds.at(-1));
  const bottomRim=boundary.filter(e=>first.has(e.a)&&first.has(e.b)).length;
  const topRim=boundary.filter(e=>last.has(e.a)&&last.has(e.b)).length;
  const ids=mesh.logicalRoundVertexIds[0];
  const capTriangles=Array.from({length:mesh.triangles.length/3},(_,i)=>i*3).filter(i=>first.has(mesh.triangles[i])&&first.has(mesh.triangles[i+1])&&first.has(mesh.triangles[i+2])).length;
  const interiorYarn=countFoundationYarn(mesh);
  const gaps=mesh.logicalRoundVertexIds.map(r=>Math.hypot(p[r[0]*3]-p[r.at(-1)*3],p[r[0]*3+2]-p[r.at(-1)*3+2]));
  if(boundaryOverlay){fitted.scene.remove(boundaryOverlay);boundaryOverlay.geometry.dispose();boundaryOverlay.material.dispose();}
  const linePositions=[];
  for(const e of boundary) for(const id of [e.a,e.b]) for(let k=0;k<3;k++) linePositions.push(p[id*3+k]+mesh.normals[id*3+k]*mesh.gaugeW*.45);
  const geometry=new THREE.BufferGeometry();geometry.setAttribute('position',new THREE.Float32BufferAttribute(linePositions,3));
  boundaryOverlay=new THREE.LineSegments(geometry,new THREE.LineBasicMaterial({color:0xdd3b64,depthTest:true,depthWrite:false,transparent:true,opacity:.85}));
  boundaryOverlay.visible=$('edges').checked;fitted.scene.add(boundaryOverlay);
  return {height_cm:hi[1]-lo[1],display_height_cm:bounds.size.y,mid_aspect_ratio:ratios[Math.floor(ratios.length/2)],
    foundation_cap_triangles:capTriangles,foundation_interior_yarn_edges:interiorYarn,seam_min_gap_cm:Math.min(...gaps),
    boundary_edges:boundary.length,bottom_rim_edges:bottomRim,top_rim_edges:topRim,side_boundary_edges:boundary.length-bottomRim-topRim,
    center_drift_x_cm:Math.max(...rings.map(r=>r.center[0]))-Math.min(...rings.map(r=>r.center[0])),
    center_drift_z_cm:Math.max(...rings.map(r=>r.center[2]))-Math.min(...rings.map(r=>r.center[2])),rings};
}
for (const [source, target] of [[reference,fitted],[fitted,reference]]) {
  source.controls.addEventListener('change', () => {
    if (!$('sync').checked || syncing) return;
    syncing = true;
    target.setCameraPose(source.getCameraPose());
    syncing = false;
  });
}
function reset() {
  floorVisible(true);
  const centerY = previewHeight/2, distance = Math.max(20,previewHeight*2);
  const pose = {position:[distance*.6,centerY+distance*.3,distance*.85],target:[0,centerY,0]};
  reference.setCameraPose(pose);
  fitted.setCameraPose(pose);
}
function backView() {
  const centerY=previewHeight/2,distance=Math.max(20,previewHeight*2);
  floorVisible(true);
  const pose={position:[distance*.5,centerY+distance*.65,-distance*.85],target:[0,centerY,0]};
  fitted.setCameraPose(pose);
  if($('sync').checked) reference.setCameraPose(pose);
}
function fail(error) {
  $('status').textContent = '加载失败：' + error.message;
  $('status').dataset.state = 'error';
}
function showReport(data) {
  const fit = data.fit.fit_report, summary = data.summary;
  $('metrics').innerHTML = [
    ['平均 / 最大半径误差',`${fit.mean_radius_error_mm} / ${fit.max_radius_error_mm}`, 'mm · 切片指标'],
    ['起针方式',summary.start_method==='CH' ? `CH ${summary.oval_chain || summary.rounds[0].stitches}` : 'MR 6X', summary.open_arc_span_rad ? `后开襟 ${(summary.open_arc_span_rad*180/Math.PI).toFixed(0)}° · 往返行` : `${summary.closed_start?'底闭':'底开'} · ${summary.closed_end?'顶闭':'顶开'}${summary.oval_chain?' · 原生椭圆底':''}`],
    ['BLO 折角圈',summary.blo_rounds.length ? summary.blo_rounds.map(r=>'R'+r).join(' · ') : '无', `${summary.rounds.length} 圈 · ${fit.asymmetric_rounds} 圈定向塑形`],
    ['针法守恒检查',`${data.fit.lint_errors} Error`,`${data.fit.lint_warnings} Warning · 不等于物理通过`],
  ].map(([title,value,unit])=>`<div class="metric"><small>${escape(title)}</small><strong>${escape(value)}</strong><br><em>${escape(unit)}</em></div>`).join('');
  $('grade').textContent = `${data.preflight.status} · ${data.preflight.score}/100`;
  $('checks').innerHTML = data.preflight.checks.map(c=>`<div class="check"><span class="badge ${c.status}">${c.status}</span><b>${names[c.name]}</b><p>${escape(c.suggestion || '在当前几何筛查阈值内')}</p></div>`).join('');
  $('round-count').textContent = `${summary.rounds.length} ${summary.open_arc_span_rad?'行':'圈'}`;
  $('pattern').innerHTML = summary.rounds.map(r=>`<div><b>${r.is_row?'Row':'R'}${r.round}</b>　${escape(r.instruction)}</div>`).join('');
}
async function load(name) {
  const current = ++job;
  if(boundaryOverlay) boundaryOverlay.visible=false;
  if (worker) worker.terminate();
  $('status').textContent = '正在切片与求解…';
  $('status').dataset.state = 'loading';
  const url = new URL(location.href); url.searchParams.set('model',name); history.replaceState(null,'',url);
  const item = catalog.find(item=>item.filename===name);
  $('description').textContent = item?.description || '';
  try {
    const [fitResponse, modelResponse] = await Promise.all([
      fetch(`/api/mesh/examples/${encodeURIComponent(name)}/fit`),
      fetch(`/api/mesh/examples/${encodeURIComponent(name)}/model`),
    ]);
    if (!fitResponse.ok || !modelResponse.ok) throw new Error('样例加载失败');
    const [data, buffer] = await Promise.all([fitResponse.json(),modelResponse.arrayBuffer()]);
    if (current!==job) return;
    showReport(data);
    reference.loadReferenceModelBuffer(buffer,name,10);
    reference.setReferenceModelOptions({opacity:.6,visible:true});
    fitted.clearGroup(fitted.meshGroup);
    fitted.loadReferenceModelBuffer(buffer,name,10);
    fitted.setReferenceModelOptions({opacity:.25,visible:$('overlay').checked});
    const parsed = parseAndValidateCro3d(JSON.stringify(data.project));
    if (!parsed.ok) throw new Error(parsed.error);
    project = parsed.project;
    worker = new Worker('/crochet3d-sdk/engine/simWorker.js',{type:'module'});
    worker.onerror = () => fail(new Error('3D 物理求解 Worker 加载失败'));
    worker.onmessage = ({data: result}) => {
      if(current!==job) return;
      if(!result.ok) return fail(new Error(result.error));
      const bounds = fitted.updateSimulation(result,project.parts);
      try {
        window.meshReviewMetrics = {filename:name,...measure(result,bounds),fit:data.fit.fit_report,preflight:data.preflight.status,lint_errors:data.fit.lint_errors,ovalBase:project.parts[0].ovalBase,opening:data.summary,project_part:project.parts[0]};
      } catch(error) {fail(error);return;}
      const audit=window.meshReviewMetrics;
      $('visual-audit').textContent = data.preflight.status==='FAIL' ? '不可交付：右侧仅为轮廓诊断试算，不表示破洞已修复、薄片或悬挑已可钩。' : project.parts[0].ovalBase && audit.foundation_cap_triangles>0 && audit.foundation_interior_yarn_edges===0 ? `视觉缺陷已确认：实体底有 ${audit.foundation_cap_triangles} 个封面三角形，但 SDK 未输出首圈内部毛线跨接（0 条）。毛线模式中央可能呈平滑暗洞；不能据实体封面宣称毛线已封严。请对照底视/实体模式。` : data.summary.open_arc_span_rad ? `开放边轨的最小实际间距 ${audit.seam_min_gap_cm.toFixed(2)} cm。默认从后上方斜视，粉色线只标记真实自由边；可用俯视核查 C 形缺口。` : '请对照毛线/实体、顶视/底视检查实际表面。边界线仅为诊断叠加，不是新增针法。';
      previewHeight = Math.max(10,bounds?.size?.y || 10);
      reset();
      if(data.summary.open_arc_span_rad) backView();
      $('status').textContent = `预览就绪 · 实际高 ${window.meshReviewMetrics.height_cm.toFixed(2)} cm · 横截比 ${window.meshReviewMetrics.mid_aspect_ratio?.toFixed(2)} · ${result.totalStitches} 针`;
      $('status').dataset.state = 'ready';
    };
    reset();
    worker.postMessage({jobId:current,project});
  } catch(error) { if(current===job) fail(error); }
}
$('mode').onchange = () => {fitted.setRenderMode($('mode').value);floorVisible(!bottomActive);};
$('overlay').onchange = () => fitted.setReferenceModelOptions({visible:$('overlay').checked});
$('reset').onclick = reset;
$('back').onclick = backView;
$('edges').onchange=()=>{if(boundaryOverlay)boundaryOverlay.visible=$('edges').checked;};
$('bottom').onclick=()=>{floorVisible(false);const cy=previewHeight/2,d=Math.max(20,previewHeight*2),pose={position:[0,cy-d,.01],target:[0,cy,0]};fitted.setCameraPose(pose);if($('sync').checked)reference.setCameraPose(pose);};
$('front').onclick=()=>{floorVisible(true);fitted.setCameraPreset('front');if($('sync').checked)reference.setCameraPose(fitted.getCameraPose());};
for(const [id,preset] of [['side','side'],['top','top']]) $(id).onclick = () => {
  floorVisible(true);
  fitted.setCameraPreset(preset); if($('sync').checked) reference.setCameraPose(fitted.getCameraPose());
};
let catalog = [];
try {
  const response = await fetch('/api/mesh/examples');
  if (!response.ok) throw new Error('无法读取内置样例');
  catalog = (await response.json()).examples;
  $('example').innerHTML = catalog.map(item=>`<option value="${escape(item.filename)}">${escape(item.title)}</option>`).join('');
  const requested = new URL(location.href).searchParams.get('model');
  $('example').value = catalog.some(item=>item.filename===requested) ? requested : catalog[0].filename;
  $('example').onchange = () => load($('example').value);
  await load($('example').value);
} catch(error) { fail(error); }
window.addEventListener('pagehide',()=>{worker?.terminate();reference.dispose();fitted.dispose();});
