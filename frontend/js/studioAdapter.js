/**
 * StudioToXPBDAdapter:
 * Translates Crochet Pattern Studio's `/api/orders/{id}/preview3d` payload (Crochet DSL v2)
 * into the exact `project` schema consumed by crochet-3d-preview's Web Worker (`simWorker.js`),
 * `Viewport3D.js` volumetric 3D yarn renderer, and standard `.cro3d` v1.0.0 export.
 *
 * Key capability: compiles `previewData.anchors` (PatternSpec.assembly[]) into real 3D spatial
 * `attachTo` (`top_to_bottom` / `ring_to_ring` / `ring_to_surface`) and layered `garmentConfig`
 * so multi-part dolls & removable garments assemble seamlessly with visible sewing anchors!
 */

const COLOR_NAME_HEX = {
  奶白色: '#f7f1e3',
  米白色: '#f5efe6',
  米白: '#f5efe6',
  白色: '#fafafa',
  纯白: '#ffffff',
  浅肤色: '#fde8d7',
  肉色: '#fbdcc4',
  燕麦卡其: '#d8c3a5',
  卡其色: '#cbb292',
  雾霾牛仔蓝: '#6d8ea0',
  牛仔蓝: '#5b7d95',
  雾霾蓝: '#7e9bae',
  浅蓝: '#a8c6dc',
  藏青: '#34495e',
  焦糖棕: '#a46b48',
  深棕: '#6b442a',
  浅棕: '#b98b68',
  棕色: '#8c5b3c',
  樱花粉: '#f2c6ce',
  豆沙粉: '#d89a9e',
  浅粉: '#f4ced6',
  粉色: '#eeb7c2',
  腮红粉: '#ea9fa8',
  珊瑚红: '#d96b52',
  暖姜黄: '#dda448',
  姜黄: '#d69c3a',
  姜黄色: '#d69c3a',
  鹅黄: '#f2dc8d',
  森林绿: '#4a6e52',
  鼠尾草绿: '#7f9c84',
  炭黑: '#383431',
  黑色: '#2e2b29',
  浅灰: '#c9c4bc',
};

function buildColorLookup(previewData) {
  const map = Object.assign({}, COLOR_NAME_HEX);
  for (const sw of previewData.color_palette || []) {
    if (sw && sw.name && sw.hex) map[sw.name] = sw.hex;
  }
  for (const p of previewData.parts || []) {
    if (p.primary_color && p.primary_hex) map[p.primary_color] = p.primary_hex;
  }
  return map;
}

