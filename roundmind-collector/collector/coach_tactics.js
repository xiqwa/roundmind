// RoundMind local review. Field names follow collector.coach.api and collector.tactics.api.
(() => {
  'use strict';
  const make = (tag, text, cls) => {
    const out = document.createElement(tag);
    if (text != null) out.textContent = String(text);
    if (cls) out.className = cls;
    return out;
  };
  const note = text => make('p', text, 'role-alt');
  const metric = (label, value, style = 'kpi-card') => {
    const box = make('div', null, style);
    box.append(make('small', label), make('strong', value ?? '缺记录'));
    return box;
  };
  const fold = (title, open = false) => {
    const detail = make('details');
    detail.append(make('summary', title));
    detail.open = open;
    return detail;
  };
  const confidence = value => ({high:'高', medium:'中', low:'低', insufficient:'样本不足'})[value] || '待核实';
  const role = obj => obj?.role_zh || '样本不足';
  const txt = v => typeof v === 'string' ? v : '';
  const money = v => Number.isFinite(v) ? '$' + v.toLocaleString('en-US') : '缺记录';
  const seq = x => Array.isArray(x) ? x : [];
  const pct = x => Number.isFinite(x) ? x + '%' : '缺记录';
  const sections = [
    ['t_defaults','T','默认','默认控图'], ['executes','T','爆弹','进攻配合'],
    ['fakes','T','爆弹','假打转点'], ['mid_round','','默认','中段调整'],
    ['ct_setups','CT','防守','防守站位'], ['retakes','CT','回防','回防'],
    ['post_plant','T','回防','下包后'], ['economy','','经济','经济与手枪局'],
    ['standard_utility','','道具','关键道具'], ['timings','','时机','到位时间'],
    ['callouts','','点位','地图点位']
  ];

  class CoachAndTacticsView {
    constructor(el, json, replay) {
      this.el = el;
      this.json = json;
      this.replay = replay;
      this.cache = new Map();
      this.mapRevision = 0;
      this.match = null;
      el('coach-player').onchange = () => this.loadCoach(el('coach-player').value);
      el('coach-refresh').onclick = () => this.loadCoach(el('coach-player').value, true);
      el('open-coach').onclick = () => this.openPlayerDiagnosis(el('player').value);
      el('open-tactics').onclick = () => { this.loadTactics(); window.goTo('tactics', el('nav-tactics')); };
      el('tactics-refresh').onclick = () => this.loadTactics(true);
      el('tactics-map-select').onchange = () => this.detail();
      for (const id of ['tactics-side-filter','tactics-category-filter','tactics-search']) {
        el(id).oninput = () => this.drawBook();
      }
      window.openPlayerRoleDiagnosis = id => this.openPlayerDiagnosis(id);
    }

    async read(path, force = false) {
      if (!force && this.cache.has(path)) return this.cache.get(path);
      const job = fetch(path).then(this.json);
      this.cache.set(path, job);
      try { return await job; }
      catch (e) { if (this.cache.get(path) === job) this.cache.delete(path); throw e; }
    }

    setMatch(match) {
      this.cache.clear();
      this.match = match;
      this.coach = this.tactics = null;
      this.bookMap = null;
      this.routeError = '';
      this.el('coach-player').replaceChildren(...match.players.map(p => new Option(p.name, p.id)));
      for (const id of ['coach-role-card','coach-roster-roles','coach-weaknesses','coach-rows','coach-report-body','tactics-match-body']) {
        this.el(id).replaceChildren();
      }
      this.el('tactics-match-status').textContent = '选择「本场地图战术」查看进攻路线和防守站位。';
      if (this.book) this.loadTactics();
    }

    jump(ev, player, title = '') {
      const round = Number(ev.round);
      const tick = ev.tick;
      const label = 'R' + round + (tick != null ? ' · tick ' + tick : '');
      const btn = make('button', (title ? title + ' · ' : '') + label, 'evidence-chip');
      btn.type = 'button';
      btn.disabled = !this.replay?.available(round);
      btn.title = btn.disabled ? '缺少回放采样，请重导原始录像' : (ev.note || '定位到这条记录');
      btn.onclick = () => {
        const kind = ev.event_kind || ev.kind;
        const kill = kind === 'kills' ? ev.event_id ?? ev.id ?? null : null;
        this.replay.open(round, {round, tick, kind:'context', label:ev.note || title || label},
          true, kill, player || ev.actor_id || ev.victim_id || null);
      };
      return btn;
    }

    chips(items, player) {
      const bar = make('div', null, 'evidence-bar');
      for (const ev of seq(items)) if (ev?.round != null && ev.tick != null) bar.append(this.jump(ev, player));
      return bar;
    }

    finding(item, player, positive = false) {
      const card = make('article', null, 'weakness-card ' + (positive ? 'sev-low' : ''));
      const title = item.title_zh || item.title || '可复查的片段';
      card.append(make('strong', title));
      const fact = item.metric_value?.display || item.summary_zh || item.detail?.split(' 证据：')[0];
      if (fact) card.append(make('p', fact, 'weakness-metric'));
      const alt = item.alternative_hypothesis || item.alternative_explanation;
      if (alt) card.append(note('另一种解释 · ' + alt));
      const drill = item.actionable_drill_zh || item.actionable_drill;
      if (txt(drill)) card.append(make('p', '下次练习 · ' + drill, 'weakness-advice'));
      card.append(this.chips(item.evidence_links || item.incidents || item.evidence, player));
      return card;
    }

    openPlayerDiagnosis(player) {
      if (!this.match) return;
      this.loadCoach(player);
      window.goTo('coach', document.querySelector('[data-module="coach"]'));
    }

    async loadCoach(player = '', force = false) {
      const {el, match} = this;
      if (!match) return;
      if (force) this.cache.clear();
      const select = el('coach-player');
      if (match.players.some(p => p.id === player)) select.value = player;
      el('coach').hidden = false;
      const status = el('coach-role-status');
      status.textContent = '正在核对事件与阵营…';
      const tag = this.coachTag = {};
      try {
        const data = await this.read('/api/analysis/' + match.id + '/coach', force);
        if (this.match !== match || tag !== this.coachTag) return;
        this.coach = data;
        this.drawCoach();
        this.loadRoutes(force).catch(() => {});
      } catch (e) {
        if (match === this.match && tag === this.coachTag) status.textContent = '教练报告暂不可用 · ' + e.message;
      }
    }

    drawCoach() {
      const {el, coach:c, match} = this;
      const pid = el('coach-player').value;
      const p = c.roles?.players?.find(v => v.player_id === pid);
      if (!p) {
        el('coach-role-status').textContent = '该选手缺少可核对的位置样本。';
        for (const id of ['coach-role-card','coach-weaknesses','coach-rows']) el(id).replaceChildren();
        return;
      }
      const player = c.report.players.find(v => v.player_id === pid);
      const d = c.duels.players.find(v => v.id === pid);
      const u = c.utility.players?.find(v => v.id === pid);
      const f = p.feature_breakdown || {};
      el('coach-role-status').textContent = p.player_name + ' · ' + p.sample_rounds_n + ' 回合 · 位置置信度' +
        confidence(p.primary_tendency?.confidence) + '。以下为本场行为推断，换位、临时补防都会改变结果。';
      const strip = make('div', null, 'role-badge-strip');
      strip.append(metric('整场倾向', role(p.primary_tendency),'role-pill primary'),
        metric('T 进攻 · ' + (f.t_rounds ?? '—') + ' 回合',role(p.t_role),'role-pill t-side'),
        metric('CT 防守 · ' + (f.ct_rounds ?? '—') + ' 回合',role(p.ct_role),'role-pill ct-side'));
      const grid = make('div', null, 'kpi-grid');
      if (d) grid.append(metric('首杀 / 首死', d.opening_kills + ' / ' + d.opening_deaths),
        metric('补枪 / 阵亡后获补', d.trade_kills + ' / ' + d.traded_deaths),
        metric('KAST', pct(d.kast_pct)), metric('每回合平均伤害 ADR', d.adr),
        metric('残局获胜 / 尝试',d.clutches_won + ' / ' + d.clutches_attempted));
      if (u && c.utility.available) grid.append(metric('有效闪敌人次',u.effective_enemy_flashes));
      const body = el('coach-role-card');
      body.replaceChildren(strip, grid);
      if (p.alternative_explanation) body.append(note(p.alternative_explanation));
      if (p.supporting_evidence?.length) body.append(make('h4','位置判断依据'), this.chips(p.supporting_evidence,pid));
      const routes = this.tactics?.player_roles?.players?.find(v => v.player_id === pid);
      if (routes) {
        const route = [routes.t_role?.map_route_title_zh, routes.ct_role?.map_position_title_zh].filter(Boolean);
        body.append(make('h4','地图路线 · ' + match.map),make('p',route.join(' / ') || '缺位置采样'),
          note('路线按早段落点和区域活动归纳，整场倾向还参考枪械与交火记录。两者可能不同。'));
      } else if (!this.tactics) body.append(note(this.routeError || '正在核对各回合路线…'));
      const box = el('coach-weaknesses');
      box.replaceChildren();
      const strengths = seq(player?.strengths);
      if (strengths.length) box.append(make('h4','值得保留'), this.finding(strengths[0],pid,true));
      box.append(make('h4','先复看这些片段'));
      const findings = [...seq(p.position_weaknesses), ...seq(routes?.shortcomings)];
      if (!findings.length) box.append(note('现有证据还不足以判断位置短板，可以先看下方交火。'));
      findings.forEach(item => box.append(this.finding(item,pid)));
      const roster = fold('查看全队及对手的位置倾向');
      for (const v of c.roles.players) {
        const b = make('button', v.player_name + ' · ' + role(v.primary_tendency),'evidence-chip');
        b.type = 'button';
        b.onclick = () => this.openPlayerDiagnosis(v.player_id);
        roster.append(b);
      }
      el('coach-roster-roles').replaceChildren(roster);
      el('coach-report-status').textContent = c.report.pro_baseline?.note || '本场统计';
      const report = el('coach-report-body');
      report.replaceChildren();
      for (const team of c.report.teams) {
        const group = fold((team.label || team.id) + ' · ' + seq(team.player_names).join(' / '));
        for (const item of seq(team.strengths)) group.append(this.finding(item,null,true));
        for (const item of seq(team.prioritized_leaks)) group.append(this.finding(item,null));
        if (group.childElementCount === 1) group.append(note('暂无足够证据'));
        report.append(group);
      }
      const eco = fold('逐回合经济 · 开局余额与冻结结束装备值');
      if (c.economy.degraded_note) eco.append(note(c.economy.degraded_note));
      for (const row of seq(c.economy.rounds)) {
        const line = make('div',null,'evidence-bar');
        line.append(this.jump({round:row.round,tick:row.T?.live_tick ?? row.CT?.live_tick},pid));
        for (const side of ['T','CT']) {
          const v = row[side];
          line.append(make('span',side + ' · ' + (v?.buy_label_zh || '缺记录') + ' · ' +
            money(v?.start_balance) + ' / ' + money(v?.equipment_value)));
        }
        eco.append(line);
      }
      report.append(eco);
      const rows = el('coach-rows');
      rows.replaceChildren();
      const selected = match.id;
      const tag = this.coachTag;
      el('coach-status').textContent = '读取此选手的阵亡记录…';
      this.read('/api/analysis/' + selected + '/coach/cards?player=' + encodeURIComponent(pid)).then(data => {
        if (this.match !== match || tag !== this.coachTag || pid !== el('coach-player').value) return;
        el('coach-status').textContent = p.player_name + ' · ' + data.sample_n + ' 条阵亡记录，优先展示首死，最多 5 条。';
        rows.replaceChildren();
        for (const card of data.cards) {
          const li = make('li');
          li.append(this.jump(card.evidence,pid,card.opening ? '首死' : '交火'),card.suggestion);
          rows.append(li);
        }
      }).catch(e => { if (this.match === match && tag === this.coachTag && pid === el('coach-player').value) el('coach-status').textContent = e.message; });
    }



    async loadRoutes(force = false) {
      const {match, el} = this;
      if (!match) return;
      if (this.tactics && !force) return;
      const token = this.routeTag = {};
      this.routeError = '';
      const status = el('tactics-match-status');
      status.textContent = '正在按采样点核对攻防路线与道具落点…';
      try {
        const data = await this.read('/api/analysis/' + match.id + '/tactics',force);
        if (this.match !== match || this.routeTag !== token) return;
        this.tactics = data;
        status.textContent = (data.map_name_zh || data.map) + ' · ' + data.replay_coverage.label +
          '。阵型为推测，可点时间回看。';
        const body = el('tactics-match-body');
        body.replaceChildren();
        for (const r of data.rounds) {
          const t = r.t_strategy, ct = r.ct_setup;
          const line = fold('R' + r.round + '　' + (t?.name_zh || '进攻待核实') + '　/　' +
            (ct?.name_zh || '防守待核实') + '　·　' + r.winner_side + ' 胜', r === data.rounds[0]);
          line.append(this.jump({round:r.round,tick:r.live_tick},null,'回合开始'));
          const tick = t?.evidence?.demo_record?.plant_tick;
          if (tick != null) line.append(this.jump({round:r.round,tick},null,'下包'));
          if (ct?.snapshot_12s?.tick != null) line.append(this.jump({round:r.round,tick:ct.snapshot_12s.tick},null,'防守快照'));
          const alternatives=fold('其他可能的打法');
          const summary=[];
          for (const [side, obj] of [['T',t],['CT',ct]]) {
            if (!obj) continue;
            summary.push(side + ' ' + (obj.economy?.label_zh || '经济未知') + ' · 置信度' +
              confidence(obj.confidence_level));
            if(obj.alternative_hypothesis) alternatives.append(note(side+' · '+obj.alternative_hypothesis));
          }
          if(summary.length) line.append(note(summary.join('　/　')));
          if(alternatives.childElementCount>1) line.append(alternatives);
          for (const util of seq(r.utility_lineups?.items).filter(x => x.status === 'matched')) {
            const rec = util.evidence?.demo_record;
            if (rec?.landing_tick != null) line.append(this.jump({round:r.round,tick:rec.landing_tick},
              rec.actor_id, '近似落点 · ' + util.label));
          }
          body.append(line);
        }
        if (this.coach) this.drawCoach();
      } catch (e) {
        if (this.match !== match || this.routeTag !== token) return;
        this.routeError = status.textContent = '路线识别暂不可用 · ' + e.message;
        if (this.coach) this.drawCoach();
      }
    }

    async loadTactics(force = false) {
      const {el, match} = this;
      this.loadRoutes(force);
      const select = el('tactics-map-select');
      try {
        const {maps} = await this.read('/api/tactics/maps',force);
        if (this.match !== match) return;
        const target = this.bookMap || match?.map || select.value;
        select.replaceChildren(...maps.map(m => new Option(m.name_zh + ' · ' + m.name_en,m.map)));
        if (maps.some(m => m.map === target)) select.value = target;
        await this.detail(force);
      } catch(e) { el('tactics-kb-status').textContent = e.message; }
    }

    async detail(force = false) {
      const {el} = this;
      const map = this.bookMap = el('tactics-map-select').value;
      const rev = ++this.mapRevision;
      el('tactics-kb-body').replaceChildren();
      this.book = null;
      if (!map) return;
      el('tactics-kb-status').textContent = '读取地图…';
      try {
        const data = await this.read('/api/tactics/maps/' + encodeURIComponent(map),force);
        if (rev !== this.mapRevision) return;
        this.book = data;
        this.drawBook();
      } catch (e) { if (rev === this.mapRevision) el('tactics-kb-status').textContent = e.message; }
    }

    drawBook() {
      const {el,book} = this;
      if (!book) return;
      const side = el('tactics-side-filter').value;
      const cat = el('tactics-category-filter').value;
      const q = el('tactics-search').value.trim().toLowerCase();
      const target = el('tactics-kb-body');
      target.replaceChildren();
      let count = 0;
      for (const [key, camp, category, name] of sections) {
        if ((side && camp && side !== camp) || (cat && cat !== category)) continue;
        const entries = seq(book[key]).filter(v => (!side || !['T','CT'].includes(v.side) || v.side === side)
          && (!q || JSON.stringify(v).toLowerCase().includes(q)));
        if (!entries.length) continue;
        const group = fold(name + ' · ' + entries.length, !!q || !!cat || !count);
        count += entries.length;
        for (const v of entries) {
          const title = v.name_zh || v.zh || (v.from + ' → ' + v.to);
          const text = [v.description,v.trigger,v.when,v.notes,v.signals,v.flashes_mollies_text,v.counter,
            v.utility_text,v.purpose,v.en,v.note].filter(txt).join('　');
          const entry = make('article',null,'weakness-card sev-low');
          entry.append(make('strong',title + (v.seconds != null ? ' · 约 ' + v.seconds + ' 秒' : '')));
          if (text) entry.append(make('p',text,'weakness-metric'));
          if (v.sources?.length) {
            for (const id of v.sources) {
              const src = book.sources?.find(s => s.id === id);
              if (!src || !/^https:\/\//i.test(src.url)) continue;
              const link = make('a',(src.publisher || src.title) + ' ↗　');
              link.href = src.url;
              link.target = '_blank';
              link.rel = 'noreferrer noopener';
              link.title = src.title;
              entry.append(link);
            }
          }
          group.append(entry);
        }
        target.append(group);
      }
      el('tactics-kb-status').textContent = book.name_zh + (count
        ? ' · ' + count + ' 条 · 点位仅供参考，请回看实际落点。'
        : ' · 未找到匹配条目，请调整筛选条件。');
      if(book.geometry_basis_note){
        const basis=fold('点位来源与校准方法');
        basis.append(note(book.geometry_basis_note));
        target.append(basis);
      }
    }
  }
  window.CoachAndTacticsView = CoachAndTacticsView;
})();
