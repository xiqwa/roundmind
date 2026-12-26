const aimResults = {
  won: '直接击杀对手', lost: '被对手击杀', mutual: '互相击杀',
  interrupted: '其他阵亡打断', damage_only: '只见伤害'
};
const aimOpenings = {
  first_dealt: '先打伤', first_received: '先受伤', same_tick: '同 tick 互伤', unobserved: '起手未知'
};
const aimHitgroups = {
  head: '头', chest: '胸', stomach: '腹', leftarm: '左臂', rightarm: '右臂',
  leftleg: '左腿', rightleg: '右腿', unknown: '未知'
};
const aimSpeedLabels = {
  under_10: '低于 10', '10_to_99': '10 至不足 100', '100_plus': '100 及以上', unknown: '采样缺失'
};

class AimReport {
  constructor(element, readJSON, replay, filterParams) {
    this.el = element;
    this.readJSON = readJSON;
    this.replay = replay;
    this.filterParams = filterParams;
    this.revision = 0;
    this.offset = 0;
    this.pageSize = 30;
    element('open-aim').onclick = () => {
      if (element('aim').hidden) {
        element('aim').hidden = false;
        this.load();
      }
      element('aim-title').focus();
    };
    element('filters').addEventListener('change', () => {
      this.offset = 0;
      if (!element('aim').hidden) this.load();
    });
    element('aim-outcome').onchange = () => this.renderExchanges();
    element('aim-distance').onchange = () => this.renderExchanges();
    const reloadShots = () => {
      this.offset = 0;
      this.load();
    };
    element('aim-shot-status').onchange = reloadShots;
    element('aim-shot-speed').onchange = reloadShots;
    element('aim-shots-prev').onclick = () => this.changePage(-1);
    element('aim-shots-next').onclick = () => this.changePage(1);
  }

  setMatch(match) {
    ++this.revision;
    this.matchId = match.id;
    this.names = new Map(match.players.map(player => [player.id, player.name]));
    this.data = null;
    this.offset = 0;
    this.el('aim-outcome').value = '';
    this.el('aim-distance').value = '';
    this.el('aim-shot-status').value = '';
    this.el('aim-shot-speed').value = '';
    this.el('aim').hidden = true;
    this.el('aim-report').hidden = true;
  }

  async load() {
    if (!this.matchId) return;
    const revision = ++this.revision;
    const params = this.filterParams();
    params.set('shot_offset', this.offset);
    params.set('shot_limit', this.pageSize);
    const status = this.el('aim-shot-status').value;
    if (status) params.set('shot_status', status);
    const speed = this.el('aim-shot-speed').value;
    if (speed) params.set('shot_speed', speed);
    this.el('aim-status').textContent = '正在汇总枪法与对枪证据…';
    this.el('aim-shots-prev').disabled = true;
    this.el('aim-shots-next').disabled = true;
    try {
      const data = await this.readJSON(await fetch(`/api/analysis/${this.matchId}/aim?${params}`));
      if (revision !== this.revision) return;
      this.data = data;
      this.render();
    } catch (error) {
      if (revision !== this.revision) return;
      this.data = null;
      this.el('aim-report').hidden = true;
      this.el('aim-status').textContent = error.message;
    }
  }

  changePage(direction) {
    if (!this.data) return;
    const next = this.offset + this.pageSize * direction;
    if (next >= 0 && next < this.data.first_shot_total) {
      this.offset = next;
      this.load();
    }
  }

  name(id) {
    return this.names.get(id) ?? '未知玩家';
  }

  rate(count, total) {
    return total ? `${count}/${total}（${(100 * count / total).toFixed(1)}%）` : '—';
  }

  speed(value) {
    return value == null ? '—' : `${Math.round(value)} 单位/秒`;
  }

  fill(id, rows) {
    const table = this.el(id);
    table.replaceChildren();
    for (const row of rows) {
      const tr = table.insertRow();
      for (const value of row) tr.insertCell().textContent = value;
    }
  }

  jump(parent, event, label) {
    if (!event || !this.replay?.available(event.round)) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.onclick = () => this.replay.open(event.round, event);
    parent.append(button, ' ');
  }