function resolveHex(colorName, fallbackHex, colorMap) {
  if (!colorName) return fallbackHex || '#f5efe6';
  const trimmed = String(colorName).trim();
  if (/^#[0-9a-fA-F]{3,6}$/.test(trimmed)) return trimmed;
  if (colorMap[trimmed]) return colorMap[trimmed];
  for (const key of Object.keys(colorMap)) {
    if (trimmed.includes(key)) return colorMap[key];
  }
  return fallbackHex || '#f5efe6';
}

function mapOpCode(rawOp) {
  const op = String(rawOp || 'X').trim().toUpperCase();
  if (op === 'SKIP') return 'K';
  const allowed = new Set([
    'X', 'V', 'A', 'W', 'M',
    'T', 'TV', 'TA', 'TW', 'TM',
    'F', 'FV', 'FA', 'FW', 'FM',
    'E', 'EV', 'EW', 'SL', 'CH', 'K',
    'BO', 'PC', 'PUFF',
  ]);
  return allowed.has(op) ? op : 'X';
}

function getEffectiveRounds(part) {
  const rounds = Array.isArray(part.rounds) ? part.rounds : [];
  if (
    part.shape === 'hair_wig' &&
    rounds.length >= 4 &&
    rounds[rounds.length - 1].operations &&
    rounds[rounds.length - 1].operations.length === 1 &&
    String(rounds[rounds.length - 1].operations[0].op).toUpperCase() === 'SL'
  ) {
    return rounds.slice(0, -1);
  }
  return rounds;
}

function buildParserPattern(part, colorMap) {
  const effectiveRounds = getEffectiveRounds(part);
  if (effectiveRounds.length === 0) {
    return 'R1: MR 6X\nR2: 6V\nR3: 12X';
  }

  const lines = [];
  const primaryHex = resolveHex(part.primary_color, part.primary_hex, colorMap);
  let lastHex = primaryHex;

  for (let i = 0; i < effectiveRounds.length; i++) {
    const r = effectiveRounds[i];
    const rNum = i + 1;
    const rHex = resolveHex(r.color, primaryHex, colorMap);
    const colorPrefix = rHex.toLowerCase() !== lastHex.toLowerCase() ? `[${rHex}] ` : '';
    lastHex = rHex;

    const loopMode = String(r.loop_mode || 'BOTH').toUpperCase();
    const loopPrefix = loopMode === 'BLO' || loopMode === 'FLO' ? `${loopMode} ` : '';

    const ops = Array.isArray(r.operations) ? r.operations : [];
    const repeat = Math.max(1, Number(r.repeat_count) || 1);
    if (ops.some((op) => String(op.op).toUpperCase() === 'FOLD')) {
      lines.push(`R${rNum}: ${colorPrefix}FOLD ${r.stitches_out}X`);
      continue;
    }

    if (i === 0 && !part.open_back_rows && !r.stitches_in_consumed) {
      const startSt = Math.max(4, Number(r.stitches_out) || 6);
      const isChain =
        String(part.start_method || 'MR').toUpperCase() === 'CH' ||
        (ops.length === 1 && mapOpCode(ops[0].op) === 'CH') ||
        part.shape === 'raglan_top' ||
        part.shape === 'pleated_skirt' ||
        part.shape === 'joined_tubes' ||
        part.shape === 'shoe_boot' ||
        part.shape === 'garment_tube' ||
        part.shape === 'garment_flat' ||
        part.shape === 'strap';

      lines.push(isChain ? `R1: ${colorPrefix}${startSt}CH` : `R1: ${colorPrefix}MR ${startSt}X`);
      continue;
    }

    let body = '';
    if (ops.length > 0) {
      const segs = [];
      let hasInlineColor = false;
      let lastInlineHex = rHex;
      for (const item of ops) {
        const code = mapOpCode(item.op);
        const cnt = Math.max(1, Number(item.count) || 1);
        const itemLoop = String(item.loop_mode || 'BOTH').toUpperCase();
        const lp = itemLoop !== 'BOTH' && itemLoop !== loopMode ? `${itemLoop} ` : '';
        let cp = '';
        if (item.color) {
          const itemHex = resolveHex(item.color, rHex, colorMap);
          cp = `[${itemHex}] `;
          hasInlineColor = true;
          lastInlineHex = itemHex;
        }
        segs.push(cnt === 1 ? `${cp}${lp}${code}` : (code === 'K' ? `${cp}${lp}K${cnt}` : `${cp}${lp}${cnt}${code}`));
      }
      if (hasInlineColor) {
        // parser.js retains the last inline color across round boundaries; track it so the next round resets properly
        lastHex = lastInlineHex;
      }
      if (repeat > 1) {
        if (segs.length === 1 && !segs[0].includes(' ') && !hasInlineColor) {
          const singleOp = mapOpCode(ops[0].op);
          const totalCount = (Number(ops[0].count) || 1) * repeat;
          body = `${totalCount}${singleOp}`;
        } else {
          body = `(${segs.join(', ')})*${repeat}`;
        }
      } else {
        body = segs.join(', ');
      }
    } else {
      body = `${Math.max(4, Number(r.stitches_out) || 6)}X`;
    }

    lines.push(`R${rNum}: ${colorPrefix}${loopPrefix}${body}${(r.is_row || part.open_arc_span_rad != null) ? ' TURN' : ''}`);
  }

  return lines.join('\n');
}

// Semantic zone fractions on a round of N stitches (0..N-1)
const HORIZ_ZONE_FRAC = {
  right: 0.0,
  shoulder_right: 0.0,
  top_right: 0.14,
  ear_right: 0.14,
  top_center: 0.25,
  spine: 0.25,
  top_left: 0.36,
  ear_left: 0.36,
  left: 0.5,
  shoulder_left: 0.5,
  belly_left: 0.64,
  leg_left: 0.64,
  belly_center: 0.75,
  rump_bottom: 0.75,
  belly_right: 0.86,
  leg_right: 0.86,
  rump_center: 0.0,
  back_center: 0.0,
};

const VERT_ZONE_FRAC = {
  right: 0.0,
  shoulder_right: 0.0,
  top_right: 0.0,
  ear_right: 0.0,
  front_right: 0.12,
  front_center: 0.25,
  front_left: 0.38,
  left: 0.5,
  shoulder_left: 0.5,
  top_left: 0.5,
  ear_left: 0.5,
  back_left: 0.62,
  back_center: 0.75,
  rump_bottom: 0.75,
  rump_center: 0.75,
  back_right: 0.88,
  belly_left: 0.42,
  leg_left: 0.42,
  belly_right: 0.08,
  leg_right: 0.08,
  belly_center: 0.25,
  top_center: 0.25,
  spine: 0.75,
};

function resolveSemanticZoneToStitchRange(zoneName, targetPart, roundNum) {
  if (!zoneName) return null;
  const key = String(zoneName).trim().toLowerCase();
  const rot = Array.isArray(targetPart?.rotation_3d) ? targetPart.rotation_3d : [0, 0, 0];
  const isHoriz = Math.abs(Number(rot[0]) || 0) > 1.0;
  const table = isHoriz ? HORIZ_ZONE_FRAC : VERT_ZONE_FRAC;
  if (!(key in table)) return null;

  const n = getRoundStitchCount(targetPart, roundNum, 24);
  if (key === 'rump_center' || (isHoriz && key === 'back_center')) {
    return [0, Math.max(2, n - 1)];
  }
  const span = Math.max(2, Math.min(4, Math.round(n / 10)));
  const center = Math.round(table[key] * n) % n;
  const s0 = ((center - Math.floor(span / 2)) % n + n) % n;
  return [s0, s0 + span];
}

function parseAnchorRef(anchorStr) {
  const s = String(anchorStr || '');
  let roundRange = null;
  const rMatch = s.match(/R(\d+)(?:\s*(?:\.\.|-|~)\s*R?(\d+))?/i);
  if (rMatch) {
    const r0 = parseInt(rMatch[1], 10);
    const r1 = rMatch[2] ? parseInt(rMatch[2], 10) : r0;
    roundRange = [Math.min(r0, r1), Math.max(r0, r1)];
  }
  let stitchRange = null;
  let semanticZone = null;
  const stMatch = s.match(/st\s*\[?\s*(\d+)(?:\s*(?:\.\.|-|~)\s*(\d+))?\s*\]?/i);
  if (stMatch) {
    const s0 = parseInt(stMatch[1], 10);
    const s1 = stMatch[2] ? parseInt(stMatch[2], 10) : s0 + 2;
    stitchRange = [Math.min(s0, s1), Math.max(s0, s1)];
  } else {
    const zoneMatch = s.match(/\[([a-z_]+)\]/i);
    if (zoneMatch) {
      semanticZone = zoneMatch[1].toLowerCase();
    }
  }
  return { roundRange, stitchRange, semanticZone };
}

function isShoePart(part) {
  const id = String(part.part_id || '').toLowerCase();
  const name = String(part.name || '');
  return part.shape === 'shoe_boot' || name.includes('鞋') || name.includes('靴') || id.includes('shoe') || id.includes('boot');
}

function isHatPart(part) {
  const id = String(part.part_id || '').toLowerCase();
  const name = String(part.name || '');
  return name.includes('帽') || id.includes('hat') || id.includes('beanie') || id.includes('beret');
}

function isLowerGarment(part) {
  const id = String(part.part_id || '').toLowerCase();
  const name = String(part.name || '');
  return (
    part.shape === 'pleated_skirt' ||
    name.includes('裙') ||
    name.includes('裤') ||
    id.includes('skirt') ||
    id.includes('pants') ||
    id.includes('overalls')
  );
}

function mapRole(part) {
  if (isShoePart(part)) return 'accessory'; // Shoes attach via ring_to_ring to feet, not top-of-body garment mount
  if (part.removable || part.category === 'clothes') return 'garment';
  if (part.category === 'head' || part.category === 'body') return 'body';
  if (part.category === 'limb' || part.category === 'ear' || part.category === 'tail') return 'limb';
  return 'accessory';
}

const UNSTUFFED_NOTE_RE = /^(?:完全)?(?:不|无需|免)(?:塞棉|填棉|填充)|(?:无需塞棉|无需填棉|完全不塞棉)/;

function extractStuffingNote(part) {
  if (part && part.stuffing_note) return String(part.stuffing_note).trim();
  const notes = String(part?.notes || '');
  const m = notes.match(/塞棉：([^；]+)/);
  return m ? m[1].trim() : '';
}

function isUnstuffedNote(note) {
  const s = String(note || '').trim();
  if (!s) return false;
  if (UNSTUFFED_NOTE_RE.test(s)) return true;
  return s.includes('不塞棉') && !['填充', '填棉', '塞入', '饱满', '1/3', '垫少许'].some((tok) => s.includes(tok));
}

function mapStuffing(part) {
  if (
    part.removable ||
    part.category === 'clothes' ||
    isShoePart(part) ||
    part.shape === 'hair_wig' ||
    ['cup', 'open_bottom', 'tube', 'open_arc'].includes(part.mesh_shell_mode) ||
    isUnstuffedNote(extractStuffingNote(part))
  ) {
    return 0.0;
  }
  if (part.category === 'head') return 0.90;
  if (part.category === 'body') return 0.85;
  if (part.category === 'ear') return 0.22;
  if (part.category === 'limb') return 0.50;
  if (part.category === 'tail') return 0.72;
  return 0.35;
}

function getRoundStitchCount(part, roundNum, fallback = 24) {
  if (!part || !Array.isArray(part.rounds) || part.rounds.length === 0) return fallback;
  const idx = Math.max(0, Math.min(part.rounds.length - 1, (roundNum || 1) - 1));
  return Math.max(6, Number(part.rounds[idx].stitches_out) || fallback);
}

function inferSymmetricStitchRange(part, targetPart, roundNum) {
  const n = getRoundStitchCount(targetPart, roundNum, 24);
  const id = String(part.part_id || '').toLowerCase();
  const name = String(part.name || '');
  const span = Math.max(2, Math.min(4, Math.round(n / 8)));
  const isLeft = id.includes('left') || id.endsWith('_l') || name.includes('左');
  const isRight = id.includes('right') || id.endsWith('_r') || name.includes('右');
  const isBack = part.category === 'tail' || id.includes('tail') || name.includes('尾');

  if (isLeft) {
    const start = Math.round(n * 0.22);
    return [start, start + span];
  }
  if (isRight) {
    const start = Math.round(n * 0.72);
    return [start, start + span];
  }
  if (isBack) {
    const start = Math.round(n * 0.48);
    return [start, start + Math.max(1, span - 1)];
  }
  return [0, span];
}

/**
 * Compile DSL assembly step + part semantics into exact assembler.js `attachTo` or `garmentConfig`.
 */
function compilePartAssembly(part, anchor, partsById, rowsPerCm, sideSuffix = '') {
  const role = mapRole(part);
  const effRounds = getEffectiveRounds(part);
  const childLastRound = Math.max(1, effRounds.length);
  const bodyPart = partsById.get('body') || Array.from(partsById.values()).find((p) => p.category === 'body');
  const headPart = partsById.get('head') || Array.from(partsById.values()).find((p) => p.category === 'head');

  const rawTargetId = anchor?.target_part_id || (part.category === 'head' ? bodyPart?.part_id : null);
  const targetPart = rawTargetId ? partsById.get(rawTargetId) : null;
  const parsedTarget = parseAnchorRef(anchor?.target_anchor);
  const parsedSource = parseAnchorRef(anchor?.source_anchor);

  if (anchor && (anchor.anchor_mode === 'crochet_in' || anchor.method === 'crochet_in')) {
    const attachTo = {targetPart: rawTargetId, anchorMode: 'crochet_in', joinStyle: anchor.join_style || 'flat_double', attachEnd: anchor.attach_end || 'last'};
    const fields = {targetRound: anchor.target_round ?? parsedTarget.roundRange?.[0], stitchRange: anchor.stitch_range ?? parsedTarget.stitchRange,
      semanticZone: anchor.semantic_zone ?? parsedTarget.semanticZone, joinStitches: anchor.join_stitches,
      tiltDeg: anchor.tilt_deg, rollDeg: anchor.roll_deg, conformStrength: anchor.conform_strength,
      clearanceCm: anchor.clearance_cm, offsetCm: anchor.offset_cm};
    for (const [key, value] of Object.entries(fields)) if (value != null) attachTo[key] = value;
    return {attachTo};
  }
  if (part.open_back_rows && anchor?.anchor_mode === 'ring_to_surface') {
    // Fit-panel metadata only: no wearOnPart, which would override attachTo.
    return {garmentConfig: {passOverParts: headPart ? [headPart.part_id] : [], topDown:true,
      openingEnd:'first', openBack:true, maxStretchFactor:part.stretch_allowance ?? 1.18},
      attachTo: {targetPart: anchor.target_part_id, anchorMode:'ring_to_surface',
      roundRange: parsedTarget.roundRange, attachEnd:anchor.attach_end, alignWorldDown:true,
      rollDeg:anchor.roll_deg, conformStrength:anchor.conform_strength, offsetCm:anchor.offset_cm ?? undefined}};
  }

  // 1. Shoes (single or paired _L / _R): attach via ring_to_ring directly under feet!
  if (isShoePart(part)) {
    const leftLeg = partsById.get('left_leg');
    const rightLeg = partsById.get('right_leg');
    const isLeftShoe = sideSuffix === '_L' || part.part_id.includes('left') || part.name.includes('左');
    const isRightShoe = sideSuffix === '_R' || part.part_id.includes('right') || part.name.includes('右');

    if (isLeftShoe && leftLeg) {
      const attachTo = {
        targetPart: leftLeg.part_id,
        anchorMode: 'ring_to_ring',
        targetRound: 1,
        attachRound: 1,
        flipChild: false,
      };
      if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
      if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
      return { attachTo };
    }
    if (isRightShoe && rightLeg) {
      const attachTo = {
        targetPart: rightLeg.part_id,
        anchorMode: 'ring_to_ring',
        targetRound: 1,
        attachRound: 1,
        flipChild: false,
      };
      if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
      if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
      return { attachTo };
    }
    if (bodyPart && bodyPart.crotch_join) {
      const attachTo = {
        targetPart: bodyPart.part_id,
        anchorMode: 'ring_to_ring',
        targetRound: 1,
        attachRound: childLastRound,
        flipChild: true,
        legSlot: isLeftShoe ? 'left' : 'right',
      };
      if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
      if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
      return { attachTo };
    }
    return {};
  }

  // 2. Removable Garments & Hats -> layered garmentConfig
  if (role === 'garment') {
    const isHat = isHatPart(part);
    const mountTarget = isHat ? (headPart || targetPart) : (bodyPart || targetPart);
    if (!mountTarget) return {};

    const garmentConfig = {
      wearOnPart: mountTarget.part_id,
      topDown: true,
      passOverParts: isHat ? [mountTarget.part_id] : [headPart?.part_id || mountTarget.part_id],
      openingEnd: isHat ? 'last' : 'first',
      maxStretchFactor: Number(part.stretch_allowance ?? 1.2),
      openBack: Boolean(part.open_back),
    };
    if (anchor?.wear_offset_y != null) {
      garmentConfig.wearOffsetY = anchor.wear_offset_y;
    }
    return { garmentConfig };
  }

  // 3. Hair Wig -> crown cap snapped onto head via ring_to_ring (flipped so crown domes over top of head!)
  if (part.shape === 'hair_wig' && headPart) {
    const headRounds = Math.max(1, getEffectiveRounds(headPart).length);
    const targetR = parsedTarget.roundRange && parsedTarget.roundRange[0] > 1
      ? parsedTarget.roundRange[0]
      : Math.max(2, Math.round(headRounds * 0.56));
    const attachTo = {
      targetPart: headPart.part_id,
      anchorMode: anchor?.anchor_mode || 'ring_to_ring',
      targetRound: targetR,
      attachRound: childLastRound,
      flipChild: anchor?.flip_child !== undefined && anchor?.flip_child !== null ? Boolean(anchor.flip_child) : true,
    };
    if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
    if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
    return { attachTo };
  }

  // A ring-start cap mates to the parent at its open rim, with the pole facing out.
  if (targetPart) {
    const targetLast = Math.max(1, getEffectiveRounds(targetPart).length);
    const targetRound = anchor?.target_round ?? parsedTarget.roundRange?.[0] ?? targetLast;
    const attachRound = parsedSource.roundRange?.[1] ?? (anchor?.attach_end === 'first' ? 1 : childLastRound);
    const hasOpenMatingRim = childLastRound > 1 && !effRounds[0]?.is_row && !effRounds.at(-1)?.is_row &&
      effRounds[0]?.stitches_in_consumed === 0 && effRounds[0]?.stitches_out > 0 &&
      part.shape !== 'shoe_boot' && effRounds.at(-1)?.stitches_out > effRounds[0].stitches_out &&
      part.closed_start !== false && part.closed_end === false && !part.open_vessel && part.mesh_shell_mode !== 'cup' &&
      !part.removable && !part.ovalBase && !part.branchJoin && part.open_arc_span_rad == null &&
      String(part.start_method || 'MR').toUpperCase() === 'MR';
    const mateOpenRim = hasOpenMatingRim && attachRound === childLastRound && targetRound === targetLast;
    const crotchRing = part.category === 'limb' && targetRound === 1 && (targetPart.crotch_join || targetPart.branchJoin);
    if (!crotchRing && (anchor?.anchor_mode === 'ring_to_ring' || (!anchor?.anchor_mode && mateOpenRim))) {
      const attachTo = {
        targetPart: targetPart.part_id,
        anchorMode: 'ring_to_ring',
        targetRound: Math.max(1, Math.min(targetLast, targetRound)),
        attachRound: Math.max(1, Math.min(childLastRound, attachRound)),
        flipChild: typeof anchor?.flip_child === 'boolean' ? anchor.flip_child : mateOpenRim,
      };
      if (anchor?.leg_slot) attachTo.legSlot = anchor.leg_slot;
      if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
      if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
      return { attachTo };
    }
  }

  // Head with a bottom-up or explicitly authored seam.
  if (part.category === 'head' && bodyPart) {
    const attachTo = {
      targetPart: bodyPart.part_id,
      anchorMode: anchor?.anchor_mode || 'top_to_bottom',
    };
    if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
    return { attachTo };
  }

  // 5. Legs -> Body (crotchJoin legSlot ring_to_ring OR lower-body ring_to_surface)
  const idLower = String(part.part_id || '').toLowerCase();
  const isLeg = part.category === 'limb' && (idLower.includes('leg') || String(part.name || '').includes('腿'));
  if (isLeg && (targetPart || bodyPart)) {
    const parent = targetPart || bodyPart;
    const legSlot = anchor?.leg_slot || (idLower.includes('left') || part.name.includes('左') ? 'left' : 'right');
    if (parent.crotch_join || anchor?.anchor_mode === 'ring_to_ring') {
      const attachR = parsedSource.roundRange ? parsedSource.roundRange[1] : childLastRound;
      const defaultFlip = attachR <= Math.max(1, Math.floor(childLastRound / 2));
      const attachTo = {
        targetPart: parent.part_id,
        anchorMode: 'ring_to_ring',
        targetRound: parsedTarget.roundRange ? parsedTarget.roundRange[0] : 1,
        attachRound: attachR,
        flipChild: anchor?.flip_child !== undefined && anchor?.flip_child !== null ? Boolean(anchor.flip_child) : defaultFlip,
        legSlot,
      };
      if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
      if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
      return { attachTo };
    }
    const pRounds = Math.max(1, getEffectiveRounds(parent).length);
    const rr = parsedTarget.roundRange || [2, Math.min(4, pRounds)];
    const clampedRR = [
      Math.max(1, Math.min(pRounds, rr[0])),
      Math.max(1, Math.min(pRounds, rr[1])),
    ];
    const sr =
      parsedTarget.stitchRange ||
      resolveSemanticZoneToStitchRange(parsedTarget.semanticZone, parent, clampedRR[0]) ||
      inferSymmetricStitchRange(part, parent, clampedRR[0]);
    const attachTo = {
      targetPart: parent.part_id,
      anchorMode: 'ring_to_surface',
      roundRange: clampedRR,
      stitchRange: sr,
      attachEnd: 'last',
    };
    if (parsedTarget.semanticZone) attachTo.semanticZone = parsedTarget.semanticZone;
    if (anchor?.tilt_deg != null) attachTo.tiltDeg = anchor.tilt_deg;
    if (anchor?.roll_deg != null) attachTo.rollDeg = anchor.roll_deg;
    if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
    if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
    return { attachTo };
  }

  // 6. Arms / Ears / Tail / Other attached parts -> ring_to_surface on parent with explicit or symmetric anchors!
  if (targetPart) {
    if (anchor?.anchor_mode === 'top_to_bottom') {
      const attachTo = {
        targetPart: targetPart.part_id,
        anchorMode: 'top_to_bottom',
      };
      if (anchor.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
      return { attachTo };
    }

    const pRounds = Math.max(1, getEffectiveRounds(targetPart).length);
    let defaultRR = [Math.max(1, pRounds - 3), Math.max(1, pRounds - 2)];
    if (part.category === 'ear') {
      defaultRR = [Math.max(2, Math.round(pRounds * 0.68)), Math.max(3, Math.round(pRounds * 0.78))];
    } else if (part.category === 'tail') {
      defaultRR = [3, Math.min(5, pRounds)];
    }

    const rr = parsedTarget.roundRange || defaultRR;
    const clampedRR = [
      Math.max(1, Math.min(pRounds, rr[0])),
      Math.max(1, Math.min(pRounds, rr[1])),
    ];
    const sr =
      parsedTarget.stitchRange ||
      resolveSemanticZoneToStitchRange(parsedTarget.semanticZone, targetPart, clampedRR[0]) ||
      inferSymmetricStitchRange(part, targetPart, clampedRR[0]);
    const attachEnd =
      parsedSource.roundRange && parsedSource.roundRange[0] === 1 && parsedSource.roundRange[1] === 1
        ? 'first'
        : 'last';

    const attachTo = {
      targetPart: targetPart.part_id,
      anchorMode: 'ring_to_surface',
      roundRange: clampedRR,
      stitchRange: sr,
      attachEnd,
    };
    if (parsedTarget.semanticZone) attachTo.semanticZone = parsedTarget.semanticZone;
    if (anchor?.tilt_deg != null) attachTo.tiltDeg = anchor.tilt_deg;
    if (anchor?.roll_deg != null) attachTo.rollDeg = anchor.roll_deg;
    if (anchor?.offset_cm != null) attachTo.offsetCm = anchor.offset_cm;
    if (anchor?.conform_strength != null) attachTo.conformStrength = anchor.conform_strength;
    return { attachTo };
  }

  return {};
}

/**
 * Convert Studio preview3d JSON payload into a crochet-3d-preview XPBD simulation project.
 */
export function convertStudioPreviewToXPBDProject(previewData, options = {}) {
  const showRemovable = options.showRemovable !== false;
  const colorMap = buildColorLookup(previewData);

  const g = previewData.gauge || {};
  const cal = Number(g.calibration_factor ?? previewData.calibration_factor ?? 1.0) || 1.0;
  const stitchesPerCm = Math.max(0.5, Math.min(10.0, (Number(g.stitches_per_cm) || 2.4) * cal));
  const rowsPerCm = Math.max(0.5, Math.min(10.0, (Number(g.rows_per_cm) || 2.6) * cal));

  const rawParts = previewData.parts || [];
  const partsById = new Map(rawParts.map((p) => [p.part_id, p]));
  const anchorBySourceId = new Map();
  for (const a of previewData.anchors || []) {
    if (a && a.source_part_id && !anchorBySourceId.has(a.source_part_id)) {
      anchorBySourceId.set(a.source_part_id, a);
    }
  }

  const xpbdParts = [];

  for (const part of rawParts) {
    const primaryHex = resolveHex(part.primary_color, part.primary_hex, colorMap);
    const patternText = buildParserPattern(part, colorMap);
    const role = mapRole(part);
    const stuffing = mapStuffing(part);
    const mode = part.joined_rounds ? 'joined' : 'spiral';
    const anchor = anchorBySourceId.get(part.part_id) || null;

    const pos = Array.isArray(part.position_3d) && part.position_3d.length === 3
      ? part.position_3d.map((n) => Number(n) || 0)
      : [0, 0, 0];
    const rot = Array.isArray(part.rotation_3d) && part.rotation_3d.length === 3
      ? part.rotation_3d.map((n) => Number(n) || 0)
      : [0, 0, 0];

    const isVisible = part.removable ? showRemovable : true;
    const qty = Math.max(1, Number(part.quantity) || 1);

    const buildEntry = (id, name, sideSuffix, fallbackOffset) => {
      const compiled = compilePartAssembly(part, anchor, partsById, rowsPerCm, sideSuffix);
      const entry = {
        id,
        sourcePartId: part.part_id,
        name,
        role,
        removable: Boolean(part.removable),
        color: primaryHex,
        stuffing,
        mode,
        visible: isVisible,
        pattern: patternText,
      };
      if (part.open_back_rows) { entry.openBackRows = part.open_back_rows; entry.foundationChains = part.foundation_chains; }
      if (part.flattenTop != null || part.flatten_top != null) entry.flattenTop = part.flattenTop ?? part.flatten_top;
      if (part.ovalBase) entry.ovalBase = {...part.ovalBase};
      if (part.branchJoin) entry.branchJoin = {...part.branchJoin, branches: [...part.branchJoin.branches]};
      if (['cup','open_bottom','tube','open_arc'].includes(part.mesh_shell_mode)) {
        entry.stuffing = 0.0;
        entry.role = part.closed_end ? 'body' : part.closed_start ? 'accessory' : 'garment';
      }
      if (part.open_arc_span_rad != null) {
        entry.openArcStartRound = 0;
        entry.openArcSpanRad = part.open_arc_span_rad;
      }
      if (part.crotch_join && typeof part.crotch_join === 'object') {
        entry.crotchJoin = {
          legStitches: Number(part.crotch_join.legStitches) || 12,
          bridgeStitches: Number(part.crotch_join.bridgeStitches) || 3,
        };
      }
      if (part.shape === 'hair_wig') {
        entry.wrapOverParent = true;
        entry.sphericalWrap = true;
      }
      // Detect hybrid cap-to-horseshoe open-arc shells (round cap followed by is_row open rows, e.g. hedgehog quill shell / hood)
      const effR = getEffectiveRounds(part);
      const firstOpenRowIdx = effR.findIndex((rnd, idx) => idx > 1 && Boolean(rnd.is_row) && !(rnd.operations || []).some((op) => String(op.op).toUpperCase() === 'FOLD'));
      if (firstOpenRowIdx > 1 && !effR[0].is_row) {
        const capSt = Math.max(1, Number(effR[firstOpenRowIdx - 1].stitches_out) || 1);
        const rowSt = Math.max(1, Number(effR[firstOpenRowIdx].stitches_out) || 1);
        const rad = Math.min(6.2830, (rowSt / capSt) * Math.PI * 2);
        entry.openArcStartRound = firstOpenRowIdx;
        entry.openArcSpanRad = Number(rad.toFixed(4));
        entry.wrapOverParent = true;
      }
      if (compiled.garmentConfig) entry.garmentConfig = compiled.garmentConfig;
      if (compiled.attachTo) {
        entry.attachTo = compiled.attachTo;
      } else if (compiled.garmentConfig) {
        entry.garmentConfig = compiled.garmentConfig;
      } else {
        if (Math.abs(rot[0]) > 1e-4 || Math.abs(rot[1]) > 1e-4 || Math.abs(rot[2]) > 1e-4) {
          entry.baseRotation = [rot[0], rot[1], rot[2]];
        }
        if (part.category !== 'body') {
          entry.alignBottomToY = true;
          entry.baseOffset = fallbackOffset;
        }
      }
      if (part.notes) {
        entry.notes = String(part.notes);
      }
      return entry;
    };

    if (qty === 2 && Math.abs(pos[0]) < 0.25) {
      const spreadX = Math.max(1.1, (Number(part.max_diameter_cm) || 2.2) * 0.58);
      for (const side of [-1, 1]) {
        const suffix = side < 0 ? '_L' : '_R';
        xpbdParts.push(
          buildEntry(
            `${part.part_id}${suffix}`,
            `${part.name}${side < 0 ? '(左)' : '(右)'}`,
            suffix,
            [pos[0] + side * spreadX, pos[1], pos[2]]
          )
        );
      }
    } else {
      xpbdParts.push(buildEntry(part.part_id, part.name, '', pos));
    }
  }

  const versionTag = previewData.version ? `v${previewData.version}` : 'v1';
  const yarnBrand = previewData.yarn_name || '';
  const initialPalette = (previewData.color_palette || []).map((sw, idx) => ({
    key: `yarn_${idx + 1}`,
    name: sw.name || `色号 ${idx + 1}`,
    hex: String(sw.hex || '#F5EFE6').toUpperCase(),
    brand: yarnBrand,
    code: sw.yarn_code || '',
  }));

  const bodyOrFirst = rawParts.find((p) => p.category === 'body') || rawParts[0] || null;
  const stretchFactor =
    bodyOrFirst && Number.isFinite(Number(bodyOrFirst.stretch_allowance))
      ? Number(Number(bodyOrFirst.stretch_allowance).toFixed(3))
      : 1.2;

  return {
    id: previewData.order_id || 'studio_order',
    name: previewData.title || '定制图解 3D 预览',
    ...(previewData.face_landmarks ? { faceLandmarks: previewData.face_landmarks } : {}),
    meta: {
      id: previewData.order_id || 'studio_order',
      name: previewData.title || '定制图解 3D 预览',
      author: 'Crochet Pattern Studio',
      description: previewData.description || '',
      tags: ['crochet3d', versionTag, previewData.stage || 'draft'].filter(Boolean),
      createdAt: previewData.created_at || new Date().toISOString(),
      updatedAt: previewData.updated_at || new Date().toISOString(),
    },
    yarnPalette: initialPalette,
    gauge: {
      stitchesPerCm: Number(stitchesPerCm.toFixed(3)),
      rowsPerCm: Number(rowsPerCm.toFixed(3)),
      stretchFactor,
    },
    simSettings: {
      spiralMode: true,
      spiralShift: 0.5,
      globalInflation: 1.0,
      bendingStiffness: 0.38,
      iterations: 160,
    },
    parts: xpbdParts,
  };
}
