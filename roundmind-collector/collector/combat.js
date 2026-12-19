class CombatReport {
  constructor(element, readJSON, replay) {
    this.el = element;
    this.readJSON = readJSON;
    this.replay = replay;
    this.revision = 0;
    this.filters = {team: 'combat-team', player: 'combat-player', side: 'combat-side', round_number: 'combat-round'};
    element('open-combat').onclick = () => this.open();
    for (const id of Object.values(this.filters)) element(id).onchange = () => this.load();
    element('combat-kind').onchange = () => this.renderEvidence();
    element('combat-sort').onchange = () => this.renderEvidence();
  }

  setMatch(result) {
    ++this.revision;
    this.matchId = result.id;
    this.names = new Map(result.players.map(player => [player.id, player.name]));
    this.data = null;
    this.el('combat').hidden = true;
    this.el('combat-report').hidden = true;
    this.el('combat-kind').value = '';
    this.el('combat-sort').value = '';
    this.el('combat-side').value = '';
    this.el('combat-team').replaceChildren(new Option('全部', ''), new Option('队伍 A', 'A'), new Option('队伍 B', 'B'));
    this.el('combat-player').replaceChildren(new Option('全部', ''), ...result.players.map(player =>
      new Option(player.name, player.id)));
    this.el('combat-round').replaceChildren(new Option('全部', ''), ...result.rounds.map(round =>
      new Option(`第 ${round.number} 回合`, round.number)));
  }

  open() {
    const panel = this.el('combat');
    if (panel.hidden) {
      for (const key of ['player', 'side', 'round_number']) this.el(this.filters[key]).value = this.el(key).value;
      panel.hidden = false;
      this.load();
    }
    this.el('combat-title').focus();
  }

  async load() {
    if (!this.matchId) return;
    const revision = ++this.revision;
    const params = new URLSearchParams();
    params.set('context', 'true');
    for (const [key, id] of Object.entries(this.filters)) {
      const value = this.el(id).value;
      if (value) params.set(key, value);
    }
    this.data = null;
    this.el('combat-report').hidden = true;
    this.el('combat-status').textContent = '正在汇总当前筛选的交火…';
    try {
      const data = await this.readJSON(await fetch(`/api/analysis/${this.matchId}/combat?${params}`));
      if (revision !== this.revision) return;
      this.data = data;
      this.render();
    } catch (error) {
      if (revision === this.revision) this.el('combat-status').textContent = error.message;
    }
  }

  name(id) {
    return this.names.get(id) ?? '未知玩家';
  }

  rate(numerator, denominator) {
    return denominator ? `${numerator}/${denominator}（${(100 * numerator / denominator).toFixed(1)}%）` : '—';
  }

  distance(row) {
    return row.nearest_teammate_median == null
      ? '—'
      : `${Math.round(row.nearest_teammate_median)} 单位（${row.position_samples}）`;
  }

  fillRows(id, rows, columns) {
    const table = this.el(id);
    table.replaceChildren();
    for (const row of rows) {
      const tr = table.insertRow();
      for (const value of row) tr.insertCell().textContent = value ?? '—';
    }
    if (!rows.length) {
      const td = table.insertRow().insertCell();
      td.colSpan = columns;
      td.textContent = '当前筛选没有可汇总的记录。';
    }
  }

  render() {
    const data = this.data;
    const contacts = data.first_contacts;
    const player = this.el('combat-player').value;
    const groups = {near: '500 单位内有队友', far: '最近队友超过 500 单位', alone: '仅自己存活', unknown: '位置未知'};
    const comparisons = ['near', 'far'].map(key => {
      const known = contacts.filter(s => s.support === key && s.outcome !== 'unknown');
      return groups[key] + '时，5 秒内阵亡 ' + this.rate(known.filter(s => s.outcome === 'died').length, known.length);
    });
    this.el('contact-conclusion').textContent = !player ? '选择一名玩家查看个人接敌记录。' :
      !contacts.length ? '当前筛选内没有可识别的首次枪伤接敌。' :
      `${contacts.length} 个接敌回合。${comparisons.join('；')}。仅自己存活和位置未知的回合单列。` +
      (contacts.some(s => s.support === 'far' && s.outcome === 'died') ?
        '复查远距离阵亡回合：当时是否需要队友同步接敌？若需要，下场可尝试等队友到位，再比较同类回合。' : '');
    const openings = data.evidence.filter(row => row.opening_death_in_scope);
    const traded = openings.filter(row => row.trade).length;
    const observed = openings.filter(row => row.trade || row.trade_observable).length;
    const openingRows = this.el('opening-review-rows');
    openingRows.replaceChildren();
    this.el('opening-review-summary').textContent = openings.length
      ? `当前筛选有 ${openings.length} 次首死（每回合首次敌方击杀的阵亡者，不计自杀或队杀）。` +
        `可判定记录中，${data.trade_seconds} 秒内补枪 ${this.rate(traded, observed)}；未知 ${openings.length - observed} 次。`
      : '当前筛选没有首死记录。';
    for (const {kill, trade, trade_observable, review_tick} of openings) {
      const line = document.createElement('p');
      const outcome = trade ? `${this.name(trade.actor_id)} 在 ${((trade.tick - kill.tick) / data.tick_rate).toFixed(2)} 秒后击杀同一对手` :
        trade_observable ? `${data.trade_seconds} 秒内未记录到补枪` : '补枪未知（身份缺失或回合提前结束）';
      line.textContent = `第 ${kill.round} 回合 · ${kill.victim_side} · tick ${kill.tick} · ${this.name(kill.victim_id)} 被 ${this.name(kill.actor_id)} 击杀 · ${outcome}`;
      if (this.replay?.available(kill.round)) {
        const jump = document.createElement('button');
        jump.type = 'button';
        jump.dataset.openingAction = 'before';
        jump.textContent = '从阵亡前回看';
        jump.onclick = () => this.replay.open(kill.round, {
          tick: review_tick, kind: 'context', label: '阵亡前回看起点'
        }, true, null, kill.victim_id);
        const exact = document.createElement('button');
        exact.type = 'button';
        exact.dataset.openingAction = 'death';
        exact.textContent = '定位首死';
        exact.onclick = () => this.replay.open(kill.round, kill, true, null, kill.victim_id);
        line.append(' ', jump, ' ', exact);
        if (trade && this.replay.available(trade.round)) {
          const follow = document.createElement('button');
          follow.type = 'button';
          follow.dataset.openingAction = 'trade';
          follow.textContent = `看补枪 · tick ${trade.tick}`;
          follow.onclick = () => this.replay.open(trade.round, trade, true, null, trade.actor_id);
          line.append(' ', follow);
        }
      } else line.append(' · 无位置回放');
      openingRows.append(line);
    }
    const list = this.el('contact-rounds');
    list.replaceChildren();
    for (const sample of contacts) {
      const event = sample.event;
      const line = document.createElement('p');
      line.textContent = `第 ${event.round} 回合 · tick ${event.tick} · ${groups[sample.support]}` +
        (sample.distance == null ? '' : `（${Math.round(sample.distance)} 单位，采样 tick ${sample.position_tick}）`) +
        ' · ' + ({survived:'5 秒内存活', died:'5 秒内阵亡', unknown:'回合提前结束'})[sample.outcome];
      if (this.replay?.available(event.round)) {
        const jump = document.createElement('button');
        jump.textContent = '查看接敌';
        jump.onclick = () => this.replay.open(event.round, event, true, null, player);
        line.append(' ', jump);
      }
      list.append(line);
    }
    const context = this.el('combat-context');
    context.replaceChildren();
    const add = (entry, label, summary, player = null) => {
      const row = context.insertRow();
      row.insertCell().textContent = `第 ${entry.round} 回合 · tick ${entry.tick}`;
      row.insertCell().textContent = label;
      row.insertCell().textContent = summary;
      const cell = row.insertCell();
      if (!this.replay?.available(entry.round) || !summary) {
        cell.textContent = '证据缺失';
        return;
      }
      const button = document.createElement('button');
      button.textContent = '定位复盘';
      button.onclick = async () => {
        if (!player) this.el('replay-trails').value = entry.side;
        await this.replay.open(entry.round, {tick: entry.tick, kind: 'context'}, true, null, player);
      };
      cell.append(button);
    };
    for (const shape of data.formations) {
      const count = Object.keys(shape.players).length;
      add(shape, `${shape.side} 方开局`, `坐标 ${count}/${shape.expected} · ` +
        (shape.spread == null ? '五人跨度不可计算' : `五人跨度 ${Math.round(shape.spread)} 单位`));
    }
    for (const episode of data.clutches) {
      add(episode, `${episode.side} 方 1v${episode.opponents.length}`,
        `${this.name(episode.player)} · ${episode.hp ?? '未知'} HP · ${episode.weapon ?? '武器缺失'} · ${episode.won ? '赢下' : '输掉'}该回合`,
        episode.player);
    }
    const economy = this.el('combat-economy');
    economy.replaceChildren();
    if (!data.economy_rounds.some(entry => entry.available)) {
      const cell = economy.insertRow().insertCell();
      cell.colSpan = 3;
      cell.textContent = '当前缓存没有经济与 C4 数据。可重新导入原 Demo。';
    }
    for (const entry of data.economy_rounds.filter(item => item.available)) {
      const row = economy.insertRow();
      row.insertCell().textContent = `第 ${entry.round} 回合 · ${entry.side}`;
      row.insertCell().textContent = `${entry.equipment == null ? '合计不可计算' : '$' + entry.equipment} · ${entry.won ? '胜' : '负'}`;
      const cell = row.insertCell();
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = `成员装备、${entry.purchases.length} 条购买记录、${entry.c4.length} 个 C4 事件`;
      details.append(summary);
      if (entry.plant_tick != null) {
        const phase = document.createElement('p');
        phase.textContent = `以安装 C4 的 tick ${entry.plant_tick} 划分安装前与安装后阶段。`;
        details.append(phase);
      }
      for (const [id, wallet] of Object.entries(entry.players)) {
        const line = document.createElement('p');
        line.textContent = `${this.name(id)} · 装备 ${wallet.equipment ?? '缺失'} · 余额 ${wallet.balance ?? '缺失'}`;
        details.append(line);
      }
      for (const purchase of entry.purchases) {
        const line = document.createElement('div');
        line.textContent = `tick ${purchase.tick} · ${this.name(purchase.actor_id)} · ${purchase.item ?? '物品缺失'} · ${purchase.cost ?? '价格缺失'}${purchase.was_sold ? ' · 退款/出售记录' : ''}`;
        details.append(line);
      }
      for (const event of entry.c4) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = `${c4ActionLabel(event)} · tick ${event.tick}`;
        button.disabled = !this.replay?.available(event.round);
        button.onclick = () => this.replay.open(event.round, event);
        details.append(button, ' ');
      }
      cell.append(details);
    }
    const identity = data.team_identity;
    const coverage = `${data.replay_rounds.length} 个回合有位置复盘。`;
    this.el('combat-status').textContent = data.assists_available
      ? coverage : coverage + ' 助攻字段不可用。旧缓存可重新导入原 Demo。';
    this.el('combat-rosters').textContent = identity.anchor_round
      ? `按第 ${identity.anchor_round} 回合的 5 对 5 阵容识别，${identity.mapped_rounds}/${identity.total_rounds} 回合可归队。 ` +
        Object.entries(identity.lineups).map(([team, players]) => `队伍 ${team} · ${players.map(id => this.name(id)).join('、')}`).join('。 ')
      : '录像没有可作为锚点的完整 5 对 5 阵容。可查看个人数据。';
    this.fillRows('combat-teams', data.teams.map(row => [
      row.name, this.rate(row.wins, row.rounds), this.rate(row.opening_wins, row.opening_kills),
      this.rate(row.avenged_deaths, row.eligible_deaths), row.trade_kills, this.distance(row),
      row.flash_followup_kills, row.flash_assists
    ]), 8);
    const players = [...data.players].sort((a, b) => b.rounds - a.rounds || b.kills - a.kills);
    this.fillRows('combat-players', players.map(row => [
      row.name, row.rounds,
      row.kast_pct == null ? `—（${row.kast_known_rounds}/${row.rounds} 回合已确认）` : `${row.kast_pct.toFixed(1)}%`,
      `${row.opening_kills} / ${row.opening_deaths}`, this.rate(row.avenged_deaths, row.eligible_deaths),
      row.trade_kills, this.distance(row), row.flash_setup_kills, row.flash_followup_kills, row.flash_assists
    ]), 10);
    this.renderEvidence();
    this.el('combat-report').hidden = false;
  }

  renderEvidence() {
    if (!this.data) return;
    const kind = this.el('combat-kind').value;
    const predicates = {
      opening: row => row.opening,
      trade: row => row.trade,
      'no-trade': row => row.trade_observable && !row.trade,
      position: row => row.position.status === 'sampled',
      flash: row => row.flash,
      'flash-assist': row => row.kill.flash_assist && row.kill.assister_id
    };
    const rows = predicates[kind] ? this.data.evidence.filter(predicates[kind]) : [...this.data.evidence];
    if (this.el('combat-sort').value === 'distance') {
      rows.sort((a, b) => (b.position.distance ?? -1) - (a.position.distance ?? -1));
    }
    const table = this.el('combat-evidence');
    table.replaceChildren();
    this.el('combat-evidence-status').textContent = `${rows.length} 条对应的敌方击杀记录。`;
    for (const item of rows) {
      const {kill, trade, flash, position} = item;
      const tr = table.insertRow();
      tr.insertCell().textContent = `第 ${kill.round} 回合 · ${kill.tick}`;
      tr.insertCell().textContent = `${this.name(kill.actor_id)} → ${this.name(kill.victim_id)} · ${kill.weapon}${item.opening ? ' · 首杀' : ''}`;
      const nearby = tr.insertCell();
      if (position.status === 'sampled') {
        nearby.textContent = `${this.name(position.player_id)} · ${Math.round(position.distance)} 单位 · 高差 ${Math.round(position.height)}`;
      } else {
        nearby.textContent = position.status === 'none_alive' ? '已采样队友均阵亡' : '缺少位置采样';
      }
      tr.insertCell().textContent = trade
        ? `${this.name(trade.actor_id)} · +${trade.tick - kill.tick} tick`
        : item.trade_observable ? `${this.data.trade_seconds} 秒内未记录到补枪` : '补枪未知（观察条件不足）';
      const flashes = [];
      if (flash) flashes.push(`${this.name(flash.actor_id)} · 窗口重叠`);
      if (kill.flash_assist && kill.assister_id) flashes.push(`${this.name(kill.assister_id)} · 游戏助攻`);
      tr.insertCell().textContent = flashes.join('；') || '—';
      const actions = tr.insertCell();
      const lastShot = item.death_context?.last_shot;
      for (const [event, text, player] of [[kill, '交火'], [trade, '回击'], [flash, '受闪'],
        [lastShot, '阵亡前最后开枪', kill.victim_id]]) {
        if (!event || !this.replay?.available(event.round)) continue;
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = text;
        button.onclick = () => this.replay.open(event.round, event, true, null, player);
        actions.append(button, ' ');
      }
      if (!actions.children.length) actions.textContent = '—';
      const review = document.createElement('details');
      const title = document.createElement('summary');
      title.textContent = '复盘与训练';
      if (item.death_context) {
        const view = document.createElement('p');
        const {yaw, pitch, view_tick: viewTick} = item.death_context;
        view.textContent = `朝向 ${viewTick == null ? '采样缺失' : 'tick ' + viewTick} · yaw ${yaw ?? '缺失'} / pitch ${pitch ?? '缺失'} · ` +
          (lastShot ? `此前三秒内最后开枪 tick ${lastShot.tick}，速度 ${lastShot.speed == null ? '缺失' : Math.round(lastShot.speed) + ' 单位/秒'}`
            : '此前三秒内未记录到该选手开枪');
        review.append(title, view);
        if (item.death_context.information) this.renderDeathInformation(review, kill, item.death_context.information);
      }
      const questions = document.createElement('ul');
      const prompts = [];
      if (item.opening) {
        prompts.push('这是本回合首个敌方击杀。回看接触前五秒，确认双方拿到的信息、道具和撤退路线。');
      }
      if (!trade && item.trade_observable && position.status === 'sampled') {
        prompts.push(`阵亡后 ${this.data.trade_seconds} 秒内，未记录到队友击杀同一对手。这不代表队友没有开枪。`);
        prompts.push('回看最近队友当时的位置、视线和持枪状态；只有确认存在补枪机会，再考虑练习两人接触与出枪的时机。');
      }
      if (position.status === 'none_alive') {
        prompts.push('采样中其他队友均已阵亡。回看残局人数、剩余时间和目标位置，检查这次接触的必要性。');
      }
      if (flash) {
        prompts.push('这次枪杀与队友造成的受闪时段重叠。对照爆闪、出身位与开枪时刻，复现投掷和跟进配合。');
      }
      if (!prompts.length) {
        prompts.push('回看接触前五秒与交火结束，检查准星预瞄、掩体和转移路线。结合当时信息记录一个可尝试的调整。');
      }
      for (const prompt of prompts) {
        const item = document.createElement('li');
        item.textContent = prompt;
        questions.append(item);
      }
      if (!title.parentNode) review.append(title);
      review.append(questions);
      const storageKey = `roundmind.review.v1.${this.matchId}.${kill.round}.${kill.tick}.${kill.id}`;
      const reviewUrl = `/api/analysis/${this.matchId}/review/${kill.id}`;
      const noteLabel = document.createElement('label');
      noteLabel.textContent = '我的复盘笔记';
      const note = document.createElement('textarea');
      note.maxLength = 2000;
      note.rows = 4;
      note.placeholder = '记录当时的信息、准备尝试的调整，以及训练后的结果。';
      noteLabel.append(note);
      const stageLabel = document.createElement('label');
      stageLabel.textContent = '自记训练状态';
      const stage = document.createElement('select');
      stage.append(new Option('待复盘', 'review'), new Option('准备练习', 'planned'),
        new Option('已练习，待比赛验证', 'practiced'), new Option('已在后续比赛复查', 'checked'));
      stageLabel.append(stage);
      const saved = document.createElement('p');
      saved.setAttribute('role', 'status');
      saved.textContent = '正在读取本机笔记…';
      const restore = record => {
        if (record && typeof record.note === 'string' &&
            ['review', 'planned', 'practiced', 'checked'].includes(record.stage)) {
          note.value = record.note.slice(0, 2000);
          stage.value = record.stage;
        }
      };
      const save = document.createElement('button');
      save.type = 'button';
      save.textContent = '保存笔记和状态';
      note.disabled = stage.disabled = save.disabled = true;
      let loading = false;
      let loaded = false;
      review.addEventListener('toggle', async () => {
        if (!review.open || loading || loaded) return;
        loading = true;
        try {
          const record = await this.readJSON(await fetch(reviewUrl));
          restore(record || JSON.parse(localStorage.getItem(storageKey) || 'null'));
          loaded = true;
          saved.textContent = '笔记保存在本机。训练状态由你记录。';
          note.disabled = stage.disabled = save.disabled = false;
        } catch {
          saved.textContent = '笔记读取失败，收起后重新展开可重试。';
        } finally {
          loading = false;
        }
      });
      save.onclick = async () => {
        note.disabled = stage.disabled = save.disabled = true;
        try {
          await this.readJSON(await fetch(reviewUrl, {
            method: 'PUT', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({note: note.value, stage: stage.value})
          }));
          saved.textContent = '已保存在本机。';
          document.dispatchEvent(new Event('roundmind:review-saved'));
        } catch {
          saved.textContent = '保存失败，请先复制笔记后重试。';
        } finally {
          note.disabled = stage.disabled = save.disabled = false;
        }
      };
      const changed = () => { saved.textContent = '有未保存的修改。'; };
      note.oninput = changed;
      stage.onchange = changed;
      review.append(noteLabel, stageLabel, save, saved);
      actions.append(review);
    }
  }

  renderDeathInformation(review, kill, information) {
    const {population, footsteps} = information;
    const description = document.createElement('p');
    const seconds = ((kill.tick - information.window_start_tick) / this.data.tick_rate).toFixed(1);
    const count = population
      ? `双方存活 ${population.allies} 对 ${population.opponents}（tick ${population.tick}）`
      : '缺少阵亡前完整人数采样';
    description.textContent = `阵亡前 ${seconds} 秒的 Demo 记录 · ${count}。双方人数供赛后复盘。`;
    review.append(description);
    const points = document.createElement('ul');
    for (const [label, event] of [
      ['首次对敌伤害', information.first_damage_dealt],
      ['首次受到敌方伤害', information.first_damage_received],
      ...(information.active_flashes?.length ? information.active_flashes.map(event => [
        '阵亡时仍在受闪窗口 · ' + ({enemy: '敌方', team: '队友', self: '自己'}[event.relationship] || '来源关系未知'), event
      ]) : [['阵亡时仍在受闪窗口', information.active_enemy_flash]])
    ]) {
      const point = document.createElement('li');
      point.textContent = event ? `${label} · tick ${event.tick}` : `${label} · 窗口内无对应记录`;
      if (event && this.replay?.available(event.round)) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = '跳到事件';
        button.onclick = () => this.replay.open(event.round, event, true, null, kill.victim_id);
        point.append(' ', button);
      }
      points.append(point);
    }
    review.append(points);
    const sound = document.createElement('p');
    if (!footsteps) {
      sound.textContent = '此缓存没有脚步字段，重新导入原 Demo 后可检查脚步记录。';
    } else if (!footsteps.recorded) {
      sound.textContent = '这段时间没有录到敌方脚步事件。';
    } else {
      sound.textContent = `敌方脚步记录 ${footsteps.recorded} 条，有同 tick 距离 ${footsteps.with_distance} 条。以下为最近的最多三条。距离为三维直线距离，实际传播和听见情况未知。`;
    }
    review.append(sound);
    for (const event of footsteps?.closest ?? []) {
      const line = document.createElement('p');
      const walking = event.walking == null ? '步行状态缺失' : event.walking ? '步行标记开启' : '步行标记关闭';
      line.textContent = `${this.name(event.actor_id)} · tick ${event.tick} · ${Math.round(event.distance)} 单位 · ${walking} `;
      if (this.replay?.available(event.round)) {
        const jump = document.createElement('button');
        jump.type = 'button';
        jump.textContent = '跳到脚步';
        jump.onclick = () => this.replay.open(event.round, event, true, null, kill.victim_id);
        line.append(jump);
      }
      review.append(line);
    }
  }
}
