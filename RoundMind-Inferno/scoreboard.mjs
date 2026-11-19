export function playerAvatar(element, player) {
  const initials = Array.from(player.name.trim()).slice(0, 2).join('').toUpperCase();
  element.textContent = initials;
  if (typeof player.avatar !== 'string' || !/^data:image\/(png|jpeg|webp);base64,/i.test(player.avatar)) return;
  const image = document.createElement('img');
  image.alt = '';
  image.src = player.avatar;
  image.addEventListener('error', () => {
    if (element.firstChild === image) element.textContent = initials;
  }, { once: true });
  element.replaceChildren(image);
}

export function bindScoreboard(data, playerIndex, options, pickPlayer) {
  const panel = document.getElementById('scoreboard');
  const button = document.getElementById('scoreboard-button');
  const body = panel.querySelector('tbody');
  const source = document.getElementById('score-source');
  let pinned = false;
  let held = false;
  let frame;
  let activeRound;
  let activeTick;
  let selected;
  let ordered = '';
  const entries = data.players.map((player, slot) => {
    const row = document.createElement('tr');
    const name = row.insertCell();
    const identity = document.createElement('button');
    identity.type = 'button';
    identity.addEventListener('click', () => pickPlayer(slot));
    const avatar = document.createElement('span');
    avatar.className = 'player-avatar';
    avatar.setAttribute('aria-hidden', 'true');
    playerAvatar(avatar, player);
    identity.append(avatar, document.createTextNode(player.name));
    name.append(identity);
    const cells = Array.from({ length: 5 }, () => row.insertCell());
    return { row, cells };
  });

  function render() {
    if (panel.hidden || !frame) return;
    const stats = new Map();
    const round = data.rounds[activeRound];
    if (Array.isArray(round.stats)) {
      for (const [tick, slot, kills, deaths, assists] of round.stats) {
        if (tick > activeTick) break;
        stats.set(slot, [kills, deaths, assists]);
      }
    } else {
      data.players.forEach((_, slot) => stats.set(slot, [0, 0, null]));
      for (const item of data.rounds.slice(0, activeRound + 1)) {
        for (const [tick, attacker, victim] of item.kills) {
          if (tick > activeTick) break;
          if (stats.has(playerIndex.get(victim))) stats.get(playerIndex.get(victim))[1]++;
          if (attacker !== victim && stats.has(playerIndex.get(attacker))) stats.get(playerIndex.get(attacker))[0]++;
        }
      }
    }
    source.textContent = Array.isArray(round.stats) ? '' : '旧回放按击杀事件统计，助攻需重新导入原始 Demo。';
    const rows = [...frame[1]].sort((left, right) => right[1] - left[1] || left[0] - right[0]);
    const order = rows.map(state => state[0]).join(',');
    if (order !== ordered) {
      ordered = order;
      body.replaceChildren(...rows.map(state => entries[state[0]].row));
    }
    for (const [slot, team, hp, , , , , , , weapon] of rows) {
      const { row, cells } = entries[slot];
      row.dataset.side = team === 3 ? 'CT' : 'T';
      row.dataset.alive = String(hp > 0);
      row.setAttribute('aria-current', String(slot === selected));
      const values = [...(stats.get(slot) ?? [null, null, null]), hp, weapon || '—'];
      values.forEach((value, index) => { cells[index].textContent = value ?? '—'; });
    }
  }

  function updateVisibility() {
    panel.hidden = !(held || pinned);
    button.setAttribute('aria-pressed', String(!panel.hidden));
    render();
  }

  button.addEventListener('click', () => {
    pinned = !pinned;
    updateVisibility();
  }, options);

  return {
    update(nextFrame, nextRound, tick, slot) {
      const changed = frame !== nextFrame || activeRound !== nextRound || selected !== slot;
      frame = nextFrame;
      activeRound = nextRound;
      activeTick = tick;
      selected = slot;
      if (changed) render();
    },
    hold(value) {
      held = value;
      updateVisibility();
    },
    close() {
      held = pinned = false;
      updateVisibility();
    },
    dispose() {
      held = pinned = false;
      updateVisibility();
      body.replaceChildren();
    },
  };
}
