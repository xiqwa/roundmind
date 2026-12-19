const sequenceNames = {
  flash_contact: '闪光与队友交火', double_flash: '双闪衔接',
  smoke_fire: '烟火时段重叠', double_he: '双雷集中'
};
const sequenceEvidenceNames = {
  flash_throw: '闪光投掷', flash_detonate: '闪光爆开', blind: '敌方受闪', team_blind: '队友受闪',
  first_blind: '首次受闪', second_blind: '再次受闪', followup_shot: '队友开枪',
  followup_damage: '队友造成伤害', followup_kill: '队友击杀', utility_throw: '投掷',
  effect_start: '道具生效', he_detonate: 'HE 爆开', he_damage: 'HE 对敌伤害'
};

class CoordinationReport {
  constructor(element, readJSON, replay, filterParams) {
    this.el = element;
    this.readJSON = readJSON;
    this.replay = replay;
    this.filterParams = filterParams;
    this.revision = 0;
    element('open-coordination').onclick = () => {
      if (element('coordination').hidden) {
        element('coordination').hidden = false;
        this.load();
      }
      window.activatePanel?.('coordination');
      element('coordination-title').focus({preventScroll:true});
    };
    element('coordination-team').onchange = () => this.load();
    element('coordination-kind').onchange = () => this.renderRows();
    element('filters').addEventListener('change', event => {
      if (event.target.id !== 'weapon' && !element('coordination').hidden) this.load();
    });
  }

  setMatch(match) {
    ++this.revision;
    this.matchId = match.id;
    this.names = new Map(match.players.map(player => [player.id, player.name]));
    this.data = null;
    this.el('coordination').hidden = true;
    this.el('coordination-team').value = '';
    this.el('coordination-kind').value = '';
  }

  async load() {
    if (!this.matchId) return;
    const revision = ++this.revision;
    const params = this.filterParams();
    params.delete('weapon');
    const team = this.el('coordination-team').value;
    if (team) params.set('team', team);
    this.data = null;
    this.el('coordination-status').textContent = '正在查找当前筛选的多人道具事件…';
    this.el('coordination-totals').textContent = '';
    this.el('coordination-rows').replaceChildren();
    try {
      const data = await this.readJSON(await fetch(`/api/analysis/${this.matchId}/coordination?${params}`));
      if (revision !== this.revision) return;
      this.data = data;
      const {he_coverage: he} = data;
      this.el('coordination-status').textContent = data.available
        ? `HE 对敌伤害关联覆盖 ${he.linked}/${he.damage} 条，组合展示有记录的时段与位置。`
        : '该缓存没有道具事件。可重新导入原 Demo。';
      this.renderRows();
    } catch (error) {
      if (revision === this.revision) this.el('coordination-status').textContent = error.message;
    }
  }

  name(id) {
    return this.names.get(id) ?? '未知玩家';
  }

  seconds(ticks) {
    return `${(ticks / this.data.tick_rate).toFixed(2)} 秒`;
  }

  describe(row) {
    if (row.kind === 'flash_contact') {
      const times = row.followups.map(item =>
        `${this.name(item.id)} +${this.seconds(item.delay_ticks)} · ${item.hp} HP${item.killed ? ' · 击杀' : ''}`);
      return `目标 ${this.name(row.target_id)} · ${times.join(' / ')}`;
    }
    if (row.kind === 'double_flash') {
      const window = row.overlap_ticks ? `重叠 ${this.seconds(row.overlap_ticks)}`
        : row.gap_ticks ? `间隔 ${this.seconds(row.gap_ticks)}` : '时段相接';
      return `${this.name(row.target_id)} · 两次受闪相差 ${this.seconds(row.delta_ticks)} · ${window}`;
    }
    const area = `相差 ${this.seconds(row.delta_ticks)} · 落点距离 ${Math.round(row.distance)} 单位`;
    if (row.kind === 'smoke_fire') return `${area} · 生效重叠 ${this.seconds(row.overlap_ticks)}`;
    const targets = row.shared_targets.map(id => this.name(id)).join('、');
    return `${area} · 关联伤害 ${row.linked_hp} HP${targets ? ` · 共同命中 ${targets}` : ''}`;
  }

  renderRows() {
    if (!this.data) return;
    const kind = this.el('coordination-kind').value;
    const rows = this.data.sequences.filter(row => !kind || row.kind === kind);
    this.el('coordination-totals').textContent = rows.length
      ? `${rows.length} 条候选组合，展开可查看时间顺序和原始事件。` : '当前筛选没有可配对的组合。';
    const table = this.el('coordination-rows');
    const frag = document.createDocumentFragment();
    for (const row of rows) {
      const tr = document.createElement('tr');
      tr.insertCell().textContent = `第 ${row.round} 回合 · ${row.tick}`;
      tr.insertCell().textContent = sequenceNames[row.kind];
      tr.insertCell().textContent = `${row.side} · ${row.actors.map(id => this.name(id)).join('、')}`;
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = this.describe(row);
      details.append(summary);
      const events = [...row.evidence].sort((a, b) => a.event.tick - b.event.tick);
      for (const {role, event} of events) {
        const line = document.createElement('p');
        const target = event.victim_id ? ` → ${this.name(event.victim_id)}` : '';
        const match = event.projectile_link === 'launch_window' ? ' · 投掷按时间关联'
          : event.flash_assist && event.assister_id ? ` · 游戏闪光助攻 ${this.name(event.assister_id)}` : '';
        const label = sequenceEvidenceNames[role];
        const weapon = event.kind === 'utility' ? '' : ` · ${event.weapon}`;
        line.textContent = `tick ${event.tick} · ${label} · ${this.name(event.actor_id)}${target}${weapon}${match} `;
        if (this.replay?.available(event.round)) {
          const jump = document.createElement('button');
          jump.type = 'button';
          jump.textContent = '复盘';
          jump.onclick = () => this.replay.open(event.round, event);
          line.append(jump);
        }
        details.append(line);
      }
      tr.insertCell().append(details);
      frag.append(tr);
    }
    table.replaceChildren(frag);
  }
}
