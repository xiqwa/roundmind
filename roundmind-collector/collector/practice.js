/*!
 * RoundMind · 本地只读训练助手 practice.js
 * ---------------------------------------------------------------
 * 目标：在浏览器里，只从用户自己框选的一小块矩形里读“回合计时”，
 *       给出阶段性的自我训练提醒（开局 / 中盘 / 后期 / 残局）。
 *
 * 硬边界（代码层面也遵守）：
 *   - 只有用户点击后才会请求 getDisplayMedia；或由用户手动选择本地视频文件。
 *   - 只有被框选的矩形区域会被绘制/采样；选区外的像素不读。
 *   - 不联网、不调用任何外部 API、不上传、不写盘（不产生任何截图文件）。
 *   - 不接触游戏进程/内存/网络流量，不注入输入，不做敌人/位置/武器判断。
 *
 * 支持的 HUD 样式（见 HUD_STYLE_NOTE，页面里原样展示）：
 *   深色背景 + 亮色（白/近白）数字的「MM:SS」倒计时，形如 CS2 回合剩余时间 HUD；
 *   数字等高、笔画清晰，选区高度建议 >= 16px；兼容浅底深字的反色情况。
 *   不保证支持七段数码管、艺术字、强模糊或极端缩放。
 *
 * 结构：
 *   1) 工具与采样
 *   2) 二值化 / 字形切分（带 MM:SS 版式提示）
 *   3) 0-9 模板匹配 + 置信度
 *   4) 阶段状态机（去抖、连续性、去重、未知保护）
 *   5) PracticeSession：绑定来源、选区、采样循环、停止与释放
 *   6) 页面接线（只在真实页面上执行）
 */
