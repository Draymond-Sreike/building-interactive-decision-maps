const state = {
  filter: 'all', selected: null, collapsed: new Set(), transform: null,
  token: '', config: null, decisions: null, ideas: null, editor: null,
  deleteIdeaId: null, connectionInterrupted: false,
};

const $ = id => document.getElementById(id);
const STATUS_ICONS = { confirmed: '✓', open: '?', superseded: '—', structural: '·' };
const truncate = (value, limit = 20) => String(value ?? '').length > limit ? `${String(value).slice(0, limit - 1)}…` : String(value ?? '');

function statusGroup(node) {
  if (node.kind !== 'decision') return 'structural';
  return state.config?.statuses?.find(item => item.id === node.status)?.visual_group ?? node.status;
}

function setConnection(label, mode) {
  $('connection-status').dataset.state = mode;
  $('connection-status').querySelector('.connection-text').textContent = label;
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  const body = response.status === 304 ? null : await response.json();
  if (!response.ok) throw new Error(body?.errors?.[0]?.message || '请求失败');
  return body;
}

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]));
  return value;
}

async function digest(value) {
  const data = new TextEncoder().encode(JSON.stringify(canonical(value)));
  const hash = await crypto.subtle.digest('SHA-256', data);
  return [...new Uint8Array(hash)].map(item => item.toString(16).padStart(2, '0')).join('');
}

function writeHeaders() {
  return { 'Content-Type': 'application/json', 'Origin': location.origin, 'X-Decision-Map-Token': state.token };
}

function visibleNodeIds() {
  const nodes = state.decisions.nodes;
  const byId = new Map(nodes.map(node => [node.id, node]));
  const keep = new Set();
  const matches = state.filter === 'all' ? nodes : nodes.filter(node => statusGroup(node) === state.filter);
  for (const match of matches) {
    let current = match;
    while (current && !keep.has(current.id)) {
      keep.add(current.id);
      current = byId.get(current.parent_id);
    }
  }
  const hidden = new Set();
  const children = new Map();
  for (const node of nodes) {
    if (node.parent_id) children.set(node.parent_id, [...(children.get(node.parent_id) || []), node.id]);
  }
  const hideDescendants = id => {
    for (const child of children.get(id) || []) { hidden.add(child); hideDescendants(child); }
  };
  for (const id of state.collapsed) hideDescendants(id);
  return new Set([...keep].filter(id => !hidden.has(id)));
}