  render() {
    const data = this.data;
    const total = data.weapons[0];
    this.el('aim-status').textContent = `当前筛选有 ${total.shots} 次枪械开枪、${total.damage_events} 条对敌枪械伤害记录。` +
      `伤害未配对 ${total.unlinked_damage} 条，候选冲突 ${total.ambiguous_damage} 条。`;
    this.fill('aim-weapons', data.weapons.map(row => [
      row.weapon ?? '合计', this.rate(row.linked_shots, row.shots), this.rate(row.linked_damage, row.damage_events),
      row.alias_damage, this.rate(row.linked_first_shots, row.first_shots),
      row.first_speed_samples ? `${this.speed(row.first_speed_median)}（${row.first_speed_samples}）` : '—',
      Object.entries(row.hitgroups).sort((a, b) => b[1] - a[1])
        .map(([part, count]) => `${aimHitgroups[part] ?? part} ${count}`).join('、') || '—'
    ]));
    const players = [...data.players].sort((a, b) => b.exchanges - a.exchanges);
    this.fill('aim-players', players.map(row => [
      this.name(row.id), row.exchanges, `${row.first_dealt ?? 0} / ${row.first_received ?? 0}`,
      `${row.same_tick ?? 0} / ${row.unobserved ?? 0}`, `${row.won ?? 0} / ${row.lost ?? 0}`,
      row.mutual ?? 0, row.interrupted ?? 0, row.damage_only ?? 0
    ]));
    this.fill('aim-speed-bands', data.first_shot_speed.map(row => [
      aimSpeedLabels[row.band], row.shots, this.rate(row.linked_shots, row.shots)
    ]));
    this.renderExchanges();
    this.renderShots();
    this.el('aim-report').hidden = false;
  }

  renderExchanges() {
    if (!this.data) return;
    const outcome = this.el('aim-outcome').value;
    const distance = this.el('aim-distance').value;
    const rows = this.data.exchanges.filter(exchange => (!distance || exchange.distance_band === distance) &&
      (!outcome || exchange.roles.some(role =>
        outcome === 'decided' ? ['won', 'lost', 'mutual'].includes(role.result) : role.result === outcome)));
    this.el('aim-exchange-status').textContent = `${rows.length} 段对应交火。`;
    const table = this.el('aim-exchanges');
    table.replaceChildren();
    for (const exchange of rows) {
      const tr = table.insertRow();
      tr.insertCell().textContent = `第 ${exchange.round} 回合 · ${exchange.start_tick}`;
      tr.insertCell().textContent = exchange.players.map(id => this.name(id)).join(' / ');
      tr.insertCell().textContent = exchange.distance == null ? '—' : `${Math.round(exchange.distance)} 单位`;
      tr.insertCell().textContent = exchange.players.map(id => exchange.damage_by_player[id]).join(' / ');
      const cell = tr.insertCell();
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = exchange.roles.map(role =>
        `${this.name(role.id)} · ${aimOpenings[role.opening]} · ${aimResults[role.result]}`).join(' / ');
      details.append(summary);
      for (const {hit, shot, association} of exchange.first_hits) {
        const line = document.createElement('p');
        const suffix = shot ? ` · 开枪速度 ${this.speed(shot.speed)}` : ' · 起手开枪未配对';
        const weapon = association === 'alias' ? `${hit.weapon} → ${shot.weapon}` : hit.weapon;
        line.textContent = `tick ${hit.tick} · ${this.name(hit.actor_id)} → ${this.name(hit.victim_id)} · ${weapon} · ${hit.hp} HP / ${hit.armor} 护甲${suffix} `;
        this.jump(line, hit, '起手伤害');
        details.append(line);
      }
      for (const death of exchange.deaths) {
        const line = document.createElement('p');
        line.textContent = `tick ${death.tick} · ${this.name(death.actor_id)} → ${this.name(death.victim_id)} · ${death.weapon} `;
        this.jump(line, death, '阵亡');
        details.append(line);
      }
      if (!exchange.deaths.length) this.jump(details, exchange.last_hit, '末次伤害');
      cell.append(details);
    }
  }

  renderShots() {
    const {first_shots: rows, first_shot_total: total} = this.data;
    this.el('aim-shots-prev').disabled = this.offset === 0;
    this.el('aim-shots-next').disabled = this.offset + this.pageSize >= total;
    this.el('aim-shots-page').textContent = total
      ? `第 ${this.offset + 1}–${this.offset + rows.length} 条，共 ${total} 条。` : '当前筛选没有首枪记录。';
    const table = this.el('aim-first-shots');
    table.replaceChildren();
    for (const {shot, damage} of rows) {
      const tr = table.insertRow();
      tr.insertCell().textContent = `第 ${shot.round} 回合 · ${shot.tick}`;
      tr.insertCell().textContent = `${this.name(shot.actor_id)} · ${shot.weapon}`;
      tr.insertCell().textContent = this.speed(shot.speed);
      tr.insertCell().textContent = damage.map(hit => {
        const alias = hit.association === 'alias' ? `（伤害枪型记作 ${hit.weapon}）` : '';
        return `${this.name(hit.victim_id)} · ${hit.hp} HP / ${hit.armor} 护甲${alias}`;
      }).join(' / ') || '未关联';
      const actions = tr.insertCell();
      this.jump(actions, shot, '开枪');
      if (damage.length) this.jump(actions, damage[0], '伤害');
      if (!actions.children.length) actions.textContent = '—';
    }
  }
}
