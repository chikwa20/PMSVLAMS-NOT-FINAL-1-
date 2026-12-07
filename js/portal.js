(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const main = $('#portalMain');
  const nav = $('#portalNav');
  const state = { user: null, view: 'dashboard', selectedStall: null, resubmitId: null, retryBillId: null, stalls: [], categories: [], vendors: [], applications: [], leases: [], bills: [], payments: [], reports: null, users: [], audit: [], notifications: [] };
  let stallRefreshTimer = null;
  const menus = {
    supervisor: [['dashboard','Overview'],['applications','Applications'],['users','People and accounts'],['vendor-reports','Vendor wall'],['stalls','Stall inventory'],['leases','Leases'],['billing','Rent and payments'],['reports','Reports'],['audit','Audit trail'],['notifications','Notifications']],
    staff: [['dashboard','Overview'],['applications','Applications'],['vendors','People and collectors'],['vendor-reports','Vendor wall'],['stalls','Stall inventory'],['leases','Leases'],['billing','Rent and payments'],['reports','Reports'],['notifications','Notifications']],
    collector: [['dashboard','Overview'],['billing','Collect rent'],['payments','Payment history'],['vendor-reports','Report an issue'],['reports','Collection reports'],['notifications','Notifications']],
    vendor: [['dashboard','My account'],['stalls','Browse stalls'],['applications','My applications'],['leases','My lease'],['billing','My bills'],['payments','Payment history'],['vendor-reports','Report an issue'],['notifications','Notifications']]
  };
  const label = {supervisor:'Administrator',staff:'Leasing Officer',collector:'Cashier / Collection Officer',vendor:'Vendor / Applicant'};

  async function api(path, options = {}) {
    const response = await fetch(path, { credentials: 'same-origin', ...options });
    let result = {};
    try { result = await response.json(); } catch (_) { /* API error without JSON body */ }
    if (response.status === 401) { location.replace('/html/login.html'); throw new Error('Please sign in again.'); }
    if (!response.ok || result.ok === false) { const error=new Error(result.error || 'The request could not be completed.'); error.status=response.status; throw error; }
    return result.data !== undefined ? result.data : result;
  }

  function esc(value) { return String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
  function peso(value) { return '₱' + Number(value || 0).toLocaleString('en-PH',{minimumFractionDigits:2,maximumFractionDigits:2}); }
  function date(value) { if (!value) return '—'; const parsed = new Date(value.length === 10 ? value + 'T00:00:00' : value); return Number.isNaN(parsed.valueOf()) ? value : parsed.toLocaleDateString('en-PH',{year:'numeric',month:'short',day:'numeric'}); }
  function statusPill(status) { const cls = String(status || '').toLowerCase().replaceAll(' ','-'); return `<span class="status-pill ${esc(cls)}">${esc(status || 'Unknown')}</span>`; }
  function toast(message) { const box = $('#portalToast'); box.textContent = message; box.classList.add('show'); clearTimeout(toast.timer); toast.timer = setTimeout(() => box.classList.remove('show'), 3000); }
  function fail(error) { toast(error.message || 'The request could not be completed.'); }
  function heading(title, sub = '') { return `<div class="portal-heading"><div><p class="eyebrow">${esc(label[state.user.role] || 'MARKET OPERATIONS')}</p><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ''}</div></div>`; }
  function table(headers, rows, empty = 'No records yet.') { return `<div class="portal-table-wrap"><table class="portal-table"><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows || `<tr><td colspan="${headers.length}" class="empty-state">${esc(empty)}</td></tr>`}</tbody></table></div>`; }
  function row(mainText, detail, right = '') { return `<article class="portal-row"><div class="portal-row-main"><strong>${esc(mainText)}</strong><small>${esc(detail || '')}</small></div><div class="portal-row-actions">${right}</div></article>`; }
  function stat(title, value, detail = '') { return `<article class="portal-card"><p>${esc(title)}</p><strong class="portal-card-value">${esc(value)}</strong><p>${esc(detail)}</p></article>`; }
  function updateNotificationBadge() {
    const menuButton=nav.querySelector('button[data-view="notifications"]');if(!menuButton)return;
    const unread=state.notifications.filter(item=>!Number(item.is_read)).length;
    let badge=menuButton.querySelector('.notification-badge');
    if(!unread){badge?.remove();return;}
    if(!badge){badge=document.createElement('span');badge.className='notification-badge';menuButton.appendChild(badge);}
    badge.textContent=String(unread);badge.setAttribute('aria-label',`${unread} unread notifications`);
  }

  async function load(view = state.view) {
    state.view = view;
    if (view !== 'stalls') { clearInterval(stallRefreshTimer); stallRefreshTimer = null; }
    main.innerHTML = '<div class="loading-state">Loading…</div>';
    try {
      try { state.notifications = await api('/api/notifications'); } catch (_) { state.notifications = []; }
      const unread = state.notifications.filter(n => !Number(n.is_read)).length;
      nav.innerHTML = (menus[state.user.role] || []).map(([key,title]) => `<button type="button" data-view="${key}" aria-current="${view === key ? 'page' : 'false'}">${esc(title)}${key === 'notifications' && unread ? `<span class="notification-badge" aria-label="${unread} unread notifications">${unread}</span>` : ''}</button>`).join('');
      if (view === 'dashboard') await renderDashboard();
      else if (view === 'profile') await renderProfile();
      else if (view === 'stalls') await renderStalls();
      else if (view === 'applications') await renderApplications();
      else if (view === 'vendors') await renderVendors();
      else if (view === 'vendor-reports') await renderVendorReports();
      else if (view === 'leases') await renderLeases();
      else if (view === 'billing') await renderBilling();
      else if (view === 'payments') await renderPayments();
      else if (view === 'reports') await renderReports();
      else if (view === 'users' || view === 'archived-users') await renderUsers();
      else if (view === 'audit') await renderAudit();
      else if (view === 'notifications') await renderNotifications();
    } catch (error) { main.innerHTML = `<div class="empty-state">${esc(error.message)}</div>`; }
    main.focus({preventScroll:true});
  }

  async function renderDashboard() {
    const data = await api('/api/dashboard');
    let html = heading(state.user.role === 'vendor' ? `Welcome, ${state.user.name.split(' ')[0]}` : 'Market overview', state.user.role === 'vendor' ? 'Your applications, lease, and rental balance in one place.' : 'A current view of stalls, leasing activity, and rental collections.');
    if (state.user.role === 'vendor') {
      if (!data.vendor) { main.innerHTML = html + '<div class="empty-state">Your vendor profile is not linked. Please contact the administrator.</div>'; return; }
      state.applications = data.applications || []; state.bills = data.bills || []; state.payments = data.payments || [];
      html += `<div class="portal-cards">${stat('My stall',data.stall?.number || 'Not assigned',data.stall?.section || 'Apply to rent an available stall')}${stat('Lease status',data.lease?.status || 'No active lease',data.lease ? `Ends ${date(data.lease.end_date)}` : 'Your application status is shown below')}${stat('Outstanding rent',peso(data.outstanding),'Open a bill to view its details')}${stat('Applications in progress',data.pendingApplications,'Pending review or returned for updates')}</div>`;
      html += '<section class="portal-section"><div class="portal-section-title"><h2>Next steps</h2></div><div class="portal-actions"><button class="portal-button" data-view="stalls">Browse stalls</button><button class="btn-primary" data-view="stalls">Apply for an available stall</button><button class="portal-button" data-view="billing">View rent bills</button><button class="portal-button" data-view="applications">Track applications</button></div></section>';
      html += '<section class="portal-section"><div class="portal-section-title"><h2>Recent application</h2></div>' + (state.applications[0] ? row(state.applications[0].businessName, `${state.applications[0].id} · Submitted ${date(state.applications[0].submittedAt)}`, statusPill(state.applications[0].status)) : '<div class="empty-state">No stall application yet.</div>') + '</section>';
    } else {
      const cards = [stat('Stalls',data.totalStalls,data.availableStalls + ' available'),stat('Occupied',data.occupiedStalls,'Currently leased stalls'),stat('Active vendors',data.vendors,'Vendor records in good standing'),stat('Pending applications',data.pendingApplications,'Waiting for review'),stat('Leases expiring',data.expiringLeases,'Within the next 30 days'),stat('Expired leases',data.expiredLeases,'Past the agreed end date'),stat('Overdue rent',peso(data.overdueBalance),'Outstanding rental balance')];
      if (state.user.role === 'collector') cards.push(stat('Collected today',peso(data.collectionsToday),'Confirmed rental payments'),stat('Payments pending',data.pendingPayments || 0,'Awaiting review'));
      html += `<div class="portal-cards">${cards.join('')}</div>`;
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Quick actions</h2></div><div class="portal-actions">${(menus[state.user.role] || []).filter(([v])=>['applications','stalls','billing','reports'].includes(v)).map(([v,t])=>`<button class="portal-button" data-view="${v}">${esc(t)}</button>`).join('')}</div></section>`;
    }
    main.innerHTML = html;
  }

  async function renderProfile() {
    const profile=await api('/api/profile');
    let businessField='';
    if(state.user.role==='vendor'){
      const categories=await api('/api/business-categories');
      const choices=`${profile.shopType&&!categories.some(c=>c.name===profile.shopType||c.id===profile.shopType)?`<option value="${esc(profile.shopType)}" selected>${esc(profile.shopType)} (archived)</option>`:''}${categories.map(c=>`<option value="${esc(c.id)}" ${c.name===profile.shopType||c.id===profile.shopType?'selected':''}>${esc(c.name)}</option>`).join('')}`;
      businessField=`<label>Business type<select name="shopType" required><option value="">Choose a business type</option>${choices}</select></label>`;
    }
    main.innerHTML = heading('My profile','Update your account details and password.') + `<form id="profileForm" class="portal-form"><label>Full name<input name="name" value="${esc(profile.name)}" required /></label><label>Username<input name="username" value="${esc(profile.username)}" minlength="3" maxlength="40" required autocomplete="username" /></label>${businessField}<label>Contact number<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" minlength="7" maxlength="15" value="${esc(profile.contact || '')}" required /></label><label>Email<input name="email" type="email" value="${esc(profile.email || '')}" /></label><label class="full">Address<input name="address" value="${esc(profile.address || '')}" /></label>${state.user.role==='vendor'?`<p class="muted">Account status: ${esc(profile.vendorStatus || profile.status)} · ID status: ${esc(profile.idStatus || 'Not applicable')}</p>`:''}<button class="btn-primary">Save profile</button></form><section class="portal-section"><div class="portal-section-title"><h2>Change password</h2></div><form id="passwordForm" class="portal-form"><label>Current password<input name="current" type="password" autocomplete="current-password" required /></label><label>New password<input name="new" type="password" minlength="8" autocomplete="new-password" required /></label><label>Confirm new password<input name="confirm" type="password" minlength="8" autocomplete="new-password" required /></label><button class="btn-primary">Update password</button></form></section>`;
    [...main.querySelectorAll('form#passwordForm input[type="password"]')].forEach((input,index)=>{const id=`profile-password-${index}`;input.id=id;const field=document.createElement('div');field.className='password-field';input.replaceWith(field);field.append(input);field.insertAdjacentHTML('beforeend',`<button type="button" class="password-toggle" data-action="password-preview" data-target="${id}" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button>`);});
  }

  async function renderStalls() {
    const [stalls, leases, categories] = await Promise.all([api('/api/stalls'), api('/api/leases'), api('/api/business-categories')]);
    state.stalls = stalls; state.leases = leases; state.categories=categories;
    const canManage = ['supervisor','staff'].includes(state.user.role);
    let html = heading('Stall inventory', canManage ? 'Manage stall details, rental rates, and map locations.' : 'Browse stall availability and rental rates.');
    if (state.user.role==='supervisor') {
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Business types</h2><button class="portal-button" data-action="show-business-types">Manage business types</button></div><p class="muted">Business type catalog and editing are available in the management dialog.</p></section>`;
    }
    html += '<section class="portal-section"><div class="portal-section-title"><h2>Availability map</h2><div class="portal-actions">'+(canManage?'<button class="portal-button primary" type="button" data-action="add-stall">Add stall</button>':'')+(state.user.role==='supervisor'?'<button class="portal-button" type="button" data-action="show-archived-stalls">Archived stalls</button>':'')+'<span class="muted">'+(canManage?'Click a map point or use Add stall.':'Choose an available dot to apply. Zoom or pinch to enlarge.')+'</span></div></div><div class="stall-map-layout portal-stall-map-layout"><div class="stall-map-canvas"><div id="stallMap"></div></div><aside id="stallDetail" class="stall-map-panel" aria-live="polite"></aside></div></section>';
    main.innerHTML = html;
    if (window.StallMap) StallMap.init({containerId:'stallMap',detailPanelId:'stallDetail',stalls:state.stalls,role:state.user.role,onStallClick:showStall,onApply:showApplicationForm,onAddLocation:showStallCreateForm,onAddLocationError:toast});
    if (state.selectedStall && state.stalls.some(s=>s.id===state.selectedStall)) showStall(state.selectedStall);
    clearInterval(stallRefreshTimer);
    stallRefreshTimer=setInterval(async()=>{if(state.view!=='stalls')return;try{state.stalls=await api('/api/stalls');StallMap.updateStalls(state.stalls);}catch(_){}},7000);
  }

  async function showBusinessTypes() {
    const categories=await api('/api/business-categories?all=1');
    const rows=categories.map(c=>`<tr><td>${esc(c.name)}</td><td>${c.is_active?'Active':'Archived'}</td><td><div class="portal-row-actions"><button class="portal-button" data-action="category-edit" data-id="${esc(c.id)}" data-name="${esc(c.name)}" data-active="${c.is_active}">Edit</button><button class="portal-button ${c.is_active?'danger':''}" data-action="category-status" data-id="${esc(c.id)}" data-name="${esc(c.name)}" data-active="${c.is_active?0:1}">${c.is_active?'Archive':'Restore'}</button></div></td></tr>`).join('');
    const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Stall inventory</p><h2>Business types</h2></div><button class="portal-button" data-action="cancel-review">Close</button></div><form id="categoryForm" class="portal-form"><label>New business type<input name="name" maxlength="80" required /></label><button class="btn-primary">Add type</button></form><section class="portal-section">${table(['Business type','Status','Action'],rows,'No business types.')}</section></article>`;main.appendChild(modal);
  }

  function showStall(id) {
    const stall = state.stalls.find(s=>s.id===id); if (!stall) return;
    state.selectedStall = id;
    const canManage = ['supervisor','staff'].includes(state.user.role);
    const activeLease=state.leases.find(lease=>lease.stall_id===id && lease.status==='Active');
    const locked=activeLease && activeLease.end_date>=new Date().toISOString().slice(0,10);
    const statusOptions=stall.status==='Occupied'?['Occupied']:['Available','Reserved','Maintenance'];
    const sections=['West Block','Central Block','East Block']; if(!sections.includes(stall.section)) sections.push(stall.section);
    const categoryOptions=['General',...state.categories.map(c=>c.name)].map(c=>`<option value="${esc(c)}" ${c===(stall.category||'General')?'selected':''}>${esc(c)}</option>`).join('');
    const staffEditor=canManage&&!locked&&stall.status!=='For Application'?`<form class="portal-form stallUpdateForm" data-id="${esc(id)}"><p class="muted full">Stall number <strong>${esc(stall.number)}</strong> (permanent)</p><label>Market section<select name="section">${sections.map(s=>`<option ${s===stall.section?'selected':''}>${esc(s)}</option>`).join('')}</select></label><label>Stall category<select name="category">${categoryOptions}</select></label><label>Length (m)<input name="length" type="number" min="0.1" step="0.1" value="${esc(stall.length)}" required /></label><label>Width (m)<input name="width" type="number" min="0.1" step="0.1" value="${esc(stall.width)}" required /></label><label>Monthly rent<input name="rate" type="number" min="0.01" step="0.01" value="${esc(stall.rate)}" required /></label><label>Status<select name="status">${statusOptions.map(s=>`<option ${s===stall.status?'selected':''}>${s}</option>`).join('')}</select></label><button class="portal-button primary">Save stall</button><button class="portal-button" type="button" data-action="stall-history" data-id="${esc(id)}">Occupancy history</button><button class="portal-button danger" type="button" data-action="archive-stall" data-id="${esc(id)}" data-number="${esc(stall.number)}">Remove stall</button></form>`:canManage&&locked?`<p class="muted">This stall is locked until the lease ends on ${esc(activeLease.end_date)}.</p>`:'';
    if (!window.StallMap) return;
    if (canManage) $('#stallDetail').insertAdjacentHTML('beforeend', staffEditor + `<form class="portal-form stallPhotoForm" data-id="${esc(id)}"><label>Upload stall photo<input name="photo" type="file" accept="image/png,image/jpeg,image/webp" required /></label><label>Caption<input name="caption" maxlength="200" /></label><button class="portal-button">Add stall photo</button></form>`);
    document.querySelectorAll('.stall-tile').forEach(tile=>tile.setAttribute('aria-pressed',String(tile.dataset.stall===id)));
  }

  async function showApplicationForm(stallId) {
    let stall=state.stalls.find(item=>item.id===stallId);
    if(!stall){state.stalls=await api('/api/stalls');stall=state.stalls.find(item=>item.id===stallId);}
    if(!stall || stall.status!=='Available'){toast('Choose a currently available stall dot.');return;}
    const applications=await api('/api/applications');
    const returned=state.resubmitId && applications.find(item=>item.id===state.resubmitId && item.status==='Returned');
    if(state.resubmitId && !returned){state.resubmitId=null;toast('That returned application is no longer editable.');return;}
    const activeCount=applications.filter(item=>['Pending','In Review','Returned'].includes(item.status)).length;
    const remainingSlots=returned?1:Math.max(0,3-activeCount);
    if(!returned&&remainingSlots===0){toast('You already have applications in progress for 3 stalls. Wait for a decision or cancel one before applying again.');await load('applications');return;}
    const [categories,profile]=await Promise.all([api('/api/business-categories'),api('/api/profile')]);
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    const appType=returned?.shopType||profile.shopType;
    const proposedStart=returned?.requestedLeaseStart||new Date().toISOString().slice(0,10);
    const proposedEnd=returned?.requestedLeaseEnd||(()=>{const end=new Date();end.setFullYear(end.getFullYear()+1);return end.toISOString().slice(0,10);})();
    const categoryOptions=categories.map(c=>`<option value="${esc(c.id)}" ${c.name===appType?'selected':''}>${esc(c.name)}</option>`).join('');
    const stallChoices=state.stalls.filter(s=>s.status==='Available').map(s=>`<label class="stall-choice"><input type="checkbox" name="stallIds" value="${esc(s.id)}" ${s.id===stall.id?'checked':''}/><span><strong>${esc(s.number)}</strong><small>${esc(s.section)} · ${peso(s.rate)}/month</small></span></label>`).join('');
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>${returned?'Resubmit application':'Apply'} for stall ${esc(stall.number)}</h2><button type="button" class="portal-button" data-action="cancel-review">Close</button></div><p>${esc(stall.section)} · ${peso(stall.rate)} per month · ${esc(stall.length)} × ${esc(stall.width)} m</p>${returned?`<p class="muted">${esc(returned.reviewNote||'Choose an available stall dot and update your returned application.')}</p>`:''}<form id="${returned?'applicationEditForm':'applicationForm'}" ${returned?`data-id="${esc(returned.id)}"`:''} class="portal-form">${returned?`<input type="hidden" name="preferredStallId" value="${esc(stall.id)}"/>`:`<fieldset class="full stall-choice-fieldset"><legend>Choose up to ${remainingSlots} available stall${remainingSlots===1?'':'s'}</legend><div class="stall-choice-list">${stallChoices}</div><small>Select 1 to ${remainingSlots} stalls. Each will be reviewed separately. Existing applications count toward your 3-stall limit.</small></fieldset>`}<label>Business name<input name="businessName" value="${esc(returned?.businessName||profile.name)}" required maxlength="120"/></label><label>What will you sell?<select name="shopType" required><option value="">Choose a business type</option>${categoryOptions}</select></label><label>Proposed lease start<input name="requestedLeaseStart" type="date" value="${esc(proposedStart)}" required/></label><label>Proposed lease end<input name="requestedLeaseEnd" type="date" value="${esc(proposedEnd)}" required/></label><label>Contact number<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" value="${esc(profile.contact||'')}" required autocomplete="tel"/></label><label>Email address<input name="email" type="email" value="${esc(profile.email||'')}" autocomplete="email"/></label><label class="full">Business/home address<input name="address" value="${esc(profile.address||'')}" required autocomplete="street-address"/></label><label class="full">Valid government ID photo<input name="validId" type="file" accept="image/*" capture="environment" ${returned?.hasValidId?'':'required'}/><small>${returned?.hasValidId?'Your previously submitted ID is on file. You may replace it.':'Take a clear photo with your phone camera or choose an image file.'}</small></label><label class="full">Additional application information<textarea name="requirements" required minlength="10">${esc(returned?.requirements||'')}</textarea></label><label class="full">Supporting document (optional)<input name="document" type="file" accept=".pdf,.png,.jpg,.jpeg"/></label><button class="btn-primary" type="submit">${returned?'Resubmit application':'Submit stall application'}</button></form></article>`;
    const selectionFields=modal.querySelectorAll('input[name="stallIds"]');
    selectionFields.forEach(field=>field.addEventListener('change',()=>{const selected=[...selectionFields].filter(input=>input.checked);if(selected.length>remainingSlots){field.checked=false;toast(`You can apply for up to ${remainingSlots} more stall${remainingSlots===1?'':'s'} now.`);}}));
    state.resubmitId=null;
    main.appendChild(modal);
  }

  function showStallCreateForm(point={}) {
    if(!['supervisor','staff'].includes(state.user.role))return;
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>${point.x?'Add stall at selected map point':'Add stall to map'}</h2><button type="button" class="portal-button" data-action="cancel-review">Close</button></div><form id="stallMapForm" class="portal-form">${point.x?`<input type="hidden" name="mapX" value="${esc(point.x)}"/><input type="hidden" name="mapY" value="${esc(point.y)}"/>`:''}<p class="muted full">Stall number will be assigned automatically. Without a selected point, the next open dot in the selected section will be used.</p><label>Market section<select name="section" required><option ${point.section==='West Block'?'selected':''}>West Block</option><option ${point.section==='Central Block'?'selected':''}>Central Block</option><option ${point.section==='East Block'?'selected':''}>East Block</option></select></label><label>Stall category<select name="category"><option>General</option>${state.categories.map(c=>`<option>${esc(c.name)}</option>`).join('')}</select></label><label>Length (m)<input name="length" type="number" min="0.1" step="0.1" value="3" required/></label><label>Width (m)<input name="width" type="number" min="0.1" step="0.1" value="3" required/></label><label>Monthly rental rate<input name="rate" type="number" min="0.01" step="0.01" required/></label><button class="btn-primary">Add stall dot</button></form></article>`;
    main.appendChild(modal);
  }

  async function showStallHistory(id) {
    const stall=state.stalls.find(item=>item.id===id); if(!stall) return;
    const history=await api(`/api/stalls/${encodeURIComponent(id)}/history`);
    const items=history.map(item=>row(`${item.old_status || 'Created'} → ${item.new_status}`,`${date(item.changed_at)} · ${item.changed_by_name || 'System'}${item.vendor_name ? ' · '+item.vendor_name : ''}${item.note ? ' · '+item.note : ''}`)).join('');
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Occupancy history · ${esc(stall.number)}</h2><button type="button" class="portal-button" data-action="cancel-review">Close</button></div><div class="portal-list">${items || '<div class="empty-state">No status history has been recorded.</div>'}</div></article>`;
    main.appendChild(modal);
  }

  async function showVendorHistory(id,name) {
    const data=await api(`/api/vendors/${encodeURIComponent(id)}/history`);
    const leases=(data.leases||[]).map(item=>row(`Lease ${item.id} · ${item.stall_number}`,`${date(item.start_date)} to ${date(item.end_date)} · ${peso(item.monthly_rate)}/month · ${item.status}`,`<small>${esc(item.rental_terms||'')}</small>`)).join('');
    const assignments=(data.assignments||[]).map(item=>row(`${item.stall_number}: ${item.old_status||'Created'} → ${item.new_status}`,`${date(item.changed_at)} · ${item.changed_by_name||'System'}${item.note?' · '+item.note:''}`)).join('');
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Vendor history · ${esc(name)}</h2><button type="button" class="portal-button" data-action="cancel-review">Close</button></div><h3>Lease records</h3><div class="portal-list">${leases||'<div class="empty-state">No lease records.</div>'}</div><h3>Stall assignments</h3><div class="portal-list">${assignments||'<div class="empty-state">No assignment history.</div>'}</div></article>`;
    main.appendChild(modal);
  }

  async function renderApplications() {
    state.applications = await api('/api/applications'+(state.showArchivedApplications?'?archived=1':''));
    const isVendor = state.user.role === 'vendor';
    let html = heading(isVendor ? 'My applications' : 'Stall applications', isVendor ? 'Track your application and respond to requests for more information.' : 'Review eligibility, documents, and requested stall assignments.');
    if (isVendor) {
      const active = state.applications.some(a=>['Pending','In Review','Returned'].includes(a.status));
      html += active ? '<div class="empty-state">An application is already being processed. You can follow its status below.</div>' : '<div class="empty-state">To apply, open Stall inventory and select an available dot on the market map.</div>';
    }
    const rows = state.applications.map(a => {
      const actions = isVendor ? `<button class="portal-button" data-action="review-application" data-id="${esc(a.id)}">View</button>${a.status==='Returned' ? `<button class="portal-button primary" data-action="edit-application" data-id="${esc(a.id)}">Update and resubmit</button>` : ''}${['Pending','In Review','Returned'].includes(a.status)?`<button class="portal-button danger" data-action="cancel-application" data-id="${esc(a.id)}">Cancel application</button>`:''}` : `<button class="portal-button primary" data-action="review-application" data-id="${esc(a.id)}">Review</button>${state.showArchivedApplications?`<button class="portal-button primary" data-action="restore-application" data-id="${esc(a.id)}">Restore</button>`:(['Approved','Rejected','Cancelled'].includes(a.status)?`<button class="portal-button" data-action="archive-application" data-id="${esc(a.id)}">Archive</button>`:'')}`;
      const reviewer=a.reviewerName?` · ${a.status==='Approved'?'Approved':'Last reviewed'} by ${a.reviewerName}`:'';
      return row(`${a.businessName} · ${a.shopType}`, `${a.id} · ${a.vendorName || 'You'} · Preferred stall: ${a.preferredStall || 'No preference'} · Requested lease ${date(a.requestedLeaseStart)} to ${date(a.requestedLeaseEnd)} · ${date(a.submittedAt)}${reviewer}`, `${statusPill(a.status)}${actions}`);
    }).join('');
    html += `<section class="portal-section"><div class="portal-section-title"><h2>${isVendor?'Application history':state.showArchivedApplications?'Archived applications':'Applications to review'}</h2>${!isVendor?`<button class="portal-button" data-action="toggle-archived-applications">${state.showArchivedApplications?'Current applications':'Archived applications'}</button>`:''}</div><div class="portal-list">${rows || '<div class="empty-state">No applications found.</div>'}</div></section>`;
    main.innerHTML = html;
  }

  async function showReview(id) {
    let application = state.applications.find(a=>a.id===id); if (!application) { const all=await api('/api/applications?archived=1'); application=all.find(a=>a.id===id); } if (!application) return;
    const canReview=state.user.role!=='vendor'&&['Pending','In Review','Returned'].includes(application.status);
    if(canReview) state.stalls = await api('/api/stalls');
    const available = state.stalls.filter(s=>s.status==='Available' || (s.status==='For Application' && s.id===application.preferredStallId));
    const defaultLeaseStart=application.requestedLeaseStart||new Date().toISOString().slice(0,10);
    const defaultLeaseEnd=application.requestedLeaseEnd||'';
    const detail = `<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Vendor application</p><h2>${esc(application.businessName)}</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Application ID</strong><span>${esc(application.id)}</span></p><p><strong>Applicant</strong><span>${esc(application.vendorName)}</span></p><p><strong>Business type</strong><span>${esc(application.shopType)}</span></p><p><strong>Preferred stall</strong><span>${esc(application.preferredStall||'No preference')}</span></p><p><strong>Requested lease</strong><span>${date(application.requestedLeaseStart)} to ${date(application.requestedLeaseEnd)}</span></p><p><strong>Submitted</strong><span>${date(application.submittedAt)}</span></p><p><strong>Contact</strong><span>${esc(application.contact||'—')}</span></p><p><strong>Email</strong><span>${esc(application.email||'—')}</span></p><p class="full"><strong>Address</strong><span>${esc(application.address||'—')}</span></p><p class="full"><strong>Vendor details / requirements</strong><span>${esc(application.requirements||'None supplied')}</span></p><p><strong>Status</strong><span>${esc(application.status)}</span></p><p><strong>${application.status==='Approved'?'Approved by':'Last reviewed by'}</strong><span>${esc(application.reviewerName||'Not recorded')}</span></p><p class="full"><strong>Review note</strong><span>${esc(application.reviewNote||'No review note.')}</span></p></div>${application.hasValidId?`<section class="application-id-preview"><h3>Government ID photo</h3><img src="/api/applications/${encodeURIComponent(application.id)}/valid-id" alt="Government ID submitted with this application"/><a class="portal-button" href="/api/applications/${encodeURIComponent(application.id)}/valid-id" target="_blank" rel="noopener">Open full-size photo</a></section>`:''}${application.hasDocument?`<p><a class="portal-button" href="/api/applications/${encodeURIComponent(application.id)}/document">Open supporting document</a></p>`:''}${canReview?`<form id="reviewForm" class="portal-form"><input type="hidden" name="applicationId" value="${esc(id)}"/><label>Decision<select name="status" required><option value="In Review">In review</option><option value="Returned">Return for completion</option><option value="Rejected">Reject</option><option value="Approved">Approve and create lease</option></select></label><label>Assign available stall<select name="stallId"><option value="">Select a stall for approval</option>${available.map(s=>`<option value="${esc(s.id)}" ${s.id===application.preferredStallId?'selected':''}>${esc(s.number)} · ${esc(s.section)} · ${peso(s.rate)}/month</option>`).join('')}</select></label><label>Lease start<input name="startDate" type="date" value="${esc(defaultLeaseStart)}" /></label><label>Lease end<input name="endDate" type="date" value="${esc(defaultLeaseEnd)}" /></label><label>Monthly rental rate<input name="monthlyRate" type="number" readonly /></label><div class="full standard-terms-preview"><strong>Standard public market rental terms</strong><p>Rent is payable by each bill due date; use the stall only for the approved business; keep it clean and safe; follow market rules; do not transfer or sublet without written approval; allow authorized inspections; request renewal in writing. The minimum lease term is one calendar month.</p></div><label class="full">Note to applicant<textarea name="reviewNote"></textarea></label><p class="muted full">The stall rate is fixed from inventory and cannot be changed during approval.</p><button class="btn-primary" type="submit">Save review</button></form>`:''}</article>`;
    const modal = document.createElement('div'); modal.className='portal-review-overlay'; modal.innerHTML=detail; main.appendChild(modal);
    const stallSelect = $('select[name="stallId"]',modal); const rateInput = $('input[name="monthlyRate"]',modal);
    if(stallSelect)stallSelect.addEventListener('change',()=>{const stall=state.stalls.find(s=>s.id===stallSelect.value); if(stall) rateInput.value=stall.rate;});
    const decisionSelect=$('select[name="status"]',modal); const startInput=$('input[name="startDate"]',modal); const endInput=$('input[name="endDate"]',modal);
    const updateApprovalFields=()=>{const approving=decisionSelect.value==='Approved';stallSelect.required=approving;startInput.required=approving;endInput.required=approving;};
    decisionSelect?.addEventListener('change',updateApprovalFields); updateApprovalFields();
    if (application.preferredStallId&&stallSelect) stallSelect.dispatchEvent(new Event('change'));
  }

  async function showApplicationEdit(id) {
    const application=state.applications.find(item=>item.id===id);
    if(!application || application.status!=='Returned') return;
    state.resubmitId=id;
    await load('stalls');
    toast('Select an available stall dot on the map to complete and resubmit this application.');
  }

  async function showVendorView(id) {
    const vendor=state.vendors.find(item=>item.id===id); if(!vendor)return;
    const history=await api(`/api/vendors/${encodeURIComponent(id)}/history`);
    const account=state.users?.find(item=>item.id===vendor.userId);
    const leases=(history.leases||[]).map(l=>`<article class="portal-row"><div class="portal-row-main"><strong>Stall ${esc(l.stall_number)} · ${esc(l.status)}</strong><small>${date(l.start_date)} to ${date(l.end_date)} · ${peso(l.monthly_rate)}/month</small><p>${esc(l.rental_terms||'No extra terms recorded.')}</p></div></article>`).join('');
    const assignments=(history.assignments||[]).map(a=>`<article class="portal-row"><div class="portal-row-main"><strong>${esc(a.stall_number)} · ${esc(a.old_status||'Created')} → ${esc(a.new_status)}</strong><small>${date(a.changed_at)} · ${esc(a.changed_by_name||'System')}</small><p>${esc(a.note||'')}</p></div></article>`).join('');
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Vendor account</p><h2>${esc(vendor.name)}</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Account ID</strong><span>${esc(account?.id||vendor.userId||'—')}</span></p><p><strong>Vendor ID</strong><span>${esc(vendor.id)}</span></p><p><strong>Role</strong><span>Vendor / Applicant</span></p><p><strong>Username</strong><span>${esc(account?.username||'—')}</span></p><p><strong>Account status</strong><span>${esc(account?.status||vendor.status)}</span></p><p><strong>Vendor status</strong><span>${esc(vendor.status)}</span></p><p><strong>ID verification</strong><span>${esc(vendor.idStatus||'Not submitted')}</span></p><p><strong>Business type</strong><span>${esc(vendor.shopType||'—')}</span></p><p><strong>Contact</strong><span>${esc(vendor.contact||'—')}</span></p><p><strong>Email</strong><span>${esc(vendor.email||'—')}</span></p><p><strong>Account created</strong><span>${date(account?.created_at||'')}</span></p><p><strong>Assigned stall</strong><span>${esc(vendor.stallNumber||'Unassigned')}</span></p><p><strong>Lease start</strong><span>${date(vendor.leaseStart||'')}</span></p><p><strong>Lease end</strong><span>${date(vendor.leaseEnd||'')}</span></p><p class="full"><strong>Address</strong><span>${esc(vendor.address||'—')}</span></p></div><section class="portal-section"><h3>Lease history</h3><div class="portal-list">${leases||'<div class="empty-state">No lease history.</div>'}</div></section><section class="portal-section"><h3>Stall history</h3><div class="portal-list">${assignments||'<div class="empty-state">No stall changes.</div>'}</div></section></article>`;
    main.appendChild(modal);
  }

  async function showAccountDetails(id) {
    const account=state.users.find(item=>item.id===id); if(!account)return;
    if(account.role==='vendor'){
      const vendor=state.vendors.find(item=>item.userId===id);
      if(vendor){await showVendorView(vendor.id);return;}
    }
    const roleName=account.roleLabel||label[account.role]||account.role;
    const documents=account.has_documents?`<section class="portal-section"><h3>Account documents</h3><div class="portal-row-actions"><a class="portal-button" href="/api/users/${encodeURIComponent(id)}/documents/valid-id" target="_blank" rel="noopener">View valid ID</a><a class="portal-button" href="/api/users/${encodeURIComponent(id)}/documents/papers" target="_blank" rel="noopener">View appointment / employment papers</a></div></section>`:'';
    const collector=account.role==='collector'?`<p><strong>Collector ID</strong><span>${esc(account.collector_id||'Not assigned')}</span></p><p><strong>Position</strong><span>${esc(account.collector_position||'Market Collector')}</span></p>`:'';
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Account details</p><h2>${esc(account.name)}</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Account ID</strong><span>${esc(account.id)}</span></p><p><strong>Role</strong><span>${esc(roleName)}</span></p><p><strong>Username</strong><span>${esc(account.username)}</span></p><p><strong>Status</strong><span>${esc(account.status)}</span></p><p><strong>Contact</strong><span>${esc(account.contact||'—')}</span></p><p><strong>Email</strong><span>${esc(account.email||'—')}</span></p><p><strong>Account created</strong><span>${date(account.created_at||'')}</span></p>${collector}<p class="full"><strong>Address</strong><span>${esc(account.address||'—')}</span></p></div>${documents}</article>`;
    main.appendChild(modal);
  }

  async function renderVendors() {
    const [vendors,accounts]=await Promise.all([api('/api/vendors'),api('/api/users')]);
    state.vendors=vendors; state.users=accounts;
    const vendorRows=vendors.map(v=>`<tr><td>${esc(v.name)}</td><td>${esc(v.shopType||'—')}</td><td>${esc(v.contact||'—')}</td><td>${esc(v.stallNumber||'Unassigned')}</td><td>${statusPill(v.status)}</td><td><button class="portal-button" data-action="view-vendor" data-id="${esc(v.id)}">View</button></td></tr>`).join('');
    const collectors=accounts.filter(u=>u.role==='collector');
      const collectorRows=collectors.map(u=>`<tr><td>${esc(u.name)}</td><td>${esc(u.username)}</td><td>${esc(u.contact||'—')}</td><td>${statusPill(u.status)}</td><td><div class="portal-row-actions"><button class="portal-button" data-action="view-account" data-id="${esc(u.id)}">View</button>${u.has_documents?`<a class="portal-button" href="/api/users/${encodeURIComponent(u.id)}/documents/valid-id" target="_blank" rel="noopener">Valid ID</a><a class="portal-button" href="/api/users/${encodeURIComponent(u.id)}/documents/papers">Papers</a>`:''}<button class="portal-button" data-action="reset-user-password" data-id="${esc(u.id)}" data-name="${esc(u.name)}">Set temporary password</button></div></td></tr>`).join('');
    const isLeasing=state.user.role==='staff';
    const createDialog=isLeasing?`<div class="portal-review-overlay" id="createCollectorDialog" hidden><article class="portal-card"><div class="portal-section-title"><h2>Create collector account</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><form id="userForm" class="portal-form" enctype="multipart/form-data"><input type="hidden" name="role" value="collector"/><label>Full name<input name="name" required /></label><label>Username<input name="username" minlength="3" maxlength="40" required autocomplete="username" /></label><label>Temporary password<div class="password-field"><input id="collectorPassword" name="password" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="collectorPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Confirm password<div class="password-field"><input id="collectorConfirmPassword" name="confirmPassword" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="collectorConfirmPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Contact<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" required /></label><label>Email<input name="email" type="email" required /></label><label class="full">Address<input name="address" required /></label><label>Valid ID photo<input name="validId" type="file" accept="image/*" required /></label><label>Employment papers<input name="papers" type="file" accept=".pdf,image/*" required /></label><button class="btn-primary">Create collector</button></form></article></div>`:'';
    main.innerHTML=heading('People and collectors','View vendors and collector accounts together. Open a person to review the account and history.')+(isLeasing?'<div class="portal-actions"><button class="portal-button primary" data-action="create-collector">Create collector account</button></div>':'')+`<section class="portal-section"><div class="portal-section-title"><h2>Vendors</h2></div>${table(['Vendor','Business type','Contact','Stall','Status','Manage'],vendorRows,'No vendors registered.')}</section><section class="portal-section"><div class="portal-section-title"><h2>Collectors</h2></div>${table(['Name','Username','Contact','Status','Documents / Action'],collectorRows,'No collector accounts.')}</section>${createDialog}`;
  }

  async function renderVendorReports() {
    const reporter=['vendor','collector','staff'].includes(state.user.role);
    const reports=await api('/api/vendor-reports');
    const targets=reporter?await api('/api/vendor-report-targets'):null;
    const rows=reports.map(r=>{
      const manager=!reporter;
      const targetName=r.target_name||r.target_vendor_name||r.target_role||'Stall';
      const statusControls=manager?`<button class="portal-button" data-action="save-report-status" data-id="${esc(r.id)}">Update</button>`:statusPill(r.status);
      return `<article class="portal-row"><div class="portal-row-main"><strong>${esc(r.title)}</strong><small>${esc(r.reporter_name||'Reporter')} · ${esc(targetName)} · ${esc(r.category)} · ${date(r.submitted_at)}</small></div><div class="portal-row-actions">${statusControls}<button class="portal-button" data-action="view-report" data-id="${esc(r.id)}">View</button></div></article>`;
    }).join('');
    let form='';
    if(reporter){
      const personOptions=targets.people.map(p=>`<option value="${esc(p.id)}" data-role="${esc(p.role)}">${esc(p.name)} · ${p.role==='collector'?'Collector':'Leasing Officer'}</option>`).join('');
      const vendorOptions=targets.vendors.map(v=>`<option value="${esc(v.id)}" data-user="${esc(v.user_id)}">${esc(v.name)}${v.stall_number?' · Stall '+esc(v.stall_number):''}</option>`).join('');
      const stallOptions=targets.stalls.map(s=>`<option value="${esc(s.id)}" data-vendor="${esc(s.vendor_id||'')}">${esc(s.number)} · ${esc(s.section)}</option>`).join('');
      const stallLabelText=state.user.role==='vendor'?'Your stall':'Stall';
      form=`<section class="portal-section"><div class="portal-section-title"><h2>Report an issue</h2></div><form id="vendorReportForm" class="portal-form" enctype="multipart/form-data"><label>Issue concerns<select name="targetRole" required><option value="Stall">Stall or market area</option><option value="Collector">Collector</option><option value="Leasing Officer">Leasing officer</option><option value="Vendor">Vendor</option><option value="Other">Other</option></select></label><label>Issue type<select name="category"><option>Cleanliness</option><option>Repair</option><option>Safety</option><option>Conduct</option><option>Other</option></select></label><label class="report-target-person" hidden>Person<select name="targetUserId"><option value="">Choose a person</option>${personOptions}</select></label><label class="report-target-vendor" hidden>Vendor<select name="targetVendorId"><option value="">Choose a vendor</option>${vendorOptions}</select></label><label class="report-target-stall" hidden>${stallLabelText}<select name="stallId"><option value="">Choose ${state.user.role==='vendor'?'your stall':'a stall'}</option>${stallOptions}</select></label><label class="full">Details<textarea name="description" minlength="10" required placeholder="Describe what happened or what needs attention."></textarea></label><label class="full">Photo (optional)<input name="photo" type="file" accept="image/png,image/jpeg,image/webp" /></label><label class="full report-anonymous"><input name="anonymous" type="checkbox" value="1" /> Submit anonymously</label><button class="btn-primary">Submit report</button></form></section>`;
    }
    main.innerHTML=heading(reporter?'Report an issue':'Vendor wall',reporter?'Report a stall, market, or conduct concern. Details are required; a photo is optional.':'Review full reports, update their status, and issue a notice when warranted.')+form+`<section class="portal-section"><div class="portal-section-title"><h2>${reporter?'My reports':'Reported issues'}</h2></div><div class="portal-list">${rows||'<div class="empty-state">No reports have been submitted.</div>'}</div></section>`;
    if(reporter){
      const formEl=$('#vendorReportForm'), role=formEl.elements.targetRole, person=formEl.elements.targetUserId, targetVendor=formEl.elements.targetVendorId, stall=formEl.elements.stallId;
      const personLabel=$('.report-target-person',formEl), vendorLabel=$('.report-target-vendor',formEl), stallLabel=$('.report-target-stall',formEl);
      const category=formEl.elements.category;
      const updateTargets=()=>{const val=role.value,isNamed=['Collector','Leasing Officer'].includes(val),isVendor=val==='Vendor',isStall=val==='Stall',ownStallOnly=isStall&&state.user.role==='vendor';personLabel.hidden=!isNamed;vendorLabel.hidden=!isVendor;stallLabel.hidden=!(isStall||isVendor);person.required=isNamed;targetVendor.required=isVendor;stall.required=isStall;[...person.options].forEach(o=>{if(!o.value)return;o.hidden=o.dataset.role!==({Collector:'collector','Leasing Officer':'staff'}[val])||o.value===state.user.id;});[...vendorLabel.querySelectorAll('option')].forEach(o=>{if(!o.value)return;o.hidden=o.dataset.user===state.user.id;});[...stall.options].forEach(o=>{if(!o.value)return;o.hidden=isVendor&&targetVendor.value?o.dataset.vendor!==targetVendor.value:ownStallOnly?o.value!==targets.ownStallId:false;});if(isVendor&&stall.value&&stall.selectedOptions[0]?.hidden)stall.value='';if(ownStallOnly&&targets.ownStallId)stall.value=targets.ownStallId;const cats=val==='Stall'?['Cleanliness','Repair','Safety','Other']:['Collector','Leasing Officer'].includes(val)?['Conduct','Other']:val==='Vendor'?['Cleanliness','Repair','Safety','Conduct','Other']:['Other'];const old=category.value;category.innerHTML=cats.map(c=>`<option>${c}</option>`).join('');if(cats.includes(old))category.value=old;};
      role.addEventListener('change',updateTargets);targetVendor.addEventListener('change',updateTargets);updateTargets();
    }
  }

  async function showReportDetails(id) {
    const report=(await api('/api/vendor-reports')).find(item=>item.id===id);if(!report)return;
    const admin=state.user.role==='supervisor';
    const target=await api('/api/vendor-report-targets');
    const noticeOptions=[...target.vendors.filter(v=>v.has_active_lease).map(v=>`<option value="vendor:${esc(v.id)}">Vendor · ${esc(v.name)}${v.stall_number?' · Stall '+esc(v.stall_number):''}</option>`),...target.people.map(p=>`<option value="staff:${esc(p.id)}">${p.role==='staff'?'Leasing officer':'Collector'} · ${esc(p.name)}</option>`)].join('');
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Issue report</p><h2>${esc(report.title)}</h2></div><button class="portal-button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Reported by</strong><span>${esc(report.reporter_name||'Anonymous')}${report.is_anonymous?' (anonymous)':''}</span></p><p><strong>Concern</strong><span>${esc(report.target_role)} · ${esc(report.target_name||report.target_vendor_name||'')}</span></p><p><strong>Category</strong><span>${esc(report.category)}</span></p><p><strong>Submitted</strong><span>${date(report.submitted_at)}</span></p><p><strong>Stall</strong><span>${esc(report.stall_number||'Not specified')}</span></p><p><strong>Status</strong><span>${esc(report.status)}</span></p><p class="full"><strong>Details</strong><span>${esc(report.description)}</span></p><p class="full"><strong>Staff note</strong><span>${esc(report.staff_note||'None')}</span></p></div>${report.photo?`<p><a class="portal-button" href="/api/vendor-reports/${encodeURIComponent(report.id)}/photo" target="_blank" rel="noopener">View report photo</a></p>`:''}${!admin&&!['vendor','collector'].includes(state.user.role)?`<form class="portal-form" id="reportStatusForm" data-id="${esc(report.id)}"><label>Status<select name="status"><option ${report.status==='Open'?'selected':''}>Open</option><option ${report.status==='In Progress'?'selected':''}>In Progress</option><option ${report.status==='Resolved'?'selected':''}>Resolved</option></select></label><label class="full">Staff note<textarea name="staffNote">${esc(report.staff_note||'')}</textarea></label><button class="btn-primary">Update report</button></form>`:''}${admin?`<form class="portal-form" id="reportStatusForm" data-id="${esc(report.id)}"><label>Status<select name="status"><option ${report.status==='Open'?'selected':''}>Open</option><option ${report.status==='In Progress'?'selected':''}>In Progress</option><option ${report.status==='Resolved'?'selected':''}>Resolved</option></select></label><label class="full">Staff note<textarea name="staffNote">${esc(report.staff_note||'')}</textarea></label><button class="btn-primary">Update report</button></form><details class="portal-section"><summary>Issue a formal notice</summary><form id="reportNoticeForm" class="portal-form" data-id="${esc(report.id)}"><label class="full">Notice recipient<select name="recipient" required><option value="">Choose a vendor, leasing officer, or collector</option>${noticeOptions}</select></label><label class="full">Notice details<textarea name="description" minlength="10" required></textarea></label><button class="btn-primary">Issue notice</button></form></details>`:''}</article>`;
    main.appendChild(modal);
  }

  async function renderLeases() {
    state.leases = await api('/api/leases');
    const isVendor = state.user.role === 'vendor';
    const rows = state.leases.map(l=>`<tr><td>${esc(l.id)}</td><td>${esc(l.vendor_name || 'You')}</td><td>${esc(l.stall_number)} · ${esc(l.section)}</td><td>${date(l.start_date)}</td><td>${date(l.end_date)}</td><td>${peso(l.monthly_rate)}</td><td>${esc(l.approved_by_name||'Not recorded')}</td><td>${statusPill(l.status)}</td><td><div class="portal-row-actions"><button class="portal-button" data-action="view-lease" data-id="${esc(l.id)}">View agreement</button>${['Active','Expired'].includes(l.status) && isVendor && !l.renewal_requested ? `<button class="portal-button" data-action="renew-lease" data-id="${esc(l.id)}">Request renewal</button>` : ''}${l.status==='Active' && state.user.role==='supervisor' ? `<button class="portal-button danger" data-action="end-lease" data-id="${esc(l.id)}">Force End Lease</button>` : ''}${l.renewal_requested && !isVendor ? `<button class="portal-button primary" data-action="review-renewal" data-id="${esc(l.id)}">Review renewal</button>` : ''}</div>${l.renewal_requested ? '<small>Renewal requested</small>' : ''}</td></tr>`).join('');
    main.innerHTML = heading(isVendor ? 'My lease' : 'Lease agreements', 'Open any agreement to review its full terms and recorded details.') + table(['Lease','Vendor','Stall','Starts','Ends','Monthly rent','Approved by','Status','Action'], rows, 'No lease agreements yet.');
  }

  function showLeaseDetails(id) {
    const lease=state.leases.find(item=>item.id===id); if(!lease)return;
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Lease agreement</p><h2>${esc(lease.id)}</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Vendor</strong><span>${esc(lease.vendor_name||'You')}</span></p><p><strong>Stall</strong><span>${esc(lease.stall_number)} · ${esc(lease.section)}</span></p><p><strong>Lease start</strong><span>${date(lease.start_date)}</span></p><p><strong>Lease end</strong><span>${date(lease.end_date)}</span></p><p><strong>Monthly rent</strong><span>${peso(lease.monthly_rate)}</span></p><p><strong>Approved by</strong><span>${esc(lease.approved_by_name||'Not recorded')}</span></p><p><strong>Status</strong><span>${esc(lease.status)}</span></p><p><strong>Created</strong><span>${date(lease.created_at||'')}</span></p><p><strong>Renewal request</strong><span>${lease.renewal_requested?'Pending review':'None'}</span></p>${lease.renewal_requested?`<p><strong>Proposed dates</strong><span>${date(lease.renewal_start_date)} to ${date(lease.renewal_end_date)}</span></p><p><strong>Proposed rent</strong><span>${peso(lease.renewal_monthly_rate)}</span></p>`:''}<p class="full"><strong>Rental terms</strong><span>${esc(lease.rental_terms||'No additional terms recorded.')}</span></p><p class="full"><strong>Agreement notes</strong><span>${esc(lease.notes||'None')}</span></p></div></article>`;
    main.appendChild(modal);
  }

  function showRenewalReview(id) {
    const lease=state.leases.find(item=>item.id===id); if(!lease) return;
    const oldEnd=new Date(lease.end_date+'T00:00:00');
    const today=new Date(); const base=oldEnd>today?oldEnd:today; base.setFullYear(base.getFullYear()+1);
    const endValue=lease.renewal_end_date || base.toISOString().slice(0,10);
    const suggestedStart=new Date(lease.end_date+'T00:00:00'); suggestedStart.setDate(suggestedStart.getDate()+1);
    const startValue=lease.renewal_start_date || suggestedStart.toISOString().slice(0,10);
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><h2>Review renewal · ${esc(lease.id)}</h2><p>${esc(lease.vendor_name)} · Stall ${esc(lease.stall_number)}</p><form id="renewalReviewForm" class="portal-form"><input type="hidden" name="leaseId" value="${esc(id)}"/><label>Decision<select name="decision"><option>Approved</option><option>Rejected</option></select></label><label>New lease start date<input name="startDate" type="date" value="${startValue}" required /></label><label>New lease end date<input name="endDate" type="date" value="${endValue}" required /></label><label>Monthly rental rate<input name="monthlyRate" type="number" min="0.01" step="0.01" value="${esc(lease.renewal_monthly_rate||lease.monthly_rate)}" required /></label><label class="full">Note to vendor<textarea name="note"></textarea></label><button class="btn-primary">Save decision</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;
    main.appendChild(modal);
    const form=$('#renewalReviewForm',modal); const decision=$('[name="decision"]',form); const start=$('[name="startDate"]',form); const end=$('[name="endDate"]',form); const rate=$('[name="monthlyRate"]',form);
    const updateFields=()=>{const approving=decision.value==='Approved';start.required=approving;end.required=approving;rate.required=approving;};
    decision.addEventListener('change',updateFields); updateFields();
  }

  function showRenewalRequest(id) {
    const lease=state.leases.find(item=>item.id===id); if(!lease) return;
    const start=new Date(lease.end_date+'T00:00:00'); start.setDate(start.getDate()+1);
    const end=new Date(start); end.setFullYear(end.getFullYear()+1);
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><h2>Request lease renewal</h2><p>Stall ${esc(lease.stall_number)} · current lease ends ${date(lease.end_date)}</p><form id="renewalRequestForm" class="portal-form" data-lease-id="${esc(id)}"><label>Proposed start<input name="startDate" type="date" value="${start.toISOString().slice(0,10)}" required /></label><label>Proposed end<input name="endDate" type="date" value="${end.toISOString().slice(0,10)}" required /></label><label>Proposed monthly rent<input name="monthlyRate" type="number" min="0.01" step="0.01" value="${esc(lease.monthly_rate)}" required /></label><p class="muted full">The leasing officer will review your proposed dates and rent before the renewal takes effect.</p><button class="btn-primary">Send renewal request</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;
    main.appendChild(modal);
  }

  async function renderBilling() {
    state.bills = await api('/api/bills');
    const isManager = ['supervisor','staff'].includes(state.user.role);
    const isCashier = state.user.role === 'collector';
    const isVendor = state.user.role === 'vendor';
    let html = heading(isCashier ? 'Collect rental payments' : state.user.role==='vendor' ? 'My bills' : 'Rent and payments', 'Bills and receipts are stored against vendor, stall, and lease records.');
    if (isManager) {
      const vendors = await api('/api/vendors');
      const activeLeases=(await api('/api/leases')).filter(l=>l.status==='Active'&&l.end_date>=new Date().toISOString().slice(0,10));
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Create rental bill</h2></div><form id="billForm" class="portal-form"><label>Vendor<select id="billVendor" name="vendorId" required><option value="">Select vendor</option>${vendors.filter(v=>v.status==='Active').map(v=>`<option value="${esc(v.id)}">${esc(v.name)}</option>`).join('')}</select></label><label>Leased stall<select id="billStall" name="stallId" required><option value="">Select vendor first</option></select></label><label>Bill type<select name="type"><option>Rent</option><option>Damage - Stall structure</option><option>Damage - Electrical</option><option>Damage - Plumbing</option><option>Damage - Equipment</option><option>Other</option></select></label><label>Billing period<input name="period" type="month" required /></label><label>Due date<input name="dueDate" type="date" required /></label><label>Amount<input name="amount" type="number" min="0.01" step="0.01" required /></label><button class="btn-primary" type="submit">Create bill</button></form></section>`;
      html = html.replace('<button class="btn-primary" type="submit">Create bill</button>', '<label class="full">Note (optional)<textarea name="note" maxlength="1000"></textarea></label><button class="btn-primary" type="submit">Create bill</button>');
      state.activeLeasesForBilling=activeLeases;
    }
    if (isCashier) {
      const today=new Date().toISOString().slice(0,10);
      const unpaid = state.bills.filter(b=>b.status!=='Paid').sort((a,b)=>{
        const rank=x=>x.due_date<today?0:x.due_date===today?1:2;
        return rank(a)-rank(b)||String(a.due_date).localeCompare(String(b.due_date));
      });
      const priorityRows=unpaid.filter(b=>b.due_date<=today).map(b=>`<tr><td>${esc(b.vendor_name)}</td><td>${esc(b.stall_number||'—')}</td><td>${esc(b.type)} · ${esc(b.period)}</td><td>${date(b.due_date)}</td><td>${peso(b.amount-b.paid)}</td><td>${statusPill(b.due_date<today?'Overdue':'Due today')}</td></tr>`).join('');
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Collection priorities</h2><span class="muted">Overdue balances first, then bills due today.</span></div>${table(['Vendor','Stall','Bill','Due','Balance','Priority'],priorityRows,'No overdue or due-today bills.')}</section>`;
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Record collection</h2></div><form id="paymentForm" class="portal-form"><label>Bill<select name="billId" required><option value="">Select an unpaid bill</option>${unpaid.map(b=>`<option value="${esc(b.id)}">${esc(b.vendor_name)} · ${esc(b.type)} · ${esc(b.period)} · balance ${peso(b.amount-b.paid)}</option>`).join('')}</select></label><label>Amount received<input name="amount" type="number" min="0.01" step="0.01" required /></label><label>Payment method<select name="method"><option>Cash</option><option>GCash</option><option>Maya</option><option>Bank Transfer</option></select></label><label>Reference / acknowledgment<input name="reference" /></label><label>Date<input name="date" type="date" value="${new Date().toISOString().slice(0,10)}" required /></label><button class="btn-primary" type="submit">Record payment</button></form></section>`;
      state.payments = await api('/api/payments');
      const pending = state.payments.filter(p=>p.status==='Pending');
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Vendor payment requests</h2><span class="muted">Confirm only after receiving cash or verifying the online transfer.</span></div><div class="portal-list">${pending.map(p=>row(`${p.vendor_name} · ${peso(p.amount)}`,`${p.type} · ${p.display_period||p.period||'—'} · ${p.method}${p.stall_no?` · Stall ${p.stall_no}`:''}${p.method==='Cash'&&Number(p.cash_tendered)>Number(p.amount)?` · Cash tendered ${peso(p.cash_tendered)} · Possible change ${peso(p.cash_tendered-p.amount)}`:''}${p.ref?' · Ref '+p.ref:''} · ${date(p.date)}`,`${p.proof_file?`<a class="portal-button" href="/api/payments/${encodeURIComponent(p.id)}/proof" target="_blank" rel="noopener">View proof</a>`:''}<button class="portal-button primary" data-action="confirm-payment" data-id="${esc(p.id)}">Confirm and issue receipt</button><button class="portal-button danger" data-action="reject-payment" data-id="${esc(p.id)}">Reject</button>`)).join('')||'<div class="empty-state">No vendor payments are awaiting confirmation.</div>'}</div></section>`;
    }
    if (isVendor) {
      state.payments=await api('/api/payments');
      const currentPeriod=new Date().toISOString().slice(0,7);
      const futureLeases=(await api('/api/leases')).filter(l=>l.status==='Active'&&l.end_date>=new Date().toISOString().slice(0,10)&&l.end_date.slice(0,7)>currentPeriod);
      const pendingAdvanceLeaseIds=new Set(state.payments.filter(p=>p.type==='Advance Rent'&&p.status==='Pending').map(p=>p.lease_id));
      state.vendorPendingAdvance=futureLeases.filter(l=>pendingAdvanceLeaseIds.has(l.id));
      state.vendorCurrentLeases=futureLeases.filter(l=>!pendingAdvanceLeaseIds.has(l.id));
      // Keep the bills ledger usable if an older running server has not yet
      // loaded the advance-credit endpoint. The core bill and payment data
      // remains independent of this optional summary request.
      let advanceCredits={balance:0};
      try { advanceCredits=await api('/api/advance-payment-credits'); }
      catch (error) { console.warn('Advance payment credit summary unavailable:', error.message); }
      if(Number(advanceCredits.balance)>0){html+=`<section class="portal-section"><div class="portal-section-title"><h2>Advance rent credit</h2><strong>${peso(advanceCredits.balance)} available</strong></div><p class="muted">Confirmed advance payments are automatically applied to eligible rent bills as they are issued.</p></section>`;}
      if(state.vendorPendingAdvance.length){html+=`<div class="empty-state">An advance payment request is awaiting Collector confirmation. You can submit another request for that lease after it is confirmed or denied.</div>`;}
      if(state.vendorCurrentLeases.length){html+=`<div class="portal-actions"><button class="portal-button" type="button" data-action="pay-advance-rent">Request advance payment</button></div>`;}
      const pendingBills=new Set(state.payments.filter(p=>p.status==='Pending').map(p=>p.bill_id));
      const unpaid = state.vendorUnpaidBills=state.bills.filter(b=>b.status!=='Paid' && Number(b.amount)>Number(b.paid) && !pendingBills.has(b.id));
      const rejected=state.payments.filter(p=>p.status==='Rejected');
      html += `${rejected.length?'<div class="empty-state payment-denied-note">A collector denied a previous payment request. Review Payment history to resubmit that bill.</div>':''}<section class="portal-section"><div class="portal-section-title"><h2>Pay a rent bill</h2></div><form id="vendorPaymentForm" class="portal-form" enctype="multipart/form-data"><label>Bill<select name="billId" required><option value="">Select a bill without a pending request</option>${unpaid.map(b=>`<option value="${esc(b.id)}">${esc(b.type)} · ${esc(b.period)} · balance ${peso(b.amount-b.paid)}</option>`).join('')}</select><small>Pending requests lock that bill until a collector confirms or denies them.</small></label><label>Amount to pay<input id="vendorPaymentAmount" name="amount" type="number" min="0.01" step="0.01" required /><small id="vendorPaymentAmountHelp">Choose a bill to fill its remaining balance. You can lower the amount.</small></label><label>Payment method<select id="vendorPaymentMethod" name="method" required><option value="Cash">Cash (collector will collect and confirm)</option><option value="Online">Online transfer</option></select></label><label id="vendorPaymentReferenceLabel" hidden>Transaction reference<input id="vendorPaymentReference" name="reference" /></label><label id="vendorPaymentProofLabel" class="full" hidden>Online payment proof (screenshot or PDF)<input id="vendorPaymentProof" name="proof" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp"/><small>Upload your transfer confirmation. A collector will verify it before issuing your receipt.</small></label><button class="btn-primary" type="submit">Submit payment request</button></form></section>`;
    }
    const rows = state.bills.map(b=>`<tr><td>${esc(b.id)}</td><td>${esc(b.vendor_name || 'You')}</td><td>${esc(b.stall_number || '—')}</td><td>${esc(b.type)}</td><td>${esc(b.period)}</td><td>${date(b.due_date)}</td><td>${peso(b.amount)}</td><td>${peso(b.paid)}</td><td><strong>${peso(b.amount-b.paid)}</strong></td><td>${statusPill(b.status)}</td></tr>`).join('');
    html += `<section class="portal-section"><div class="portal-section-title"><h2>${isCashier?'Bills to collect':'Rental bill ledger'}</h2></div>${table(['Bill','Vendor','Stall','Type','Period','Due','Amount','Paid','Balance','Status'], rows, 'No rental bills found.')}</section>`;
    main.innerHTML = html;
    if(isVendor){
      const ledger=main.querySelector('.portal-table');
      if(ledger){
        ledger.querySelector('thead tr')?.insertAdjacentHTML('beforeend','<th>Action</th>');
        ledger.querySelectorAll('tbody tr').forEach((tr,index)=>{
          const bill=state.bills[index];
          if(!bill || bill.status==='Paid')return;
          const cell=document.createElement('td');
          const pending=state.payments.some(p=>p.status==='Pending'&&p.bill_id===bill.id);
          cell.innerHTML=pending?'<span class="portal-row-meta">Request pending</span>':`<button class="portal-button primary" type="button" data-action="select-bill" data-id="${esc(bill.id)}">Pay this bill</button>`;
          tr.appendChild(cell);
        });
      }
    }
    if (isManager) {
      const vendorSelect=$('#billVendor'), stallSelect=$('#billStall');
      const typeSelect=$('#billForm [name="type"]'), amount=$('#billForm [name="amount"]'), note=$('#billForm [name="note"]');
      const periodInput=$('#billForm [name="period"]'),dueInput=$('#billForm [name="dueDate"]');
      const updateBillAmount=()=>{const lease=(state.activeLeasesForBilling||[]).find(l=>l.stall_id===stallSelect.value);const isRent=typeSelect.value==='Rent',isDamage=!isRent;amount.readOnly=false;note.required=isDamage;if(lease&&isRent){amount.max=Number(lease.monthly_rate).toFixed(2);if(!amount.value||Number(amount.value)>Number(lease.monthly_rate))amount.value=Number(lease.monthly_rate).toFixed(2);periodInput.min=lease.start_date.slice(0,7);periodInput.max=lease.end_date.slice(0,7);dueInput.min=lease.start_date;dueInput.max=lease.end_date;}else if(isDamage){amount.removeAttribute('max');amount.value='';periodInput.removeAttribute('min');periodInput.removeAttribute('max');dueInput.removeAttribute('min');dueInput.removeAttribute('max');}};
      const updateBillStalls=()=>{const leases=(state.activeLeasesForBilling||[]).filter(l=>l.vendor_id===vendorSelect.value);stallSelect.innerHTML='<option value="">Select leased stall</option>'+leases.map(l=>`<option value="${esc(l.stall_id)}">${esc(l.stall_number)} · ${esc(l.section)}</option>`).join('');if(leases.length===1)stallSelect.value=leases[0].stall_id;updateBillAmount();};
      vendorSelect.addEventListener('change',updateBillStalls);stallSelect.addEventListener('change',updateBillAmount);typeSelect.addEventListener('change',updateBillAmount);
    }
    if (isVendor) {
      const method=$('#vendorPaymentMethod'), reference=$('#vendorPaymentReference'), proof=$('#vendorPaymentProof');
      const amountInput=$('#vendorPaymentAmount');
      const updateOnlineFields=()=>{const online=method.value==='Online';$('#vendorPaymentReferenceLabel').hidden=!online;$('#vendorPaymentProofLabel').hidden=!online;reference.required=online;proof.required=online;$('#vendorPaymentAmountHelp').textContent=online?'Enter an amount up to the total available balance on issued bills.':'Enter the cash you will hand to the collector. If it exceeds the bill balance, the collector will see the possible change.';amountInput.removeAttribute('max');};
      method.addEventListener('change',updateOnlineFields);updateOnlineFields();
      const billSelect=$('#vendorPaymentForm [name="billId"]');
      const pendingForBill=billId=>state.payments.filter(p=>p.status==='Pending'&&p.bill_id===billId).reduce((sum,p)=>sum+Number(p.amount||0),0);
      const updatePaymentLimit=(resetAmount=false)=>{const selected=(state.vendorUnpaidBills||[]).find(b=>b.id===billSelect.value);if(!selected){amountInput.value='';amountInput.removeAttribute('max');return;}const balance=Math.max(0,Number(selected.amount)-Number(selected.paid)-pendingForBill(selected.id));const allBalance=state.bills.filter(b=>Number(b.amount)>Number(b.paid)).reduce((sum,b)=>sum+Math.max(0,Number(b.amount)-Number(b.paid)),0);const pendingTotal=state.payments.filter(p=>p.status==='Pending').reduce((sum,p)=>sum+Number(p.amount||0),0);const maximum=method.value==='Online'?Math.max(0,allBalance-pendingTotal):null;if(maximum===null)amountInput.removeAttribute('max');else amountInput.max=maximum.toFixed(2);if(resetAmount||!amountInput.value)amountInput.value=balance.toFixed(2);else if(maximum!==null)amountInput.value=Math.min(Number(amountInput.value),maximum).toFixed(2);};
      billSelect.addEventListener('change',()=>updatePaymentLimit(true));method.addEventListener('change',()=>updatePaymentLimit(false));
      if(state.retryBillId&&(state.vendorUnpaidBills||[]).some(b=>b.id===state.retryBillId)){billSelect.value=state.retryBillId;state.retryBillId=null;billSelect.dispatchEvent(new Event('change'));}
    }
  }

  async function renderPayments() {
    state.payments = await api('/api/payments');
    const rows = state.payments.map(p=>`<tr><td>${date(p.date)}</td><td>${esc(p.receipt_no || 'Pending')}</td><td>${esc(p.vendor_name || 'You')}</td><td>${esc(p.display_period||'—')}</td><td>${esc(p.type || 'Rent')}</td><td>${peso(p.amount)}</td><td>${esc(p.method)}</td><td>${statusPill(p.status)}${state.user.role==='vendor'&&p.status==='Rejected'?'<small>Denied by collector. You may submit this request again.</small>':''}</td><td>${p.status==='Confirmed'?`<button class="portal-button" data-action="receipt" data-id="${esc(p.id)}">Receipt</button>`:state.user.role==='vendor'&&p.status==='Rejected'&&p.bill_id?`<button class="portal-button primary" data-action="retry-payment" data-id="${esc(p.bill_id)}">Resubmit payment</button>`:''}</td></tr>`).join('');
    main.innerHTML = heading(state.user.role==='vendor' ? 'Payment history' : 'Rental payment history', 'Cashier confirmation issues your receipt. Pending and rejected requests remain visible here.') + table(['Date','Receipt','Vendor','Period / through','Type','Amount','Method','Status',''], rows, 'No payments recorded yet.');
  }

  async function renderReports() {
    const from=new Date(); from.setDate(1);
    const fromValue=from.toISOString().slice(0,10),toValue=new Date().toISOString().slice(0,10);
    const initialRange=new URLSearchParams({from:fromValue,to:toValue});
    state.reports = await api('/api/reports?'+initialRange);
    await renderReportsWithData(state.reports,fromValue,toValue);
  }

  async function renderReportsWithData(data,fromValue,toValue) {
    let html = heading('Reports and summaries', 'Rental collections, outstanding balances, stall occupancy, vendors, applications, and leases.');
    html += `<form id="reportFilter" class="portal-filters"><label>From<input type="date" name="from" value="${esc(fromValue)}" /></label><label>To<input type="date" name="to" value="${esc(toValue)}" /></label><button class="btn-primary">Refresh report</button><a id="exportReport" class="portal-button" href="/api/reports/export.csv?kind=collections&from=${encodeURIComponent(fromValue)}&to=${encodeURIComponent(toValue)}">Export collections CSV</a></form>`;
    html += `<div class="portal-cards">${stat('Collections',peso(data.total),`${data.transactions} confirmed payments in range`)}${stat('Cash',peso(data.cash),'Selected period')}${stat('Non-cash',peso(data.nonCash),'Selected period')}${stat('Overall collected',peso(data.allTimeTotal),'All recorded time')}${stat('Outstanding',peso(data.outstandingBalance),'Unpaid and overdue rent')}${data.overdueBills?stat('Overdue bills',data.overdueBills.count,peso(data.overdueBills.balance)+' outstanding'):''}</div>`;
    if (data.occupancy) {
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Stall occupancy</h2><span>${data.vendorCount} active vendors</span></div><div class="portal-cards">${data.occupancy.map(x=>stat(x.status,x.count,'Stalls')).join('')}</div><div class="portal-actions"><a class="portal-button" href="/api/reports/export.csv?kind=occupancy">Occupancy CSV</a><a class="portal-button" href="/api/reports/export.csv?kind=vendors">Vendor CSV</a><a class="portal-button" href="/api/reports/export.csv?kind=applications">Applications CSV</a><a class="portal-button" href="/api/reports/export.csv?kind=leases">Leases CSV</a><a class="portal-button" href="/api/reports/export.csv?kind=overdue">Overdue balances CSV</a></div></section>`;
      html += `<section class="portal-section"><h2>Vendor status</h2><div class="portal-cards">${data.vendors.map(x=>stat(x.status,x.count,'Vendor records')).join('')}</div></section>`;
      html += `<section class="portal-section"><h2>Application status</h2><div class="portal-cards">${data.applications.map(x=>stat(x.status,x.count,'Applications')).join('')}</div></section>`;
      html += `<section class="portal-section"><h2>Lease status</h2><div class="portal-cards">${data.leases.map(x=>stat(x.status,x.count,'Lease records')).join('')}</div></section>`;
    }
    const periodTable=(title,items,label)=>`<section class="portal-section"><div class="portal-section-title"><h2>${title}</h2></div>${table([label,'Transactions','Total'],items.map(x=>`<tr><td>${esc(x.date||x.week||x.month||x.year)}</td><td>${x.transactions}</td><td>${peso(x.total)}</td></tr>`).join(''),'No collections in this period.')}</section>`;
    html += periodTable('Daily collections',data.byDay,'Date')+periodTable('Weekly collections',data.byWeek,'Week')+periodTable('Monthly collections',data.byMonth,'Month')+periodTable('Annual collections',data.byYear,'Year');
    main.innerHTML = html;
    $('#reportFilter').addEventListener('submit', async e=>{e.preventDefault();try { const f=new FormData(e.currentTarget); const qs=new URLSearchParams({from:f.get('from'),to:f.get('to')}); state.reports=await api('/api/reports?'+qs); await renderReportsWithData(state.reports, f.get('from'), f.get('to')); } catch(err){fail(err);} });
  }

  async function renderUsers() {
    const isAdmin=state.user.role==='supervisor', archived=state.view==='archived-users';
    state.users=await api('/api/users');
    const vendors=await api('/api/vendors');
    state.vendors=vendors;
    const vendorByUser=new Map(vendors.map(v=>[v.userId,v]));
    const visible=state.users.filter(u=>u.role!=='supervisor' && (u.status==='Inactive')===archived);
    const accountRows=(role)=>visible.filter(u=>u.role===role).map(u=>{
      const vendor=vendorByUser.get(u.id);
      return `<tr><td><input type="checkbox" data-user-select data-role="${esc(role)}" value="${esc(u.id)}" aria-label="Select ${esc(u.name)}" /></td><td>${esc(u.name)}</td><td>${esc(u.username)}</td>${role==='vendor'?`<td>${esc(vendor?.shopType||'—')}</td><td>${esc(vendor?.stallNumber||'Unassigned')}</td>`:''}<td>${esc(u.contact||'—')}</td><td>${statusPill(archived?'Archived':'Active')}</td><td><div class="portal-row-actions"><button class="portal-button" data-action="view-account" data-id="${esc(u.id)}">View</button>${u.has_documents?`<a class="portal-button" href="/api/users/${encodeURIComponent(u.id)}/documents/valid-id" target="_blank" rel="noopener">Valid ID</a><a class="portal-button" href="/api/users/${encodeURIComponent(u.id)}/documents/papers">Papers</a>`:''}<button class="portal-button ${archived?'':'danger'}" data-action="user-status" data-id="${esc(u.id)}" data-status="${archived?'Active':'Inactive'}">${archived?'Restore account':'Archive account'}</button><button class="portal-button" data-action="reset-user-password" data-id="${esc(u.id)}" data-name="${esc(u.name)}">Set temporary password</button></div></td></tr>`;
    }).join('');
    const tables=[['Leasing officers','staff',accountRows('staff'),['Select','Name','Username','Contact','Status','Documents / Action']],['Collectors','collector',accountRows('collector'),['Select','Name','Username','Contact','Status','Documents / Action']],['Vendors','vendor',accountRows('vendor'),['Select','Name','Username','Business type','Stall','Contact','Status','Documents / Action']]];
    const form=`<form id="userForm" class="portal-form" enctype="multipart/form-data"><label>Full name<input name="name" required /></label><label>Username<input name="username" minlength="3" maxlength="40" autocomplete="username" required /></label><label>Role<select name="role"><option value="staff">Leasing Officer</option><option value="collector">Cashier / Collector</option></select></label><label>Temporary password<div class="password-field"><input id="newAccountPassword" name="password" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="newAccountPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Confirm password<div class="password-field"><input id="confirmAccountPassword" name="confirmPassword" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="confirmAccountPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Contact<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" minlength="7" maxlength="15" required /></label><label>Email<input name="email" type="email" required /></label><label class="full">Address<input name="address" required /></label><label>Valid ID photo<input name="validId" type="file" accept="image/*" required /></label><label>Appointment / employment papers<input name="papers" type="file" accept=".pdf,image/*" required /></label><button class="btn-primary">Create account</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form>`;
    const createDialog=isAdmin&&!archived?`<div class="portal-review-overlay" id="createStaffDialog" hidden><article class="portal-card"><div class="portal-section-title"><h2>Create staff account</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div>${form}</article></div>`:'';
    const headerActions=`<div class="portal-actions">${isAdmin&&!archived?'<button class="portal-button primary" data-action="create-staff">Staff accounts</button>':''}${isAdmin?`<button class="portal-button" data-view="${archived?'users':'archived-users'}">${archived?'Active accounts':'Archived accounts'}</button><a class="portal-button" href="/api/maintenance/backup">Download SQLite backup</a>`:''}</div>`;
    const sections=tables.map(([title,role,rows,headers])=>`<section class="portal-section account-role-section" data-account-role="${role}"><div class="portal-section-title"><h2>${title}</h2></div><div class="portal-account-tools"><label>Search by name<input type="search" data-account-search="${role}" placeholder="Search ${title.toLowerCase()}" autocomplete="off" /></label>${isAdmin?`<div class="portal-actions"><button class="portal-button" data-action="toggle-role-users" data-role="${role}">Select all</button><button class="portal-button danger" data-action="bulk-role-user-status" data-role="${role}" data-status="${archived?'Active':'Inactive'}">${archived?'Restore selected':'Archive selected'}</button></div>`:''}</div>${table(headers,rows,`No ${title.toLowerCase()} found.`)}<p class="empty-state" data-search-empty hidden>No matching names in this table.</p></section>`).join('');
    main.innerHTML=heading(archived?'Archived accounts':'People and accounts',archived?'Archived vendors and staff accounts can be restored here.':'People are grouped by account role; search and archive accounts within each table.')+headerActions+sections+createDialog;
  }

  async function renderAudit() {
    state.audit=await api('/api/audit');
    const rows=state.audit.map(r=>`<tr><td>${date(r.timestamp)}</td><td>${esc(r.user_name || 'System')}</td><td>${esc(r.action)}</td><td>${esc(r.entity || '')} ${esc(r.entity_id || '')}</td><td>${esc(r.detail || '')}</td></tr>`).join('');
    main.innerHTML=heading('Audit trail','Important record changes are kept for accountability.')+table(['Time','User','Action','Record','Details'],rows,'No audit entries.');
  }

  function showPasswordReset(userId,name) {
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><h2>Set a temporary password</h2><p>For ${esc(name)}. The existing password remains protected and cannot be displayed.</p><form id="passwordResetForm" class="portal-form" data-user-id="${esc(userId)}"><label>New password<div class="password-field"><input id="resetPassword" name="password" type="password" minlength="8" autocomplete="new-password" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="resetPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Confirm password<div class="password-field"><input id="resetPasswordConfirm" name="confirmPassword" type="password" minlength="8" autocomplete="new-password" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="resetPasswordConfirm" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><p class="muted full">Share the temporary password with the account owner through your approved channel; they can change it after sign-in.</p><button class="btn-primary">Save new password</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;
    main.appendChild(modal);
  }

  async function renderNotifications() {
    state.notifications=await api('/api/notifications');
    const destination=n=>{const type=String(n.type||'').toLowerCase();if(type==='user_registered')return state.user.role==='supervisor'?'users':'vendors';if(type.startsWith('advance_payment_request'))return 'billing';if(type.startsWith('admin_notice_')){const page=type.slice('admin_notice_'.length);return (menus[state.user.role]||[]).some(([key])=>key===page)?page:'dashboard';}if(type.includes('application'))return 'applications';if(type.includes('lease')||type.includes('renewal'))return 'leases';if(type.includes('bill'))return 'billing';if(type.includes('payment')||type.includes('receipt'))return 'payments';if(type.includes('report')||type.includes('notice'))return 'vendor-reports';if(type.includes('user')||type.includes('staff'))return state.user.role==='supervisor'?'users':'dashboard';return 'dashboard';};
    const rows=state.notifications.map(n=>`<article class="portal-row notification-row ${n.is_read?'is-read':''}"><button class="notification-link" type="button" data-view="${destination(n)}" data-notification-id="${esc(n.id)}"><strong>${esc(n.message)}</strong><small>${date(n.created_at)} · ${n.is_read?'Read':'Unread'}</small></button><div class="portal-row-actions"><button class="portal-button" data-action="archive-notification" data-id="${esc(n.id)}">Archive</button></div></article>`).join('');
    main.innerHTML=heading('Notifications','Application decisions, lease updates, and rental activity.')+`<div class="portal-actions">${state.user.role==='supervisor'?'<button class="portal-button primary" data-action="compose-notification">Send notification</button>':''}<button class="portal-button primary" data-action="read-all-notifications">Mark all as read</button><button class="portal-button" data-action="show-archived-notifications">Archived notifications</button></div><div class="portal-list">${rows || '<div class="empty-state">You have no notifications.</div>'}</div>`;
  }

  async function submitForm(form) {
    const formData=new FormData(form); const id=formData.get('applicationId');
    let savedMessage='Saved successfully.';
    try {
      if (form.id==='stallForm' || form.id==='stallMapForm') { await api('/api/stalls',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))}); $('.portal-review-overlay')?.remove(); }
      else if (form.classList.contains('stallUpdateForm')) await api(`/api/stalls/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.classList.contains('stallPhotoForm')) await api(`/api/stalls/${encodeURIComponent(form.dataset.id)}/photos`,{method:'POST',body:formData});
      else if (form.id==='applicationForm') { await api('/api/applications',{method:'POST',body:formData}); $('.portal-review-overlay')?.remove(); }
      else if (form.id==='applicationEditForm') { await api(`/api/applications/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',body:formData}); $('.portal-review-overlay')?.remove(); }
      else if (form.id==='reviewForm') {
        const payload=Object.fromEntries(formData.entries()); delete payload.applicationId;
        await api(`/api/applications/${encodeURIComponent(id)}/review`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
        $('.portal-review-overlay')?.remove();
      }
      else if (form.id==='renewalReviewForm') {
        const payload=Object.fromEntries(formData.entries()); const leaseId=payload.leaseId; delete payload.leaseId;
        await api(`/api/leases/${encodeURIComponent(leaseId)}/renewal`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
        $('.portal-review-overlay')?.remove();
      }
      else if (form.id==='renewalRequestForm') {
        const payload=Object.fromEntries(formData.entries());
        const target=form.dataset.leaseId;
        await api(`/api/leases/${encodeURIComponent(target)}/renew`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
        $('.portal-review-overlay')?.remove(); savedMessage='Renewal request sent for review.';
      }
      else if (form.id==='billForm') await api('/api/bills',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.id==='vendorReportForm') await api('/api/vendor-reports',{method:'POST',body:formData});
      else if (form.id==='adminNotificationForm') {await api('/api/notifications',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});$('.portal-review-overlay')?.remove();savedMessage='Notification sent.';}
      else if (form.id==='reportNoticeForm') { const [targetKind,targetId]=String(formData.get('recipient')||'').split(':'); await api(`/api/vendor-reports/${encodeURIComponent(form.dataset.id)}/notice`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({description:formData.get('description'),targetKind,targetId})}); }
      else if (form.id==='reportStatusForm') { await api(`/api/vendor-reports/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:formData.get('status'),staffNote:formData.get('staffNote')})}); $('.portal-review-overlay')?.remove(); savedMessage='Issue report updated.'; }
      else if (form.id==='categoryEditForm') await api(`/api/business-categories/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:formData.get('name'),isActive:Number(formData.get('isActive'))})});
      else if (form.id==='paymentForm') await api('/api/payments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.id==='advancePaymentRequestForm') {await api('/api/advance-payment-requests',{method:'POST',body:formData});$('.portal-review-overlay')?.remove();savedMessage='Advance payment request submitted. A Collector must confirm it.';}
      else if (form.id==='vendorPaymentForm') { await api('/api/payments',{method:'POST',body:formData}); savedMessage='Payment request submitted. Your receipt will be available after the cashier confirms payment.'; }
      else if (form.id==='userForm') await api('/api/users',{method:'POST',body:formData});
      else if (form.id==='categoryForm') await api('/api/business-categories',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.id==='passwordResetForm') await api(`/api/users/${encodeURIComponent(form.dataset.userId)}/password-reset`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.id==='profileForm') {
        const updated=await api('/api/auth/profile',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
        if (updated.user) { state.user=updated.user; $('#portalUser').textContent=`${state.user.name} · ${label[state.user.role]}`; }
      }
      else if (form.id==='passwordForm') { await api('/api/auth/change-password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))}); form.reset(); }
      else if (form.classList.contains('vendorEditForm')) await api(`/api/vendors/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      toast(savedMessage); await load(state.view);
    } catch(error) { fail(error); }
  }

  async function action(button) {
    const id=button.dataset.id;
    try {
      if(button.dataset.action==='create-staff'){const dialog=$('#createStaffDialog');if(dialog)dialog.hidden=false;return;}
      else if(button.dataset.action==='create-collector'){const dialog=$('#createCollectorDialog');if(dialog)dialog.hidden=false;return;}
      else if(button.dataset.action==='view-vendor'){await showVendorView(id);return;}
      else if(button.dataset.action==='view-account'){await showAccountDetails(id);return;}
      else if(button.dataset.action==='show-business-types'){await showBusinessTypes();return;}
      else if(button.dataset.action==='view-report'){await showReportDetails(id);return;}
      if (button.dataset.action==='open-vendor-edit') { document.getElementById(button.dataset.target)?.showModal(); return; }
      else if (button.dataset.action==='close-vendor-edit') { document.getElementById(button.dataset.target)?.close(); return; }
      else if (button.dataset.action==='category-status') await api(`/api/business-categories/${encodeURIComponent(id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:button.dataset.name,isActive:Number(button.dataset.active)})});
      else if (button.dataset.action==='category-edit') { const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Edit business type</h2><form id="categoryEditForm" class="portal-form" data-id="${esc(id)}"><label>Business type name<input name="name" value="${esc(button.dataset.name)}" maxlength="80" required /></label><label>Status<select name="isActive"><option value="1" ${button.dataset.active==='1'?'selected':''}>Active</option><option value="0" ${button.dataset.active==='0'?'selected':''}>Archived</option></select></label><button class="btn-primary">Save changes</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='reset-user-password') { showPasswordReset(id,button.dataset.name); return; }
      else if (button.dataset.action==='vendor-history') { await showVendorHistory(id,button.dataset.name); return; }
      else if (button.dataset.action==='view-lease') { showLeaseDetails(id); return; }
      else if (button.dataset.action==='retry-payment') { state.retryBillId=id; await load('billing'); return; }
      else if (button.dataset.action==='pay-advance-rent') {const leases=state.vendorCurrentLeases||[];if(!leases.length){toast('There are no future months left in your active lease.');return;}const now=new Date(),nextMonth=new Date(now.getFullYear(),now.getMonth()+1,1),nextPeriod=`${nextMonth.getFullYear()}-${String(nextMonth.getMonth()+1).padStart(2,'0')}`;const options=leases.map(l=>`<option value="${esc(l.id)}" data-start="${esc(l.start_date.slice(0,7))}" data-end="${esc(l.end_date.slice(0,7))}">Stall ${esc(l.stall_number)} · ${date(l.start_date)} to ${date(l.end_date)}</option>`).join('');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Request advance payment</h2><p>Pay rent ahead for unbilled months in your active lease. A Collector must confirm the cash or verify the online transfer. You can pay the full eligible limit or a lower amount.</p><form id="advancePaymentRequestForm" class="portal-form" enctype="multipart/form-data"><label>Lease<select name="leaseId" required>${options}</select></label><label>Pay rent through<input name="throughPeriod" type="month" min="${nextPeriod}" max="${esc(leases[0].end_date.slice(0,7))}" value="${nextPeriod}" required /></label><label class="full">Advance amount<input name="amount" type="number" min="0.01" step="0.01" required /><small id="advancePaymentLimitHelp">Calculating the eligible lease amount…</small></label><label>Payment method<select name="method"><option value="Cash">Cash (Collector will confirm receipt)</option><option value="Online">Online transfer</option></select></label><label class="advance-reference" hidden>Transaction reference<input name="reference" /></label><label class="full advance-proof" hidden>Online payment proof<input name="proof" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp"/><small>Upload a transfer confirmation for the Collector to verify.</small></label><div class="advance-payment-actions"><button class="btn-primary">Submit advance payment request</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></div></form></article>`;main.appendChild(modal);const form=modal.querySelector('#advancePaymentRequestForm'),leaseSelect=form.elements.leaseId,period=form.elements.throughPeriod,amount=form.elements.amount,method=form.elements.method,reference=form.elements.reference,proof=form.elements.proof,submitButton=form.querySelector('button.btn-primary');const refreshLimit=async(reset=false)=>{const option=leaseSelect.selectedOptions[0];period.min=option.dataset.start>nextPeriod?option.dataset.start:nextPeriod;period.max=option.dataset.end;if(period.value<period.min)period.value=period.min;if(period.value>period.max)period.value=period.max;try{const result=await api(`/api/advance-payment-limit?leaseId=${encodeURIComponent(leaseSelect.value)}&throughPeriod=${encodeURIComponent(period.value)}`);const limit=Number(result.limit||0);amount.max=limit.toFixed(2);if(reset||!amount.value)amount.value=limit.toFixed(2);else if(Number(amount.value)>limit)amount.value=limit.toFixed(2);$('#advancePaymentLimitHelp',form).textContent=`Available advance balance: ${peso(limit)} through ${period.value}. Choose this amount or a lower amount.`;amount.disabled=limit<=0;submitButton.disabled=limit<=0;}catch(error){amount.value='';amount.removeAttribute('max');amount.disabled=true;submitButton.disabled=true;$('#advancePaymentLimitHelp',form).textContent=error.status===404?'Advance payment service is not loaded by the running server. Restart Flask, then reopen My bills.':error.message;}};const updateMethod=()=>{const online=method.value==='Online';$('.advance-reference',form).hidden=!online;$('.advance-proof',form).hidden=!online;reference.required=online;proof.required=online;proof.disabled=!online;};leaseSelect.addEventListener('change',()=>refreshLimit(true));period.addEventListener('change',()=>refreshLimit(true));method.addEventListener('change',updateMethod);updateMethod();await refreshLimit(true);return;}
      else if (button.dataset.action==='save-report-status') { await showReportDetails(id); return; }
      else if (button.dataset.action==='issue-vendor-notice') { const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Issue vendor notice</h2><p>Formal notices are limited to vendors with an assigned stall.</p><form id="reportNoticeForm" class="portal-form" data-id="${esc(id)}"><label class="full">Notice details<textarea name="description" minlength="10" required></textarea></label><button class="btn-primary">Issue notice</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='review-application') await showReview(id);
      else if (button.dataset.action==='toggle-archived-applications') {state.showArchivedApplications=!state.showArchivedApplications;await renderApplications();return;}
      else if (button.dataset.action==='archive-application') {await api(`/api/applications/${encodeURIComponent(id)}/archive`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});}
      else if (button.dataset.action==='restore-application') {await api(`/api/applications/${encodeURIComponent(id)}/archive`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({restore:true})});}
      else if (button.dataset.action==='cancel-application') {const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Cancel application?</h2><p>The selected application will be marked cancelled and its temporary stall hold will be released if no other application needs it.</p><div class="portal-actions"><button class="portal-button danger" data-action="confirm-cancel-application" data-id="${esc(id)}">Cancel application</button><button class="portal-button" data-action="cancel-review">Keep application</button></div></article>`;main.appendChild(modal);return;}
      else if (button.dataset.action==='confirm-cancel-application') {await api(`/api/applications/${encodeURIComponent(id)}/cancel`,{method:'POST'});$('.portal-review-overlay')?.remove();}
      else if (button.dataset.action==='compose-notification') {const users=await api('/api/users');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Send notification</h2><form id="adminNotificationForm" class="portal-form"><label>Recipients<select name="recipient" required><option value="all">All active users</option><option value="role:vendor">All vendors</option><option value="role:staff">All leasing officers</option><option value="role:collector">All collectors</option><option value="role:supervisor">All administrators</option>${users.filter(u=>u.status==='Active').map(u=>`<option value="user:${esc(u.id)}">${esc(u.name)} · ${esc(u.role)}</option>`).join('')}</select></label><label>Open page<select name="page"><option value="dashboard">Dashboard</option><option value="applications">Applications</option><option value="users">People and accounts</option><option value="vendor-reports">Vendor wall</option><option value="stalls">Stall inventory</option><option value="leases">Leases</option><option value="billing">Rent and payments</option><option value="reports">Reports</option><option value="notifications">Notifications</option></select></label><label class="full">Message<textarea name="message" minlength="3" maxlength="1000" required></textarea></label><button class="btn-primary">Send notification</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;main.appendChild(modal);return;}
      else if (button.dataset.action==='edit-application') await showApplicationEdit(id);
      else if (button.dataset.action==='review-renewal') showRenewalReview(id);
      else if (button.dataset.action==='cancel-review') button.closest('.portal-review-overlay')?.remove();
      else if (button.dataset.action==='stall-history') await showStallHistory(id);
      else if (button.dataset.action==='apply-stall') { await showApplicationForm(id); return; }
      else if (button.dataset.action==='add-stall') { showStallCreateForm(); return; }
      else if (button.dataset.action==='archive-stall') { const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Remove stall ${esc(button.dataset.number)}?</h2><p>The stall dot will be removed from the active map. Its history and linked records will be kept in Archived stalls. Stalls with an active lease or application cannot be removed.</p><div class="portal-actions"><button class="portal-button danger" data-action="confirm-archive-stall" data-id="${esc(id)}">Remove stall</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='confirm-archive-stall') { await api(`/api/stalls/${encodeURIComponent(id)}`,{method:'DELETE'});state.selectedStall=null;$('.portal-review-overlay')?.remove(); }
      else if (button.dataset.action==='show-archived-stalls') { const archived=await api('/api/stalls?archived=1');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Archived stalls</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-list">${archived.map(s=>`<article class="portal-row"><div class="portal-row-main"><strong>${esc(s.number)} · ${esc(s.section)}</strong><small>${esc(s.category)} · ${esc(s.length)} × ${esc(s.width)} m · ${peso(s.rate)}/month</small></div><button class="portal-button primary" data-action="restore-stall" data-id="${esc(s.id)}">Restore</button></article>`).join('')||'<div class="empty-state">No archived stalls.</div>'}</div></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='restore-stall') { await api(`/api/stalls/${encodeURIComponent(id)}/archive`,{method:'PUT'});$('.portal-review-overlay')?.remove(); }
      else if (button.dataset.action==='end-lease') { const reason=prompt('Enter the emergency reason for force ending this lease (at least 10 characters):'); if(reason===null)return; if(reason.trim().length<10){toast('Please provide a reason of at least 10 characters.');return;} await api(`/api/leases/${encodeURIComponent(id)}/end`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason:reason.trim()})}); }
      else if (button.dataset.action==='renew-lease') { showRenewalRequest(id); return; }
      else if (button.dataset.action==='select-bill') { const form=$('#vendorPaymentForm');const select=form?.querySelector('[name="billId"]');if(select){select.value=id;select.dispatchEvent(new Event('change'));select.focus();form.scrollIntoView({behavior:'smooth',block:'center'});} }
      else if (button.dataset.action==='user-status') {
        const archiving=button.dataset.status==='Inactive';
        const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>${archiving?'Archive':'Restore'} account?</h2><p>${archiving?'The account will be signed out and cannot log in until restored. The account record and history will remain available in Archived accounts.':'The account will be able to sign in again. Its stored history remains intact.'}</p><div class="portal-actions"><button class="portal-button ${archiving?'danger':'primary'}" data-action="confirm-user-status" data-id="${esc(id)}" data-status="${esc(button.dataset.status)}">${archiving?'Archive account':'Restore account'}</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);return;
      }
      else if (button.dataset.action==='toggle-role-users') { const section=button.closest('[data-account-role]');const boxes=[...section.querySelectorAll('[data-user-select]')];const select=boxes.some(box=>!box.checked);boxes.forEach(box=>box.checked=select);return; }
      else if (button.dataset.action==='bulk-role-user-status') {
        const role=button.dataset.role,section=main.querySelector(`[data-account-role="${CSS.escape(role)}"]`);
        const ids=[...(section?.querySelectorAll('[data-user-select]:checked')||[])].map(box=>box.value);
        if(!ids.length){toast('Select at least one account in this table first.');return;}
        const archiving=button.dataset.status==='Inactive';
        const roleLabel=({staff:'leasing officer',collector:'collector',vendor:'vendor'})[role]||'account';
        const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>${archiving?'Archive':'Restore'} ${ids.length} ${roleLabel}${ids.length===1?'':'s'}?</h2><p>${archiving?'Selected accounts will be signed out and blocked from login. Their account records and history will remain in the archive and can be restored.':'Selected accounts will be enabled for login again.'}</p><div class="portal-actions"><button class="portal-button ${archiving?'danger':'primary'}" data-action="confirm-bulk-user-status" data-status="${esc(button.dataset.status)}" data-ids="${esc(JSON.stringify(ids))}">${archiving?'Archive selected':'Restore selected'}</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);return;
      }
      else if (button.dataset.action==='confirm-user-status') await api(`/api/users/${encodeURIComponent(id)}/status`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:button.dataset.status})});
      else if (button.dataset.action==='confirm-bulk-user-status') await api('/api/users/archive',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:JSON.parse(button.dataset.ids),status:button.dataset.status})});
      else if (button.dataset.action==='password-preview') { const input=document.getElementById(button.dataset.target); if(input){const reveal=input.type==='password';input.type=reveal?'text':'password';const icon=button.querySelector('i');icon?.classList.toggle('ri-eye-line',!reveal);icon?.classList.toggle('ri-eye-off-line',reveal);button.setAttribute('aria-label',reveal?'Hide password':'Show password');button.setAttribute('aria-pressed',String(reveal));} return; }
      else if (button.dataset.action==='read-notification') await api(`/api/notifications/${encodeURIComponent(id)}/read`,{method:'POST'});
      else if (button.dataset.action==='read-all-notifications') await api('/api/notifications/read-all',{method:'POST'});
      else if (button.dataset.action==='archive-notification') await api(`/api/notifications/${encodeURIComponent(id)}/archive`,{method:'POST'});
      else if (button.dataset.action==='show-archived-notifications') {const archived=await api('/api/notifications/archived');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Archived notifications</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-list">${archived.map(n=>row(n.message,date(n.created_at))).join('')||'<div class="empty-state">No archived notifications.</div>'}</div></article>`;main.appendChild(modal);return;}
      else if (button.dataset.action==='receipt') { const receipt=await api(`/api/payment-receipt/${encodeURIComponent(id)}`); printReceipt(receipt); return; }
      else if (button.dataset.action==='confirm-payment') await api(`/api/payments/${encodeURIComponent(id)}/confirm`,{method:'POST'});
      else if (button.dataset.action==='reject-payment') { if(!confirm('Reject this vendor payment request?'))return; await api(`/api/payments/${encodeURIComponent(id)}/reject`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({note:'Please contact the cashier for details.'})}); }
      else if (button.dataset.stall) { showStall(button.dataset.stall); return; }
      if (!['review-application','edit-application','review-renewal','cancel-review','apply-stall','stall-history'].includes(button.dataset.action)) { toast('Saved successfully.'); await load(state.view); }
    } catch(error) { fail(error); }
  }

  function printReceipt(r) {
    const win=window.open('','_blank','width=520,height=650'); if(!win){toast('Allow pop-ups to open a receipt.');return;}
    win.document.write(`<!doctype html><title>Receipt ${esc(r.receipt_no)}</title><style>body{font:15px Arial,sans-serif;max-width:420px;margin:36px auto;color:#171526}h1{font-size:22px}hr{border:0;border-top:1px solid #ddd;margin:22px 0}p{display:flex;justify-content:space-between;gap:20px}.amt{font-size:22px;font-weight:bold}</style><h1>Minglanilla Public Market</h1><p>Payment receipt</p><hr><p><span>Receipt</span><strong>${esc(r.receipt_no)}</strong></p><p><span>Vendor</span><strong>${esc(r.vendor_name)}</strong></p><p><span>Stall</span><strong>${esc(r.stall_no || '—')}</strong></p><p><span>Rental type</span><strong>${esc(r.bill_type)}</strong></p><p><span>Period</span><strong>${esc(r.period)}</strong></p><p><span>Date</span><strong>${date(r.date)}</strong></p><p><span>Method</span><strong>${esc(r.method)}</strong></p><hr><p><span>Received</span><strong class="amt">${peso(r.amount)}</strong></p><p>Recorded by ${esc(r.collector_name || '')}</p><script>window.print()<\/script>`);
    win.document.close();
  }

  nav.addEventListener('click',event=>{const button=event.target.closest('[data-view]'); if(button) load(button.dataset.view);});
  main.addEventListener('input',event=>{const input=event.target.closest('[data-account-search]');if(!input)return;const section=input.closest('[data-account-role]');const query=input.value.trim().toLocaleLowerCase();let matches=0;section.querySelectorAll('tbody tr').forEach(tr=>{const name=tr.querySelector('td:nth-child(2)')?.textContent.trim().toLocaleLowerCase()||'';const visible=name.includes(query);tr.hidden=!visible;if(visible)matches++;});const empty=section.querySelector('[data-search-empty]');if(empty)empty.hidden=matches>0||query==='';});
  main.addEventListener('click',async event=>{const button=event.target.closest('[data-action],[data-stall],[data-view]'); if(!button) return; if(button.dataset.view){if(button.dataset.notificationId){const item=state.notifications.find(n=>n.id===button.dataset.notificationId);if(item&&!Number(item.is_read)){item.is_read=1;button.closest('.notification-row')?.classList.add('is-read');const readLabel=button.querySelector('small');if(readLabel)readLabel.textContent=`${readLabel.textContent.split(' · ')[0]} · Read`;updateNotificationBadge();try{await api(`/api/notifications/${encodeURIComponent(item.id)}/read`,{method:'POST'});}catch(error){item.is_read=0;button.closest('.notification-row')?.classList.remove('is-read');if(readLabel)readLabel.textContent=`${readLabel.textContent.split(' · ')[0]} · Unread`;updateNotificationBadge();fail(error);return;}}}await load(button.dataset.view);return;} action(button);});
  main.addEventListener('submit',event=>{const form=event.target.closest('form'); if(!form) return; event.preventDefault(); submitForm(form);});
  $('#logoutButton').addEventListener('click',async()=>{try{await api('/api/auth/logout',{method:'POST'});}finally{location.replace('/html/login.html');}});
  $('#profileButton').addEventListener('click',()=>load('profile'));
  (async()=>{try { const result=await api('/api/session'); state.user=result.user; $('#portalUser').textContent=`${state.user.name} · ${label[state.user.role]}`; const requestedStall=new URLSearchParams(location.search).get('applyStall'); if(requestedStall && state.user.role==='vendor'){await load('stalls');await showApplicationForm(requestedStall);}else await load('dashboard'); } catch(error){ location.replace('/html/login.html'); }})();
})();
