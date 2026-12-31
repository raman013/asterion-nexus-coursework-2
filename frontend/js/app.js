/* Asterion Nexus client application. UI operations call the Flask REST API. */
const state = {
  user: null,
  page: 'dashboard',
  selectedResource: null,
  selectedInspection: null,
  resources: [],
  specialists: [],
  bookings: [],
  inspections: [],
  dashboard: null,
  search: ''
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const titleCase = value => String(value || '').replaceAll('_', ' ').replace(/\b\w/g, letter => letter.toUpperCase());
const dateShort = value => value ? new Date(`${String(value).slice(0,10)}T00:00:00`).toLocaleDateString(undefined, {day:'2-digit',month:'short',year:'numeric'}) : '—';
const dateTime = value => value ? new Date(value.replace(' ', 'T') + (value.includes('Z') ? '' : '')).toLocaleString(undefined,{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}) : '';
const role = () => state.user?.role || '';
const isRole = (...roles) => roles.includes(role());
const offlineQueueKey = 'asterionNexusOfflineInspections';
const simulateOfflineKey = 'asterionNexusSimulateOffline';

function toast(message, isError = false) {
  const element = $('#toast');
  element.textContent = message;
  element.className = `toast show${isError ? ' error' : ''}`;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => element.className = 'toast', 3200);
}
function queueRead() {
  try { return JSON.parse(localStorage.getItem(offlineQueueKey) || '[]'); }
  catch { return []; }
}
function queueWrite(items) { localStorage.setItem(offlineQueueKey, JSON.stringify(items)); }
function isOfflineMode() { return !navigator.onLine || localStorage.getItem(simulateOfflineKey) === 'true'; }
function newUuid() {
  return (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : `nexus-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

async function start() {
  $('#loginForm').addEventListener('submit', handleLogin);
  $('#logoutButton').addEventListener('click', handleLogout);
  $('#mobileMenu').addEventListener('click', () => $('#sidebar').classList.toggle('open'));
  $('#sideNav').addEventListener('click', event => {
    const button = event.target.closest('[data-page]');
    if (button) navigate(button.dataset.page);
  });
  window.addEventListener('online', () => {
    updateConnection();
    if (queueRead().length && localStorage.getItem(simulateOfflineKey) !== 'true') syncOfflineQueue();
  });
  window.addEventListener('offline', updateConnection);
  updateConnection();
  try {
    const result = await api('/api/auth/me');
    if (result.user) enterApplication(result.user);
  } catch (error) {
    console.warn(error);
  }
}

async function handleLogin(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  $('#loginError').textContent = '';
  try {
    const result = await api('/api/auth/login', {method:'POST', body:{username:form.get('username'), password:form.get('password')}});
    enterApplication(result.user);
  } catch (error) {
    $('#loginError').textContent = error.message;
  }
}
async function handleLogout() {
  try { await api('/api/auth/logout', {method:'POST', body:{}}); } catch (error) { console.warn(error); }
  state.user = null;
  $('#appView').classList.add('hidden');
  $('#loginView').classList.remove('hidden');
  $('#loginForm').reset();
}
function enterApplication(user) {
  state.user = user;
  $('#loginView').classList.add('hidden');
  $('#appView').classList.remove('hidden');
  $('#userName').textContent = user.full_name;
  $('#userRole').textContent = titleCase(user.role);
  $('#userAvatar').textContent = (user.full_name || 'N').trim().charAt(0).toUpperCase();
  updateNavigation();
  navigate('dashboard');
}
function updateNavigation() {
  const allowed = {
    approvals: isRole('admin','reviewer','steward'),
    audit: isRole('admin','steward','project_manager')
  };
  $$('[data-page]').forEach(button => {
    if (Object.hasOwn(allowed, button.dataset.page)) button.classList.toggle('hidden', !allowed[button.dataset.page]);
  });
}
function updateConnection() {
  const element = $('#connectionStatus');
  if (!element) return;
  const offline = isOfflineMode();
  element.classList.toggle('offline', offline);
  element.innerHTML = `<i></i>${offline ? 'Offline mode' : 'Connected'}`;
}

async function navigate(page) {
  state.page = page;
  state.selectedResource = null;
  state.selectedInspection = null;
  $('#sidebar').classList.remove('open');
  const labels = {dashboard:'Overview',knowledge:'Knowledge resources',approvals:'Approvals',specialists:'Specialists',inspections:'Inspections',audit:'Audit history'};
  $('#breadcrumbCurrent').textContent = labels[page] || 'Overview';
  $$('[data-page]').forEach(button => button.classList.toggle('active', button.dataset.page === page));
  try {
    if (page === 'dashboard') await renderDashboard();
    else if (page === 'knowledge') await renderKnowledge();
    else if (page === 'approvals') await renderApprovals();
    else if (page === 'specialists') await renderSpecialists();
    else if (page === 'inspections') await renderInspections();
    else if (page === 'audit') await renderAudit();
  } catch (error) {
    $('#pageContent').innerHTML = `<div class="empty-state"><strong>Unable to load this section</strong>${esc(error.message)}</div>`;
    if (error.status === 401) handleLogout();
  }
}
function pageHeading(title, subtitle, actions = '') {
  return `<div class="page-heading"><div><span class="eyebrow">ASTERION NEXUS / WORKSPACE</span><h1>${title}</h1><p>${subtitle}</p></div><div class="heading-actions">${actions}</div></div>`;
}
function badge(status) { return `<span class="badge badge-${esc(status)}">${esc(titleCase(status))}</span>`; }
function emptyState(title, message) { return `<div class="empty-state"><strong>${esc(title)}</strong>${esc(message)}</div>`; }

async function renderDashboard() {
  const data = await api('/api/dashboard');
  state.dashboard = data;
  const c = data.counts;
  $('#approvalNavCount').textContent = c.pending_approvals || '';
  $('#pageContent').innerHTML = `${pageHeading(`Good ${greeting()}, ${esc(state.user.full_name.split(' ')[0])}`, 'Here is the current picture of knowledge, people and field activity across Nexus.')}
    <section class="stat-grid">
      ${statCard('Knowledge resources',c.resources,'▤','Managed resources')}
      ${statCard('Awaiting approval',c.pending_approvals,'✓','Review workflow')}
      ${statCard('Active specialists',c.specialists,'♙','Available profiles')}
      ${statCard('Inspection records',c.inspections,'⌕',`${c.signed_inspections} signed records`)}
    </section>
    <section class="dashboard-grid">
      <div class="panel"><div class="panel-header"><div><h3>Recent activity</h3><p>Latest recorded actions and decisions</p></div><span class="badge badge-approved">Live audit trail</span></div><div class="panel-body activity-list">${data.recent_activity.length ? data.recent_activity.map(activityRow).join('') : emptyState('No activity yet','Actions will appear here as the system is used.')}</div></div>
      <div class="panel"><div class="panel-header"><div><h3>Quick access</h3><p>Common workspace tasks</p></div></div><div class="panel-body quick-actions">
        <button class="quick-action" data-goto="knowledge"><span class="quick-icon">＋</span><span><strong>Create knowledge resource</strong><small>Add a governed document or procedure</small></span></button>
        ${isRole('admin','reviewer','steward') ? '<button class="quick-action" data-goto="approvals"><span class="quick-icon">✓</span><span><strong>Review submissions</strong><small>Check resources awaiting approval</small></span></button>' : ''}
        ${isRole('admin','project_manager','steward') ? '<button class="quick-action" data-goto="specialists"><span class="quick-icon">♙</span><span><strong>Allocate a specialist</strong><small>Check certification and availability</small></span></button>' : ''}
        ${isRole('admin','engineer','project_manager','steward') ? '<button class="quick-action" data-goto="inspections"><span class="quick-icon">⌕</span><span><strong>Record an inspection</strong><small>Capture field observations and evidence</small></span></button>' : ''}
      </div></div>
    </section>
    <div class="section-label">Operational focus</div><div class="content-card"><div class="card-top"><div><div class="card-title">Governed knowledge and traceable field decisions</div><p class="card-description">Nexus preserves resource versions, validates specialist eligibility and protects signed inspection evidence. This prototype uses local corporate-service demonstration data.</p></div><span class="badge badge-approved">Component-based</span></div></div>`;
  $$('[data-goto]').forEach(button => button.addEventListener('click', () => navigate(button.dataset.goto)));
}
function greeting() { const hour = new Date().getHours(); return hour < 12 ? 'morning' : hour < 17 ? 'afternoon' : 'evening'; }
function statCard(label, value, icon, note) { return `<article class="stat-card"><div class="stat-top"><span>${label}</span><span class="stat-icon">${icon}</span></div><div class="stat-value">${value}</div><div class="stat-note">${note}</div></article>`; }
function activityRow(item) { return `<div class="activity-item"><div class="activity-icon">◷</div><div class="activity-copy"><strong>${esc(titleCase(item.action))}</strong><span>${esc(item.user_name || 'System')} · ${esc(item.entity_type)} ${item.entity_id ? '#'+item.entity_id : ''}${item.details ? ' · '+esc(item.details) : ''}</span></div><div class="activity-time">${esc(dateTime(item.created_at))}</div></div>`; }

async function renderKnowledge() {
  const params = state.search ? `?q=${encodeURIComponent(state.search)}` : '';
  const result = await api(`/api/resources${params}`);
  state.resources = result.resources;
  let detail = '';
  if (state.selectedResource) {
    try { detail = resourceDetailMarkup(await api(`/api/resources/${state.selectedResource}`)); }
    catch { state.selectedResource = null; }
  }
  $('#pageContent').innerHTML = `${pageHeading('Knowledge resources','Discover approved guidance and manage controlled resource versions.', isRole('admin','author','steward','engineer','partner_engineer') ? '<button class="button button-primary" id="showCreateResource">＋ New resource</button>' : '')}
    <div class="two-column"><section class="stack"><div class="search-row"><input id="resourceSearch" placeholder="Search titles, descriptions or categories…" value="${esc(state.search)}"><button class="button button-secondary" id="searchResources">Search</button></div>
      ${state.resources.length ? state.resources.map(resourceCard).join('') : emptyState('No resources found','Create a knowledge resource or change your search.')}
    </section><section class="stack">${detail || (isRole('admin','author','steward','engineer','partner_engineer') ? resourceForm() : `<div class="content-card">${emptyState('Select a resource','Choose a resource to inspect its version history and governance details.')}</div>`)}</section></div>`;
  $('#searchResources').addEventListener('click', () => { state.search = $('#resourceSearch').value.trim(); renderKnowledge(); });
  $('#resourceSearch').addEventListener('keydown', event => { if (event.key === 'Enter') { state.search = event.currentTarget.value.trim(); renderKnowledge(); } });
  $('#showCreateResource')?.addEventListener('click', () => { state.selectedResource = null; renderKnowledge().then(() => $('#resourceTitle')?.focus()); });
  $('#createResourceForm')?.addEventListener('submit', createResource);
  $$('[data-resource-detail]').forEach(button => button.addEventListener('click', () => { state.selectedResource = Number(button.dataset.resourceDetail); renderKnowledge(); }));
  $$('[data-submit-resource]').forEach(button => button.addEventListener('click', () => submitResource(Number(button.dataset.submitResource))));
  $$('[data-withdraw-resource]').forEach(button => button.addEventListener('click', () => withdrawResource(Number(button.dataset.withdrawResource))));
  $('#newVersionForm')?.addEventListener('submit', addResourceVersion);
  $('#contributionForm')?.addEventListener('submit', addContribution);
}
function resourceCard(resource) {
  return `<article class="content-card"><div class="card-top"><div><div class="card-title">${esc(resource.title)}</div><div class="small muted">${esc(resource.category)} · ${esc(resource.owner_org)}</div></div>${badge(resource.status)}</div><p class="card-description">${esc(resource.description || 'No description supplied.')}</p><div class="meta-row"><span>Version ${resource.current_version}</span><span>By ${esc(resource.creator_name)}</span><span>${Number(resource.approval_count || 0)} approvals</span><span>${esc(titleCase(resource.access_level))} access</span></div><div class="card-actions"><button class="button button-secondary button-small" data-resource-detail="${resource.id}">View details</button>${resource.status === 'draft' && (resource.created_by === state.user.id || isRole('admin','steward')) ? `<button class="button button-primary button-small" data-submit-resource="${resource.id}">Submit for review</button>` : ''}${isRole('admin','steward') && resource.status !== 'withdrawn' ? `<button class="button button-danger button-small" data-withdraw-resource="${resource.id}">Withdraw</button>` : ''}</div></article>`;
}
function resourceForm() {
  return `<form id="createResourceForm" class="form-card"><h3>Create knowledge resource</h3><p>New resources begin as drafts and must pass review before publication.</p><div class="form-grid">
    <div class="field full"><label>Resource title</label><input id="resourceTitle" name="title" required maxlength="180" placeholder="e.g. Turbine Inspection Procedure"></div>
    <div class="field"><label>Category</label><select name="category"><option>Procedure</option><option>Checklist</option><option>Technical Note</option><option>Training Material</option><option>Guidance</option></select></div>
    <div class="field"><label>Access level</label><select name="access_level"><option value="internal">Internal</option><option value="project">Project</option><option value="restricted">Restricted</option></select></div>
    <div class="field"><label>Owning organisation</label><input name="owner_org" value="${esc(state.user.organisation)}" required></div>
    <div class="field"><label>Project (optional)</label><input name="project_name" placeholder="Project name"></div>
    <div class="field full"><label>Description</label><textarea name="description" placeholder="Purpose and scope of the resource"></textarea></div>
    <div class="field full"><label>Initial version content</label><textarea name="content" required placeholder="Enter the first version of the procedure or knowledge resource…"></textarea></div>
    <label class="check-field field full"><input type="checkbox" name="permission_to_reuse" checked> Permission to reuse the initial contribution is recorded.</label>
  </div><div class="form-actions"><button class="button button-primary" type="submit">Save draft</button></div></form>`;
}
function resourceDetailMarkup(data) {
  const r = data.resource;
  return `<div class="content-card"><div class="card-top"><div><div class="card-title">${esc(r.title)}</div><div class="small muted">Resource #${r.id} · Version ${r.current_version}</div></div>${badge(r.status)}</div><p class="card-description">${esc(r.description)}</p><div class="meta-row"><span>Owner: ${esc(r.owner_org)}</span><span>Access: ${esc(titleCase(r.access_level))}</span><span>Created by: ${esc(r.creator_name)}</span></div>
    <div class="detail-block"><h4>Current version content</h4><div class="small" style="white-space:pre-wrap;line-height:1.6">${esc(data.current_version?.content || 'No content')}</div></div>
    <div class="detail-block"><h4>Version history</h4>${data.versions.map(v => `<div class="version-row"><div><strong>Version ${v.version_number}</strong><small>${esc(v.change_summary)} · ${esc(v.author_name)} · ${dateShort(v.created_at)}</small></div><div>${badge(v.status)}</div></div>`).join('')}</div>
    <div class="detail-block"><h4>Review decisions (${data.approvals.length}/${data.required_approvals} approvals)</h4>${data.approvals.length ? data.approvals.map(a => `<div class="version-row"><div><strong>${esc(a.reviewer_name)}</strong><small>${esc(a.comment || 'No comment')} · ${dateShort(a.decided_at)}</small></div>${badge(a.decision)}</div>`).join('') : '<span class="small muted">No decisions recorded for the current version.</span>'}</div>
    <div class="detail-block"><h4>Ownership and contributions</h4>${data.contributions.map(c => `<div class="version-row"><div><strong>${esc(c.organisation)}</strong><small>${esc(c.contribution_description)}</small></div><span class="badge ${c.permission_to_reuse ? 'badge-approved' : 'badge-rejected'}">${c.permission_to_reuse ? 'Reuse allowed' : 'Reuse restricted'}</span></div>`).join('')}</div>
    ${r.status !== 'in_review' && r.status !== 'withdrawn' && (r.created_by === state.user.id || isRole('admin','steward')) ? `<form id="newVersionForm" class="detail-block"><h4>Create next version</h4><div class="field"><label>Change summary</label><input name="change_summary" required placeholder="Describe the change"></div><div class="field" style="margin-top:9px"><label>New version content</label><textarea name="content" required placeholder="Enter the revised content"></textarea></div><button class="button button-secondary button-small" style="margin-top:9px" type="submit">Save new version</button></form>` : ''}
    ${isRole('admin','author','steward') ? `<form id="contributionForm" class="detail-block"><h4>Record a contribution</h4><div class="field"><label>Organisation</label><input name="organisation" required placeholder="Partner or client organisation"></div><div class="field" style="margin-top:8px"><label>Contribution description</label><input name="contribution_description" required placeholder="Section, appendix or diagram supplied"></div><label class="check-field" style="margin-top:8px"><input type="checkbox" name="permission_to_reuse"> Permission to reuse is granted</label><button class="button button-secondary button-small" style="margin-top:9px" type="submit">Record contribution</button></form>` : ''}
    <div class="card-actions"><button class="button button-secondary button-small" id="closeResourceDetail">Close details</button></div></div>`;
}
async function createResource(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const payload = Object.fromEntries(form.entries());
  payload.permission_to_reuse = form.get('permission_to_reuse') === 'on';
  try { const result = await api('/api/resources',{method:'POST',body:payload}); toast(result.message); state.selectedResource = result.id; renderKnowledge(); }
  catch(error){ toast(error.message,true); }
}
async function submitResource(id) {
  try { const result = await api(`/api/resources/${id}/submit`,{method:'POST',body:{}}); toast(result.message); renderKnowledge(); }
  catch(error){ toast(error.message,true); }
}
async function withdrawResource(id) {
  if (!confirm('Withdraw this resource? Historical versions will be retained.')) return;
  try { const result = await api(`/api/resources/${id}/withdraw`,{method:'POST',body:{}}); toast(result.message); state.selectedResource = id; renderKnowledge(); }
  catch(error){ toast(error.message,true); }
}
async function addResourceVersion(event) {
  event.preventDefault(); const form = new FormData(event.currentTarget);
  try { const result = await api(`/api/resources/${state.selectedResource}/versions`,{method:'POST',body:Object.fromEntries(form.entries())}); toast(result.message); renderKnowledge(); }
  catch(error){ toast(error.message,true); }
}
async function addContribution(event) {
  event.preventDefault(); const form = new FormData(event.currentTarget);
  try { const result = await api(`/api/resources/${state.selectedResource}/contributions`,{method:'POST',body:{organisation:form.get('organisation'),contribution_description:form.get('contribution_description'),permission_to_reuse:form.get('permission_to_reuse')==='on'}}); toast(result.message); renderKnowledge(); }
  catch(error){ toast(error.message,true); }
}

async function renderApprovals() {
  const result = await api('/api/approvals');
  $('#pageContent').innerHTML = `${pageHeading('Approval workflow','Independent review protects the integrity of published knowledge.',`<span class="badge badge-in_review">${result.approvals.length} awaiting review</span>`)}
    <div class="content-card" style="margin-bottom:16px"><div class="card-title">Publication control</div><p class="card-description">A resource becomes approved only after ${result.required_approvals} independent approvals. Rejection returns the resource to the author for correction.</p></div>
    <div class="stack">${result.approvals.length ? result.approvals.map(item => `<article class="content-card"><div class="card-top"><div><div class="card-title">${esc(item.title)}</div><div class="small muted">Resource #${item.resource_id} · Version ${item.current_version} · ${esc(item.owner_org)}</div></div>${badge('in_review')}</div><p class="card-description">${esc(item.content)}</p><div class="meta-row"><span>${item.approval_count}/${result.required_approvals} approvals recorded</span><span>${item.rejection_count} rejections</span></div>${item.reviewed_by_me ? '<p class="small muted" style="margin:12px 0 0">You have already reviewed this version.</p>' : `<form class="review-form" data-review-id="${item.resource_id}" style="margin-top:14px"><div class="field"><label>Review comment</label><input name="comment" placeholder="Add a brief reason or note"></div><div class="card-actions"><button class="button button-success button-small" name="decision" value="approved">Approve version</button><button class="button button-danger button-small" name="decision" value="rejected">Reject version</button></div></form>`}</article>`).join('') : emptyState('No pending reviews','There are no resources awaiting a review decision.')}</div>`;
  $$('.review-form').forEach(form => form.addEventListener('submit', async event => {
    event.preventDefault(); const submitter = event.submitter; const payload = {decision:submitter.value,comment:new FormData(form).get('comment')};
    try { const response = await api(`/api/resources/${form.dataset.reviewId}/review`,{method:'POST',body:payload}); toast(`${response.message} Status: ${titleCase(response.resource_status)}.`); renderApprovals(); }
    catch(error){toast(error.message,true);}
  }));
}

async function renderSpecialists() {
  const [specialistResult, bookingResult] = await Promise.all([api('/api/specialists'),api('/api/bookings')]);
  state.specialists = specialistResult.specialists; state.bookings = bookingResult.bookings;
  const canManage = isRole('admin','project_manager','steward');
  $('#pageContent').innerHTML = `${pageHeading('Specialist allocation','Verify certification, client acceptance and availability before confirming an assignment.')}
    <section class="two-column"><div class="stack"><div class="panel"><div class="panel-header"><div><h3>Specialist directory</h3><p>Profiles and current certifications</p></div><span class="badge badge-approved">${state.specialists.length} profiles</span></div><div class="panel-body stack">${state.specialists.map(specialistCard).join('') || emptyState('No specialists','Create a specialist profile to begin.')}</div></div>
      <div class="panel"><div class="panel-header"><div><h3>Confirmed bookings</h3><p>Current and future specialist reservations</p></div></div><div class="panel-body">${state.bookings.length ? state.bookings.map(b => `<div class="booking-row"><div><strong>${esc(b.specialist_name)}</strong><small>${esc(b.project_name)} · ${esc(b.client_name)}<br>${dateShort(b.start_date)} – ${dateShort(b.end_date)}</small></div>${badge(b.status)}${canManage && b.status==='confirmed' ? `<button class="button button-danger button-small" data-cancel-booking="${b.id}">Cancel</button>` : ''}</div>`).join('') : '<span class="small muted">No bookings have been created yet.</span>'}</div></div>
    </div><div class="stack">${canManage ? specialistCreateForm() + bookingForm() : `<div class="content-card">${emptyState('Allocation permissions','Project managers, stewards and administrators can create specialist profiles and bookings.')}</div>`}</div></section>`;
  $('#createSpecialistForm')?.addEventListener('submit', createSpecialist);
  $('#createBookingForm')?.addEventListener('submit', createBooking);
  $$('[data-cert-form]').forEach(form => form.addEventListener('submit', addCertification));
  $$('[data-cancel-booking]').forEach(button => button.addEventListener('click', () => cancelBooking(Number(button.dataset.cancelBooking))));
}
function specialistCard(s) {
  const certifications = s.certifications.map(c => {
    const valid = c.expires_on >= new Date().toISOString().slice(0,10);
    return `<div class="cert-row"><div><strong>${esc(c.name)}</strong><small>Expires ${dateShort(c.expires_on)}</small></div><span class="badge ${valid?'badge-approved':'badge-rejected'}">${valid?'Current':'Expired'}</span></div>`;
  }).join('') || '<span class="small muted">No certifications recorded.</span>';
  return `<article class="content-card"><div class="card-top"><div><div class="card-title">${esc(s.full_name)}</div><div class="small muted">${esc(s.office)} office · ${s.experience_years} years' experience</div></div><span class="badge badge-approved">${s.active?'Active':'Inactive'}</span></div><div class="meta-row"><span>${esc(s.email)}</span></div><div class="detail-block"><h4>Certifications</h4>${certifications}</div>${isRole('admin','project_manager','steward') ? `<form class="detail-block" data-cert-form="${s.id}"><h4>Add certification</h4><div class="field"><label>Certification name</label><input name="name" required placeholder="Exact certification title"></div><div class="form-grid" style="margin-top:8px"><div class="field"><label>Issued on</label><input type="date" name="issued_on" required></div><div class="field"><label>Expires on</label><input type="date" name="expires_on" required></div></div><button class="button button-secondary button-small" style="margin-top:9px" type="submit">Add certification</button></form>` : ''}</article>`;
}
function specialistCreateForm() { return `<form id="createSpecialistForm" class="form-card"><h3>Add specialist</h3><p>Create a profile before recording certifications and bookings.</p><div class="form-grid"><div class="field full"><label>Full name</label><input name="full_name" required></div><div class="field full"><label>Email</label><input name="email" type="email" required></div><div class="field"><label>Office</label><input name="office" required></div><div class="field"><label>Experience (years)</label><input name="experience_years" type="number" min="0" step="0.5" value="1" required></div></div><div class="form-actions"><button class="button button-primary" type="submit">Create profile</button></div></form>`; }
function bookingForm() { return `<form id="createBookingForm" class="form-card"><h3>Allocate specialist</h3><p>All eligibility conditions must pass before confirmation.</p><div class="form-grid"><div class="field full"><label>Specialist</label><select name="specialist_id" required>${state.specialists.map(s=>`<option value="${s.id}">${esc(s.full_name)} – ${esc(s.office)}</option>`).join('')}</select></div><div class="field full"><label>Project name</label><input name="project_name" required></div><div class="field full"><label>Client name</label><input name="client_name" required></div><div class="field"><label>Start date</label><input type="date" name="start_date" required></div><div class="field"><label>End date</label><input type="date" name="end_date" required></div><div class="field full"><label>Required certification (exact name)</label><input name="required_certification" required placeholder="Match a specialist certification"></div><div class="field full"><label>Minimum experience (years)</label><input name="minimum_experience_years" type="number" min="0" step="0.5" value="0" required></div><label class="check-field field full"><input type="checkbox" name="client_accepted" required> Client acceptance has been obtained</label></div><div class="form-actions"><button class="button button-primary" type="submit">Check and confirm booking</button></div></form>`; }
async function createSpecialist(event) { event.preventDefault(); const f=new FormData(event.currentTarget); const payload=Object.fromEntries(f.entries()); try{const r=await api('/api/specialists',{method:'POST',body:payload});toast(r.message);renderSpecialists();}catch(e){toast(e.message,true);} }
async function addCertification(event) { event.preventDefault(); const f=new FormData(event.currentTarget); try{const r=await api(`/api/specialists/${event.currentTarget.dataset.certForm}/certifications`,{method:'POST',body:Object.fromEntries(f.entries())});toast(r.message);renderSpecialists();}catch(e){toast(e.message,true);} }
async function createBooking(event) { event.preventDefault(); const f=new FormData(event.currentTarget); const payload=Object.fromEntries(f.entries()); payload.client_accepted=f.get('client_accepted')==='on'; try{const r=await api('/api/bookings',{method:'POST',body:payload});toast(r.message);renderSpecialists();}catch(e){toast(e.message,true);} }
async function cancelBooking(id) { if(!confirm('Cancel this booking?'))return; try{const r=await api(`/api/bookings/${id}/cancel`,{method:'POST',body:{}});toast(r.message);renderSpecialists();}catch(e){toast(e.message,true);} }

async function renderInspections() {
  const [result] = await Promise.all([api('/api/inspections')]);
  state.inspections = result.inspections;
  let detail = '';
  if (state.selectedInspection) {
    try { detail = inspectionDetailMarkup(await api(`/api/inspections/${state.selectedInspection}`)); }
    catch { state.selectedInspection = null; }
  }
  const queue = queueRead();
  const offline = isOfflineMode();
  const canCreate = isRole('admin','engineer','project_manager','steward');
  $('#pageContent').innerHTML = `${pageHeading('Field inspections','Capture evidence, work through connectivity interruptions and preserve client-signed records.')}
    <div class="offline-banner"><span><strong>${offline?'Offline capture is enabled':'Connectivity available'}</strong> · ${queue.length} pending record(s) stored on this device.</span><div class="heading-actions"><label class="check-field"><input id="simulateOffline" type="checkbox" ${localStorage.getItem(simulateOfflineKey)==='true'?'checked':''}> Simulate offline</label><button id="syncQueue" class="button button-secondary button-small" ${offline||!queue.length?'disabled':''}>Synchronise pending records</button></div></div>
    <div class="two-column"><section class="stack">${state.inspections.length ? state.inspections.map(inspectionCard).join('') : emptyState('No inspections recorded','Create an inspection to start recording field evidence.')}${queue.length ? `<div class="content-card"><div class="card-title">Pending on this device</div>${queue.map(item=>`<div class="version-row"><div><strong>${esc(item.project_name)}</strong><small>${esc(item.site)} · ${esc(item.client_uuid)}</small></div><span class="badge badge-in_review">Pending sync</span></div>`).join('')}</div>`:''}</section><section class="stack">${detail || (canCreate ? inspectionCreateForm() : `<div class="content-card">${emptyState('Inspection access','Your role can view inspection records but cannot create them.')}</div>`)}</section></div>`;
  $('#simulateOffline')?.addEventListener('change', event => { localStorage.setItem(simulateOfflineKey,event.target.checked?'true':'false'); updateConnection(); renderInspections(); });
  $('#syncQueue')?.addEventListener('click', syncOfflineQueue);
  $('#createInspectionForm')?.addEventListener('submit', createInspectionFromUI);
  $$('[data-inspection-detail]').forEach(button => button.addEventListener('click',()=>{state.selectedInspection=Number(button.dataset.inspectionDetail);renderInspections();}));
  $('#observationForm')?.addEventListener('submit', addInspectionObservation);
  $('#submitInspection')?.addEventListener('click', submitInspection);
  $('#signInspectionForm')?.addEventListener('submit', signInspection);
  $('#amendmentForm')?.addEventListener('submit', addInspectionAmendment);
  if (navigator.onLine && !offline && queue.length) $('#syncQueue')?.removeAttribute('disabled');
}
function inspectionCard(i) { return `<article class="content-card"><div class="card-top"><div><div class="card-title">${esc(i.project_name)}</div><div class="small muted">${esc(i.site)} · Inspection #${i.id}</div></div>${badge(i.status)}</div><div class="meta-row"><span>Inspector: ${esc(i.inspector_name)}</span><span>${i.observation_count} observations</span><span>${dateShort(i.created_at)}</span></div><div class="card-actions"><button class="button button-secondary button-small" data-inspection-detail="${i.id}">Open inspection</button></div></article>`; }
function inspectionCreateForm() { return `<form id="createInspectionForm" class="form-card"><h3>New inspection record</h3><p>Records are assigned a unique client identifier to prevent duplicate synchronisation.</p><div class="form-grid"><div class="field full"><label>Project name</label><input name="project_name" required></div><div class="field full"><label>Site / installation</label><input name="site" required></div><div class="field full"><label>Guidance reference or version</label><input name="guidance_reference" placeholder="e.g. Procedure v2.1"></div><div class="field full"><label>Initial observation (optional)</label><textarea name="observation_text" placeholder="Record an observation from the inspection"></textarea></div><div class="field"><label>Severity</label><select name="severity"><option value="low">Low</option><option value="medium" selected>Medium</option><option value="high">High</option><option value="critical">Critical</option></select></div></div><div class="form-actions"><button class="button button-primary" type="submit">Save inspection</button></div></form>`; }
function inspectionDetailMarkup(data) {
  const i=data.inspection;
  const canEdit = isRole('admin','engineer','project_manager','steward');
  return `<div class="content-card"><div class="card-top"><div><div class="card-title">${esc(i.project_name)}</div><div class="small muted">${esc(i.site)} · Inspection #${i.id}</div></div>${badge(i.status)}</div><div class="meta-row"><span>Inspector: ${esc(i.inspector_name)}</span><span>Guidance: ${esc(i.guidance_reference||'Not specified')}</span><span>Created: ${dateShort(i.created_at)}</span></div>
    <div class="detail-block"><h4>Observations (${data.observations.length})</h4>${data.observations.length?data.observations.map(o=>`<div class="observation"><span class="severity severity-${esc(o.severity)}">${esc(o.severity)}</span><p>${esc(o.observation_text)}</p><span class="tiny muted">${esc(o.author_name)} · ${dateShort(o.created_at)}</span></div>`).join(''):'<span class="small muted">No observations recorded.</span>'}</div>
    ${i.status!=='signed' && canEdit ? `<form id="observationForm" class="detail-block"><h4>Add observation</h4><div class="field"><label>Observation</label><textarea name="observation_text" required></textarea></div><div class="field" style="margin-top:8px"><label>Severity</label><select name="severity"><option>low</option><option selected>medium</option><option>high</option><option>critical</option></select></div><button class="button button-secondary button-small" style="margin-top:9px" type="submit">Add observation</button></form>`:''}
    ${i.status==='draft' && canEdit ? `<div class="detail-block"><button id="submitInspection" class="button button-primary button-small">Submit for client sign-off</button></div>`:''}
    ${i.status==='submitted' && isRole('admin','client_representative') ? `<form id="signInspectionForm" class="detail-block"><h4>Client sign-off</h4><p class="small muted">Typed sign-off confirmation for this coursework prototype.</p><div class="field"><label>Client representative name</label><input name="client_signature" required placeholder="Full name of representative"></div><button class="button button-success button-small" style="margin-top:9px" type="submit">Confirm sign-off</button></form>`:''}
    ${i.status==='signed' ? `<div class="detail-block"><h4>Signed evidence</h4><p class="small">Signed by <strong>${esc(i.client_signature)}</strong> on ${dateTime(i.signed_at)}. The original inspection record is locked.</p><form id="amendmentForm"><div class="field"><label>Separate amendment</label><textarea name="amendment_text" required placeholder="Record a correction or later consolidated finding without changing signed evidence"></textarea></div><button class="button button-secondary button-small" style="margin-top:9px" type="submit">Append amendment</button></form></div>`:''}
    ${data.amendments.length ? `<div class="detail-block"><h4>Separate amendments</h4>${data.amendments.map(a=>`<div class="version-row"><div><strong>${esc(a.author_name)}</strong><small>${esc(a.amendment_text)} · ${dateShort(a.created_at)}</small></div><span class="badge badge-in_review">Amendment</span></div>`).join('')}</div>`:''}
    <div class="card-actions"><button id="closeInspectionDetail" class="button button-secondary button-small">Close details</button></div></div>`;
}
async function createInspectionFromUI(event) {
  event.preventDefault(); const form=new FormData(event.currentTarget);
  const payload={client_uuid:newUuid(),project_name:form.get('project_name'),site:form.get('site'),guidance_reference:form.get('guidance_reference'),observations:form.get('observation_text')?[{observation_text:form.get('observation_text'),severity:form.get('severity')}]:[]};
  if(isOfflineMode()) { const queue=queueRead(); queue.push(payload); queueWrite(queue); toast('Inspection saved on this device and queued for synchronisation.'); renderInspections(); return; }
  try { const result=await api('/api/inspections',{method:'POST',body:payload}); toast(result.message); state.selectedInspection=result.id; renderInspections(); }
  catch(error){ if(!navigator.onLine){const queue=queueRead();queue.push(payload);queueWrite(queue);toast('Connection lost. Inspection queued on this device.');renderInspections();}else toast(error.message,true); }
}
async function syncOfflineQueue() {
  const records=queueRead();
  if(!records.length){toast('There are no pending records to synchronise.');return;}
  if(!navigator.onLine){toast('The device is offline. Reconnect before synchronising.',true);return;}
  try {
    const result=await api('/api/inspections/sync',{method:'POST',body:{records}});
    const completedIds=new Set([...result.synced,...result.duplicates].map(item=>item.client_uuid));
    queueWrite(records.filter(item=>!completedIds.has(item.client_uuid)));
    toast(`${result.synced.length} record(s) synchronised; ${result.duplicates.length} duplicate(s) safely ignored; ${result.errors.length} error(s).`,result.errors.length>0);
    if(result.errors.length) console.warn('Sync errors',result.errors);
    renderInspections();
  } catch(error){toast(error.message,true);}
}
async function addInspectionObservation(event){event.preventDefault();const f=new FormData(event.currentTarget);try{const r=await api(`/api/inspections/${state.selectedInspection}/observations`,{method:'POST',body:Object.fromEntries(f.entries())});toast(r.message);renderInspections();}catch(e){toast(e.message,true);}}
async function submitInspection(){try{const r=await api(`/api/inspections/${state.selectedInspection}/submit`,{method:'POST',body:{}});toast(r.message);renderInspections();}catch(e){toast(e.message,true);}}
async function signInspection(event){event.preventDefault();const f=new FormData(event.currentTarget);try{const r=await api(`/api/inspections/${state.selectedInspection}/sign`,{method:'POST',body:Object.fromEntries(f.entries())});toast(r.message);renderInspections();}catch(e){toast(e.message,true);}}
async function addInspectionAmendment(event){event.preventDefault();const f=new FormData(event.currentTarget);try{const r=await api(`/api/inspections/${state.selectedInspection}/amendments`,{method:'POST',body:Object.fromEntries(f.entries())});toast(r.message);renderInspections();}catch(e){toast(e.message,true);}}

async function renderAudit() {
  const result=await api('/api/audit?limit=150');
  $('#pageContent').innerHTML=`${pageHeading('Audit history','A traceable record of key decisions, changes and operational events.')}
    <div class="content-card"><div class="panel-header" style="padding:0 0 14px;margin-bottom:5px"><div><h3>System activity log</h3><p>${result.events.length} most recent event(s)</p></div><span class="badge badge-approved">Traceability enabled</span></div>
    <div class="table-wrap"><table class="data-table"><thead><tr><th>Timestamp</th><th>User</th><th>Action</th><th>Entity</th><th>Details</th></tr></thead><tbody>${result.events.map(e=>`<tr><td>${esc(dateTime(e.created_at))}</td><td>${esc(e.user_name||'System')}<br><span class="tiny muted">${esc(e.user_role||'')}</span></td><td><strong>${esc(titleCase(e.action))}</strong></td><td>${esc(e.entity_type)} ${e.entity_id?'#'+e.entity_id:''}</td><td>${esc(e.details)}</td></tr>`).join('')}</tbody></table></div></div>`;
}

document.addEventListener('click', event => {
  if(event.target.id==='closeResourceDetail'){state.selectedResource=null;renderKnowledge();}
  if(event.target.id==='closeInspectionDetail'){state.selectedInspection=null;renderInspections();}
});

document.addEventListener('DOMContentLoaded', start);
