function c4ActionLabel(event) {
  return {bomb_pickup: '拾取 C4', bomb_dropped: '掉落 C4', bomb_planted: '安装 C4',
    bomb_defused: '拆除 C4', bomb_exploded: 'C4 爆炸'}[event.action] || 'C4 事件';
}

class RoundReplay {
  constructor(element, readJSON) {
    this.el = element;
    this.readJSON = readJSON;
    this.revision = 0;
    this.viewRevision = 0;
    this.logicalWidth = 720;
    this.logicalHeight = 720;
    this.rafId = null;
    this.timer = null;
    this._lastNeighborKey = null;
    this._dpr = 0;
    this.canvas = element('replay-canvas');
    this.context = this.canvas.getContext('2d');
    this.tick = element('replay-tick');
    this.autoPlayer = true;
    const panels = [['replay-tools-btn','replay-tools'],['replay-inspect','replay-facts']];
    const showPanel = selected => {
      for (const [btn,panel] of panels) {
        element(panel).hidden = selected !== panel;
        element(btn).setAttribute('aria-expanded',String(selected === panel));
      }
      this.render();
    };
    for (const [button,panel] of panels) {
      element(button).onclick = () => showPanel(element(panel).hidden ? panel : null);
    }
    element('replay').addEventListener('keydown', e => {
      const shown = panels.find(([,id]) => !element(id).hidden);
      if (shown && e.key === 'Escape') {
        showPanel(null);
        element(shown[0]).focus();
      }
    });
    if (typeof ResizeObserver === 'function') {
      this.sizeObserver = new ResizeObserver(() => {
        if (this.data && element('replay').classList.contains('active-screen') && !element('replay-controls').hidden) this.render();
      });
      this.sizeObserver.observe(element('replay-3d-host'));
    }
    for (const [id, delta] of [['replay-prev-tick', -1], ['replay-next-tick', 1]]) {
      element(id).onclick = () => {
        if (!this.data) return;
        this.pause();
        const next = Math.max(this.data.live_tick, Math.min(this.data.end_tick, Number(this.tick.value) + delta));
        this.seek(next, next === this.event?.tick ? this.event : null);
      };
    }
    element('open-replay').onclick = () => this.open(
      Number(element('round_number').value) || this.rounds[0], null, true, null, element('player').value);
    element('replay-fullscreen').onclick = async () => {
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await element('replay').requestFullscreen();
      } catch {
        element('replay-status').textContent = '此窗口暂不支持全屏回放。';
      }
    };
    document.addEventListener('fullscreenchange', () => {
      const button=element('replay-fullscreen');
      button.title = document.fullscreenElement ? '退出全屏' : '全屏回放';
      button.setAttribute('aria-label',button.title);
      requestAnimationFrame(()=>this.render());
    });
    element('replay-round').onchange = event => this.open(Number(event.target.value), null, false);
    element('replay-player').onchange = () => {
      this.autoPlayer = !element('replay-player').value;
      this._lastNeighborKey = null;
      this.render();
    };
    element('replay-trails').onchange = () => this.render();
    element('replay-layer').onchange = () => this.loadLayer();
    element('replay-play').onclick = () => this.togglePlayback();
    element('replay-effects-toggle').onchange = () => this.render();
    element('replay-view').onchange = () => this.changeView();
    element('follow-lens').onchange = () => this.render();
    element('replay-3d-cut').oninput = () => this.render();
    element('replay-3d-reset').onclick = () => {
      this.view3d?.reset();
      this.render();
    };
    this.mirrorEnabled = false;
    this.mirrorCamera = false;
    this.reversePlayback = false;
    if (element('replay-3d-mirror')) {
      element('replay-3d-mirror').onclick = () => {
        this.mirrorEnabled = !this.mirrorEnabled;
        if (!this.mirrorEnabled) {
          this.mirrorCamera = false;
          this.reversePlayback = false;
        }
        this.syncMirrorControls();
        this.render();
      };
      element('replay-3d-mirror-mode').onchange = () => {
        this.syncMirrorControls();
        this.render();
      };
      element('replay-3d-mirror-cam').onclick = () => {
        this.mirrorCamera = !this.mirrorCamera;
        this.syncMirrorControls();
        this.render();
      };
      element('replay-3d-rev-play').onclick = () => {
        this.reversePlayback = !this.reversePlayback;
        element('replay-3d-rev-play').setAttribute('aria-pressed', String(this.reversePlayback));
        element('replay-3d-rev-play').textContent = this.reversePlayback ? '方向：倒放' : '倒放时间轴';
      };
    }
    element('replay-position-load').onclick = () => this.loadPositionEvidence();
    element('replay-pro-load').onclick = () => this.loadProfessionalScenes();
    element('replay-pro-population').onchange = () => this.loadProfessionalScenes();
    element('replay-pro-patch').onchange = () => this.loadProfessionalScenes();
    element('replay-position-kind').onchange = () => {
      this.renderPositionEvidence();
      this.render();
    };
    element('replay-moment').onchange = event => {
      this.pause();
      const selected = this.moments[event.target.value];
      if (selected?.actor_id && this.autoPlayer && this.data.players[selected.actor_id]) {
        this.el('replay-player').value=selected.actor_id;
      }
      this.seek(selected?.tick ?? Number(this.tick.value), selected);
    };
    this.tick.oninput = () => {
      this.pause();
      this.seek(Number(this.tick.value));
    };
    window.addEventListener('resize', () => {
      if (!this.el('replay').hidden && this.data) {
        this._dpr = 0;
        this.render();
      }
    });
    document.addEventListener('keydown', event => this.handleKeydown(event));
  }

  handleKeydown(event) {
    if (!this.el('replay').classList.contains('active-screen') || this.el('replay').hidden || this.el('replay-controls').hidden || !this.data) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const active = document.activeElement;
    const tag = active?.tagName;
    if (tag === 'SUMMARY' || tag === 'TEXTAREA' || tag === 'SELECT' || active?.isContentEditable) return;
    if (tag === 'INPUT' && !['range', 'checkbox', 'button'].includes(active.type)) return;

    if (event.code === 'Space') {
      if (tag === 'BUTTON' || active?.type === 'checkbox') return;
      event.preventDefault();
      this.togglePlayback();
      return;
    }
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      if (active === this.tick) return;
      event.preventDefault();
      this.pause();
      const step = event.shiftKey ? 1 : (this.data.sample_step || 8);
      const delta = event.key === 'ArrowLeft' ? -step : step;
      const next = Math.max(this.data.live_tick, Math.min(this.data.end_tick, Number(this.tick.value) + delta));
      this.seek(next, next === this.event?.tick ? this.event : null);
      return;
    }
    if (/^[0-9]$/.test(event.key) && active !== this.tick) {
      const select = this.el('replay-player');
      const idx = event.key === '0' ? 10 : Number(event.key);
      if (idx >= 1 && idx < select.options.length) {
        event.preventDefault();
        select.selectedIndex = idx;
        this.autoPlayer = false;
        this._lastNeighborKey = null;
        this.render();
      }
    }
  }

  syncCanvasScale() {
    const dpr = Math.min(Math.max(window.devicePixelRatio || 1, 1), 2);
    const targetW = Math.round(this.logicalWidth * dpr);
    const targetH = Math.round(this.logicalHeight * dpr);
    if (this.canvas.width !== targetW || this.canvas.height !== targetH || this._dpr !== dpr) {
      this.canvas.width = targetW;
      this.canvas.height = targetH;
      this._dpr = dpr;
    }
    this.context.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  setMatch(result) {
    this.pause();
    ++this.revision;
    ++this.viewRevision;
    this.view3d?.dispose();
    this.view3d = null;
    this.viewAssetRequest = null;
    this.geometry3d = result.geometry;
    this.mapId = result.map;
    this.mirrorEnabled = false;
    this.mirrorCamera = false;
    this.reversePlayback = false;
    this.syncMirrorControls();
    this.el('replay-view').value = '2d';
    this.el('replay-3d-controls').hidden = true;
    this.el('replay-3d-host').hidden = true;
    this.canvas.hidden = false;
    this.matchId = result.id;
    this.autoPlayer = true;
    this.el('replay-player').replaceChildren();
    this.el('player-strip').hidden = true;
    this.el('view-notice').hidden = true;
    this.rounds = result.replay_rounds || [];
    this.radar = result.radar;
    this.data = null;
    this.effects = null;
    this.image = null;
    this.event = null;
    this._lastNeighborKey = null;
    this.syncPositionEvidence();
    this.el('replay').hidden = true;
    this.el('replay-controls').hidden = true;
    this.el('replay-round').replaceChildren(...this.rounds.map(n => new Option(`第 ${n} 回合`, n)));
    const layer = this.el('replay-layer');
    layer.replaceChildren(...(this.radar?.layers || []).map(item =>
      new Option({default: '上层', lower: '下层'}[item.id] ?? item.id, item.id)));
    this.el('replay-layer-label').hidden = layer.options.length <= 1;
    if (layer.options.length) this.loadLayer();
  }

  available(round) {
    return this.rounds?.includes(round) ?? false;
  }

  async changeView() {
    const revision = ++this.viewRevision;
    const mode = this.el('replay-view').value;
    const controls = this.el('replay-3d-controls');
    const host = this.el('replay-3d-host');
    const status = this.el('replay-3d-status');
    controls.hidden = mode === '2d';
    this.el('player-strip').hidden = true;
    const notice = this.el('view-notice');
    notice.hidden = mode === '2d';
    this.el('replay-3d-status').hidden = mode === '2d';
    this.el('replay-trails').closest('label').hidden = mode !== '2d';
    this.el('replay-layer-label').hidden = mode !== '2d' || this.el('replay-layer').options.length <= 1;
    const fallback = message => {
      this.el('replay-view').value='2d';
      controls.hidden=true;
      host.hidden=true;
      this.canvas.hidden=false;
      this.el('replay-trails').closest('label').hidden=false;
      this.el('replay-layer-label').hidden=this.el('replay-layer').options.length<=1;
      this.el('player-strip').hidden=true;
      this.reversePlayback=false;
      this.syncMirrorControls();
      status.textContent=message;
      notice.textContent=message+' 已切回 2D。';
      notice.hidden=false;
      this.render();
    };
    host.hidden = true;
    this.canvas.hidden = false;
    if (mode === '2d') {
      this.reversePlayback = false;
      this.syncMirrorControls();
      this.render();
      return;
    }
    this.el('replay-3d-cut').disabled = true;
    this.el('replay-3d-reset').disabled = true;
    if (!this.geometry3d) {
      fallback('本机没有这张地图的 3D 网格。');
      return;
    }
    notice.textContent=status.textContent='正在加载 3D 场景…';
    try {
      if (!this.view3d) {
        this.viewAssetRequest ??= Promise.all([
          import('/replay3d.mjs'),
          fetch(`/api/analysis/${this.matchId}/mesh`).then(response => {
            if (!response.ok) throw new Error('本机地图网格读取失败。');
            return response.arrayBuffer();
          })
        ]);
        const [{Replay3D}, buffer] = await this.viewAssetRequest;
        if (revision !== this.viewRevision) return;
        this.view3d = new Replay3D(host, buffer, this.mapId);
        const cut = this.el('replay-3d-cut');
        cut.min = Math.floor(this.view3d.bounds.min.z);
        cut.max = Math.ceil(this.view3d.bounds.max.z) + 1;
        cut.value = cut.max;
      }
      await this.view3d.surfacesReady;
      if (revision !== this.viewRevision) return;
      host.hidden = false;
      this.canvas.hidden = true;
      this.el('lens-row').hidden = mode !== 'follow';
      this.el('replay-3d-cut').disabled = mode === 'pov';
      this.el('replay-3d-reset').disabled = mode !== 'orbit';
      this.syncMirrorControls();
      this.render();
    } catch (error) {
      if (revision !== this.viewRevision) return;
      this.viewAssetRequest = null;
      fallback(error.message || '3D 场景无法显示。');
    }
  }

  syncMirrorControls() {
    const btn = this.el('replay-3d-mirror');
    if (!btn) return;
    btn.setAttribute('aria-pressed', String(this.mirrorEnabled));
    this.el('replay-3d-mirror-mode-wrap').hidden = !this.mirrorEnabled;
    this.el('replay-3d-mirror-cam').hidden = !this.mirrorEnabled;
    this.el('replay-3d-rev-play').hidden = !this.mirrorEnabled;
    this.el('replay-mirror-hud').hidden = !this.mirrorEnabled || this.el('replay-view').value === '2d';
    this.el('replay-3d-mirror-cam').setAttribute('aria-pressed', String(this.mirrorCamera));
    const revBtn = this.el('replay-3d-rev-play');
    if (revBtn) {
      revBtn.setAttribute('aria-pressed', String(this.reversePlayback));
      revBtn.textContent = this.reversePlayback ? '方向：倒放' : '倒放时间轴';
    }
    this.view3d?.setMirrorConfig({
      enabled: this.mirrorEnabled,
      mode: this.el('replay-3d-mirror-mode').value,
      mirrorCamera: this.mirrorCamera,
    });
  }

  draw3D(tick, states) {
    if (!this.view3d || this.el('replay-3d-host').hidden) return;
    const mode = this.el('replay-view').value;
    const select = this.el('replay-player');
    if (mode !== 'orbit' && !select.value) {
      const live = id => states.find(s => s[0] === id && s[2]);
      const best = live(this.event?.actor_id) || live(this.el('player').value) || states.find(s => s[2]);
      if (best) select.value=best[0];
      this.autoPlayer = true;
    }
    const player = select.value;
    const effects = this.el('replay-effects-toggle').checked ? this.activeEffects(tick) : [];
    this.view3d.lensRange = Number(this.el('follow-lens').value);
    const visible = this.view3d.frame({mode, player, states, names: this.data.players, effects, lines: this.positionLines(),
      cut: Number(this.el('replay-3d-cut').value), eventPosition: this.event?.victim_position ?? this.event?.position,
      roundFrames: this.data.frames, tick, activeEvent: this.event,
      roundMoments: this.data.moments || []});
    if (this.mirrorEnabled) {
      this.el('col-mirror-plane').textContent = this.view3d.describeMirrorPlane();
    }
    this.el('replay-3d-crosshair').hidden = mode !== 'pov' || !visible;
    const {version_status: version, patch, demo_patch: demo} = this.geometry3d;
    const reference = version === 'same' ? `网格与录像补丁一致（${patch}）`
      : version === 'different' ? `网格 ${patch} / 录像 ${demo}，版本不同` : '网格补丁未核对';
    const row = states.find(state => state[0] === player);
    const eye = Math.round(64 - 18 * (Number.isFinite(row?.[10]) ? row[10] : 0));
    const view = {orbit: '自由观察', follow: '跟随玩家', pov: `重建玩家视角（相机高 ${eye} 单位）`}[mode];
    const label = mode === 'orbit' ? '' : visible && row
      ? ` · ${this.name(player)} · ${row[8] ?? '—'} HP${row[9] ? ` · ${row[9]}` : ''}`
      : player ? ' · 该 tick 缺少可用的玩家视角采样' : ' · 请在「关注玩家」选择玩家';
    const msg = mode === 'follow' && this.view3d.followNotice
      ? this.view3d.followNotice
      : mode !== 'orbit' && !visible ? (player ? '当前没有选手视角采样' : '此刻没有可跟随的选手') : '';
    const notice=this.el('view-notice');
    if (notice.textContent !== msg) notice.textContent=msg;
    notice.hidden=!msg;
    const strip=this.el('player-strip');
    strip.hidden=mode==='orbit'||!row||!visible;
    if (!strip.hidden) {
      const line=[this.name(player), row[8]!=null ? row[8]+' HP' : null,row[9]].filter(Boolean).join('     ');
      if (strip.textContent!==line) strip.textContent=line;
      strip.dataset.team=row[1];
    }
    const text = view + (msg ? ' · ' + msg : label) + ' · ' + reference;
    const status = this.el('replay-3d-status');
    if (status.textContent !== text) status.textContent = text;
  }

  loadLayer() {
    this.layer = this.radar?.layers.find(item => item.id === this.el('replay-layer').value);
    if (!this.layer) return;
    const image = new Image();
    this.image = image;
    const redraw = () => { if (this.image === image && this.data) this.render(); };
    image.onload = redraw;
    image.onerror = redraw;
    image.src = this.layer.url;
    redraw();
  }

  async open(round, moment, focus = true, killId = null, playerId = null) {
    round = Number(round);
    this.pause();
    const revision = ++this.revision;
    this.el('replay').hidden = false;
    window.activatePanel?.('replay');
    const status = this.el('replay-status');
    if (focus) {
      this.el('replay-title').focus({preventScroll: true});
      this.el('replay').scrollIntoView({block: 'nearest'});
    }
    if (!this.available(round)) {
      this.el('replay-controls').hidden = true;
      status.textContent = '此回合还没有复盘采样。可以重新导入原 Demo。';
      return;
    }
    const changedRound = this.data?.round !== round;
    this.el('replay-round').value = round;
    if (this.data?.round !== round || this.effects === null) {
      this.el('replay-controls').hidden = true;
      status.textContent = '正在读取本回合的玩家位置…';
      try {
        const base = `/api/analysis/${this.matchId}`;
        const [data, effects] = await Promise.all([
          fetch(`${base}/replay/${round}`).then(this.readJSON),
          fetch(`${base}/effects/${round}`).then(this.readJSON).catch(() => null)
        ]);
        if (revision !== this.revision) return;
        this.data = data;
        this.effects = effects;
        this._lastNeighborKey = null;
      } catch (error) {
        if (revision === this.revision) status.textContent = error.message;
        return;
      }
    }
    this.el('replay-controls').hidden = false;
    this.tick.min = this.data.live_tick;
    this.tick.max = this.data.end_tick;
    this.moments = this.data.moments.filter(e => e.kind === 'kills' || e.action === 'detonate' || e.action === 'start');
    this.el('replay-moment').replaceChildren(new Option('关键事件', ''), ...this.moments.map((e, index) =>
      new Option(`${this.seconds(e.tick)} 秒 · ${this.eventLabel(e)}`, index)));
    const player = this.el('replay-player');
    const keep = playerId || (this.autoPlayer && changedRound ? '' : player.value) || this.el('player').value;
    if (playerId) this.autoPlayer=false;
    if (changedRound) this.fillTimeline();
    player.replaceChildren(new Option('自动选择', ''), ...Object.entries(this.data.players).map(([id, name]) =>
      new Option(name, id)));
    player.value = Object.hasOwn(this.data.players, keep) ? keep : '';
    if (killId !== null) moment = this.moments.find(event => event.kind === 'kills' && event.id === killId);
    const targetTick = moment?.tick != null
      ? Math.max(this.data.live_tick, Math.min(this.data.end_tick, Number(moment.tick)))
      : this.data.live_tick;
    this.seek(targetTick, moment);
    if (killId !== null && !moment) status.textContent = '此回合没有对应的击杀事件。';
  }

  name(id) {
    return this.data?.players?.[id] || '未知玩家';
  }

  eventLabel(event) {
    if (event.label) return event.label;
    if (event.kind === 'c4') return c4ActionLabel(event);
    if (event.kind === 'context') return '阵型或残局采样';
    if (event.kind === 'shots') return `开枪 · ${this.name(event.actor_id)} · ${event.weapon}`;
    if (event.kind === 'kills' || event.kind === 'damage') {
      const type = event.kind === 'kills' ? '击杀' : '伤害';
      return `${type} · ${this.name(event.actor_id)} → ${this.name(event.victim_id)} · ${event.weapon}`;
    }
    const name = {smokegrenade: '烟雾弹', flashbang: '闪光弹', fire: '燃烧弹', hegrenade: '高爆手雷',
      decoy: '诱饵弹'}[event.type] || event.weapon || '事件';
    const action = {throw: '投掷', start: '生效', detonate: '爆开', blind: '受闪', end: '结束'}[event.action] || '';
    return event.actor_id ? `${name}${action} · ${this.name(event.actor_id)}` : `${name}${action}`;
  }

  seconds(tick) {
    return ((tick - this.data.live_tick) / this.data.tick_rate).toFixed(2);
  }

  displayTime(tick) {
    const hs = Math.max(0,Math.round((tick-this.data.live_tick)*100/this.data.tick_rate));
    const two=n=>String(n).padStart(2,'0');
    return two(Math.floor(hs/6000))+':'+two(Math.floor(hs/100)%60)+'.'+two(hs%100);
  }

  fillTimeline() {
    const markers=this.el('time-markers');
    this.el('time-total').textContent=this.displayTime(this.data.end_tick);
    markers.replaceChildren();
    const span=Math.max(1,this.data.end_tick-this.data.live_tick);
    for (const m of this.moments) {
      if (m.kind!=='kills' || m.tick < this.data.live_tick || m.tick>this.data.end_tick) continue;
      const marker=document.createElement('i');
      marker.style.left=(m.tick-this.data.live_tick)/span*100+'%';
      markers.append(marker);
    }
  }

  seek(tick, event = null) {
    this.tick.value = Math.round(tick);
    this.tick.style.setProperty('--played', (this.tick.value-this.tick.min)/Math.max(1,this.tick.max-this.tick.min)*100+'%');
    if (this.event !== event) this._lastNeighborKey = null;
    this.event = event;
    const index = event ? this.moments.findIndex(e => e.kind === event.kind && e.id === event.id) : -1;
    this.el('replay-moment').value = index < 0 ? '' : index;
    this.render();
  }

  pause() {
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.timer !== null) {
      clearInterval(this.timer);
      this.timer = null;
    }
    this.el('replay-play').textContent = '播放';
    this.el('replay-play').dataset.playing='false';
  }

  togglePlayback() {
    if (this.rafId !== null || this.timer !== null) {
      this.pause();
      return;
    }
    if (!this.data) return;
    let playTick = Number(this.tick.value);
    if (!this.reversePlayback && playTick >= this.data.end_tick) playTick = this.data.live_tick;
    else if (this.reversePlayback && playTick <= this.data.live_tick) playTick = this.data.end_tick;
    let previous = performance.now();
    this.el('replay-play').textContent = '暂停';
    this.el('replay-play').dataset.playing='true';

    const step = now => {
      if (!this.data) {
        this.pause();
        return;
      }
      const dt = Math.min(100, Math.max(0, now - previous));
      previous = now;
      const speed = Number(this.el('replay-speed').value) || 1;
      const delta = dt * this.data.tick_rate * speed / 1000;
      playTick = Math.max(this.data.live_tick, Math.min(this.data.end_tick, playTick + (this.reversePlayback ? -delta : delta)));
      const nextInt = Math.floor(playTick);
      if (nextInt !== Number(this.tick.value)) {
        this.seek(nextInt);
      }
      if (this.reversePlayback ? playTick <= this.data.live_tick : playTick >= this.data.end_tick) {
        this.pause();
        return;
      }
      this.rafId = requestAnimationFrame(step);
    };
    this.rafId = requestAnimationFrame(step);
  }

  /**
   * Positions between two samples for the 3D view only, so the camera and players move smoothly. The 2D replay
   * and every evidence label keep showing the recorded sample.
   */
  smoothStates(tick) {
    const {frames, sample_step: step} = this.data;
    let low = 0, high = frames.length;
    while (low < high) {
      const middle = Math.floor((low + high) / 2);
      if (frames[middle][0] <= tick) low = middle + 1;
      else high = middle;
    }
    const before = frames[low - 1], after = frames[low];
    if (!before || !after || after[0] - before[0] > step * 2 || tick === before[0]) return null;
    const t = (tick - before[0]) / (after[0] - before[0]);
    const next = new Map(after[1].map(state => [state[0], state]));
    const lerp = (a, b) => Number.isFinite(a) && Number.isFinite(b) ? a + (b - a) * t : a;
    return before[1].filter(([, , alive, x, y, z]) => alive && [x, y, z].every(Number.isFinite)).map(state => {
      const other = next.get(state[0]);
      if (!other?.[2] || other[1] !== state[1] || Math.hypot(other[3] - state[3], other[4] - state[4]) > 200) return state;
      const turn = Number.isFinite(state[6]) && Number.isFinite(other[6])
        ? state[6] + ((((other[6] - state[6]) % 360) + 540) % 360 - 180) * t : state[6];
      const mixed = [...state];
      for (const index of [3, 4, 5, 7, 10]) mixed[index] = lerp(state[index], other[index]);
      mixed[6] = turn;
      return mixed;
    });
  }

  frameAt(tick) {
    const {frames, sample_step: step} = this.data;
    let low = 0, high = frames.length;
    while (low < high) {
      const middle = Math.floor((low + high) / 2);
      if (frames[middle][0] <= tick) low = middle + 1;
      else high = middle;
    }
    const frame = frames[low - 1];
    return frame && tick - frame[0] < step ? frame : null;
  }

  project(position, bounds, width, height) {
    const [x, y] = position;
    if (this.image?.naturalWidth) {
      return [(x - this.radar.pos_x) / this.radar.scale * width / this.image.naturalWidth,
        (this.radar.pos_y - y) / this.radar.scale * height / this.image.naturalHeight];
    }
    return [width / 2 + (x - bounds.x) * bounds.scale, height / 2 - (y - bounds.y) * bounds.scale];
  }

  fieldBounds(width) {
    let xmin = Infinity, ymin = Infinity, xmax = -Infinity, ymax = -Infinity;
    for (const [, states] of this.data.frames) {
      for (const [, , , x, y] of states) {
        if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
        xmin = Math.min(xmin, x);
        xmax = Math.max(xmax, x);
        ymin = Math.min(ymin, y);
        ymax = Math.max(ymax, y);
      }
    }
    if (!Number.isFinite(xmin)) return {x: 0, y: 0, scale: 1};
    return {x: (xmin + xmax) / 2, y: (ymin + ymax) / 2,
      scale: (width - 56) / Math.max(xmax - xmin, ymax - ymin, 1)};
  }

  drawMarker(position, bounds, color, radius, solid) {
    const {context, logicalWidth, logicalHeight} = this;
    const [x, y] = this.project(position, bounds, logicalWidth, logicalHeight);
    context.beginPath();
    context.arc(x, y, radius, 0, 2 * Math.PI);
    context.fillStyle = color;
    context.strokeStyle = solid ? '#10171e' : color;
    context.lineWidth = 2.5;
    if (solid) context.fill();
    context.stroke();
    return [x, y];
  }

  drawTrails(tick, onLayer) {
    const side = this.el('replay-trails').value;
    if (!side) return;
    const paths = new Map();
    const {context, logicalWidth, logicalHeight} = this;
    const ctPath = new Path2D();
    const tPath = new Path2D();
    let hasCt = false;
    let hasT = false;
    const maxGap = this.data.sample_step;

    for (const [sampleTick, states] of this.data.frames) {
      if (sampleTick > tick) break;
      for (const [id, faction, alive, x, y, z] of states) {
        if (side !== 'both' && side !== faction) continue;
        if (!alive || ![x, y, z].every(Number.isFinite) || !onLayer(z)) {
          paths.delete(id);
          continue;
        }
        const point = this.project([x, y], this.bounds, logicalWidth, logicalHeight);
        const previous = paths.get(id);
        if (previous && sampleTick - previous.tick <= maxGap) {
          if (faction === 'CT') {
            ctPath.moveTo(previous.point[0], previous.point[1]);
            ctPath.lineTo(point[0], point[1]);
            hasCt = true;
          } else {
            tPath.moveTo(previous.point[0], previous.point[1]);
            tPath.lineTo(point[0], point[1]);
            hasT = true;
          }
        }
        paths.set(id, {tick: sampleTick, point});
      }
    }
    if (!hasCt && !hasT) return;
    context.save();
    context.globalAlpha = 0.6;
    context.lineWidth = 2;
    context.lineCap = 'round';
    context.lineJoin = 'round';
    if (hasCt) {
      context.strokeStyle = '#60caff';
      context.stroke(ctPath);
    }
    if (hasT) {
      context.strokeStyle = '#ffc75f';
      context.stroke(tPath);
    }
    context.restore();
  }

  activeEffects(tick) {
    return (this.effects?.effects || []).filter(effect => {
      if (effect.end_tick != null) return effect.tick <= tick && tick < effect.end_tick;
      if (effect.action === 'detonate') return 0 <= tick - effect.tick && tick - effect.tick < 16;
      return effect.tick === tick;
    });
  }

  drawUtilityEffects(tick, states, onLayer) {
    const status = this.el('replay-effects-status');
    if (!this.el('replay-effects-toggle').checked || !this.effects?.available) {
      const msg = this.effects?.available ? '道具图层已关闭。' : '当前回合未加载道具图层。';
      if (status.textContent !== msg) status.textContent = msg;
      return;
    }
    const effects = this.activeEffects(tick);
    const flashed = new Set(effects.filter(effect => effect.action === 'blind').map(effect => effect.victim_id));
    const {context, logicalWidth, logicalHeight} = this;
    const project = point => this.project(point, this.bounds, logicalWidth, logicalHeight);
    const counts = {smokegrenade: 0, fire: 0, detonate: 0, start_only: 0};
    context.save();
    for (const effect of effects) {
      if (effect.action === 'blind' || !effect.position?.every(Number.isFinite) || !onLayer(effect.position[2])) continue;
      const [x, y] = project(effect.position);
      const zone = effect.radius && effect.end_tick != null;
      const edge = zone ? project([effect.position[0] + effect.radius, effect.position[1]])[0] : x + 6;
      const color = effect.type === 'smokegrenade' ? '#b7cad8' : effect.type === 'fire' ? '#ff9a51' : '#ffe36c';
      context.beginPath();
      context.arc(x, y, Math.max(4, Math.abs(edge - x)), 0, 2 * Math.PI);
      context.strokeStyle = color;
      context.fillStyle = color;
      context.lineWidth = 2;
      context.setLineDash(zone ? [5, 4] : []);
      context.globalAlpha = zone ? 0.23 : 0.85;
      context.fill();
      context.globalAlpha = 0.85;
      context.stroke();
      if (zone) ++counts[effect.type];
      else if (effect.action === 'detonate') ++counts.detonate;
      else ++counts.start_only;
    }
    let players = 0;
    context.strokeStyle = '#fff';
    context.setLineDash([]);
    context.globalAlpha = 0.9;
    for (const [id, , , x, y, z] of states) {
      if (!flashed.has(id) || !onLayer(z)) continue;
      const [px, py] = project([x, y]);
      context.beginPath();
      context.arc(px, py, 12, 0, 2 * Math.PI);
      context.stroke();
      ++players;
    }
    context.restore();
    const current = `本层烟 ${counts.smokegrenade} · 火 ${counts.fire} · 受闪 ${players} · 近期爆点 ${counts.detonate}` +
      (counts.start_only ? ` · ${counts.start_only} 条只记录生效起点` : '');
    if (status.textContent !== current) status.textContent = current;
  }

  anchor(states) {
    const chosen = this.el('replay-player').value;
    const event = this.event;
    if (event && (!chosen || chosen === event.victim_id) && (event.kind === 'kills' || event.kind === 'damage')) {
      return {id: event.victim_id, side: event.victim_side, position: event.victim_position};
    }
    if (chosen) {
      const found = states.find(state => state[0] === chosen);
      return found ? {id: found[0], side: found[1], position: found.slice(3, 6)} : {id: chosen};
    }
    if (!event) return null;
    const actor = states.find(state => state[0] === event.actor_id);
    return actor ? {id: actor[0], side: actor[1], position: actor.slice(3, 6)} : {id: event.actor_id};
  }

  renderNeighbors(anchor, states, frameTick) {
    const key = `${this.data?.round}:${frameTick}:${anchor?.id ?? ''}:${anchor?.side ?? ''}:${anchor?.position?.join(',') ?? ''}`;
    if (this._lastNeighborKey === key) return;
    this._lastNeighborKey = key;

    const list = this.el('replay-nearby');
    const status = this.el('replay-anchor');
    list.replaceChildren();
    if (!anchor) {
      status.textContent = '选择关注玩家或一个交火事件。';
      return;
    }
    if (!anchor.side || !anchor.position?.every(Number.isFinite)) {
      status.textContent = `${this.name(anchor.id)}在此刻没有可用位置。`;
      return;
    }
    const [x, y, z] = anchor.position;
    const neighbors = states.filter(([id, side]) => side === anchor.side && id !== anchor.id)
      .map(([id, , , a, b, c]) => ({id, distance: Math.hypot(a - x, b - y, c - z), height: c - z}))
      .sort((a, b) => a.distance - b.distance);
    status.textContent = `${this.name(anchor.id)} · ${neighbors.length} 名队友有存活位置采样`;
    const frag = document.createDocumentFragment();
    for (const neighbor of neighbors.slice(0, 3)) {
      const item = document.createElement('li');
      const height = Math.round(neighbor.height);
      item.textContent = `${this.name(neighbor.id)} · ${Math.round(neighbor.distance)} 单位 · 高差 ${height > 0 ? '+' : ''}${height}`;
      frag.append(item);
    }
    list.append(frag);
  }

  findTrade(death) {
    if (death.kind !== 'kills' || !death.enemy || !death.victim_id || !death.actor_id) return null;
    const last = death.tick + 5 * this.data.tick_rate;
    return this.data.moments.find(event =>
      event.kind === 'kills' && event.enemy && event.tick > death.tick && event.tick <= last &&
      event.victim_id === death.actor_id && event.side === death.victim_side &&
      event.actor_id && event.actor_id !== death.victim_id);
  }

  coveringFlash(id, tick) {
    if (!id) return null;
    return this.data.moments.findLast(event =>
      event.action === 'blind' && event.victim_id === id && event.tick <= tick &&
      Number.isFinite(event.blind_seconds) && (tick - event.tick) / this.data.tick_rate < event.blind_seconds);
  }

  renderCombatEvidence() {
    if (this.evidenceEvent === this.event && this.evidenceRound === this.data) return;
    this.evidenceEvent = this.event;
    this.evidenceRound = this.data;
    const event = this.event;
    const panel = this.el('replay-combat');
    panel.hidden = !event || !['kills', 'damage'].includes(event.kind);
    if (panel.hidden) return;
    const tradeLabel = this.el('replay-trade');
    const jump = this.el('replay-trade-jump');
    const trade = this.findTrade(event);
    tradeLabel.hidden = event.kind !== 'kills' || !event.enemy || !event.actor_id || !event.victim_id;
    jump.hidden = !trade;
    if (trade) {
      const delay = ((trade.tick - event.tick) / this.data.tick_rate).toFixed(2);
      tradeLabel.textContent = `${this.name(trade.actor_id)}在 ${delay} 秒后击杀原击杀者。`;
      jump.onclick = () => this.seek(trade.tick, trade);
    } else if (!tradeLabel.hidden) {
      tradeLabel.textContent = '在阵亡后 5 秒或回合结束前，没有记录到队友击杀原击杀者。';
    }
    const flashes = this.el('replay-flashes');
    flashes.replaceChildren();
    if (event.flash_assist && event.assister_id) {
      const item = document.createElement('li');
      item.textContent = `游戏记录的闪光助攻 · ${this.name(event.assister_id)}`;
      flashes.append(item);
    }
    for (const id of new Set([event.actor_id, event.victim_id])) {
      const flash = this.coveringFlash(id, event.tick);
      if (!flash) continue;
      const elapsed = ((event.tick - flash.tick) / this.data.tick_rate).toFixed(2);
      const item = document.createElement('li');
      item.textContent = `${this.name(id)}在 ${elapsed} 秒前被 ${this.name(flash.actor_id)} 的闪光影响（tick ${flash.tick}）。按记录的 ${flash.blind_seconds.toFixed(2)} 秒估算，受闪时段与这次交火重叠。`;
      flashes.append(item);
    }
    panel.hidden = tradeLabel.hidden && flashes.children.length === 0;
  }

  syncPositionEvidence() {
    const kill = this.event?.kind === 'kills' && this.event.enemy ? this.event : null;
    this.el('replay-position').hidden = !kill;
    if (this.positionEvent === kill) return;
    this.positionEvent = kill;
    this.positionData = null;
    this.el('replay-position-load').disabled = false;
    this.el('replay-position-status').textContent = '';
    this.el('replay-position-results').hidden = true;
    this.el('replay-position-kind').value = 'support';
    this.el('replay-pro').hidden = !kill;
    this.el('replay-pro-load').disabled = false;
    this.el('replay-pro-status').textContent = '';
    this.el('replay-pro-scenes').replaceChildren();
  }

  async loadProfessionalScenes() {
    const kill = this.positionEvent;
    if (!kill) return;
    const match = this.matchId;
    const button = this.el('replay-pro-load');
    const samePopulation = this.el('replay-pro-population').checked;
    const samePatch = this.el('replay-pro-patch').checked;
    const request = this.proRequest = (this.proRequest || 0) + 1;
    const status = this.el('replay-pro-status');
    const scenes = this.el('replay-pro-scenes');
    button.disabled = true;
    status.textContent = '正在查找本机职业片段…';
    scenes.replaceChildren();
    const current = () => this.matchId === match && this.positionEvent === kill &&
      this.proRequest === request;
    try {
      const data = await this.readJSON(await fetch(`/api/analysis/${match}/professional/${kill.id}?same_population=${samePopulation}&same_patch=${samePatch}`));
      if (!current()) return;
      status.textContent = {
        no_catalog: '本机职业样本库还没有授权录像。',
        missing_population: '当前事件的人数采样不完整，无法按相同人数筛选。',
        missing_patch: '当前录像缺少补丁版本，无法按相同补丁筛选。',
        no_map_samples: '这张地图暂无已登记的职业录像。',
        no_similar_scenes: '目前没有满足条件且可回放的职业片段。',
        unsupported_scene: '需要有双方坐标的敌方枪械击杀。',
        ok: `找到 ${data.scenes.length} 个可回放片段，每位选手保留一个。`
      }[data.status];
      if (data.population) {
        status.textContent += ` 当前事件 tick 存活人数 T ${data.population.T} / CT ${data.population.CT}。`;
      }
      const flashText = flashes => {
        const labels = {active: '受闪时段内', no_overlap: '未见受闪时段重叠', unknown: '受闪数据不足'};
        return `击杀者${labels[flashes?.actor] || labels.unknown}，阵亡者${labels[flashes?.victim] || labels.unknown}`;
      };
      status.textContent += ' ' + flashText(data.flashes) + '。';
      const frag = document.createDocumentFragment();
      for (const scene of data.scenes) {
        const item = document.createElement('li');
        const link = document.createElement('a');
        link.href = '/?' + new URLSearchParams({
          match: scene.digest, round: scene.round, kill: scene.kill_id, player: scene.player_id
        });
        link.target = '_blank';
        link.rel = 'noopener';
        link.textContent = `${scene.player} · ${scene.team} #${scene.team_rank} 对 ${scene.opponent} #${scene.opponent_rank} · 第 ${scene.round} 回合`;
        const version = {same: '同版本', different: '不同版本', unknown: '版本未知'}[scene.version];
        const rank = scene.player_rank ? ` · ${scene.player_rank.year} 年度 #${scene.player_rank.rank}` : '';
        const source = document.createElement('a');
        source.href = scene.match_url;
        source.target = '_blank';
        source.rel = 'noopener noreferrer';
        source.textContent = '比赛来源';
        item.append(link, ` · ${scene.played_on} · ${version}${rank} · 位置差 ${Math.round(scene.shooter_gap)} / ${Math.round(scene.target_gap)} 单位 · `, source);
        item.append(scene.population
          ? ` · 事件 tick 存活 T ${scene.population.T} / CT ${scene.population.CT}`
          : ' · 人数采样不完整');
        item.append(' · ' + flashText(scene.flashes));
        const explanation = document.createElement('small');
        explanation.textContent = ` · 地图、阵营、枪械、首杀状态匹配 · 职业排名权重 ×${scene.rank_weight} · 经济、队伍路线和意图未参与匹配`;
        item.append(explanation);
        frag.append(item);
      }
      scenes.append(frag);
    } catch (error) {
      if (current()) status.textContent = error.message;
    } finally {
      if (current()) button.disabled = false;
    }
  }

  async loadPositionEvidence() {
    const kill = this.positionEvent;
    if (!kill) return;
    const match = this.matchId;
    const status = this.el('replay-position-status');
    const button = this.el('replay-position-load');
    button.disabled = true;
    status.textContent = '正在检查地图中的直线路径…';
    try {
      const data = await this.readJSON(await fetch(`/api/analysis/${match}/position/${kill.id}`));
      if (this.matchId !== match || this.positionEvent !== kill) return;
      this.positionData = data;
      this.renderPositionEvidence();
      this.render();
    } catch (error) {
      if (this.matchId === match && this.positionEvent === kill) status.textContent = error.message;
    } finally {
      if (this.matchId === match && this.positionEvent === kill) button.disabled = false;
    }
  }

  positionLines() {
    if (this.positionData?.status !== 'ready') return [];
    const kind = this.el('replay-position-kind').value;
    return this.positionData.lines.filter(line => kind === 'all' || line.kind === 'duel' || line.kind === kind);
  }

  renderPositionEvidence() {
    const data = this.positionData;
    if (!data) return;
    const ready = data.status === 'ready';
    this.el('replay-position-results').hidden = !ready;
    const status = this.el('replay-position-status');
    if (!ready) {
      const messages = {
        missing_geometry: '本机还没有这张地图的碰撞模型。',
        missing_positions: '此事件缺少完整的双方坐标。',
        geometry_unavailable: '碰撞模型或 Awpy 组件读取失败。',
        unsupported_kill: '静态直线分析适用于枪械敌方击杀。'
      };
      status.textContent = messages[data.status] || '此事件没有可用的地图射线。';
      return;
    }
    const {asset} = data;
    const version = {
      same: `网格与录像补丁相同（${asset.patch}）。`,
      different: `参考网格 ${asset.patch}，录像补丁 ${asset.demo_patch}。版本不同，结果仅供参考。`,
      unknown: '网格与录像的版本未能核对，结果仅供参考。'
    };
    status.textContent = `tick ${data.tick} · ${version[asset.version_status]}` +
      (data.snapshot_available ? '' : ' 缺少该 tick 的其他玩家采样，只计算击杀双方。');
    const labels = {clear: '通畅', mixed: '部分通畅', blocked: '受阻', unknown: '无法判断'};
    const kinds = {duel: '交火', support: '队友方向', exposure: '其他敌人方向'};
    const list = this.el('replay-position-lines');
    const frag = document.createDocumentFragment();
    for (const line of this.positionLines()) {
      const item = document.createElement('li');
      const yaw = line.yaw_gap == null ? '' : ` · 与朝向相差 ${Math.round(line.yaw_gap)}°`;
      const smoke = (line.smoke_overlaps || []).map(overlap => {
        const effect = data.smokes?.find(candidate => candidate.id === overlap.id);
        return `${this.name(effect?.actor_id)} 的烟 ${overlap.rays}/${line.tested_rays}`;
      });
      item.textContent = `${kinds[line.kind]} · ${this.name(line.source_id)} → ${this.name(line.target_id)} · ` +
        `${labels[line.state]}（${line.clear_rays}/${line.tested_rays}） · ${Math.round(line.distance)} 单位${yaw}` +
        (smoke.length ? ` · 参考烟区相交 ${smoke.join('、')}` : '');
      frag.append(item);
    }
    list.replaceChildren(frag);
  }

  drawPositionEvidence(onLayer) {
    const {context, logicalWidth, logicalHeight} = this;
    const colors = {clear: '#54efa5', mixed: '#ffb75f', blocked: '#ff7f9e'};
    const lines = this.positionLines();
    if (!lines.length) return;
    context.save();
    context.setLineDash([7, 5]);
    context.lineWidth = 2.5;
    for (const line of lines) {
      if (!colors[line.state] || !onLayer(line.source[2]) || !onLayer(line.target[2])) continue;
      const from = this.project(line.source, this.bounds, logicalWidth, logicalHeight);
      const to = this.project(line.target, this.bounds, logicalWidth, logicalHeight);
      context.beginPath();
      context.moveTo(...from);
      context.lineTo(...to);
      context.strokeStyle = colors[line.state];
      context.stroke();
    }
    context.restore();
  }

  render() {
    if (!this.data) return;
    this.syncPositionEvidence();
    const tick = Number(this.tick.value);
    const frame = this.frameAt(tick);
    const states = (frame?.[1] || []).filter(([, , alive, x, y, z]) =>
      alive && [x, y, z].every(Number.isFinite));
    const {context, canvas, logicalWidth, logicalHeight} = this;
    const hasRadar = Boolean(this.image?.naturalWidth);
    if (!hasRadar && this.boundsFor !== this.data) {
      this.bounds = this.fieldBounds(logicalWidth);
      this.boundsFor = this.data;
    }
    const onLayer = z => !hasRadar ||
      (z >= (this.layer.z_min ?? -Infinity) && z < (this.layer.z_max ?? Infinity));
    const anchor = this.anchor(states);

    if (!canvas.hidden) {
      this.syncCanvasScale();
      context.clearRect(0, 0, logicalWidth, logicalHeight);
      if (hasRadar) context.drawImage(this.image, 0, 0, logicalWidth, logicalHeight);
      this.drawTrails(tick, onLayer);
      this.drawUtilityEffects(tick, states, onLayer);
      this.drawPositionEvidence(onLayer);
      context.font = '12px system-ui';
      for (const [id, side, , x, y, z, yaw] of states) {
        if (!onLayer(z)) continue;
        const color = side === 'CT' ? '#60caff' : '#ffc75f';
        const [px, py] = this.drawMarker([x, y], this.bounds, color, id === anchor?.id ? 8 : 6, true);
        if (Number.isFinite(yaw)) {
          const angle = yaw * Math.PI / 180;
          context.beginPath();
          context.moveTo(px, py);
          context.lineTo(px + 18 * Math.cos(angle), py - 18 * Math.sin(angle));
          context.strokeStyle = color;
          context.stroke();
        }
        context.lineWidth = 3;
        context.strokeStyle = '#10171e';
        context.strokeText(this.name(id), px + 10, py - 9, 120);
        context.fillStyle = '#fff';
        context.fillText(this.name(id), px + 10, py - 9, 120);
      }
      const position = this.event?.victim_position ?? this.event?.position;
      if (position?.every(Number.isFinite) && onLayer(position[2])) {
        this.drawMarker(position, this.bounds, '#ff7997', 11, false);
      }
    }

    const version = this.radar?.asset_version ? ` ${this.radar.asset_version}` : '';
    const status = (hasRadar ? `本机雷达底图${version}` : '世界坐标俯视，无底图') +
      (this.event ? ` · ${this.eventLabel(this.event)}` : '');
    if (this.el('replay-status').textContent !== status) this.el('replay-status').textContent = status;
    const clockText = this.displayTime(tick);
    this.el('replay-clock').title='tick '+tick;
    if (this.el('replay-clock').textContent !== clockText) this.el('replay-clock').textContent = clockText;
    const sampleText = frame
      ? `采样 tick ${frame[0]} · ${states.length} 名玩家有存活位置` : '此时段没有玩家位置采样';
    if (this.el('replay-sample').textContent !== sampleText) this.el('replay-sample').textContent = sampleText;
    this.renderNeighbors(anchor, states, frame?.[0] ?? -1);
    this.renderCombatEvidence();
    this.draw3D(tick, this.smoothStates(tick) ?? states);
  }
}
