(() => {
  const $ = id => document.getElementById(id);
  const levels = [
    {name: '快速', effort: 'low', tokens: 1200, help: '较短回答，优先速度'},
    {name: '标准', effort: 'medium', tokens: 2400, help: '平衡速度与推理深度'},
    {name: '深度', effort: 'high', tokens: 4800, help: '更充分推理，响应时间可能更长'},
  ];
  const storageKey = 'roundmind.agent.settings.v1';
  // Model ids drift: relays rename and add models constantly, so the field stays
  // editable and is seeded with a short list plus whatever the relay reports.
  const FALLBACK_MODELS = [
    'deepseek-v4.1-flash', 'deepseek-chat', 'deepseek-reasoner',
    'gpt-6.2-sol', 'gpt-4o-mini', 'claude-sonnet', 'qwen-max', 'glm-4-plus',
  ];
  const modelKey = 'roundmind.agent.models.v1';
  const conversation = [];
  const messages = $('agent-messages');
  const status = (text, error = false) => {
    $('agent-status').textContent = text;
    $('agent-status').dataset.state = error ? 'error' : 'ok';
  };
  const connection = (text, error = false) => {
    $('agent-connection').textContent = text;
    $('agent-connection').dataset.state = error ? 'error' : 'ok';
  };
  function readSettings() {
    return {base: $('agent-base').value.trim().replace(/\/$/, ''), model: $('agent-model').value.trim(), key: $('agent-key').value.trim(), level: Number($('agent-level').value)};
  }
  function save() {
    const value = readSettings();
    localStorage.setItem(storageKey, JSON.stringify(value));
    connection(value.key ? '设置已保存在本机。' : '请输入 API Key 后保存。', !value.key);
  }
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || '{}');
    $('agent-base').value = saved.base || '';
    $('agent-model').value = saved.model || 'deepseek-v4.1-flash';
    $('agent-key').value = saved.key || '';
    $('agent-level').value = String([0, 1, 2].includes(saved.level) ? saved.level : 1);
  } catch { $('agent-model').value = 'deepseek-v4.1-flash'; }
  function updateLevel() {
    const level = levels[Number($('agent-level').value)] || levels[1];
    $('agent-level-label').textContent = level.name;
    $('agent-level-help').textContent = level.help;
  }
  updateLevel();
  $('agent-level').addEventListener('input', updateLevel);

  // --- model list -----------------------------------------------------------
  function fillModels(list) {
    const datalist = $('agent-models');
    if (!datalist) return;
    datalist.replaceChildren(...list.map(id => {
      const option = document.createElement('option');
      option.value = id;
      return option;
    }));
  }
  function rememberedModels() {
    try {
      const saved = JSON.parse(localStorage.getItem(modelKey) || '[]');
      return Array.isArray(saved) ? saved.filter(id => typeof id === 'string' && id) : [];
    } catch { return []; }
  }
  fillModels(Array.from(new Set([...rememberedModels(), ...FALLBACK_MODELS])));

  async function refreshModels() {
    const cfg = readSettings();
    if (!cfg.base) { connection('请先填写中转站 Base URL。', true); return; }
    const button = $('agent-refresh-models');
    button.disabled = true;
    connection('正在读取模型列表…');
    try {
      // OpenAI-compatible relays expose GET {base}/models.
      const response = await fetch(`${cfg.base}/models`, {
        headers: cfg.key ? {Authorization: `Bearer ${cfg.key}`} : {},
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error?.message || `HTTP ${response.status}`);
      const ids = (Array.isArray(data.data) ? data.data : Array.isArray(data.models) ? data.models : [])
        .map(item => (typeof item === 'string' ? item : item?.id))
        .filter(id => typeof id === 'string' && id);
      if (!ids.length) throw new Error('中转站没有返回模型列表');
      localStorage.setItem(modelKey, JSON.stringify(ids));
      fillModels(Array.from(new Set([...ids, ...FALLBACK_MODELS])));
      if (!cfg.model.trim()) $('agent-model').value = ids[0];
      connection(`已读取 ${ids.length} 个模型，可在「模型名称」里选择。`);
    } catch (error) {
      connection(`读取模型列表失败：${error.message}。仍可手动填写模型名称。`, true);
    } finally {
      button.disabled = false;
    }
  }
  $('agent-refresh-models').addEventListener('click', refreshModels);

  $('agent-save').addEventListener('click', save);
  $('agent-clear').addEventListener('click', () => {
    $('agent-key').value = '';
    const current = readSettings();
    localStorage.setItem(storageKey, JSON.stringify({...current, key: ''}));
    connection('已从本机存储清除 API Key。');
  });
  if (!$('agent-key').value) connection('首次使用：填写中转站地址、模型名和 API Key，然后保存。');
  else connection('已读取本机设置。');

  function addMessage(role, text) {
    const node = document.createElement('div');
    node.className = `agent-message ${role}`;
    node.textContent = text;
    messages.append(node);
    messages.scrollTop = messages.scrollHeight;
    return node;
  }
  async function send() {
    const input = $('agent-input');
    const prompt = input.value.trim();
    if (!prompt) return;
    const cfg = readSettings();
    if (!cfg.base || !cfg.model || !cfg.key) {
      connection('请先填写 Base URL、模型名称和 API Key，并保存设置。', true);
      return;
    }
    if (!/^https:\/\//i.test(cfg.base)) {
      connection('Base URL 必须使用 HTTPS。', true);
      return;
    }
    const level = levels[cfg.level] || levels[1];
    input.value = '';
    addMessage('user', prompt);
    conversation.push({role: 'user', content: prompt});
    const pending = addMessage('assistant', '正在连接模型…');
    $('agent-send').disabled = true;
    status('请求发送到你配置的模型中转站…');
    try {
      const response = await fetch(`${cfg.base}/chat/completions`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'Authorization': `Bearer ${cfg.key}`},
        body: JSON.stringify({model: cfg.model, messages: conversation, reasoning_effort: level.effort, max_tokens: level.tokens, stream: false}),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data?.error?.message || data?.message || `请求失败（HTTP ${response.status}）`);
      const answer = data?.choices?.[0]?.message?.content;
      if (typeof answer !== 'string' || !answer.trim()) throw new Error('接口响应中没有 choices[0].message.content；请确认中转站兼容 Chat Completions。');
      pending.textContent = answer;
      conversation.push({role: 'assistant', content: answer});
      status(`完成 · ${cfg.model} · ${level.name}`);
    } catch (error) {
      pending.textContent = `调用失败：${error.message}`;
      conversation.pop();
      status('请检查中转站地址、模型名、密钥、接口兼容性和 CORS 设置。', true);
    } finally {
      $('agent-send').disabled = false;
      messages.scrollTop = messages.scrollHeight;
    }
  }
  $('agent-send').addEventListener('click', send);
  $('agent-input').addEventListener('keydown', event => {
    if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); send(); }
  });
})();