(function (global) {
  'use strict';

  const VERSION = 'practice-1.0.0';

  // 字形归一化网格（宽 x 高）。太大会变慢，太小会混淆 6/8、3/5。
  const GW = 14;
  const GH = 20;
  // 采样画布最大宽度：只影响识别开销，不改变“只读选区”的语义。
  const MAX_WORK_WIDTH = 480;

  const HUD_STYLE_NOTE =
    '支持的样式：深色背景上的亮色（白色 / 近白）「分:秒」倒计时数字，例如 CS2 回合剩余时间 HUD 的 MM:SS；' +
    '数字等高、笔画清晰，计时数字高度建议不小于 20px（约 28px 字号以上的粗体数字最稳）。' +
    '同时兼容浅底深字的反色显示；不保证支持七段数码管、彩色描边艺术字、强模糊或极端缩放的文字。';

  function clamp(v, lo, hi) { return v < lo ? lo : v > hi ? hi : v; }
  function clamp01(v) { return clamp(v, 0, 1); }

  /** 秒数 -> "m:ss"（分钟不补零，与 HUD 显示一致）。 */
  function fmtClock(totalSeconds) {
    if (totalSeconds == null || !isFinite(totalSeconds)) return '--:--';
    const s = Math.max(0, Math.round(totalSeconds));
    const mm = Math.floor(s / 60);
    const ss = s % 60;
    return String(mm) + ':' + (ss < 10 ? '0' + ss : String(ss));
  }

  // ---------------------------------------------------------------
  // 1) 采样：把“来源 + 裁剪矩形”变成一小块 RGBA 像素
  // ---------------------------------------------------------------

  let WORK = null;
  function workCanvas(w, h) {
    if (!WORK) {
      if (typeof document === 'undefined') return null;
      WORK = document.createElement('canvas');
    }
    // 注意：改 width/height 会清空画布，这里每次都要重新取 context。
    if (WORK.width !== w) WORK.width = w;
    if (WORK.height !== h) WORK.height = h;
    return WORK;
  }

  function isVideo(source) {
    return !!source && typeof source.videoWidth === 'number' && typeof source.readyState === 'number';
  }
  function isImageData(source) {
    return !!source && source.data instanceof Uint8ClampedArray && typeof source.width === 'number';
  }
  function isCanvasLike(source) {
    return !!source && typeof source.getContext === 'function' && typeof source.width === 'number';
  }

  /** 把可选裁剪矩形裁剪到来源尺寸内（像素坐标）。 */
  function fitCrop(crop, sw, sh) {
    if (!crop) return { x: 0, y: 0, w: sw, h: sh };
    const x = clamp(Math.round(crop.x || 0), 0, Math.max(0, sw - 1));
    const y = clamp(Math.round(crop.y || 0), 0, Math.max(0, sh - 1));
    const w = clamp(Math.round(crop.w || sw - x), 1, sw - x);
    const h = clamp(Math.round(crop.h || sh - y), 1, sh - y);
    return { x: x, y: y, w: w, h: h };
  }

  /** 取一格 RGBA 像素，必要时等比缩小到 MAX_WORK_WIDTH。 */
  function grabRgba(source, crop, reasonOut) {
    if (!source) { if (reasonOut) reasonOut.push('no-source'); return null; }
    if (isImageData(source)) {
      const c = fitCrop(crop, source.width, source.height);
      const out = new Uint8ClampedArray(c.w * c.h * 4);
      for (let y = 0; y < c.h; y++) {
        const srcRow = ((c.y + y) * source.width + c.x) * 4;
        out.set(source.data.subarray(srcRow, srcRow + c.w * 4), y * c.w * 4);
      }
      return { data: out, w: c.w, h: c.h };
    }
    let sw = 0, sh = 0;
    if (isVideo(source)) {
      if (source.readyState < 2 || !source.videoWidth) { if (reasonOut) reasonOut.push('no-frame'); return null; }
      sw = source.videoWidth; sh = source.videoHeight;
    } else if (isCanvasLike(source)) {
      sw = source.width; sh = source.height;
    } else if (typeof source.naturalWidth === 'number' && source.naturalWidth) {
      sw = source.naturalWidth; sh = source.naturalHeight;
    } else {
      if (reasonOut) reasonOut.push('bad-source');
      return null;
    }
    const c = fitCrop(crop, sw, sh);
    const scale = Math.min(1, MAX_WORK_WIDTH / Math.max(1, c.w));
    const tw = Math.max(1, Math.round(c.w * scale));
    const th = Math.max(1, Math.round(c.h * scale));
    const cv = workCanvas(tw, th);
    if (!cv) { if (reasonOut) reasonOut.push('no-canvas'); return null; }
    const ctx = cv.getContext('2d', { willReadFrequently: true });
    if (!ctx) { if (reasonOut) reasonOut.push('no-ctx'); return null; }
    ctx.clearRect(0, 0, tw, th);
    ctx.imageSmoothingEnabled = true;
    try {
      ctx.drawImage(source, c.x, c.y, c.w, c.h, 0, 0, tw, th);
    } catch (err) {
      if (reasonOut) reasonOut.push('draw-failed');
      return null;
    }
    let img;
    try {
      img = ctx.getImageData(0, 0, tw, th);
    } catch (err) {
      // 跨源画面会污染画布，这里如实失败，不做任何绕过。
      if (reasonOut) reasonOut.push('tainted');
      return null;
    }
    return { data: img.data, w: tw, h: th };
  }

  // ---------------------------------------------------------------
  // 2) 灰度 / 二值化 / 字形切分
  // ---------------------------------------------------------------

  function toGray(rgba, w, h) {
    const gray = new Float32Array(w * h);
    for (let i = 0, p = 0; i < gray.length; i++, p += 4) {
      // 亮度权重；HUD 数字常见淡青色，也会被算进“亮”。
      gray[i] = 0.299 * rgba[p] + 0.587 * rgba[p + 1] + 0.114 * rgba[p + 2];
    }
    return gray;
  }

  /** Otsu 阈值：把“字”和“底”分两类的确定性做法。 */
  function otsu(gray) {
    const hist = new Uint32Array(256);
    let min = 255, max = 0;
    for (let i = 0; i < gray.length; i++) {
      const v = gray[i] | 0;
      hist[v]++;
      if (v < min) min = v;
      if (v > max) max = v;
    }
    const total = gray.length;
    let sum = 0;
    for (let v = 0; v < 256; v++) sum += v * hist[v];
    let sumB = 0, wB = 0, best = -1, thr = min;
    for (let v = 0; v < 256; v++) {
      wB += hist[v];
      if (!wB) continue;
      const wF = total - wB;
      if (!wF) break;
      sumB += v * hist[v];
      const mB = sumB / wB;
      const mF = (sum - sumB) / wF;
      const between = wB * wF * (mB - mF) * (mB - mF);
      if (between > best) { best = between; thr = v; }
    }
    return { threshold: thr, min: min, max: max };
  }

  /**
   * 二值化。HUD 是“亮字深底”，所以先看亮像素占比：
   * 占比过大说明是“深字浅底”，自动反相（兼容反色显示）。
   */
  function binarize(gray, w, h) {
    const o = otsu(gray);
    const contrast = o.max - o.min;
    let bright = 0;
    for (let i = 0; i < gray.length; i++) if (gray[i] > o.threshold) bright++;
    const ratio = bright / Math.max(1, gray.length);
    const inkIsBright = ratio <= 0.5;
    const mask = new Uint8Array(w * h);
    let ink = 0;
    for (let i = 0; i < gray.length; i++) {
      const isInk = inkIsBright ? gray[i] > o.threshold : gray[i] <= o.threshold;
      if (isInk) { mask[i] = 1; ink++; }
    }
    return {
      mask: mask,
      inkIsBright: inkIsBright,
      inkRatio: ink / Math.max(1, gray.length),
      contrast: contrast,
      threshold: o.threshold,
      min: o.min,
      max: o.max
    };
  }

  function bboxOf(mask, w, h) {
    let x0 = w, y0 = h, x1 = -1, y1 = -1;
    for (let y = 0; y < h; y++) {
      const row = y * w;
      for (let x = 0; x < w; x++) {
        if (mask[row + x]) {
          if (x < x0) x0 = x;
          if (x > x1) x1 = x;
          if (y < y0) y0 = y;
          if (y > y1) y1 = y;
        }
      }
    }
    if (x1 < 0) return null;
    return { x0: x0, x1: x1, y0: y0, y1: y1, w: x1 - x0 + 1, h: y1 - y0 + 1 };
  }

  function makeRun(mask, w, x0, x1) {
    let y0 = Infinity, y1 = -1, ink = 0;
    for (let x = x0; x <= x1; x++) {
      for (let y = 0; y < mask.length / w; y++) {
        if (mask[y * w + x]) {
          ink++;
          if (y < y0) y0 = y;
          if (y > y1) y1 = y;
        }
      }
    }
    return { x0: x0, x1: x1, y0: y0, y1: y1, w: x1 - x0 + 1, h: y1 - y0 + 1, ink: ink };
  }

  /** 列投影 -> 字形竖条（run）。 */
  function columnRuns(mask, w, h, gapMerge) {
    const runs = [];
    let start = -1;
    let gap = 0;
    for (let x = 0; x < w; x++) {
      let ink = 0;
      for (let y = 0; y < h; y++) if (mask[y * w + x]) { ink++; break; }
      if (ink) {
        if (start < 0) start = x;
        gap = 0;
      } else if (start >= 0) {
        gap++;
        if (gap > gapMerge) {
          runs.push(makeRun(mask, w, start, x - gap));
          start = -1;
          gap = 0;
        }
      }
    }
    if (start >= 0) runs.push(makeRun(mask, w, start, w - 1));
    return runs;
  }

  /**
   * 一个竖条 -> 若干数字格。
   * 正常一个竖条就是一个数字；只有宽度明显超过单字宽度时（相邻数字粘在一起，
   * 例如小字号的 "00"）才在竖条内部按等宽切分，再各自取墨迹包围盒。
   */
  function runCells(mask, w, h, run, expectedW) {
    const n = Math.max(1, Math.min(3, Math.round(run.w / expectedW)));
    if (n === 1) return [{ x0: run.x0, x1: run.x1, y0: run.y0, y1: run.y1, w: run.w, h: run.h }];
    return cellsOn(mask, w, h, { x0: run.x0, x1: run.x1 }, n);
  }
  function cellsOn(mask, w, h, span, count) {
    const spanW = span.x1 - span.x0 + 1;
    if (spanW < count * 3) return null;
    const out = [];
    for (let i = 0; i < count; i++) {
      const cx0 = span.x0 + Math.floor((spanW * i) / count);
      const cx1 = span.x0 + Math.floor((spanW * (i + 1)) / count) - 1;
      if (cx1 < cx0) return null;
      let x0 = w, x1 = -1, y0 = h, y1 = -1;
      for (let x = cx0; x <= cx1; x++) {
        for (let y = 0; y < h; y++) {
          if (mask[y * w + x]) {
            if (x < x0) x0 = x;
            if (x > x1) x1 = x;
            if (y < y0) y0 = y;
            if (y > y1) y1 = y;
          }
        }
      }
      if (x1 < 0) return null;
      out.push({ x0: x0, x1: x1, y0: y0, y1: y1, w: x1 - x0 + 1, h: y1 - y0 + 1 });
    }
    return out;
  }

  /**
   * 一个字形竖条在竖直方向上的“墨迹段”数量。
   * 冒号 = 2 段（上下两个点），任何数字 = 1 段。这是识别冒号最稳的特征。
   */
  function verticalBands(mask, w, run) {
    let bands = 0, inBand = false;
    for (let y = run.y0; y <= run.y1; y++) {
      let ink = false;
      for (let x = run.x0; x <= run.x1; x++) if (mask[y * w + x]) { ink = true; break; }
      if (ink && !inBand) { bands++; inBand = true; }
      else if (!ink) inBand = false;
    }
    return bands;
  }

  /**
   * 识别冒号：窄、竖直方向两段墨迹、高度不超过数字。
   * 找不到也没关系 —— 退回到“4 个数字 = MMSS”的版式提示。
   */
  function pickColon(mask, w, runs, maxH, medW) {
    const narrow = Math.max(3, medW * 0.55);
    let best = null, bestScore = -Infinity;
    for (const r of runs) {
      if (r.w > narrow) continue;
      if (r.h > 0.9 * maxH) continue;
      if (r.h < 0.2 * maxH) continue;
      if (verticalBands(mask, w, r) !== 2) continue;
      const left = runs.filter((o) => o.x1 < r.x0).length;
      const right = runs.filter((o) => o.x0 > r.x1).length;
      if (!left || !right) continue;
      // 越窄、越居中越像冒号。
      const score = (1 - r.w / narrow) + (r.h / maxH < 0.8 ? 0.4 : 0);
      if (score > bestScore) { bestScore = score; best = r; }
    }
    return best;
  }

  // ---------------------------------------------------------------
  // 3) 模板匹配
  // ---------------------------------------------------------------

  const TEMPLATE_FONTS = [
    'bold 96px Arial',
    'bold 96px "Segoe UI"',
    'bold 96px Consolas',
    'bold 96px "Microsoft YaHei"',
    '96px Arial',
    'bold 96px "Helvetica Neue"'
  ];

  let TEMPLATES = null;

  /** 把小字形区域归一化成 GW*GH 的覆盖率网格（0..1）。 */
  function normalizeGlyph(gray, w, bbox, lo, span, sign) {
    const gw = bbox.w, gh = bbox.h;
    const acc = new Float32Array(GW * GH);
    const cnt = new Float32Array(GW * GH);
    const inv = (sign < 0 ? -1 : 1) / Math.max(1e-6, span);
    for (let y = 0; y < gh; y++) {
      const gy = Math.min(GH - 1, Math.floor((y * GH) / gh));
      for (let x = 0; x < gw; x++) {
        const gx = Math.min(GW - 1, Math.floor((x * GW) / gw));
        const idx = gy * GW + gx;
        cnt[idx]++;
        // 用灰度而不是二值：抗锯齿保留下来，小字号时和模板更像。
        acc[idx] += clamp01((gray[(bbox.y0 + y) * w + (bbox.x0 + x)] - lo) * inv);
      }
    }
    for (let i = 0; i < acc.length; i++) acc[i] = cnt[i] ? acc[i] / cnt[i] : 0;
    return acc;
  }

  /** 两个归一化网格的相似度（1 = 完全一样）。 */
  function similarity(a, b) {
    let sum = 0;
    for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
    return 1 - sum / a.length;
  }

  /**
   * 统计字形里的封闭空洞数量（在归一化网格上做，抗锯齿和 1px 毛刺都不影响结论）：
   * 0/4/6/9 有 1 个洞，8 有 2 个，1/2/3/5/7 没有。
   * 这是区分 8 和 3、6 和 5 最省事也最稳的结构特征。
   */
  function countHoles(grid, gw, gh) {
    const W = gw + 2, H = gh + 2;
    const bin = new Uint8Array(W * H);
    for (let y = 0; y < gh; y++) {
      for (let x = 0; x < gw; x++) bin[(y + 1) * W + (x + 1)] = grid[y * gw + x] >= 0.45 ? 1 : 0;
    }
    const seen = new Uint8Array(W * H);
    const stack = new Int32Array(W * H);
    let holes = 0;
    for (let start = 0; start < W * H; start++) {
      if (bin[start] || seen[start]) continue;
      let top = 0, touchesBorder = false, area = 0;
      stack[top++] = start;
      seen[start] = 1;
      while (top > 0) {
        const p = stack[--top];
        area++;
        const x = p % W, y = (p - x) / W;
        if (x === 0 || y === 0 || x === W - 1 || y === H - 1) touchesBorder = true;
        if (x > 0 && !bin[p - 1] && !seen[p - 1]) { seen[p - 1] = 1; stack[top++] = p - 1; }
        if (x < W - 1 && !bin[p + 1] && !seen[p + 1]) { seen[p + 1] = 1; stack[top++] = p + 1; }
        if (y > 0 && !bin[p - W] && !seen[p - W]) { seen[p - W] = 1; stack[top++] = p - W; }
        if (y < H - 1 && !bin[p + W] && !seen[p + W]) { seen[p + W] = 1; stack[top++] = p + W; }
      }
      if (!touchesBorder && area >= 2) holes++;
    }
    return holes;
  }

  /** 用 canvas 现画 0-9 当模板（多字体多字重，取最像的那个）。 */
  function buildTemplates() {
    if (TEMPLATES) return TEMPLATES;
    if (typeof document === 'undefined') return null;
    const size = 140;
    const cv = document.createElement('canvas');
    cv.width = size; cv.height = size;
    const ctx = cv.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    const byDigit = [];
    for (let d = 0; d <= 9; d++) byDigit.push([]);
    for (const font of TEMPLATE_FONTS) {
      for (let d = 0; d <= 9; d++) {
        ctx.clearRect(0, 0, size, size);
        ctx.fillStyle = '#000';
        ctx.fillRect(0, 0, size, size);
        ctx.fillStyle = '#fff';
        ctx.font = font;
        ctx.textBaseline = 'alphabetic';
        ctx.fillText(String(d), 24, 112);
        const img = ctx.getImageData(0, 0, size, size);
        const w = size, h = size, mask = new Uint8Array(w * h);
        const grays = toGray(img.data, w, h);
        for (let i = 0, p = 0; i < mask.length; i++, p += 4) mask[i] = img.data[p] > 128 ? 1 : 0;
        const bb = bboxOf(mask, w, h);
        if (!bb) continue;
        const grid = normalizeGlyph(grays, w, bb, 0, 255, 1);
        byDigit[d].push({ grid: grid, holes: countHoles(grid, GW, GH) });
      }
    }
    TEMPLATES = byDigit;
    return TEMPLATES;
  }

  function matchDigit(glyph, glyphHoles) {
    const templates = buildTemplates();
    if (!templates) return { digit: -1, score: 0, margin: 0, runnerUp: -1, holes: glyphHoles };
    let bestDigit = -1, bestScore = -Infinity, secondDigit = -1, secondScore = -Infinity;
    for (let d = 0; d <= 9; d++) {
      let s = -Infinity;
      for (const t of templates[d]) {
        // 空洞数对不上就打折（软惩罚：小字号下空洞可能被阈值糊掉，不能一票否决）
        const v = similarity(glyph, t.grid) * (t.holes === glyphHoles ? 1 : 0.85);
        if (v > s) s = v;
      }
      if (s > bestScore) {
        secondScore = bestScore; secondDigit = bestDigit;
        bestScore = s; bestDigit = d;
      } else if (s > secondScore) {
        secondScore = s; secondDigit = d;
      }
    }
    return {
      digit: bestDigit,
      score: bestScore,
      margin: isFinite(secondScore) ? bestScore - secondScore : 1,
      runnerUp: secondDigit,
      holes: glyphHoles
    };
  }

  const REASON_TEXT = {
    'no-source': '没有可用的画面来源',
    'no-frame': '画面还没准备好',
    'bad-source': '画面来源类型不支持',
    'no-canvas': '当前环境无法创建画布',
    'no-ctx': '当前环境无法读取像素',
    'draw-failed': '读取选区失败',
    tainted: '画面被浏览器标记为不可读取',
    'low-contrast': '选区对比度不足',
    'too-small': '选区太小，放不下计时数字',
    'no-ink': '选区里没有找到文字',
    layout: '没有定位到「分:秒」版式',
    range: '时钟数值超出合理范围',
    ambiguous: '数字识别置信度不足',
    'decode-error': '解码时出现异常'
  };

  function fail(reason, extra) {
    const out = {
      ok: false,
      reason: reason,
      message: REASON_TEXT[reason] || '无法识别',
      text: null,
      mm: null,
      ss: null,
      seconds: null,
      confidence: 0,
      digits: [],
      layout: null
    };
    return Object.assign(out, extra || {});
  }

  /**
   * 从画面（video / canvas / ImageData）里解码 MM:SS。
   * @param {*} source 画面来源
   * @param {{crop?:{x:number,y:number,w:number,h:number}, minConfidence?:number}} opts
   *        crop 是来源像素坐标；只有这块矩形会被读取。
   */
  function decodeClock(source, opts) {
    const options = opts || {};
    try {
      const reasons = [];
      const px = grabRgba(source, options.crop, reasons);
      if (!px) return fail(reasons[0] || 'no-source');
      const { data, w, h } = px;
      if (w < 16 || h < 8) return fail('too-small', { size: { w: w, h: h } });

      const gray = toGray(data, w, h);
      const bin = binarize(gray, w, h);
      if (bin.contrast < 40) return fail('low-contrast', { contrast: Math.round(bin.contrast) });

      const box = bboxOf(bin.mask, w, h);
      if (!box) return fail('no-ink');
      if (box.w < 12 || box.h < 6) return fail('too-small', { bbox: box });
      const density = (function () {
        let ink = 0;
        for (let y = box.y0; y <= box.y1; y++) for (let x = box.x0; x <= box.x1; x++) if (bin.mask[y * w + x]) ink++;
        return ink / (box.w * box.h);
      })();
      if (density < 0.03 || density > 0.9) return fail('no-ink', { density: density });

      // --- 只在这个 bbox 里切字 ---
      let runs = columnRuns(bin.mask, w, h, Math.max(1, Math.round(box.h * 0.05)));
      runs = runs.filter(function (r) { return r.ink >= 3; });
      if (runs.length < 2) return fail('no-ink', { runs: runs.length });

      const maxH = runs.reduce(function (m, r) { return Math.max(m, r.h); }, 0);
      const tallWidths = runs.filter(function (r) { return r.h >= 0.75 * maxH; }).map(function (r) { return r.w; }).sort(function (a, b) { return a - b; });
      const medW = tallWidths.length ? tallWidths[Math.floor(tallWidths.length / 2)] : maxH * 0.55;
      const expectedW = Math.max(5, maxH * 0.68);
      // 数字：高度接近最高条 + 竖直方向上只有一段墨迹（冒号是两段）。
      const isDigitLike = function (r) {
        return r.h >= 0.72 * maxH && verticalBands(bin.mask, w, r) === 1;
      };

      const colon = pickColon(bin.mask, w, runs, maxH, medW);
      let layout = 'colon';
      let leftRuns = [], rightRuns = [];
      if (colon) {
        leftRuns = runs.filter(function (r) { return r !== colon && isDigitLike(r) && r.x1 < colon.x0; }).slice(-2);
        rightRuns = runs.filter(function (r) { return r !== colon && isDigitLike(r) && r.x0 > colon.x1; }).slice(0, 2);
        if (!leftRuns.length || !rightRuns.length) return fail('layout', { runs: runs.length, stage: 'sides' });
      } else {
        // 没有冒号：只有恰好 4 个等高数字时才敢按 MMSS 读，多一个都不猜。
        const digitRuns = runs.filter(isDigitLike);
        if (digitRuns.length !== 4) return fail('layout', { runs: runs.length, colon: false });
        layout = 'hinted-4';
        leftRuns = digitRuns.slice(0, 2);
        rightRuns = digitRuns.slice(2);
      }

      // 每个竖条 -> 数字格（相邻数字粘连时在竖条内部再等宽切开）
      let broken = false;
      const expand = function (list) {
        const out = [];
        for (const r of list) {
          const cs = runCells(bin.mask, w, h, r, expectedW);
          if (!cs) { broken = true; return out; }
          for (const c of cs) out.push(c);
        }
        return out;
      };
      const leftCells = expand(leftRuns);
      const rightCells = expand(rightRuns);
      if (broken) return fail('layout', { stage: 'cells' });
      // 秒固定两位；分钟 1~2 位。
      if (rightCells.length !== 2 || leftCells.length < 1 || leftCells.length > 2) {
        return fail('layout', { stage: 'counts', left: leftCells.length, right: rightCells.length });
      }
      const cells = leftCells.concat(rightCells);

      const glyphs = [];
      // 软归一化参数：亮字深底时向亮端拉，反色时反过来。
      const inkLo = bin.threshold;
      const inkSpan = bin.inkIsBright ? Math.max(1, bin.max - bin.threshold) : Math.max(1, bin.threshold - bin.min);
      const inkSign = bin.inkIsBright ? 1 : -1;
      for (const cell of cells) {
        if (cell.w < 1 || cell.h < 4) return fail('too-small', { cell: { w: cell.w, h: cell.h } });
        const grid = normalizeGlyph(gray, w, cell, inkLo, inkSpan, inkSign);
        glyphs.push(matchDigit(grid, countHoles(grid, GW, GH)));
      }
      if (glyphs.some(function (g) { return g.digit < 0; })) return fail('no-ink', { reason: 'no-template' });
      let mmDigits, ssDigits;
      if (glyphs.length === 4) { mmDigits = [glyphs[0], glyphs[1]]; ssDigits = [glyphs[2], glyphs[3]]; }
      else { mmDigits = [glyphs[0]]; ssDigits = [glyphs[1], glyphs[2]]; }

      const mm = mmDigits.reduce((v, g) => v * 10 + g.digit, 0);
      const ss = ssDigits.reduce((v, g) => v * 10 + g.digit, 0);
      // 每个数字的分 = 模板相似度 × 歧义惩罚（与第二名太接近时打折）
      const scores = glyphs.map(function (g) { return g.score * clamp01(0.5 + g.margin * 4); });
      const minScore = Math.min.apply(null, scores);
      const meanScore = scores.reduce((a, b) => a + b, 0) / scores.length;
      const confidence = clamp01(0.75 * minScore + 0.25 * meanScore);

      const text = String(mm) + ':' + (ss < 10 ? '0' + ss : String(ss));
      const base = {
        mm: mm,
        ss: ss,
        seconds: mm * 60 + ss,
        text: text,
        confidence: confidence,
        digits: glyphs.map(function (g) {
          return { digit: g.digit, score: Number(g.score.toFixed(3)), margin: Number(g.margin.toFixed(3)), runnerUp: g.runnerUp };
        }),
        layout: layout,
        cells: cells.map(function (c) { return { x0: c.x0, y0: c.y0, w: c.w, h: c.h }; })
      };

      const minDigit = options.minDigitScore != null ? options.minDigitScore : 0.5;
      const minConf = options.minConfidence != null ? options.minConfidence : 0.62;
      if (minScore < minDigit) return fail('ambiguous', Object.assign({ ok: false, guess: text, confidence: confidence }, base));
      if (ss > 59) return fail('range', Object.assign({ guess: text }, base));
      if (mm > 99) return fail('range', Object.assign({ guess: text }, base));
      if (confidence < minConf) return fail('ambiguous', Object.assign({ guess: text }, base));

      return Object.assign({ ok: true, reason: 'ok', message: '已识别', guess: text }, base);
    } catch (err) {
      return fail('decode-error', { error: String((err && err.message) || err) });
    }
  }

  // ---------------------------------------------------------------
  // 4) 阶段状态机
  // ---------------------------------------------------------------

  // 倒计时剩余秒数 -> 阶段（数值越大越早）。
  const PHASE_DEFS = [
    { id: 'opening', label: '开局', remainAbove: 70 },
    { id: 'mid', label: '中盘', remainAbove: 35 },
    { id: 'late', label: '后期', remainAbove: 12 },
    { id: 'clutch', label: '残局', remainAbove: 1 },
    { id: 'zero', label: '时间到', remainAbove: -1 }
  ];

  function phaseFor(seconds) {
    for (const p of PHASE_DEFS) if (seconds > p.remainAbove) return p;
    return PHASE_DEFS[PHASE_DEFS.length - 1];
  }

  // 每种阶段只说一次的训练提醒；late 里带上“叫道具/轮转”的要求。
  function reminderText(phaseId, clock) {
    switch (phaseId) {
      case 'opening':
        return '开局（剩余 ' + clock + '）：按计划起手，先报点再交火，顺手记下对手的默认站位。';
      case 'mid':
        return '中盘（剩余 ' + clock + '）：先对人数和道具差，再决定继续默认还是转点；要转就提前叫。';
      case 'late':
        return '后期（剩余 ' + clock + '）：该叫道具和轮转了——烟雾/闪光/燃烧按计划投，别各自单干。';
      case 'clutch':
        return '残局（剩余 ' + clock + '）：放慢节奏，报清剩余时间和位置，等队友信息再动。';
      case 'zero':
        return '时间到：本回合结束，趁复盘看看这段时间是怎么花掉的。';
      default:
        return '';
    }
  }

  const COACH_DEFAULTS = {
    minConfidence: 0.62,      // 低于它一律“未确认”，不发提醒
    jumpTolerance: 8,         // 秒：与“按时间推算的倒计时”偏差超过即视为跳变
    continuityToTrust: 3,     // 跳变后需要连续几帧一致才重新信任
    phaseConfirm: 3,          // 切换阶段需要的连续帧数
    remindersNeed: 2,         // 发提醒前至少需要的连续可信帧数
    roundResetRise: 20        // 秒：倒计时回升超过它 => 新回合
  };

  /**
   * 阶段状态机。输入是“每帧解码结果”，输出是给 UI/日志用的稳定状态。
   * 关键保护：
   *   - 低置信度 -> 未确认，不发提醒
   *   - 时钟跳变 -> 未确认，连续 N 帧一致才重新信任
   *   - 阶段切换需要连续 N 帧确认，且同阶段只发一次提醒（按回合去重）
   */
  function createCoach(options) {
    const cfg = Object.assign({}, COACH_DEFAULTS, options || {});
    const seen = new Set();       // "round:phase" 去重
    const reminders = [];         // 完整提醒历史（含时间戳）

    const st = {
      status: 'idle',             // idle | running | uncertain
      reason: null,
      phase: null,
      phaseCand: null,
      phaseVotes: 0,
      lastGoodSec: null,
      lastGoodAt: null,
      cont: 0,
      cand: null,
      round: 1,
      confidence: 0,
      clock: null,
      frames: 0,
      uncertainFrames: 0
    };

    function snapshot() {
      return {
        status: st.status,
        reason: st.reason,
        phase: st.phase ? st.phase.id : null,
        phaseLabel: st.phase ? st.phase.label : '—',
        round: st.round,
        clock: st.clock,
        confidence: st.confidence,
        continuity: st.cont,
        frames: st.frames,
        uncertainFrames: st.uncertainFrames
      };
    }

    function uncertain(reason) {
      st.status = 'uncertain';
      st.reason = reason;
      st.cont = 0;
      st.phaseVotes = 0;
      st.uncertainFrames++;
      return { status: 'uncertain', reason: reason, phase: st.phase ? st.phase.id : null, reminders: [], continuity: 0 };
    }

    /**
     * @param {{ok:boolean, seconds:number|null, confidence:number, tMs:number, reason?:string}} s
     */
    function push(s) {
      st.frames++;
      const tMs = typeof s.tMs === 'number' ? s.tMs : 0;
      const conf = typeof s.confidence === 'number' ? s.confidence : 0;
      st.confidence = conf;
      const out = [];

      if (!s.ok || s.seconds == null || conf < cfg.minConfidence) {
        // 这一步很重要：未确认时清空连续性，避免“蒙对一次”就把阶段推进。
        st.cand = null;
        return uncertain(!s.ok ? (s.reason || 'decode-fail') : 'low-confidence');
      }

      const sec = s.seconds;
      let trusted = false;

      if (st.lastGoodSec == null) {
        trusted = true;                       // 第一帧可信值直接接纳
      } else {
        const dt = Math.max(0, (tMs - st.lastGoodAt) / 1000);
        const expected = st.lastGoodSec - dt; // 倒计时应当随真实时间递减
        const delta = sec - expected;
        if (Math.abs(delta) <= cfg.jumpTolerance) {
          trusted = true;
        } else {
          // 跳变：要么是识别错误，要么是新回合。先当候选，连续一致才重新信任。
          st.cont = 0;
          if (st.cand && sec <= st.cand.sec && (st.cand.sec - sec) <= cfg.jumpTolerance) {
            st.cand = { sec: sec, count: st.cand.count + 1, firstFrom: st.cand.firstFrom };
          } else {
            st.cand = { sec: sec, count: 1, firstFrom: st.lastGoodSec };
          }
          if (st.cand.count < cfg.continuityToTrust) {
            st.status = 'uncertain';
            st.reason = 'clock-jump';
            st.clock = sec;
            st.phaseVotes = 0;
            st.uncertainFrames++;
            return { status: 'uncertain', reason: 'clock-jump', phase: st.phase ? st.phase.id : null, reminders: [], continuity: 0, clock: sec };
          }
          // 候选成立：可能是新回合，正式接纳。
          const rise = sec - st.cand.firstFrom;
          st.lastGoodSec = st.cand.sec;
          st.lastGoodAt = tMs;
          st.cont = st.cand.count;
          if (rise >= cfg.roundResetRise) {
            st.round++;
            seen.clear();
            out.push({
              id: 'round:' + st.round,
              kind: 'round',
              text: '检测到新回合：倒计时回到 ' + fmtClock(sec) + '，按计划重新起手。',
              atMs: tMs,
              clock: fmtClock(sec)
            });
          }
          st.cand = null;
          trusted = true;
        }
      }

      if (!trusted) return uncertain('clock-jump');

      st.lastGoodSec = sec;
      st.lastGoodAt = tMs;
      st.cont++;
      st.clock = sec;
      st.status = 'running';
      st.reason = null;

      // --- 阶段判定：需要连续 N 帧同向，且连续性足够 ---
      const ph = phaseFor(sec);
      if (!st.phase) {
        st.phase = ph;
        st.phaseCand = null;
        st.phaseVotes = 0;
      } else if (ph.id !== st.phase.id) {
        if (st.phaseCand === ph.id) st.phaseVotes++;
        else { st.phaseCand = ph.id; st.phaseVotes = 1; }
        if (st.phaseVotes >= cfg.phaseConfirm && st.cont >= cfg.remindersNeed) {
          st.phase = ph;
          st.phaseCand = null;
          st.phaseVotes = 0;
        }
      } else {
        st.phaseCand = null;
        st.phaseVotes = 0;
      }

      // --- 提醒：阶段已确认 + 连续性够 + 本回合没发过 ---
      if (st.cont >= cfg.remindersNeed) {
        const key = st.round + ':' + st.phase.id;
        if (!seen.has(key)) {
          seen.add(key);
          const item = {
            id: key,
            kind: 'phase',
            phase: st.phase.id,
            text: reminderText(st.phase.id, fmtClock(sec)),
            atMs: tMs,
            clock: fmtClock(sec)
          };
          out.push(item);
          reminders.push(item);
        }
      }

      return {
        status: 'running',
        reason: null,
        phase: st.phase.id,
        phaseLabel: st.phase.label,
        clock: sec,
        confidence: conf,
        continuity: st.cont,
        reminders: out
      };
    }

    function reset() {
      st.status = 'idle';
      st.reason = null;
      st.phase = null;
      st.phaseCand = null;
      st.phaseVotes = 0;
      st.lastGoodSec = null;
      st.lastGoodAt = null;
      st.cont = 0;
      st.cand = null;
      st.round = 1;
      st.confidence = 0;
      st.clock = null;
      st.frames = 0;
      st.uncertainFrames = 0;
      seen.clear();
      reminders.length = 0;
    }

    return {
      push: push,
      reset: reset,
      snapshot: snapshot,
      history: reminders,
      config: cfg
    };
  }

  // ---------------------------------------------------------------
  // 5) PracticeSession：来源 / 选区 / 采样 / 停止释放
  // ---------------------------------------------------------------

  /**
   * @param {{video?:HTMLVideoElement, manual?:boolean, minInterval?:number,
   *          coachOptions?:object, onChange?:function, onCrop?:function, now?:function}} options
   * manual=true 时不启动 rAF（离线测试用；页面永远用默认值）。
   */
  function createPracticeSession(options) {
    const opts = options || {};
    const now = opts.now || (function () {
      if (typeof performance !== 'undefined' && performance.now) return function () { return performance.now(); };
      return function () { return Date.now(); };
    })();
    const coach = createCoach(opts.coachOptions);
    const minInterval = typeof opts.minInterval === 'number' ? opts.minInterval : 250;

    const self = {
      video: opts.video || null,
      stream: null,
      objectUrl: null,
      running: false,
      manual: !!opts.manual,
      selection: null,          // 归一化 {x,y,w,h}，相对预览画面
      startedAt: 0,
      samples: 0,
      last: null,               // 最近一次 snapshot
      lastRaw: null,            // 最近一次解码结果
      lastTickAt: -Infinity,
      lastError: null,
      _raf: 0,
      _stopping: false,
      coach: coach
    };

    function emit() {
      if (typeof opts.onChange === 'function') {
        try { opts.onChange(self.last); } catch (e) { /* 渲染失败不影响识别 */ }
      }
    }

    /** 归一化选区 -> 来源像素矩形。只有这块会被采样。 */
    function sourceCrop() {
      const v = self.video;
      if (!v || !self.selection) return null;
      const sw = v.videoWidth, sh = v.videoHeight;
      if (!sw || !sh) return null;
      const s = self.selection;
      const x = Math.round(clamp01(s.x) * sw);
      const y = Math.round(clamp01(s.y) * sh);
      const w = Math.max(1, Math.round(clamp01(s.w) * sw));
      const h = Math.max(1, Math.round(clamp01(s.h) * sh));
      return { x: Math.min(x, Math.max(0, sw - 1)), y: Math.min(y, Math.max(0, sh - 1)), w: Math.min(w, sw - x), h: Math.min(h, sh - y) };
    }

    function snapshot() {
      const c = coach.snapshot();
      const elapsed = self.running && self.startedAt ? (now() - self.startedAt) / 1000 : 0;
      return {
        // 只有状态机确认过一帧可信时钟才叫“运行中”，否则一律“未确认”。
        status: !self.running ? 'stopped' : (c.status === 'running' ? 'running' : 'uncertain'),
        coachStatus: c.status,
        reason: self.lastError || c.reason,
        clock: c.clock,
        clockText: c.clock == null ? '--:--' : fmtClock(c.clock),
        confidence: c.confidence,
        phase: c.phase,
        phaseLabel: c.phaseLabel,
        round: c.round,
        continuity: c.continuity,
        samples: self.samples,
        elapsedSeconds: Math.round(elapsed),
        hasSource: self.hasSource(),
        hasSelection: !!self.selection,
        running: self.running,
        raw: self.lastRaw ? { ok: self.lastRaw.ok, reason: self.lastRaw.reason, message: self.lastRaw.message, text: self.lastRaw.text } : null
      };
    }

    self.hasSource = function () {
      const v = self.video;
      return !!v && (!!v.srcObject || !!v.currentSrc || !!v.src) && v.readyState >= 1;
    };

    self.setSelection = function (rect) {
      if (!rect) { self.selection = null; return null; }
      const x = clamp01(Math.min(rect.x, rect.x + rect.w));
      const y = clamp01(Math.min(rect.y, rect.y + rect.h));
      const w = clamp01(Math.abs(rect.w));
      const h = clamp01(Math.abs(rect.h));
      if (w <= 0.002 || h <= 0.002) { self.selection = null; return null; }
      self.selection = { x: x, y: y, w: Math.min(w, 1 - x), h: Math.min(h, 1 - y) };
      return self.selection;
    };

    self._releaseStream = function () {
      // 既停掉 session 自己挂的流，也停掉有人直接塞进 video.srcObject 的流，
      // 保证“停止”之后页面上没有任何还活着的画面轨道。
      const holders = [];
      if (self.stream) holders.push(self.stream);
      const attached = self.video && self.video.srcObject;
      if (attached && attached !== self.stream && typeof attached.getTracks === 'function') holders.push(attached);
      holders.forEach(function (st) {
        try {
          st.getTracks().forEach(function (t) {
            try { t.stop(); } catch (e) { /* 已经结束 */ }
          });
        } catch (e) { /* ignore */ }
      });
      self.stream = null;
      if (self.video && self.video.srcObject) {
        try { self.video.srcObject = null; } catch (e) { /* ignore */ }
      }
    };

    self._releaseFile = function () {
      if (self.objectUrl) {
        try { URL.revokeObjectURL(self.objectUrl); } catch (e) { /* ignore */ }
        self.objectUrl = null;
      }
      const v = self.video;
      if (v && v.getAttribute && v.getAttribute('src')) {
        try { v.removeAttribute('src'); v.load(); } catch (e) { /* ignore */ }
      }
    };

    /** 绑定用户点选后拿到的 MediaStream（屏幕/窗口/标签页共享）。 */
    self.attachStream = async function (stream) {
      self.lastError = null;
      self.stop('replace');
      self.stream = stream;
      const v = self.video;
      if (!v) throw new Error('缺少预览 video 元素');
      v.srcObject = stream;
      try { await v.play(); } catch (e) { /* 有些浏览器要等元数据 */ }
      stream.getTracks().forEach(function (t) {
        t.addEventListener('ended', function () {
          if (self._stopping) return;
          self.lastError = '分享已结束';
          self.stop('track-ended');
        });
      });
      return snapshot();
    };

    /** 由用户选择的本地视频文件。 */
    self.loadFile = function (file) {
      self.lastError = null;
      if (!file) return { ok: false, reason: '没有选择文件' };
      self.stop('replace');
      self._releaseFile();
      const v = self.video;
      if (!v) return { ok: false, reason: '缺少预览 video 元素' };
      self.objectUrl = URL.createObjectURL(file);
      v.srcObject = null;
      v.src = self.objectUrl;
      v.loop = false;
      try { v.play().catch(function () { /* 需要用户再点播放 */ }); } catch (e) { /* ignore */ }
      return { ok: true, name: file.name || 'local-video' };
    };

    self.start = function () {
      self.lastError = null;
      if (self.running) return { ok: true };
      if (!self.video || !self.hasSource()) return { ok: false, reason: '还没有可用的画面来源' };
      if (!self.selection) return { ok: false, reason: '还没有框选计时区域' };
      self.running = true;
      self.startedAt = now();
      self.lastTickAt = -Infinity;
      self.coach.reset();
      self.last = snapshot();
      emit();
      if (!self.manual) loop();
      return { ok: true };
    };

    function loop() {
      if (!self.running) return;
      self._raf = global.requestAnimationFrame(function (t) {
        self.tick(t);
        loop();
      });
    }

    /**
     * 采样一帧并推进状态机。rAF 循环每 250ms 调一次；
     * 离线测试会直接以虚拟时间戳调用它。
     */
    self.tick = function (tMs) {
      if (!self.running) return null;
      const t = typeof tMs === 'number' ? tMs : now();
      if (t - self.lastTickAt < minInterval) return null;
      self.lastTickAt = t;
      const v = self.video;
      if (!v || v.readyState < 2 || !v.videoWidth) {
        self.lastError = '画面还没准备好';
        self.last = snapshot();
        emit();
        return null;
      }
      const crop = sourceCrop();
      // 没有选区就绝不整幅读取：直接停下，等用户重新框选。
      if (!crop) {
        self.running = false;
        self.lastError = '选区已失效，请重新框选';
        self.last = snapshot();
        emit();
        return null;
      }
      const res = decodeClock(v, { crop: crop });
      self.samples++;
      self.lastRaw = res;
      if (!res.ok) self.lastError = res.message;
      else self.lastError = null;
      const pushed = self.coach.push({
        ok: res.ok,
        seconds: res.seconds,
        confidence: res.confidence,
        tMs: t,
        reason: res.reason
      });
      self.last = snapshot();
      self.last.reminders = pushed.reminders || [];
      if (typeof opts.onCrop === 'function' && crop) {
        try { opts.onCrop(v, crop); } catch (e) { /* ignore */ }
      }
      emit();
      return pushed;
    };

    /** 停止：停掉所有轨道、释放文件、停掉循环，并保留最后一次识别结果。 */
    self.stop = function (reason) {
      self._stopping = true;
      self.running = false;
      if (self._raf) {
        try { global.cancelAnimationFrame(self._raf); } catch (e) { /* ignore */ }
        self._raf = 0;
      }
      self._releaseStream();
      self._releaseFile();
      self.last = snapshot();
      self.last.stopReason = reason || 'user';
      if (reason !== 'replace') emit();
      self._stopping = false;
      return self.last;
    };

    self.destroy = function () {
      self.stop('destroy');
      self.selection = null;
      self.coach.reset();
    };

    self.snapshot = snapshot;
    return self;
  }

  // ---------------------------------------------------------------
  // 6) 页面接线
  // ---------------------------------------------------------------

  function initPage() {
    const doc = global.document;
    if (!doc) return;
    const app = doc.getElementById('practice-app');
    if (!app) return;
    const $ = function (id) { return doc.getElementById(id); };

    const video = $('pv-video');
    const stage = $('pv-stage');
    const overlay = $('pv-overlay');
    const box = $('pv-box');
    const stageEmpty = $('stage-empty');
    const selMeta = $('sel-meta');
    const cropPreview = $('crop-preview');
    const statusBadge = $('st-status');
    const clockEl = $('st-clock');
    const confEl = $('st-conf');
    const phaseEl = $('st-phase');
    const elapsedEl = $('st-elapsed');
    const hintEl = $('st-hint');
    const logEl = $('log');
    const shareBtn = $('btn-share');
    const fileBtn = $('btn-file');
    const fileInput = $('file-input');
    const startBtn = $('btn-start');
    const stopBtn = $('btn-stop');
    const clearBtn = $('btn-clear');
    const msgEl = $('msg');

    if (!video || !stage || !overlay) return;

    const session = createPracticeSession({
      video: video,
      onChange: render,
      onCrop: drawCropPreview
    });

    function showMsg(text, kind) {
      if (!msgEl) return;
      msgEl.textContent = text || '';
      msgEl.className = 'msg' + (kind ? ' ' + kind : '');
      msgEl.hidden = !text;
    }

    /** 有画面后收起“还没有画面”提示；停止后恢复，并把拖框一起禁掉。 */
    function setStagePlaceholder(visible) {
      if (stageEmpty) stageEmpty.style.display = visible ? '' : 'none';
      if (visible) overlay.classList.add('disabled');
      else overlay.classList.remove('disabled');
    }

    function drawCropPreview(v, crop) {
      if (!cropPreview) return;
      const ctx = cropPreview.getContext('2d');
      if (!ctx) return;
      const w = cropPreview.width, h = cropPreview.height;
      ctx.clearRect(0, 0, w, h);
      try {
        ctx.drawImage(v, crop.x, crop.y, crop.w, crop.h, 0, 0, w, h);
      } catch (e) { /* 预览失败不影响识别 */ }
    }

    /** 把状态机快照画到右栏。 */
    function render(snap) {
      if (!snap) return;
      const label = snap.status === 'running' ? '运行中' : snap.status === 'uncertain' ? '未确认' : '已停止';
      if (statusBadge) {
        statusBadge.textContent = label;
        statusBadge.className = 'badge ' + (snap.status === 'running' ? 'ok' : snap.status === 'uncertain' ? 'warn' : 'off');
      }
      if (clockEl) clockEl.textContent = snap.clockText || '--:--';
      if (confEl) confEl.textContent = snap.confidence ? Math.round(snap.confidence * 100) + '%' : '--';
      if (phaseEl) phaseEl.textContent = snap.phaseLabel || '—';
      if (elapsedEl) elapsedEl.textContent = (snap.elapsedSeconds || 0) + 's';
      if (hintEl) {
        if (snap.status === 'stopped') hintEl.textContent = snap.samples ? '已停止：轨道与文件都已释放。' : '等待你开始。';
        else if (snap.status === 'uncertain') hintEl.textContent = '未确认（' + (snap.raw && snap.raw.message ? snap.raw.message : '等待稳定的时钟画面') + '），暂不发提醒。';
        else hintEl.textContent = '正在读取选区内的计时。';
      }
      const reminders = snap.reminders || [];
      for (const item of reminders) appendLog(item);
      // 有画面就收��占位提示，没有画面就恢复（并禁掉拖框）。
      setStagePlaceholder(!snap.hasSource);
      startBtn.disabled = !(snap.hasSource && snap.hasSelection) || snap.running;
      stopBtn.disabled = !snap.running;
      if (snap.hasSelection && !snap.running) showMsg('', null);
    }

    function appendLog(item) {
      if (!logEl) return;
      const empty = logEl.querySelector('.log-empty');
      if (empty) empty.remove();
      const row = doc.createElement('li');
      row.className = 'log-item';
      const t = doc.createElement('span');
      t.className = 'log-time';
      t.textContent = new Date().toLocaleTimeString('zh-CN', { hour12: false });
      const body = doc.createElement('span');
      body.textContent = item.text;
      row.appendChild(t);
      row.appendChild(body);
      logEl.insertBefore(row, logEl.firstChild);
    }

    // ---- 方式 A：用户点击后分享窗口/标签页（唯一会调用 getDisplayMedia 的地方）----
    async function shareScreen() {
      if (!global.navigator || !navigator.mediaDevices || typeof navigator.mediaDevices.getDisplayMedia !== 'function') {
        showMsg('这个浏览器不支持屏幕分享，请改用「载入本地视频」。', 'bad');
        return;
      }
      // 关键：只在点击回调里调用，且 video only / audio:false。
      let stream;
      try {
        stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
      } catch (err) {
        if (err && err.name === 'NotAllowedError') showMsg('你取消了分享，没有采集任何画面。', 'warn');
        else showMsg('分享失败：' + ((err && err.message) || err), 'bad');
        return;
      }
      // 用户只选了一块区域也只会拿到那一块；其余由浏览器控制。
      if (stream.getVideoTracks().length === 0) {
        stream.getTracks().forEach(function (t) { t.stop(); });
        showMsg('这次分享里没有画面轨道。', 'bad');
        return;
      }
      await session.attachStream(stream);
      await waitMeta();
      setStagePlaceholder(false);
      showMsg('已连上画面。请在预览上拖一个框，只框住计时数字。', 'ok');
    }

    function waitMeta() {
      return new Promise(function (resolve) {
        if (video.readyState >= 1 && video.videoWidth) { syncAspect(); resolve(); return; }
        const done = function () { video.removeEventListener('loadedmetadata', done); syncAspect(); resolve(); };
        video.addEventListener('loadedmetadata', done);
        setTimeout(done, 4000);
      });
    }

    function syncAspect() {
      if (!video.videoWidth) return;
      stage.style.aspectRatio = video.videoWidth + ' / ' + video.videoHeight;
    }

    shareBtn.addEventListener('click', function () { shareScreen(); });

    // ---- 方式 B：用户手动选择本地视频 ----
    fileBtn.addEventListener('click', function () { fileInput.click(); });
    fileInput.addEventListener('change', function () {
      const f = fileInput.files && fileInput.files[0];
      if (!f) return;
      const r = session.loadFile(f);
      if (!r.ok) { showMsg(r.reason, 'bad'); return; }
      // 清空 value，方便用户重新选同一个文件
      try { fileInput.value = ''; } catch (e) { /* ignore */ }
      waitMeta().then(function () {
        setStagePlaceholder(false);
        showMsg('已载入本地视频「' + f.name + '」，拖框选择计时区域后开始。', 'ok');
      });
    });

    // ---- 拖框选区 ----
    let drag = null;
    function normPoint(ev) {
      const rect = stage.getBoundingClientRect();
      return {
        x: clamp01((ev.clientX - rect.left) / Math.max(1, rect.width)),
        y: clamp01((ev.clientY - rect.top) / Math.max(1, rect.height))
      };
    }
    function paintSelection(sel) {
      if (!box) return;
      if (!sel) { box.style.display = 'none'; if (selMeta) selMeta.textContent = '还没有选区'; return; }
      box.style.display = 'block';
      box.style.left = (sel.x * 100) + '%';
      box.style.top = (sel.y * 100) + '%';
      box.style.width = (sel.w * 100) + '%';
      box.style.height = (sel.h * 100) + '%';
      // 选区贴着顶部时把标签挪到框内，免得被裁掉
      box.classList.toggle('label-inside', sel.y < 0.05);
      if (selMeta) {
        const sw = video.videoWidth || 0, sh = video.videoHeight || 0;
        const px = sw && sh ? Math.round(sel.w * sw) + '×' + Math.round(sel.h * sh) + ' px · ' : '';
        selMeta.textContent = px + (sel.w * 100).toFixed(1) + '% × ' + (sel.h * 100).toFixed(1) + '%';
      }
    }

    overlay.addEventListener('pointerdown', function (ev) {
      if (overlay.classList.contains('disabled')) return;
      if (!session.hasSource()) return;
      ev.preventDefault();
      const p = normPoint(ev);
      drag = { x0: p.x, y0: p.y };
      if (overlay.setPointerCapture) { try { overlay.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ } }
    });
    overlay.addEventListener('pointermove', function (ev) {
      if (!drag) return;
      const p = normPoint(ev);
      const sel = session.setSelection({ x: drag.x0, y: drag.y0, w: p.x - drag.x0, h: p.y - drag.y0 });
      if (sel) paintSelection(sel);
    });
    overlay.addEventListener('pointerup', function () {
      if (!drag) return;
      drag = null;
      const sel = session.selection;
      if (!sel) { showMsg('选区太小了，请重新拖一个稍大的框。', 'warn'); return; }
      paintSelection(sel);
      showMsg('选区已锁定；只有这块矩形会被读取。', 'ok');
      render(session.snapshot());
    });
    overlay.addEventListener('pointercancel', function () { drag = null; });

    clearBtn.addEventListener('click', function () {
      session.setSelection(null);
      paintSelection(null);
      render(session.snapshot());
    });

    startBtn.addEventListener('click', function () {
      const r = session.start();
      if (!r.ok) showMsg(r.reason, 'warn');
    });
    stopBtn.addEventListener('click', function () {
      session.stop('user');
      session.setSelection(null);
      if (statusBadge) statusBadge.textContent = '已停止';
      setStagePlaceholder(true);
      paintSelection(null);
      showMsg('已停止：画面轨道和本地文件都已释放。', 'ok');
    });

    // ---- 页面卸载：必须停掉所有轨道并释放文件 ----
    function hardStop() {
      try { session.stop('pagehide'); } catch (e) { /* ignore */ }
    }
    global.addEventListener('pagehide', hardStop);
    global.addEventListener('beforeunload', hardStop);
    // 暴露给离线测试/自检用，不参与采集逻辑。
    global.__practice = { session: session, HUD_STYLE_NOTE: HUD_STYLE_NOTE };

    // 支持的 HUD 样式说明只有一个来源：practice.js 里的 HUD_STYLE_NOTE。
    const hudStyle = $('hud-style');
    if (hudStyle) hudStyle.textContent = HUD_STYLE_NOTE;

    paintSelection(null);
    render(session.snapshot());
  }

  // ---------------------------------------------------------------
  // 导出
  // ---------------------------------------------------------------
  const api = {
    VERSION: VERSION,
    HUD_STYLE_NOTE: HUD_STYLE_NOTE,
    decodeClock: decodeClock,
    createCoach: createCoach,
    createPracticeSession: createPracticeSession,
    phaseFor: phaseFor,
    PHASE_DEFS: PHASE_DEFS,
    fmtClock: fmtClock,
    reminderText: reminderText,
    buildTemplates: buildTemplates,
    // 便于离线自检：直接看二值化/切分结果
    _internals: { toGray: toGray, binarize: binarize, columnRuns: columnRuns, bboxOf: bboxOf, verticalBands: verticalBands, countHoles: countHoles }
  };

  global.RoundMindPractice = api;

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initPage);
    else initPage();
  }
})(typeof window !== 'undefined' ? window : globalThis);