function renderGraph() {
  if (!state.decisions || !globalThis.d3) return;
  const d3 = globalThis.d3;
  const svg = d3.select('#decision-map');
  const element = svg.node();
  const width = Math.max(640, element.clientWidth || 640);
  const visible = visibleNodeIds();
  const nodes = state.decisions.nodes.filter(node => visible.has(node.id));
  svg.selectAll('*').remove();
  if (!nodes.length) return;

  const hierarchy = d3.stratify().id(node => node.id).parentId(node => node.parent_id)(nodes);
  const root = d3.tree().nodeSize([66, 260])(hierarchy);
  const all = root.descendants();
  const minX = Math.min(...all.map(node => node.x));
  const maxX = Math.max(...all.map(node => node.x));
  const height = Math.max(560, maxX - minX + 120);
  svg.attr('viewBox', `0 0 ${width} ${height}`);
  const viewport = svg.append('g').attr('class', 'zoom-viewport');
  const graph = viewport.append('g').attr('transform', `translate(42,${60 - minX})`);

  graph.selectAll('path.tree-link').data(root.links()).join('path')
    .attr('class', 'tree-link')
    .attr('d', d3.linkHorizontal().x(point => point.y).y(point => point.x));

  const groups = graph.selectAll('g.tree-node').data(all).join('g')
    .attr('class', node => `tree-node ${node.data.id === state.selected ? 'is-selected' : ''} ${node.data.id === state.decisions.focus_node_id ? 'is-focus' : ''}`)
    .attr('transform', node => `translate(${node.y},${node.x})`)
    .attr('tabindex', 0).attr('role', 'treeitem')
    .on('click', (_, node) => selectNode(node.data.id))
    .on('keydown', (event, node) => { if (['Enter', ' '].includes(event.key)) { event.preventDefault(); selectNode(node.data.id); } });

  groups.append('rect').attr('class', 'node-body').attr('width', 220).attr('height', 50).attr('y', -25).attr('rx', 12);
  groups.append('text').attr('class', 'node-title').attr('x', 12).attr('y', -5).text(node => truncate(node.data.title));
  groups.append('text').attr('class', node => `node-status ${statusGroup(node.data)}`).attr('x', 12).attr('y', 15)
    .text(node => `${STATUS_ICONS[statusGroup(node.data)] || '?'} ${state.config?.statuses?.find(item => item.id === node.data.status)?.label || (node.data.kind === 'decision' ? node.data.status : '结构节点')}`);

  const parentIds = new Set(nodes.map(node => node.parent_id).filter(Boolean));
  const controls = groups.filter(node => parentIds.has(node.data.id)).append('g').attr('transform', 'translate(220,0)').attr('tabindex', 0).attr('role', 'button')
    .on('click', (event, node) => { event.stopPropagation(); toggleCollapsed(node.data.id); })
    .on('keydown', (event, node) => { if (['Enter', ' '].includes(event.key)) { event.preventDefault(); event.stopPropagation(); toggleCollapsed(node.data.id); } });
  controls.append('circle').attr('class', 'collapse-hit').attr('r', 12);
  controls.append('text').attr('class', 'collapse-symbol').text(node => state.collapsed.has(node.data.id) ? '+' : '−');

  const zoom = d3.zoom().scaleExtent([.35, 2.5]).on('zoom', event => { state.transform = event.transform; viewport.attr('transform', event.transform); });
  svg.call(zoom);
  state.zoomBehavior = zoom;
  state.svg = svg;
  const transform = state.transform || d3.zoomIdentity;
  svg.call(zoom.transform, transform);
}

function selectNode(id) { state.selected = id; renderGraph(); renderDetail(); }
function toggleCollapsed(id) { state.collapsed.has(id) ? state.collapsed.delete(id) : state.collapsed.add(id); renderGraph(); }

function renderSummary() {
  const counts = { confirmed: 0, open: 0 };
  for (const node of state.decisions?.nodes || []) if (statusGroup(node) in counts) counts[statusGroup(node)] += 1;
  $('confirmed-count').textContent = counts.confirmed;
  $('open-count').textContent = counts.open;
}

function renderDetail() {
  const node = state.decisions?.nodes.find(item => item.id === state.selected);
  $('collapse-selected').disabled = !node;
  if (!node) { $('detail-heading').textContent = '请选择一个节点'; return; }
  $('detail-heading').textContent = node.title;
  const content = $('detail-content');
  content.replaceChildren();
  const badge = document.createElement('span');
  const group = statusGroup(node);
  badge.className = `status-badge ${group}`;
  badge.textContent = `${STATUS_ICONS[group] || '?'} ${state.config?.statuses?.find(item => item.id === node.status)?.label || node.status}`;
  content.append(badge);
  for (const [heading, value] of [['摘要', node.summary], ['已选项', node.selected], ['来源', node.source?.path || node.source]]) {
    if (value == null || value === '') continue;
    const section = document.createElement('section'); section.className = 'detail-section';
    const title = document.createElement('h3'); title.textContent = heading;
    const paragraph = document.createElement('p'); paragraph.textContent = String(value);
    section.append(title, paragraph); content.append(section);
  }
  renderIdeas();
}

function renderIdeas() {
  const list = $('ideas'); list.replaceChildren();
  const ideas = (state.ideas?.ideas || []).filter(item => item.node_id === state.selected);
  for (const idea of ideas) {
    const item = document.createElement('article'); item.className = 'idea-item';
    const text = document.createElement('div'); text.textContent = idea.content;
    const meta = document.createElement('div'); meta.className = 'idea-meta'; meta.textContent = idea.status;
    item.append(text, meta);
    if (idea.status !== 'withdrawn') {
      const actions = document.createElement('div'); actions.className = 'idea-actions';
      const edit = document.createElement('button'); edit.type = 'button'; edit.textContent = '编辑'; edit.onclick = () => { state.editor = idea.id; $('edit-draft').value = idea.content; syncIdeaEditors(); };
      const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = '删除／撤回'; remove.onclick = () => { state.deleteIdeaId = idea.id; syncIdeaEditors(); };
      actions.append(edit, remove); item.append(actions);
    }
    list.append(item);
  }
  syncIdeaEditors();
}

function syncIdeaEditors() {
  $('edit-box').hidden = !state.editor;
  $('new-box').hidden = Boolean(state.editor);
  $('delete-box').hidden = !state.deleteIdeaId;
}

async function refresh() {
  const [bootstrap, decisions, ideas] = await Promise.all([api('/api/bootstrap'), api('/api/decisions'), api('/api/ideas')]);
  state.token = bootstrap.data.write_token; state.config = bootstrap.data.config;
  state.decisions = decisions.data.ledger; state.ideas = ideas.data.ledger;
  state.selected = state.selected && state.decisions.nodes.some(node => node.id === state.selected)
    ? state.selected : (state.decisions.focus_node_id || state.decisions.nodes[0]?.id || null);
  $('page-title').textContent = state.config.display?.title || '项目决策图';
  document.title = state.config.display?.title || '项目决策图';
  renderSummary(); renderGraph(); renderDetail(); setConnection('正常', 'healthy');
}

async function mutateIdea(path, method, body) {
  const inbox = state.ideas;
  await api(path, { method, headers: writeHeaders(), body: JSON.stringify({ expected_revision: inbox.revision, expected_sha256: await digest(inbox), ...body }) });
  await refresh();
}

$('filter').addEventListener('change', event => { state.filter = event.target.value; renderGraph(); });
$('expand-all').onclick = () => { state.collapsed.clear(); renderGraph(); };
$('collapse-all').onclick = () => { state.collapsed = new Set(state.decisions.nodes.map(node => node.parent_id).filter(Boolean)); renderGraph(); };
$('collapse-selected').onclick = () => state.selected && toggleCollapsed(state.selected);
$('zoom-in').onclick = () => state.svg?.transition().call(state.zoomBehavior.scaleBy, 1.25);
$('zoom-out').onclick = () => state.svg?.transition().call(state.zoomBehavior.scaleBy, .8);
$('reset-view').onclick = () => { state.transform = d3.zoomIdentity; state.svg?.transition().call(state.zoomBehavior.transform, d3.zoomIdentity); };
$('draft').addEventListener('input', event => { $('save').disabled = !state.selected || !event.target.value.trim(); });
$('save').onclick = async () => { try { await mutateIdea('/api/ideas', 'POST', { node_id: state.selected, content: $('draft').value }); $('draft').value = ''; $('save').disabled = true; $('message').textContent = '已保存新想法。'; } catch (error) { $('message').textContent = error.message; } };
$('save-edit').onclick = async () => { try { await mutateIdea(`/api/ideas/${encodeURIComponent(state.editor)}`, 'PATCH', { content: $('edit-draft').value }); state.editor = null; syncIdeaEditors(); $('message').textContent = '已保存修改。'; } catch (error) { $('message').textContent = error.message; } };
$('cancel-edit').onclick = () => { state.editor = null; syncIdeaEditors(); };
$('confirm-delete').onclick = async () => { try { await mutateIdea(`/api/ideas/${encodeURIComponent(state.deleteIdeaId)}`, 'DELETE', {}); state.deleteIdeaId = null; syncIdeaEditors(); $('message').textContent = '已完成删除或撤回。'; } catch (error) { $('message').textContent = error.message; } };
$('cancel-delete').onclick = () => { state.deleteIdeaId = null; syncIdeaEditors(); };
window.addEventListener('resize', renderGraph);

refresh().catch(() => setConnection('连接暂停', 'paused'));
setInterval(() => refresh().catch(() => { state.connectionInterrupted = true; setConnection('连接暂停', 'paused'); }), 1000);

