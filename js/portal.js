(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const main = $('#portalMain');
  const nav = $('#portalNav');
  const state = { user: null, view: 'dashboard', selectedStall: null, resubmitId: null, retryBillId: null, vendorSearchQuery: '', stalls: [], categories: [], vendors: [], applications: [], leases: [], bills: [], payments: [], reports: null, users: [], audit: [], notifications: [], archivedNotifications: [] };
  let stallRefreshTimer = null;
  const menus = {
    supervisor: [['dashboard','Overview'],['applications','Applications'],['users','People and accounts'],['vendor-search','Vendor search'],['vendor-reports','Vendor wall'],['stalls','Stall inventory'],['leases','Leases'],['billing','Rent and payments'],['reports','Reports'],['audit','Audit trail'],['notifications','Notifications']],
    staff: [['dashboard','Overview'],['applications','Applications'],['users','People and accounts'],['vendor-search','Vendor search'],['vendor-reports','Vendor wall'],['stalls','Stall inventory'],['leases','Leases'],['billing','Rent and payments'],['reports','Reports'],['notifications','Notifications']],
    collector: [['dashboard','Overview'],['vendor-search','Vendor search'],['billing','Collect rent'],['payments','Payment history'],['vendor-reports','Report an issue'],['reports','Collection reports'],['notifications','Notifications']],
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
  function peso(value) { return '\u20B1' + Number(value || 0).toLocaleString('en-PH',{minimumFractionDigits:2,maximumFractionDigits:2}); }
  function date(value) { if (!value) return '—'; const parsed = new Date(value.length === 10 ? value + 'T00:00:00' : value); return Number.isNaN(parsed.valueOf()) ? value : parsed.toLocaleDateString('en-PH',{year:'numeric',month:'short',day:'numeric'}); }
  function localDateValue(value=new Date()) { const offset=value.getTimezoneOffset()*60000; return new Date(value.getTime()-offset).toISOString().slice(0,10); }
  function localMonthValue(value=new Date()) { return localDateValue(value).slice(0,7); }
  function rentInstallmentCount(startValue,endValue) { if(!startValue||!endValue)return 0;const [year,month,day]=startValue.split('-').map(Number);const end=endValue;let count=0;for(let offset=0;offset<240;offset++){const monthIndex=year*12+(month-1)+offset;const y=Math.floor(monthIndex/12),m=monthIndex%12+1;const lastDay=new Date(Date.UTC(y,m,0)).getUTCDate();const anniversary=y+'-'+String(m).padStart(2,'0')+'-'+String(Math.min(day,lastDay)).padStart(2,'0');if(anniversary>=end)break;count++;}return count; }
  function statusPill(status) { const cls = String(status || '').toLowerCase().replaceAll(' ','-'); return `<span class="status-pill ${esc(cls)}">${esc(status || 'Unknown')}</span>`; }
  function toast(message) { const box = $('#portalToast'); box.textContent = message; box.classList.add('show'); clearTimeout(toast.timer); toast.timer = setTimeout(() => box.classList.remove('show'), 3000); }
  function fail(error) { toast(error.message || 'The request could not be completed.'); }
  function heading(title, sub = '') { return `<div class="portal-heading"><div><p class="eyebrow">${esc(label[state.user.role] || 'MARKET OPERATIONS')}</p><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ''}</div></div>`; }
  function table(headers, rows, empty = 'No records yet.') { return `<div class="portal-table-wrap"><table class="portal-table"><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows || `<tr><td colspan="${headers.length}" class="empty-state">${esc(empty)}</td></tr>`}</tbody></table></div>`; }
  function row(mainText, detail, right = '') { return `<article class="portal-row"><div class="portal-row-main"><strong>${esc(mainText)}</strong><small>${esc(detail || '')}</small></div><div class="portal-row-actions">${right}</div></article>`; }
  function vendorTermsMarkup(terms) { const clauses=String(terms||'').split(/\r?\n+/).map(clause=>clause.trim()).filter(Boolean); return `<section class="standard-terms-preview"><strong>Vendor and lease terms</strong><ul>${clauses.map(clause=>`<li>${esc(clause)}</li>`).join('')}</ul></section>`; }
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
      else if (view === 'vendor-search') await renderVendorSearch();
      else if (view === 'profile') await renderProfile();
      else if (view === 'stalls') await renderStalls();
      else if (view === 'applications') await renderApplications();
      else if (view === 'vendors') await renderVendors();
      else if (view === 'vendor-reports') await renderVendorReports();
      else if (view === 'leases') await renderLeases();
      else if (view === 'billing') { if(state.user.role==='collector') await renderCollector(); else await renderBilling(); }
      else if (view === 'payments') await renderPayments();
      else if (view === 'reports') await renderReports();
      else if (view === 'users' || view === 'archived-users') {
        if (state.user.role === 'staff') await renderVendors();
        else await renderUsers();
      }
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
      html += '<section class="portal-section"><div class="portal-section-title"><h2>Next steps</h2></div><div class="portal-actions"><button class="btn-primary" data-view="stalls">Apply for an available stall</button><button class="portal-button" data-view="billing">View rent bills</button><button class="portal-button" data-view="applications">Track applications</button><button class="portal-button" type="button" data-action="review-vendor-terms">Review of terms</button></div></section>';
      html += '<section class="portal-section"><div class="portal-section-title"><h2>Recent application</h2></div>' + (state.applications[0] ? row(state.applications[0].businessName, `${state.applications[0].id} \u00B7 Submitted ${date(state.applications[0].submittedAt)}`, statusPill(state.applications[0].status)) : '<div class="empty-state">No stall application yet.</div>') + '</section>';
    } else {
      const cards = [stat('Stalls',data.totalStalls,data.availableStalls + ' available'),stat('Occupied',data.occupiedStalls,'Currently leased stalls'),stat('Active vendors',data.vendors,'Vendor records in good standing'),stat('Pending applications',data.pendingApplications,'Waiting for review'),stat('Leases expiring',data.expiringLeases,'Within the next 30 days'),stat('Expired leases',data.expiredLeases,'Past the agreed end date'),stat('Overdue rent',peso(data.overdueBalance),'Outstanding rental balance')];
      if (state.user.role === 'collector') cards.push(stat('Collected today',peso(data.collectionsToday),'Confirmed rental payments'),stat('Payments pending',data.pendingPayments || 0,'Awaiting review'));
      html += `<div class="portal-cards">${cards.join('')}</div>`;
      const canEditRentalTerms=['supervisor','staff'].includes(state.user.role);
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Quick actions</h2></div><div class="portal-actions">${(menus[state.user.role] || []).filter(([v])=>['applications','users','stalls','billing','reports'].includes(v)).map(([v,t])=>`<button class="portal-button" data-view="${v}">${esc(t)}</button>`).join('')}${canEditRentalTerms?'<button class="portal-button" type="button" data-action="edit-rental-terms">Edit vendor terms</button>':''}</div></section>`;
    }
    main.innerHTML = html;
  }

  async function showVendorTermsDialog() {
    const settings=await api('/api/rental-terms');
    const modal=document.createElement('div');
    modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card" role="dialog" aria-modal="true" aria-labelledby="vendorTermsTitle"><div class="portal-section-title"><div><p class="eyebrow">Vendor information</p><h2 id="vendorTermsTitle">Review of terms</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><p>Review these application, lease, rent, and stall-use rules.</p>${vendorTermsMarkup(settings.terms)}</article>`;
    main.appendChild(modal);
    modal.querySelector('[data-action="cancel-review"]')?.focus();
  }

  async function showRentalTermsEditor() {
    const settings=await api('/api/rental-terms');
    const modal=document.createElement('div');
    modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card" role="dialog" aria-modal="true" aria-labelledby="editRentalTermsTitle"><div class="portal-section-title"><div><p class="eyebrow">System settings</p><h2 id="editRentalTermsTitle">Edit vendor terms</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><p>Changes are included in new leases approved after the update. Existing lease records keep their saved terms. The automatic rent schedule and PHP 50 monthly late fee remain fixed; preserve the late-fee sentence so the written terms match billing.</p><form id="rentalTermsForm" class="portal-form"><label class="full">Vendor and lease terms<textarea name="terms" rows="14" minlength="100" maxlength="12000" required>${esc(settings.terms)}</textarea></label>${settings.updated_at?`<p class="full muted">Last updated ${date(settings.updated_at)}${settings.updated_by_name?` by ${esc(settings.updated_by_name)}`:''}.</p>`:''}<div class="portal-actions full"><button class="btn-primary" type="submit">Save terms</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></div></form></article>`;
    main.appendChild(modal);
    modal.querySelector('[name="terms"]')?.focus();
  }

  async function renderProfile() {
    const profile=await api('/api/profile');
    let businessField='';
    if(state.user.role==='vendor'){
      const categories=await api('/api/business-categories');
      const choices=`${profile.shopType&&!categories.some(c=>c.name===profile.shopType||c.id===profile.shopType)?`<option value="${esc(profile.shopType)}" selected>${esc(profile.shopType)} (archived)</option>`:''}${categories.map(c=>`<option value="${esc(c.id)}" ${c.name===profile.shopType||c.id===profile.shopType?'selected':''}>${esc(c.name)}</option>`).join('')}`;
      businessField=`<label>Business type<select name="shopType" required><option value="">Choose a business type</option>${choices}</select></label>`;
    }
    main.innerHTML = heading('My profile','Update your account details and password.') + `<form id="profileForm" class="portal-form"><label>Full name<input name="name" value="${esc(profile.name)}" required /></label><label>Username<input name="username" value="${esc(profile.username)}" minlength="3" maxlength="40" required autocomplete="username" /></label>${businessField}<label>Contact number<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" minlength="7" maxlength="15" value="${esc(profile.contact || '')}" required /></label><label>Email<input name="email" type="email" value="${esc(profile.email || '')}" /></label><label class="full">Address<input name="address" value="${esc(profile.address || '')}" /></label>${state.user.role==='vendor'?`<p class="muted">Account status: ${esc(profile.vendorStatus || profile.status)} \u00B7 ID status: ${esc(profile.idStatus || 'Not applicable')}</p>`:''}<button class="btn-primary">Save profile</button></form><section class="portal-section"><div class="portal-section-title"><h2>Change password</h2></div><form id="passwordForm" class="portal-form"><label>Current password<input name="current" type="password" autocomplete="current-password" required /></label><label>New password<input name="new" type="password" minlength="8" autocomplete="new-password" required /></label><label>Confirm new password<input name="confirm" type="password" minlength="8" autocomplete="new-password" required /></label><button class="btn-primary">Update password</button></form></section>`;
    [...main.querySelectorAll('form#passwordForm input[type="password"]')].forEach((input,index)=>{const id=`profile-password-${index}`;input.id=id;const field=document.createElement('div');field.className='password-field';input.replaceWith(field);field.append(input);field.insertAdjacentHTML('beforeend',`<button type="button" class="password-toggle" data-action="password-preview" data-target="${id}" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button>`);});
  }

  async function renderStalls() {
    const [stalls, leases, categories, applications] = await Promise.all([api('/api/stalls'), api('/api/leases'), api('/api/business-categories'), state.user.role==='vendor'?api('/api/applications'):Promise.resolve([])]);
    state.stalls = stalls; state.leases = leases; state.categories=categories;
    const canManage = ['supervisor','staff'].includes(state.user.role);
    let canApply=true, applyUnavailableMessage='You already have a stall application or assignment. Complete or cancel it before applying for another stall.';
    if(state.user.role==='vendor'){
      const profile=await api('/api/profile');
      const returned=state.resubmitId&&applications.find(item=>item.id===state.resubmitId&&item.status==='Returned');
      const otherApplication=applications.some(item=>item.id!==returned?.id&&['Pending','In Review','Returned'].includes(item.status));
      const activeLease=leases.some(item=>item.status==='Active'&&item.end_date>=new Date().toISOString().slice(0,10));
      canApply=!profile.stallId&&!activeLease&&!otherApplication;
      if(profile.stallId||activeLease) applyUnavailableMessage='You already have an assigned stall. Only one stall may be assigned to each vendor.';
      else if(otherApplication) applyUnavailableMessage='You already have an application in progress. Track it under My applications.';
    }
    let html = heading('Stall inventory', canManage ? 'Manage stall details, rental rates, and map locations.' : 'Browse stall availability and rental rates.');
    if (state.user.role==='supervisor') {
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Business types</h2><button class="portal-button" data-action="show-business-types">Manage business types</button></div><p class="muted">Business type catalog and editing are available in the management dialog.</p></section>`;
    }
    html += '<section class="portal-section"><div class="portal-section-title"><h2>Availability map</h2><div class="portal-actions">'+(canManage?'<button class="portal-button primary" type="button" data-action="add-stall">Add stall</button>':'')+(state.user.role==='supervisor'?'<button class="portal-button" type="button" data-action="show-archived-stalls">Archived stalls</button>':'')+'<span class="muted">'+(canManage?'Click a map point or use Add stall.':'Choose an available dot to apply. Zoom or pinch to enlarge.')+'</span></div></div><div class="stall-map-layout portal-stall-map-layout"><div class="stall-map-canvas"><div id="stallMap"></div></div><aside id="stallDetail" class="stall-map-panel" aria-live="polite"></aside></div></section>';
    main.innerHTML = html;
    if (window.StallMap) StallMap.init({containerId:'stallMap',detailPanelId:'stallDetail',stalls:state.stalls,role:state.user.role,canManage:canManage,canApply:canApply,applyUnavailableMessage:applyUnavailableMessage,onStallClick:showStall,onApply:showApplicationForm,onAddLocation:showStallCreateForm,onAddLocationError:toast});
    if (state.selectedStall && state.stalls.some(s=>s.id===state.selectedStall)) showStall(state.selectedStall);
    clearInterval(stallRefreshTimer);
    stallRefreshTimer=setInterval(async()=>{if(state.view!=='stalls')return;try{state.stalls=await api('/api/stalls');StallMap.updateStalls(state.stalls);}catch(_){}},7000);
  }

  async function showBusinessTypes() {
    const categories=await api('/api/business-categories?all=1');
    const rows=categories.map(c=>`<tr><td>${esc(c.name)}</td><td>${c.is_active?'Active':'Archived'}</td><td><div class="portal-row-actions"><button class="portal-button" data-action="category-edit" data-id="${esc(c.id)}" data-name="${esc(c.name)}" data-active="${c.is_active}">Edit</button><button class="portal-button ${c.is_active?'danger':''}" data-action="category-status" data-id="${esc(c.id)}" data-name="${esc(c.name)}" data-active="${c.is_active?0:1}">${c.is_active?'Archive':'Restore'}</button></div></td></tr>`).join('');
    const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Stall inventory</p><h2>Business types</h2></div><button class="portal-button" data-action="cancel-review">Close</button></div><form id="categoryForm" class="portal-form"><label>New business type<input name="name" maxlength="80" required /></label><div class="portal-actions"><button class="btn-primary">Add type</button></div></form><section class="portal-section">${table(['Business type','Status','Action'],rows,'No business types.')}</section></article>`;main.appendChild(modal);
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
    const [applications,profile]=await Promise.all([api('/api/applications'),api('/api/profile')]);
    const returned=state.resubmitId && applications.find(item=>item.id===state.resubmitId && item.status==='Returned');
    if(state.resubmitId && !returned){state.resubmitId=null;toast('That returned application is no longer editable.');return;}
    const otherApplication=applications.some(item=>item.id!==returned?.id&&['Pending','In Review','Returned'].includes(item.status));
    const activeLease=state.leases.some(item=>item.status==='Active'&&item.end_date>=new Date().toISOString().slice(0,10));
    if(otherApplication||activeLease||profile.stallId){toast(activeLease||profile.stallId?'You already have an assigned stall. Only one stall may be assigned to each vendor.':'You already have an application in progress. Track it under My applications.');await load('applications');return;}
    const [categories,termsData]=await Promise.all([api('/api/business-categories'),api('/api/rental-terms')]);
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    const matchCategoryForStall=(targetStall,list)=>{
      const norm=v=>String(v||'').trim().toLowerCase();
      const catVal=norm(targetStall.category);
      if(catVal && catVal!=='general'){
        const exactCat=list.find(c=>norm(c.name)===catVal);
        if(exactCat) return exactCat.name;
      }
      const secVal=norm(targetStall.section);
      if(!secVal) return '';
      const exactSec=list.find(c=>norm(c.name)===secVal);
      if(exactSec) return exactSec.name;
      const sectionHints=[
        ['wet','fish and seafoods'],
        ['fish','fish and seafoods'],
        ['seafood','fish and seafoods'],
        ['meat','meat and poultry'],
        ['poultry','meat and poultry'],
        ['vegetable','vegetables'],
        ['fruit','fruits'],
        ['rice','rice and grains'],
        ['grain','rice and grains'],
        ['dry','dry goods'],
        ['cooked','cooked food'],
        ['baked','baked goods'],
        ['bakery','baked goods'],
        ['household','household goods'],
      ];
      for(const [needle,target] of sectionHints){
        if(secVal.includes(needle)){
          const hit=list.find(c=>norm(c.name)===target);
          if(hit) return hit.name;
        }
      }
      const stripped=secVal.replace(/\s+section$/,'').trim();
      const partial=stripped && list.find(c=>{const cn=norm(c.name);return cn!=='other'&&(secVal.includes(cn)||cn.includes(stripped));});
      return partial?partial.name:'';
    };
    const appType=returned?.shopType||matchCategoryForStall(stall,categories)||profile.shopType;
    const proposedStart=returned?.requestedLeaseStart||new Date().toISOString().slice(0,10);
    const proposedEnd=returned?.requestedLeaseEnd||(()=>{const end=new Date();end.setFullYear(end.getFullYear()+1);return end.toISOString().slice(0,10);})();
    const categoryOptions=categories.map(c=>`<option value="${esc(c.id)}" ${c.name===appType?'selected':''}>${esc(c.name)}</option>`).join('');
    const vendorTerms=vendorTermsMarkup(termsData.terms);
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>${returned?'Resubmit application':'Apply'} for stall ${esc(stall.number)}</h2><button type="button" class="portal-button" data-action="cancel-review">Close</button></div><p>${esc(stall.section)} \u00B7 ${peso(stall.rate)} per month \u00B7 ${esc(stall.length)} \u00D7 ${esc(stall.width)} m</p>${returned?`<p class="muted">${esc(returned.reviewNote||'Review the application details and update the requested information.')}</p>`:''}<form id="${returned?'applicationEditForm':'applicationForm'}" ${returned?`data-id="${esc(returned.id)}"`:''} class="portal-form"><input type="hidden" name="preferredStallId" value="${esc(stall.id)}"/><label>Business name<input name="businessName" value="${esc(returned?.businessName||profile.name)}" required maxlength="120"/></label><label>What will you sell?<select name="shopType" required><option value="">Choose a business type</option>${categoryOptions}</select></label><label>Proposed lease start<input name="requestedLeaseStart" type="date" value="${esc(proposedStart)}" required/></label><label>Proposed lease end<input name="requestedLeaseEnd" type="date" value="${esc(proposedEnd)}" required/></label><p class="full muted" data-rent-estimate></p>${vendorTerms}<label>Contact number<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" value="${esc(profile.contact||'')}" required autocomplete="tel"/></label><label>Email address<input name="email" type="email" value="${esc(profile.email||'')}" autocomplete="email"/></label><label class="full">Business/home address<input name="address" value="${esc(profile.address||'')}" required autocomplete="street-address"/></label><label class="full">Valid government ID photo<input name="validId" type="file" accept="image/*" capture="environment" ${returned?.hasValidId?'':'required'}/><small>${returned?.hasValidId?'Your previously submitted ID is on file. You may replace it.':'Take a clear photo with your phone camera or choose an image file.'}</small></label><label class="full">Additional application information (optional)<textarea name="requirements">${esc(returned?.requirements||'')}</textarea></label><label class="full">Supporting document (optional)<input name="document" type="file" accept=".pdf,.png,.jpg,.jpeg"/></label><button class="btn-primary" type="submit">${returned?'Resubmit application':'Submit stall application'}</button></form></article>`;
    const rentEstimate=modal.querySelector('[data-rent-estimate]');
    const updateRentEstimate=()=>{if(!rentEstimate)return;const rate=Number(stall.rate);const months=rentInstallmentCount(modal.querySelector('[name="requestedLeaseStart"]')?.value,modal.querySelector('[name="requestedLeaseEnd"]')?.value);rentEstimate.textContent=months?`Estimated scheduled rent: ${peso(rate*months)} for ${months} monthly payment${months===1?'':'s'}. A full monthly rate applies to the final partial period.`:'Choose valid lease dates to see the estimated rent.';};
    modal.querySelector('[name="requestedLeaseStart"]')?.addEventListener('change',updateRentEstimate);
    modal.querySelector('[name="requestedLeaseEnd"]')?.addEventListener('change',updateRentEstimate);
    updateRentEstimate();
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
    const items=history.map(item=>row(`${item.old_status || 'Created'} ? ${item.new_status}`,`${date(item.changed_at)} \u00B7 ${item.changed_by_name || 'System'}${item.vendor_name ? ' \u00B7 '+item.vendor_name : ''}${item.note ? ' \u00B7 '+item.note : ''}`)).join('');
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Occupancy history \u00B7 ${esc(stall.number)}</h2><button type="button" class="portal-button" data-action="cancel-review">Close</button></div><div class="portal-list">${items || '<div class="empty-state">No status history has been recorded.</div>'}</div></article>`;
    main.appendChild(modal);
  }

  async function showVendorHistory(id,name) {
    const data=await api(`/api/vendors/${encodeURIComponent(id)}/history`);
    const leases=(data.leases||[]).map(item=>row(`Lease ${item.id} \u00B7 ${item.stall_number}`,`${date(item.start_date)} to ${date(item.end_date)} \u00B7 ${peso(item.monthly_rate)}/month \u00B7 ${item.status}`,`<small>${esc(item.rental_terms||'')}</small>`)).join('');
    const assignments=(data.assignments||[]).map(item=>row(`${item.stall_number}: ${item.old_status||'Created'} ? ${item.new_status}`,`${date(item.changed_at)} \u00B7 ${item.changed_by_name||'System'}${item.note?' \u00B7 '+item.note:''}`)).join('');
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Vendor history \u00B7 ${esc(name)}</h2><button type="button" class="portal-button" data-action="cancel-review">Close</button></div><h3>Lease records</h3><div class="portal-list">${leases||'<div class="empty-state">No lease records.</div>'}</div><h3>Stall assignments</h3><div class="portal-list">${assignments||'<div class="empty-state">No assignment history.</div>'}</div></article>`;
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
      const reviewer=a.reviewerName?` \u00B7 ${a.status==='Approved'?'Approved':'Last reviewed'} by ${a.reviewerName}`:'';
      return row(`${a.businessName} \u00B7 ${a.shopType}`, `${a.id} \u00B7 ${a.vendorName || 'You'} \u00B7 Preferred stall: ${a.preferredStall || 'No preference'} \u00B7 Requested lease ${date(a.requestedLeaseStart)} to ${date(a.requestedLeaseEnd)} \u00B7 ${date(a.submittedAt)}${reviewer}`, `${statusPill(a.status)}${actions}`);
    }).join('');
    html += `<section class="portal-section"><div class="portal-section-title"><h2>${isVendor?'Application history':state.showArchivedApplications?'Archived applications':'Applications to review'}</h2>${!isVendor?`<button class="portal-button" data-action="toggle-archived-applications">${state.showArchivedApplications?'Current applications':'Archived applications'}</button>`:''}</div><div class="portal-list">${rows || '<div class="empty-state">No applications found.</div>'}</div></section>`;
    main.innerHTML = html;
  }

  async function showReview(id) {
    let application = state.applications.find(a=>a.id===id); if (!application) { const all=await api('/api/applications?archived=1'); application=all.find(a=>a.id===id); } if (!application) return;
    const canReview=state.user.role!=='vendor'&&['Pending','In Review','Returned'].includes(application.status);
    let termsData=null;
    if(canReview) [state.stalls,termsData] = await Promise.all([api('/api/stalls'),api('/api/rental-terms')]);
    const available = state.stalls.filter(s=>s.status==='Available' || (s.status==='For Application' && s.id===application.preferredStallId));
    const defaultLeaseStart=application.requestedLeaseStart||new Date().toISOString().slice(0,10);
    const defaultLeaseEnd=application.requestedLeaseEnd||'';
    const detail = `<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Vendor application</p><h2>${esc(application.businessName)}</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Application ID</strong><span>${esc(application.id)}</span></p><p><strong>Applicant</strong><span>${esc(application.vendorName)}</span></p><p><strong>Business type</strong><span>${esc(application.shopType)}</span></p><p><strong>Preferred stall</strong><span>${esc(application.preferredStall||'No preference')}</span></p><p><strong>Requested lease</strong><span>${date(application.requestedLeaseStart)} to ${date(application.requestedLeaseEnd)}</span></p><p><strong>Submitted</strong><span>${date(application.submittedAt)}</span></p><p><strong>Contact</strong><span>${esc(application.contact||'—')}</span></p><p><strong>Email</strong><span>${esc(application.email||'—')}</span></p><p class="full"><strong>Address</strong><span>${esc(application.address||'—')}</span></p><p class="full"><strong>Vendor details / requirements</strong><span>${esc(application.requirements||'None supplied')}</span></p><p><strong>Status</strong><span>${esc(application.status)}</span></p><p><strong>${application.status==='Approved'?'Approved by':'Last reviewed by'}</strong><span>${esc(application.reviewerName||'Not recorded')}</span></p><p class="full"><strong>Review note</strong><span>${esc(application.reviewNote||'No review note.')}</span></p></div>${application.hasValidId?`<section class="application-id-preview"><h3>Government ID photo</h3><img src="/api/applications/${encodeURIComponent(application.id)}/valid-id" alt="Government ID submitted with this application"/><a class="portal-button" href="/api/applications/${encodeURIComponent(application.id)}/valid-id" target="_blank" rel="noopener">Open full-size photo</a></section>`:''}${application.hasDocument?`<p><a class="portal-button" href="/api/applications/${encodeURIComponent(application.id)}/document">Open supporting document</a></p>`:''}${canReview?`<form id="reviewForm" class="portal-form"><input type="hidden" name="applicationId" value="${esc(id)}"/><label>Decision<select name="status" required><option value="In Review">In review</option><option value="Returned">Return for completion</option><option value="Rejected">Reject</option><option value="Approved">Approve and create lease</option></select></label><label>Assign available stall<select name="stallId"><option value="">Select a stall for approval</option>${available.map(s=>`<option value="${esc(s.id)}" ${s.id===application.preferredStallId?'selected':''}>${esc(s.number)} \u00B7 ${esc(s.section)} \u00B7 ${peso(s.rate)}/month</option>`).join('')}</select></label><label>Lease start<input name="startDate" type="date" value="${esc(defaultLeaseStart)}" /></label><label>Lease end<input name="endDate" type="date" value="${esc(defaultLeaseEnd)}" /></label><label>Monthly rental rate<input name="monthlyRate" type="number" readonly /></label>${vendorTermsMarkup(termsData?.terms||"")}<label class="full">Note to applicant<textarea name="reviewNote"></textarea></label><p class="muted full">The stall rate is fixed from inventory and cannot be changed during approval.</p><button class="btn-primary" type="submit">Save review</button></form>`:''}</article>`;
    const modal = document.createElement('div'); modal.className='portal-review-overlay'; modal.innerHTML=detail; main.appendChild(modal);
    const stallSelect = $('select[name="stallId"]',modal); const rateInput = $('input[name="monthlyRate"]',modal);
    if(stallSelect&&rateInput)stallSelect.addEventListener('change',()=>{const stall=state.stalls.find(s=>s.id===stallSelect.value); if(stall) rateInput.value=stall.rate;});
    const decisionSelect=$('select[name="status"]',modal); const startInput=$('input[name="startDate"]',modal); const endInput=$('input[name="endDate"]',modal);
    const updateApprovalFields=()=>{if(!decisionSelect||!stallSelect||!startInput||!endInput)return;const approving=decisionSelect.value==='Approved';stallSelect.required=approving;startInput.required=approving;endInput.required=approving;};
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
    const isAdmin=state.user.role==='supervisor';
    const accountActions=account?`<div class="portal-actions account-detail-actions">${account.has_documents?`<a class="portal-button" href="/api/users/${encodeURIComponent(account.id)}/documents/valid-id" target="_blank" rel="noopener">View valid ID</a><a class="portal-button" href="/api/users/${encodeURIComponent(account.id)}/documents/papers" target="_blank" rel="noopener">View papers</a>`:''}${state.user.role==='staff'||isAdmin?`<button class="portal-button" data-action="reset-user-password" data-id="${esc(account.id)}" data-name="${esc(account.name)}">Set temporary password</button>`:''}${isAdmin?`<button class="portal-button danger" data-action="user-archive" data-id="${esc(account.id)}" data-archived="${account.is_archived?'0':'1'}">${account.is_archived?'Restore from archive':'Archive account'}</button>`:''}</div>`:'';
    const leases=(history.leases||[]).map(l=>`<article class="portal-row"><div class="portal-row-main"><strong>Stall ${esc(l.stall_number)} \u00B7 ${esc(l.status)}</strong><small>${date(l.start_date)} to ${date(l.end_date)} \u00B7 ${peso(l.monthly_rate)}/month</small><p>${esc(l.rental_terms||'No extra terms recorded.')}</p></div></article>`).join('');
    const assignments=(history.assignments||[]).map(a=>`<article class="portal-row"><div class="portal-row-main"><strong>${esc(a.stall_number)} \u00B7 ${esc(a.old_status||'Created')} ? ${esc(a.new_status)}</strong><small>${date(a.changed_at)} \u00B7 ${esc(a.changed_by_name||'System')}</small><p>${esc(a.note||'')}</p></div></article>`).join('');
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Vendor account</p><h2>${esc(vendor.name)}</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Account ID</strong><span>${esc(account?.id||vendor.userId||'—')}</span></p><p><strong>Vendor ID</strong><span>${esc(vendor.id)}</span></p><p><strong>Role</strong><span>Vendor / Applicant</span></p><p><strong>Username</strong><span>${esc(account?.username||'—')}</span></p><p><strong>Account status</strong>${isAdmin&&account?`<span>${accountStatusSelect(account.id,account.status||'Active')}</span>`:`<span>${esc(account?.status||vendor.status)}</span>`}</p><p><strong>Vendor status</strong><span>${esc(vendor.status)}</span></p><p><strong>ID verification</strong><span>${esc(vendor.idStatus||'Not submitted')}</span></p><p><strong>Business type</strong><span>${esc(vendor.shopType||'—')}</span></p><p><strong>Contact</strong><span>${esc(vendor.contact||'—')}</span></p><p><strong>Email</strong><span>${esc(vendor.email||'—')}</span></p><p><strong>Account created</strong><span>${date(account?.created_at||'')}</span></p><p><strong>Assigned stall</strong><span>${esc(vendor.stallNumber||'Unassigned')}</span></p><p><strong>Lease start</strong><span>${date(vendor.leaseStart||'')}</span></p><p><strong>Lease end</strong><span>${date(vendor.leaseEnd||'')}</span></p><p class="full"><strong>Address</strong><span>${esc(vendor.address||'—')}</span></p></div>${accountActions}<section class="portal-section"><h3>Lease history</h3><div class="portal-list">${leases||'<div class="empty-state">No lease history.</div>'}</div></section><section class="portal-section"><h3>Stall history</h3><div class="portal-list">${assignments||'<div class="empty-state">No stall changes.</div>'}</div></section></article>`;
    main.appendChild(modal);
  }

  async function showAccountDetails(id) {
    const account=state.users.find(item=>item.id===id); if(!account)return;
    if(account.role==='vendor'){
      const vendor=state.vendors.find(item=>item.userId===id);
      if(vendor){await showVendorView(vendor.id);return;}
    }
    const roleName=account.roleLabel||label[account.role]||account.role;
    const isAdmin=state.user.role==='supervisor';
    const statusControl=isAdmin?accountStatusSelect(account.id,account.status||'Active'):statusPill(account.status||'Active');
    const archiveAction=isAdmin?`<button class="portal-button ${account.is_archived?'':'danger'}" data-action="user-archive" data-id="${esc(id)}" data-archived="${account.is_archived?'0':'1'}">${account.is_archived?'Restore from archive':'Archive account'}</button>`:'';
    const documents=account.has_documents?`<section class="portal-section"><h3>Account documents</h3><div class="portal-actions account-detail-actions"><a class="portal-button" href="/api/users/${encodeURIComponent(id)}/documents/valid-id" target="_blank" rel="noopener">View valid ID</a><a class="portal-button" href="/api/users/${encodeURIComponent(id)}/documents/papers" target="_blank" rel="noopener">View appointment / employment papers</a></div></section>`:'';
    const accountActions=`<div class="portal-actions account-detail-actions">${state.user.role==='staff'||isAdmin?`<button class="portal-button" data-action="reset-user-password" data-id="${esc(id)}" data-name="${esc(account.name)}">Set temporary password</button>`:''}${archiveAction}</div>`;
    const collector=account.role==='collector'?`<p><strong>Collector ID</strong><span>${esc(account.collector_id||'Not assigned')}</span></p><p><strong>Position</strong><span>${esc(account.collector_position||'Market Collector')}</span></p>`:'';
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Account details</p><h2>${esc(account.name)}</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Account ID</strong><span>${esc(account.id)}</span></p><p><strong>Role</strong><span>${esc(roleName)}</span></p><p><strong>Username</strong><span>${esc(account.username)}</span></p><p><strong>Status</strong><span>${statusControl}</span></p><p><strong>Contact</strong><span>${esc(account.contact||'—')}</span></p><p><strong>Email</strong><span>${esc(account.email||'—')}</span></p><p><strong>Account created</strong><span>${date(account.created_at||'')}</span></p>${collector}<p class="full"><strong>Address</strong><span>${esc(account.address||'—')}</span></p></div>${documents}${accountActions}</article>`;
    main.appendChild(modal);
  }

  async function renderVendors() {
    const [vendors,accounts]=await Promise.all([api('/api/vendors'),api('/api/users')]);
    state.vendors=vendors; state.users=accounts;
    const vendorRows=vendors.map(v=>`<tr><td>${esc(v.name)}</td><td>${esc(v.shopType||'—')}</td><td>${esc(v.contact||'—')}</td><td>${esc(v.stallNumber||'Unassigned')}</td><td>${statusPill(v.status)}</td><td><button class="portal-button" data-action="view-vendor" data-id="${esc(v.id)}">View</button></td></tr>`).join('');
    const collectors=accounts.filter(u=>u.role==='collector');
      const collectorRows=collectors.map(u=>`<tr><td>${esc(u.name)}</td><td>${esc(u.username)}</td><td>${esc(u.contact||'—')}</td><td>${statusPill(u.status)}</td><td><button class="portal-button" data-action="view-account" data-id="${esc(u.id)}">View</button></td></tr>`).join('');
    const isLeasing=state.user.role==='staff';
    const createDialog=isLeasing?`<div class="portal-review-overlay" id="createCollectorDialog" hidden><article class="portal-card"><div class="portal-section-title"><h2>Create collector account</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><form id="userForm" class="portal-form" enctype="multipart/form-data"><input type="hidden" name="role" value="collector"/><label>Full name<input name="name" required /></label><label>Username<input name="username" minlength="3" maxlength="40" required autocomplete="username" /></label><label>Temporary password<div class="password-field"><input id="collectorPassword" name="password" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="collectorPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Confirm password<div class="password-field"><input id="collectorConfirmPassword" name="confirmPassword" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="collectorConfirmPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Contact<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" required /></label><label>Email<input name="email" type="email" required /></label><label class="full">Address<input name="address" required /></label><label>Valid ID photo<input name="validId" type="file" accept="image/*" required /></label><label>Employment papers (PDF)<input name="papers" type="file" accept=".pdf,application/pdf" required /></label><button class="btn-primary">Create collector</button></form></article></div>`:'';
    main.innerHTML=heading(isLeasing?'People and accounts':'People and collectors',isLeasing?'View vendor and collector accounts or create a collector account. Open a person to review their details and history.':'View vendors and collector accounts together. Open a person to review the account and history.')+(isLeasing?'<div class="portal-actions"><button class="portal-button primary" data-action="create-collector">Create collector account</button></div>':'')+`<section class="portal-section"><div class="portal-section-title"><h2>Vendors</h2></div>${table(['Vendor','Business type','Contact','Stall','Status','Manage'],vendorRows,'No vendors registered.')}</section><section class="portal-section"><div class="portal-section-title"><h2>Collectors</h2></div>${table(['Name','Username','Contact','Status','Documents / Action'],collectorRows,'No collector accounts.')}</section>${createDialog}`;
  }

  function vendorTraceSection(title, headers, rows, empty) {
    return `<section class="portal-section"><div class="portal-section-title"><h2>${esc(title)}</h2><span class="muted">${rows.length} record${rows.length===1?'':'s'}</span></div>${table(headers,rows,empty)}</section>`;
  }

  async function renderVendorSearch(query=state.vendorSearchQuery) {
    state.vendorSearchQuery=String(query||'').trim();
    const vendors=state.vendorSearchQuery.length>=2
      ? await api(`/api/vendor-search?q=${encodeURIComponent(state.vendorSearchQuery)}`)
      : state.vendorSearchQuery ? [] : await api('/api/vendor-search');
    const results=vendors.map(v=>`<button class="portal-row" type="button" data-action="vendor-search-detail" data-id="${esc(v.id)}" aria-label="View account history for ${esc(v.name)}"><span class="portal-row-main"><strong>${esc(v.name)}</strong><small>${esc(v.username)} \u00B7 Vendor ID ${esc(v.id)} \u00B7 ${esc(v.shopType||'No business type')}</small><small>${esc(v.stallNumber||'Unassigned')}${v.section?' \u00B7 '+esc(v.section):''} \u00B7 ${esc(v.contact||'No contact')} \u00B7 ${esc(v.email||'No email')}</small></span><span class="portal-row-meta">Account ${esc(v.accountArchived?'Archived':v.accountStatus)} \u00B7 Vendor ${esc(v.vendorStatus)}</span></button>`).join('');
    const resultMessage=state.vendorSearchQuery.length===1
      ? '<div class="empty-state">Enter at least 2 characters to search.</div>'
      : results||`<div class="empty-state">${state.vendorSearchQuery?'No matching vendor accounts found.':'No vendor accounts found.'}</div>`;
    const listTitle=state.vendorSearchQuery.length>=2?'Search results':'Vendors';
    const countLabel=state.vendorSearchQuery.length>=2?'matching vendor account':'vendor account';
    main.innerHTML=heading('Vendor search','Search for a vendor or select a name below to view their applications, leases, bills, payments, and account history.')+`<form id="vendorSearchForm" class="portal-form"><label>Search vendor accounts<input name="query" type="search" minlength="2" maxlength="100" value="${esc(state.vendorSearchQuery)}" placeholder="Name, username, contact, vendor ID, or stall" required /></label><button class="btn-primary" type="submit">Search</button></form><section class="portal-section"><div class="portal-section-title"><h2>${listTitle}</h2><span class="muted">${vendors.length} ${countLabel}${vendors.length===1?'':'s'}</span></div><div class="portal-list">${resultMessage}</div></section>`;
  }

  async function showVendorTrace(id) {
    const data=await api(`/api/vendor-search/${encodeURIComponent(id)}`);
    const v=data.profile;
    const archived=v.accountArchived?' · Archived':'';
    const profile=`<div class="portal-detail-grid"><p><strong>Vendor ID</strong><span>${esc(v.id)}</span></p><p><strong>Account ID / username</strong><span>${esc(v.userId)} · ${esc(v.username)}</span></p><p><strong>Account status</strong><span>${esc(v.accountStatus)}${archived}</span></p><p><strong>Vendor status</strong><span>${esc(v.vendorStatus)} · ID ${esc(v.idStatus||'Not submitted')}</span></p><p><strong>Business type</strong><span>${esc(v.shopType||'—')}</span></p><p><strong>Current stall</strong><span>${esc(v.stallNumber||'Unassigned')}${v.section?' · '+esc(v.section):''}</span></p><p><strong>Contact</strong><span>${esc(v.contact||'—')}</span></p><p><strong>Email</strong><span>${esc(v.email||'—')}</span></p><p><strong>Account created</strong><span>${date(v.accountCreatedAt)}</span></p><p><strong>Vendor profile created</strong><span>${date(v.vendorCreatedAt)}</span></p><p class="full"><strong>Address</strong><span>${esc(v.address||'—')}</span></p></div>`;
    const applications=data.applications.map(a=>`<tr><td>${date(a.submittedAt)}<br><small>${esc(a.id)}</small></td><td>${esc(a.businessName)}<br><small>${esc(a.shopType)}</small></td><td>${esc(a.preferredStall||'No preference')}</td><td>${date(a.requestedLeaseStart)} to ${date(a.requestedLeaseEnd)}</td><td>${statusPill(a.status)}${a.isArchived?' · Archived':''}</td><td>${esc(a.reviewNote||'—')}</td></tr>`).join('');
    const leases=data.leases.map(l=>`<tr><td>${esc(l.stall_number)} · ${esc(l.section)}</td><td>${date(l.start_date)} to ${date(l.end_date)}</td><td>${peso(l.monthly_rate)}</td><td>${statusPill(l.status)}</td><td>${esc(l.end_reason||l.notes||l.rental_terms||'—')}</td></tr>`).join('');
    const renewals=data.renewals.map(r=>`<tr><td>${date(r.requested_at)}<br><small>${esc(r.id)}</small></td><td>${esc(r.stall_number||'—')} · ${esc(r.lease_id)}</td><td>${date(r.start_date)} to ${date(r.end_date)}</td><td>${peso(r.monthly_rate)}</td><td>${statusPill(r.status)}</td><td>${esc(r.note||r.reviewer_name||'—')}</td></tr>`).join('');
    const bills=data.bills.map(b=>`<tr><td>${esc(b.type)} · ${esc(b.period)}</td><td>${esc(b.stall_number||'—')}</td><td>${date(b.due_date)}</td><td>${peso(b.amount)}</td><td>${peso(b.paid)}</td><td>${peso(b.balance)} · ${statusPill(b.status)}</td><td>${esc(b.receipt_no||'—')}</td></tr>`).join('');
    const payments=data.payments.map(p=>`<tr><td>${date(p.date)}${p.time?' · '+esc(p.time):''}<br><small>${esc(p.id)}</small></td><td>${esc(p.bill_type)} · ${esc(p.period||'—')}</td><td>${esc(p.stall_number||'—')}</td><td>${peso(p.amount)}</td><td>${esc(p.method)} · ${statusPill(p.status)}</td><td>${esc(p.collector_name||'Maya Checkout')}</td><td>${esc(p.receipt_no||p.ref||'—')}${p.receipt_voided?' · Voided':''}</td></tr>`).join('');
    const credits=data.advanceCredits.map(c=>`<tr><td>${date(c.created_at)}</td><td>${esc(c.stall_number||'—')} · ${esc(c.lease_id)}</td><td>${esc(c.through_period)}</td><td>${peso(c.amount)}</td><td>${peso(c.used)}</td><td>${peso(c.remaining)}</td></tr>`).join('');
    const assignments=data.assignments.map(a=>`<tr><td>${date(a.changed_at)}</td><td>${esc(a.stall_number)}</td><td>${esc(a.old_status||'Created')} → ${esc(a.new_status)}</td><td>${esc(a.changed_by_name||'System')}</td><td>${esc(a.note||'—')}</td></tr>`).join('');
    const reports=data.reports.map(r=>`<tr><td>${date(r.submitted_at)}<br><small>${esc(r.id)}</small></td><td>${esc(r.title)} · ${esc(r.category)}</td><td>${esc(r.stall_number||'—')}</td><td>${statusPill(r.status)}</td><td>${esc(r.description||r.staff_note||'—')}</td></tr>`).join('');
    const ids=data.idSubmissions.map(d=>`<tr><td>${date(d.submitted_at)}<br><small>${esc(d.id)}</small></td><td>${statusPill(d.status)}</td><td>${esc(d.reviewer_name||'—')}</td><td>${date(d.reviewed_at)}</td><td>${esc(d.remarks||'—')}</td><td>${d.has_front?'Front':'—'} / ${d.has_back?'Back':'—'}</td></tr>`).join('');
    const violations=data.violations.map(item=>`<tr><td>${date(item.date)}<br><small>${esc(item.id)}</small></td><td>${esc(item.violation_type)}</td><td>${esc(item.stall_number||'—')}</td><td>${statusPill(item.status)}</td><td>${peso(item.fine)}</td><td>${esc(item.description||item.resolve_note||'—')}</td></tr>`).join('');
    const notices=data.notices.map(n=>`<tr><td>${date(n.created_at)}<br><small>${esc(n.id)}</small></td><td>${esc(n.report_title||n.report_id)}</td><td>${esc(n.stall_number||'—')}</td><td>${esc(n.issued_by_name||'—')}</td><td>${esc(n.description)}</td></tr>`).join('');
    const notifications=data.notifications.map(n=>`<tr><td>${date(n.created_at)}</td><td>${esc(n.type)}</td><td>${esc(n.message)}</td><td>${Number(n.is_read)?'Read':'Unread'}${Number(n.is_archived)?' · Archived':''}</td></tr>`).join('');
    const activity=data.activity.map(item=>`<tr><td>${date(item.timestamp)}</td><td>${esc(item.action)}</td><td>${esc(item.entity||'—')} · ${esc(item.entity_id||'—')}</td><td>${esc(item.detail||'—')}</td></tr>`).join('');
    main.innerHTML=heading(v.name,'Vendor account trace · application, lease, billing, payment, and account activity')+`<div class="portal-actions"><button class="portal-button" data-action="vendor-search-back">Back to search results</button></div>${profile}${vendorTraceSection('Applications',['Submitted / ID','Business','Preferred stall','Requested lease','Status','Review note'],applications,'No application records.')}${vendorTraceSection('Leases',['Stall','Lease dates','Monthly rate','Status','Terms / notes'],leases,'No lease records.')}${vendorTraceSection('Renewal requests',['Requested / ID','Stall / lease','Requested dates','Rate','Status','Review note'],renewals,'No renewal requests.')}${vendorTraceSection('Bills',['Bill / period','Stall','Due date','Amount','Paid','Balance / status','Receipt'],bills,'No bills.')}${vendorTraceSection('Payments and transactions',['Date / ID','Type / period','Stall','Amount','Method / status','Collector','Receipt / reference'],payments,'No payment transactions.')}${vendorTraceSection('Advance rent credits',['Created','Stall / lease','Through period','Amount','Used','Remaining'],credits,'No advance credits.')}${vendorTraceSection('Stall assignment history',['Changed','Stall','Status change','Changed by','Note'],assignments,'No stall assignment history.')}${vendorTraceSection('Vendor reports',['Submitted / ID','Report','Stall','Status','Details'],reports,'No vendor reports.')}${vendorTraceSection('ID verification history',['Submitted / ID','Status','Reviewed by','Reviewed','Remarks','Documents'],ids,'No ID submissions.')}${vendorTraceSection('Violations',['Date / ID','Type','Stall','Status','Fine','Details'],violations,'No violations.')}${vendorTraceSection('Notifications',['Date','Type','Message','Read status'],notifications,'No notifications.')}${vendorTraceSection('Recorded account activity (latest 100)',['Date','Action','Record','Details'],activity,'No audit activity recorded.')}`;
    main.insertAdjacentHTML('beforeend',vendorTraceSection('Issued notices',['Date / ID','Report','Stall','Issued by','Notice'],notices,'No formal notices.'));
  }

  async function renderVendorReports() {
    const reporter=['vendor','collector','staff'].includes(state.user.role);
    const reports=await api('/api/vendor-reports');
    const targets=reporter?await api('/api/vendor-report-targets'):null;
    const rows=reports.map(r=>{
      const targetName=r.target_name||r.target_vendor_name||r.target_role||'Stall';
      return `<article class="portal-row"><div class="portal-row-main"><strong>${esc(r.title)}</strong><small>${esc(r.reporter_name||'Reporter')} \u00B7 ${esc(targetName)} \u00B7 ${esc(r.category)} \u00B7 ${date(r.submitted_at)}</small></div><div class="portal-row-actions">${statusPill(r.status)}<button class="portal-button" data-action="view-report" data-id="${esc(r.id)}">View</button></div></article>`;
    }).join('');
    let form='';
    if(reporter){
      const personOptions=targets.people.map(p=>`<option value="${esc(p.id)}" data-role="${esc(p.role)}">${esc(p.name)} \u00B7 ${p.role==='collector'?'Collector':'Leasing Officer'}</option>`).join('');
      const vendorOptions=targets.vendors.map(v=>`<option value="${esc(v.id)}" data-user="${esc(v.user_id)}">${esc(v.name)}${v.stall_number?' \u00B7 Stall '+esc(v.stall_number):''}</option>`).join('');
      const stallOptions=targets.stalls.map(s=>`<option value="${esc(s.id)}" data-vendor="${esc(s.vendor_id||'')}">${esc(s.number)} \u00B7 ${esc(s.section)}</option>`).join('');
      const stallLabelText='Stall';
      form=`<section class="portal-section"><div class="portal-section-title"><h2>Report an issue</h2></div><form id="vendorReportForm" class="portal-form" enctype="multipart/form-data"><label>Issue concerns<select name="targetRole" required><option value="Stall">Stall or market area</option><option value="Collector">Collector</option><option value="Leasing Officer">Leasing officer</option><option value="Vendor">Vendor</option><option value="Other">Other</option></select></label><label>Issue type<select name="category"><option>Cleanliness</option><option>Repair</option><option>Safety</option><option>Conduct</option><option>Other</option></select></label><label class="report-target-person" hidden>Person<select name="targetUserId"><option value="">Choose a person</option>${personOptions}</select></label><label class="report-target-vendor" hidden>Vendor<select name="targetVendorId"><option value="">Choose a vendor</option>${vendorOptions}</select></label><label class="report-target-stall" hidden>${stallLabelText}<select name="stallId"><option value="">Choose a stall</option>${stallOptions}</select></label><label class="full">Details<textarea name="description" minlength="10" required placeholder="Describe what happened or what needs attention."></textarea></label><label class="full">Photo (optional)<input name="photo" type="file" accept="image/png,image/jpeg,image/webp" /></label><label class="full report-anonymous"><input name="anonymous" type="checkbox" value="1" /> Submit anonymously</label><button class="btn-primary">Submit report</button></form></section>`;
    }
    main.innerHTML=heading(reporter?'Report an issue':'Vendor wall',reporter?'Report a stall, market, or conduct concern. Details are required; a photo is optional.':'Review full reports, update their status, and issue a notice when warranted.')+form+`<section class="portal-section"><div class="portal-section-title"><h2>${reporter?'My reports':'Reported issues'}</h2></div><div class="portal-list">${rows||'<div class="empty-state">No reports have been submitted.</div>'}</div></section>`;
    if(reporter){
      const formEl=$('#vendorReportForm'), role=formEl.elements.targetRole, person=formEl.elements.targetUserId, targetVendor=formEl.elements.targetVendorId, stall=formEl.elements.stallId;
      const personLabel=$('.report-target-person',formEl), vendorLabel=$('.report-target-vendor',formEl), stallLabel=$('.report-target-stall',formEl);
      const category=formEl.elements.category;
      const updateTargets=()=>{
        const val=role.value;
        const isNamed=['Collector','Leasing Officer'].includes(val);
        const isVendor=val==='Vendor';
        const isStall=val==='Stall';
        const ownStallOnly=isStall&&state.user.role==='vendor';
        personLabel.hidden=!isNamed;
        vendorLabel.hidden=!isVendor;
        stallLabel.hidden=!(isStall||isVendor);
        person.required=isNamed;
        targetVendor.required=isVendor;
        stall.required=isStall;
        [...person.options].forEach(o=>{
          if(!o.value)return;
          o.hidden=o.dataset.role!==({Collector:'collector','Leasing Officer':'staff'}[val])||o.value===state.user.id;
        });
        [...vendorLabel.querySelectorAll('option')].forEach(o=>{
          if(!o.value)return;
          o.hidden=o.dataset.user===state.user.id;
        });
        let visibleStallCount=0;
        [...stall.options].forEach(o=>{
          if(!o.value)return;
          const matchesVendor=!isVendor||!targetVendor.value||o.dataset.vendor===targetVendor.value;
          const matchesOwnStall=!ownStallOnly||!targets.ownStallId||o.value===targets.ownStallId;
          o.hidden=!(matchesVendor&&matchesOwnStall);
          o.disabled=o.hidden;
          if(!o.hidden)visibleStallCount++;
        });
        stall.disabled=isStall&&!visibleStallCount;
        const placeholder=stall.options[0];
        placeholder.textContent=stall.disabled?'No active or available stall':'Choose a stall';
        if(isVendor&&!targetVendor.value)stall.disabled=true;
        if(isVendor&&stall.value&&stall.selectedOptions[0]?.hidden)stall.value='';
        if(ownStallOnly&&targets.ownStallId)stall.value=targets.ownStallId;
        const cats=val==='Stall'?['Cleanliness','Repair','Safety','Other']:['Collector','Leasing Officer'].includes(val)?['Conduct','Other']:val==='Vendor'?['Cleanliness','Repair','Safety','Conduct','Other']:['Other'];
        const old=category.value;
        category.innerHTML=cats.map(c=>`<option>${c}</option>`).join('');
        if(cats.includes(old))category.value=old;
      };
      role.addEventListener('change',updateTargets);targetVendor.addEventListener('change',updateTargets);updateTargets();
    }
  }

  async function showReportDetails(id) {
    const report=(await api('/api/vendor-reports')).find(item=>item.id===id);if(!report)return;
    const admin=state.user.role==='supervisor';
    const target=await api('/api/vendor-report-targets');
    const noticeOptions=[...target.vendors.filter(v=>v.has_active_lease).map(v=>`<option value="vendor:${esc(v.id)}">Vendor \u00B7 ${esc(v.name)}${v.stall_number?' \u00B7 Stall '+esc(v.stall_number):''}</option>`),...target.people.map(p=>`<option value="staff:${esc(p.id)}">${p.role==='staff'?'Leasing officer':'Collector'} \u00B7 ${esc(p.name)}</option>`)].join('');
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Issue report</p><h2>${esc(report.title)}</h2></div><button class="portal-button" data-action="cancel-review">Close</button></div><div class="portal-detail-grid"><p><strong>Reported by</strong><span>${esc(report.reporter_name||'Anonymous')}${report.is_anonymous?' (anonymous)':''}</span></p><p><strong>Concern</strong><span>${esc(report.target_role)} \u00B7 ${esc(report.target_name||report.target_vendor_name||'')}</span></p><p><strong>Category</strong><span>${esc(report.category)}</span></p><p><strong>Submitted</strong><span>${date(report.submitted_at)}</span></p><p><strong>Stall</strong><span>${esc(report.stall_number||'Not specified')}</span></p><p><strong>Status</strong><span>${esc(report.status)}</span></p><p class="full"><strong>Details</strong><span>${esc(report.description)}</span></p><p class="full"><strong>Staff note</strong><span>${esc(report.staff_note||'None')}</span></p></div>${report.photo?`<p><a class="portal-button" href="/api/vendor-reports/${encodeURIComponent(report.id)}/photo" target="_blank" rel="noopener">View report photo</a></p>`:''}${!admin&&!['vendor','collector'].includes(state.user.role)?`<form class="portal-form" id="reportStatusForm" data-id="${esc(report.id)}"><label>Status<select name="status"><option ${report.status==='Open'?'selected':''}>Open</option><option ${report.status==='In Progress'?'selected':''}>In Progress</option><option ${report.status==='Resolved'?'selected':''}>Resolved</option></select></label><label class="full">Staff note<textarea name="staffNote">${esc(report.staff_note||'')}</textarea></label><button class="btn-primary">Update report</button></form>`:''}${admin?`<form class="portal-form" id="reportStatusForm" data-id="${esc(report.id)}"><label>Status<select name="status"><option ${report.status==='Open'?'selected':''}>Open</option><option ${report.status==='In Progress'?'selected':''}>In Progress</option><option ${report.status==='Resolved'?'selected':''}>Resolved</option></select></label><label class="full">Staff note<textarea name="staffNote">${esc(report.staff_note||'')}</textarea></label><button class="btn-primary">Update report</button></form><details class="portal-section"><summary>Issue a formal notice</summary><form id="reportNoticeForm" class="portal-form" data-id="${esc(report.id)}"><label class="full">Notice recipient<select name="recipient" required><option value="">Choose a vendor, leasing officer, or collector</option>${noticeOptions}</select></label><label class="full">Notice details<textarea name="description" minlength="10" required></textarea></label><button class="btn-primary">Issue notice</button></form></details>`:''}</article>`;
    main.appendChild(modal);
  }

  async function renderLeases() {
    state.leases = await api('/api/leases');
    const isVendor = state.user.role === 'vendor';
    const rows = state.leases.map(l=>`<tr><td>${esc(l.id)}</td><td>${esc(l.vendor_name || 'You')}</td><td>${esc(l.stall_number)} \u00B7 ${esc(l.section)}</td><td>${date(l.start_date)}</td><td>${date(l.end_date)}${l.original_end_date?`<small>Original: ${date(l.original_end_date)}</small>`:''}</td><td>${peso(l.monthly_rate)}</td><td>${peso(l.contract_rent_total)}</td><td>${peso(l.rent_balance)}</td><td>${esc(l.approved_by_name||'Not recorded')}</td><td>${statusPill(l.status)}</td><td><button class="portal-button" data-action="view-lease" data-id="${esc(l.id)}">View agreement</button>${l.renewal_requested ? '<small>Renewal requested</small>' : ''}</td></tr>`).join('');
    main.innerHTML = heading(isVendor ? 'My lease' : 'Lease agreements', 'Open any agreement to review its full terms and recorded details.') + `<div class="portal-account-tools"><label>Find lease records<input type="search" data-lease-search placeholder="Search lease, vendor, stall, dates, or status" autocomplete="off"/></label></div>` + table(['Lease','Vendor','Stall','Starts','Ends','Monthly rent','Total rent','Rent balance','Approved by','Status','Action'], rows, 'No lease agreements yet.');
  }

  function showLeaseDetails(id) {
    const lease=state.leases.find(item=>item.id===id); if(!lease)return;
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    const isVendor=state.user.role==='vendor';
    const leaseActions=`<div class="portal-actions lease-detail-actions">${['Active','Expired'].includes(lease.status)&&isVendor&&!lease.renewal_requested?`<button class="portal-button primary" data-action="renew-lease" data-id="${esc(lease.id)}">Request renewal</button>`:''}${lease.status==='Active'&&state.user.role==='supervisor'?`<button class="portal-button danger" data-action="end-lease" data-id="${esc(lease.id)}">Force End Lease</button>`:''}${lease.renewal_requested&&!isVendor?`<button class="portal-button primary" data-action="review-renewal" data-id="${esc(lease.id)}">Review renewal</button>`:''}<button class="portal-button" type="button" data-action="cancel-review">Close</button></div>`;
    modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><div><p class="eyebrow">Lease agreement</p><h2>${esc(lease.id)}</h2></div></div><div class="portal-detail-grid"><p><strong>Vendor</strong><span>${esc(lease.vendor_name||'You')}</span></p><p><strong>Stall</strong><span>${esc(lease.stall_number)} \u00B7 ${esc(lease.section)}</span></p><p><strong>Lease start</strong><span>${date(lease.start_date)}</span></p><p><strong>Effective end date</strong><span>${date(lease.end_date)}</span></p>${lease.original_end_date?`<p><strong>Original agreement end</strong><span>${date(lease.original_end_date)}</span></p>`:''}${lease.ended_at?`<p><strong>Force stopped</strong><span>${date(lease.ended_at)}</span></p><p class="full"><strong>Force-stop reason</strong><span>${esc(lease.end_reason||'Not recorded')}</span></p>`:''}<p><strong>Monthly rent</strong><span>${peso(lease.monthly_rate)}</span></p><p><strong>Total scheduled rent</strong><span>${peso(lease.contract_rent_total)}</span></p><p><strong>Rent paid</strong><span>${peso(lease.rent_paid)}</span></p><p><strong>Rent balance</strong><span>${peso(lease.rent_balance)}</span></p><p><strong>Next rent due</strong><span>${lease.next_rent_due?date(lease.next_rent_due):'No unpaid rent bill'}</span></p><p><strong>Approved by</strong><span>${esc(lease.approved_by_name||'Not recorded')}</span></p><p><strong>Status</strong><span>${esc(lease.status)}</span></p><p><strong>Created</strong><span>${date(lease.created_at||'')}</span></p><p><strong>Renewal request</strong><span>${lease.renewal_requested?'Pending review':'None'}</span></p>${lease.renewal_requested?`<p><strong>Proposed dates</strong><span>${date(lease.renewal_start_date)} to ${date(lease.renewal_end_date)}</span></p><p><strong>Proposed rent</strong><span>${peso(lease.renewal_monthly_rate)}</span></p>`:''}<p class="full"><strong>Rental terms</strong><span>${esc(lease.rental_terms||'No additional terms recorded.')}</span></p><p class="full"><strong>Agreement notes</strong><span>${esc(lease.notes||'None')}</span></p></div>${leaseActions}</article>`;
    main.appendChild(modal);
  }

  function showForceEndLeaseConfirmation(id) {
    const lease=state.leases.find(item=>item.id===id); if(!lease||lease.status!=='Active')return;
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card" role="dialog" aria-modal="true" aria-labelledby="forceEndLeaseTitle"><div class="portal-section-title"><h2 id="forceEndLeaseTitle">Are you sure you want to force stop this lease?</h2><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></div><p>This ends Lease ${esc(lease.id)} effective ${date(localDateValue())}, releases Stall ${esc(lease.stall_number)}, removes the vendor's lease assignment, and withdraws any pending renewal or advance-rent request.</p><p class="muted">No new rent bills will be generated after the stop date. Bills for rent periods that already started remain due and visible. Confirmed payments stay in the account history. The original agreement end date and force-stop reason will be kept in the lease record.</p><form id="forceEndLeaseForm" class="portal-form" data-id="${esc(lease.id)}"><label class="full">Reason for force stop<textarea name="reason" minlength="10" maxlength="1000" required></textarea></label><div class="portal-actions full"><button class="portal-button danger" type="submit">Force stop lease</button><button class="portal-button" type="button" data-action="cancel-review">Keep lease</button></div></form></article>`;
    main.appendChild(modal);modal.querySelector('[name="reason"]')?.focus();
  }

  function showRenewalReview(id) {
    const lease=state.leases.find(item=>item.id===id); if(!lease) return;
    const oldEnd=new Date(lease.end_date+'T00:00:00');
    const today=new Date(); const base=oldEnd>today?oldEnd:today; base.setFullYear(base.getFullYear()+1);
    const endValue=lease.renewal_end_date || base.toISOString().slice(0,10);
    const suggestedStart=new Date(lease.end_date+'T00:00:00'); suggestedStart.setDate(suggestedStart.getDate()+1);
    const startValue=lease.renewal_start_date || suggestedStart.toISOString().slice(0,10);
    const modal=document.createElement('div'); modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><h2>Review renewal \u00B7 ${esc(lease.id)}</h2><p>${esc(lease.vendor_name)} \u00B7 Stall ${esc(lease.stall_number)}</p><form id="renewalReviewForm" class="portal-form"><input type="hidden" name="leaseId" value="${esc(id)}"/><label>Decision<select name="decision"><option>Approved</option><option>Rejected</option></select></label><label>New lease start date<input name="startDate" type="date" value="${startValue}" required /></label><label>New lease end date<input name="endDate" type="date" value="${endValue}" required /></label><label>Monthly rental rate<input name="monthlyRate" type="number" min="0.01" step="0.01" value="${esc(lease.renewal_monthly_rate||lease.monthly_rate)}" required /></label><label class="full">Note to vendor<textarea name="note"></textarea></label><button class="btn-primary">Save decision</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;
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
    modal.innerHTML=`<article class="portal-card"><h2>Request lease renewal</h2><p>Stall ${esc(lease.stall_number)} \u00B7 current lease ends ${date(lease.end_date)}</p><form id="renewalRequestForm" class="portal-form" data-lease-id="${esc(id)}"><label>Proposed start<input name="startDate" type="date" value="${start.toISOString().slice(0,10)}" required /></label><label>Proposed end<input name="endDate" type="date" value="${end.toISOString().slice(0,10)}" required /></label><p class="muted full">The leasing officer will review your proposed dates before the renewal takes effect.</p><button class="btn-primary">Send renewal request</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;
    main.appendChild(modal);
  }

  async function renderBilling() {
    state.bills=await api('/api/bills');
    const role=state.user.role;
    const isManager=['supervisor','staff'].includes(role);
    let html=heading(role==='vendor'?'My bills':'Rent and payments','Monthly stall bills are generated automatically from the active lease.');
    if(isManager){
      const vendors=await api('/api/vendors');
      const activeLeases=(await api('/api/leases')).filter(l=>l.status==='Active'&&l.end_date>=localDateValue());
      state.activeLeasesForBilling=activeLeases;
      html+=`<section class="portal-section"><div class="portal-section-title"><h2>Create damage charge</h2></div><p class="muted">Rent is scheduled automatically. Use this form only for documented damage or another approved non-rent charge.</p><form id="billForm" class="portal-form"><label>Vendor<select id="billVendor" name="vendorId" required><option value="">Select vendor</option>${vendors.filter(v=>v.status==='Active').map(v=>`<option value="${esc(v.id)}">${esc(v.name)}</option>`).join('')}</select></label><label>Leased stall<select id="billStall" name="stallId" required><option value="">Select vendor first</option></select></label><label>Charge type<select name="type"><option>Damage - Stall structure</option><option>Damage - Electrical</option><option>Damage - Plumbing</option><option>Damage - Equipment</option><option>Other</option></select></label><label>Record month<input name="period" type="month" required /></label><label>Date issued<input name="dueDate" type="date" value="${new Date().toISOString().slice(0,10)}" required /></label><label>Amount<input name="amount" type="number" min="0.01" step="0.01" required /></label><label class="full">Details<textarea name="note" minlength="10" maxlength="1000" required></textarea></label><button class="btn-primary" type="submit">Issue charge</button></form></section>`;
    }
    if(role==='vendor'){
      state.payments=await api('/api/payments');
      let mayaUpdated=false;
      for(const payment of state.payments.filter(item=>item.status==='Pending'&&item.method==='Maya Checkout'&&item.checkout_id)){try{const result=await api(`/api/advance-payment-requests/${encodeURIComponent(payment.id)}/verify`,{method:'POST'});if(result.payment_status==='paid')mayaUpdated=true;}catch(error){console.info('Maya advance status will be checked again later:',error.message);}}
      for(const bill of state.bills.filter(item=>item.payment_status==='pending'&&item.checkout_id)){
        try{const result=await api(`/api/bills/${encodeURIComponent(bill.reference_no)}/verify`,{method:'POST'});if(result.payment_status==='paid')mayaUpdated=true;}
        catch(error){console.info('Maya payment status will be checked again later:',error.message);}
      }
      if(mayaUpdated){state.bills=await api('/api/bills');state.payments=await api('/api/payments');}
      const currentPeriod=localMonthValue();
      const futureLeases=(await api('/api/leases')).filter(l=>{
        if(l.status!=='Active'||l.end_date<localDateValue()) return false;
        const count=rentInstallmentCount(l.start_date,l.end_date);
        if(count<=1) return false;
        const [sy,sm]=l.start_date.slice(0,7).split('-').map(Number);
        const lastIdx=(sy*12+(sm-1))+(count-1);
        const lastPeriod=`${Math.floor(lastIdx/12)}-${String((lastIdx%12)+1).padStart(2,'0')}`;
        return lastPeriod>currentPeriod;
      });
      const pendingAdvanceLeaseIds=new Set(state.payments.filter(p=>p.type==='Advance Rent'&&p.status==='Pending').map(p=>p.lease_id));
      state.vendorPendingAdvance=futureLeases.filter(l=>pendingAdvanceLeaseIds.has(l.id));
      state.vendorCurrentLeases=futureLeases.filter(l=>!pendingAdvanceLeaseIds.has(l.id));
      let advanceCredits={balance:0};
      try{advanceCredits=await api('/api/advance-payment-credits');}catch(error){console.warn('Advance payment credit summary unavailable:',error.message);}
      if(Number(advanceCredits.balance)>0)html+=`<section class="portal-section"><div class="portal-section-title"><h2>Advance rent credit</h2><strong>${peso(advanceCredits.balance)} available</strong></div><p class="muted">Confirmed advance payments are automatically applied to eligible rent bills as they are issued.</p></section>`;
      if(state.vendorPendingAdvance.length)html+='<div class="empty-state">An advance payment request is awaiting Collector confirmation.</div>';
      if(state.vendorCurrentLeases.length)html+='<div class="portal-actions"><button class="portal-button" type="button" data-action="pay-advance-rent">Request advance payment</button></div>';
      const pendingBillIds=new Set(state.payments.filter(p=>p.status==='Pending'&&p.bill_id).map(p=>p.bill_id));
      const unpaid=state.bills.filter(b=>b.status!=='Paid'&&Number(b.amount)>Number(b.paid)&&!pendingBillIds.has(b.id));
      state.vendorUnpaidBills=unpaid;
      const rows=state.bills.map(b=>`<tr><td>${esc(b.type)}</td><td>${esc(b.period)}</td><td>${date(b.due_date)}</td><td>${peso(b.amount)}</td><td>${peso(b.paid)}</td><td>${statusPill(b.status)}</td><td>${b.payment_status==='pending'&&b.checkout_id&&b.reference_no?`<a class="portal-button" href="/pay/${encodeURIComponent(b.reference_no)}">Pay with Maya</a>`:pendingBillIds.has(b.id)?'<span>Payment request pending</span>':b.reference_no&&b.payment_status!=='paid'&&b.status!=='Paid'?`<a class="portal-button" href="/pay/${encodeURIComponent(b.reference_no)}">Pay with Maya</a>`:b.receipt_no?`<span>Receipt ${esc(b.receipt_no)}</span>`:''}</td></tr>`).join('');
      html+=`<section class="portal-section"><div class="portal-section-title"><h2>Cash payment option</h2></div><p class="muted">Request cash collection from a Collector. Use Pay with Maya in the bill ledger above for online Maya payments.</p><form id="vendorPaymentForm" class="portal-form" enctype="multipart/form-data"><label>Bill<select name="billId" required><option value="">Select a bill without a pending request</option>${unpaid.map(b=>`<option value="${esc(b.id)}">${esc(b.type)} · ${esc(b.period)} · balance ${peso(b.amount-b.paid)}</option>`).join('')}</select></label><label>Amount to pay<input id="vendorPaymentAmount" name="amount" type="number" min="0.01" step="0.01" required /><small id="vendorPaymentAmountHelp">Enter the cash amount you will hand to the Collector.</small></label><label>Payment method<span class="static-control">Cash (Collector will confirm)</span></label><input type="hidden" name="method" value="Cash" /><button class="btn-primary" type="submit">Submit cash request</button></form></section>`;
      html+=`<section class="portal-section"><div class="portal-section-title"><h2>Bills and charges</h2></div>${table(['Type','Period','Due','Amount','Paid','Status','Payment'],rows,'No bills found.')}</section>`;
    } else {
      const rows=state.bills.map(b=>`<tr><td>${esc(b.reference_no||b.id)}</td><td>${esc(b.vendor_name)}</td><td>${esc(b.stall_number||'—')}</td><td>${esc(b.type)}</td><td>${esc(b.period)}</td><td>${date(b.due_date)}</td><td>${peso(b.amount)}</td><td>${peso(b.paid)}</td><td>${statusPill(b.status)}</td></tr>`).join('');
      html+=`<section class="portal-section"><div class="portal-section-title"><h2>Bills and charges</h2></div>${table(['Bill reference','Vendor','Stall','Type','Period','Due','Amount','Paid','Status'],rows,'No bills found.')}</section>`;
    }
    main.innerHTML=html;
    if(isManager){const vendor=$('#billVendor'),stall=$('#billStall');const update=()=>{const leases=state.activeLeasesForBilling.filter(l=>l.vendor_id===vendor.value);stall.innerHTML='<option value="">Select leased stall</option>'+leases.map(l=>`<option value="${esc(l.stall_id)}">${esc(l.stall_number)} · ${esc(l.section)}</option>`).join('');};vendor.addEventListener('change',update);}
    if(role==='vendor'){
      const form=$('#vendorPaymentForm'),amount=$('#vendorPaymentAmount'),billSelect=form?.elements.billId;
      const updateAmount=()=>{const bill=unpaid.find(item=>item.id===billSelect.value);if(!bill){amount.value='';amount.removeAttribute('max');return;}const balance=Math.max(0,Number(bill.amount)-Number(bill.paid));amount.max=balance.toFixed(2);if(!amount.value||Number(amount.value)>balance)amount.value=balance.toFixed(2);};
      billSelect?.addEventListener('change',updateAmount);
      if(state.retryBillId&&unpaid.some(b=>b.id===state.retryBillId)){billSelect.value=state.retryBillId;state.retryBillId=null;updateAmount();}
    }
  }

  async function renderCollector(){
    let bills=await api('/api/collector/bills');
    const summary=await api('/api/collector/summary');
    const legacyBills=await api('/api/bills');
    state.payments=await api('/api/payments');
    const legacyUnpaid=legacyBills.filter(b=>b.status!=='Paid'&&Number(b.amount)>Number(b.paid));
    const today=localDateValue();
    const priorityRows=legacyUnpaid.filter(b=>b.due_date<=today).map(b=>`<tr><td>${esc(b.vendor_name)}</td><td>${esc(b.stall_number||'—')}</td><td>${esc(b.type)} · ${esc(b.period)}</td><td>${date(b.due_date)}</td><td>${peso(b.amount-b.paid)}</td><td>${statusPill(b.due_date<today?'Overdue':'Due today')}</td></tr>`).join('');
    const pending=state.payments.filter(p=>p.status==='Pending');
    const pendingMaya=bills.filter(b=>b.payment_status==='pending'&&b.checkout_id);
    const billRows=data=>data.map(b=>`<article class="portal-row collector-bill"><div><strong>${esc(b.stall_number)} · ${esc(b.vendor_name)}</strong><small>${esc(b.section||'')} · ${esc(b.period)} · ${peso(Number(b.amount)-Number(b.paid||0))} due · ${esc(b.payment_status)}</small></div><div class="portal-row-actions"><button class="portal-button" type="button" data-view-qr="${esc(b.reference_no)}">View QR</button><button class="portal-button" type="button" data-copy-link="/pay/${encodeURIComponent(b.reference_no)}">Copy bill link</button>${b.payment_status==='pending'&&b.checkout_id?`<button class="portal-button primary" type="button" data-approve-maya="${esc(b.reference_no)}">Verify Maya</button><button class="portal-button danger" type="button" data-reject-maya="${esc(b.reference_no)}">Reject</button>`:b.payment_status==='paid'?`<span>Receipt ${esc(b.receipt_no||'issued')}</span>`:''}</div></article>`).join('');
    main.innerHTML=heading('Collect rent','Record cash payments or verify pending Maya Checkout payments. Maya Checkout payments confirm automatically; use Verify Maya to retry a status check if needed.')+`<div class="portal-cards">${stat('Cash on hand',peso(summary.cash_on_hand),'Cash recorded for this shift')}${stat('Maya Checkout collections',peso(summary.online_collections),'Confirmed Maya Checkout payments')}${stat('Unpaid bills',summary.unpaid_stalls,'Includes pending and failed checkouts')}</div><section class="portal-section"><div class="portal-section-title"><h2>Record collection</h2><span class="muted">Only cash received by the Collector can be recorded here.</span></div><form id="paymentForm" class="portal-form"><label>Bill<select name="billId" required><option value="">Select an unpaid bill</option>${legacyUnpaid.map(b=>`<option value="${esc(b.id)}">${esc(b.vendor_name)} · ${esc(b.type)} · ${esc(b.period)} · balance ${peso(b.amount-b.paid)}</option>`).join('')}</select></label><label>Amount received<input name="amount" type="number" min="0.01" step="0.01" required /></label><label>Payment method<span class="static-control">Cash</span></label><input type="hidden" name="method" value="Cash" /><label>Date<input name="date" type="date" value="${today}" required /></label><button class="btn-primary" type="submit">Record payment</button></form></section><section class="portal-section"><div class="portal-section-title"><h2>Collection priorities</h2><span class="muted">Overdue balances first, then bills due today.</span></div>${table(['Vendor','Stall','Bill','Due','Balance','Priority'],priorityRows,'No overdue or due-today bills.')}</section><section class="portal-section"><div class="portal-section-title"><h2>Vendor payment requests</h2><span class="muted">Confirm received cash or verify pending Maya Checkout requests.</span></div><div class="portal-list">${pending.map(p=>row(`${p.vendor_name} · ${peso(p.amount)}`,`${p.type} · ${p.display_period||p.period||'—'} · ${p.method}${p.stall_no?` · Stall ${p.stall_no}`:''}${p.method==='Cash'&&Number(p.cash_tendered)>Number(p.amount)?` · Tendered ${peso(p.cash_tendered)} · Change ${peso(p.cash_tendered-p.amount)}`:''}${p.ref?' · Ref '+p.ref:''} · ${date(p.date)}`,`${p.method==='Maya Checkout'?`<button class="portal-button primary" data-action="verify-advance-payment" data-id="${esc(p.id)}">Verify Maya</button><button class="portal-button danger" data-action="reject-payment" data-id="${esc(p.id)}">Reject</button>`:`${p.proof_file?`<a class="portal-button" href="/api/payments/${encodeURIComponent(p.id)}/proof" target="_blank" rel="noopener">View proof</a>`:''}<button class="portal-button primary" data-action="confirm-payment" data-id="${esc(p.id)}">Confirm and issue receipt</button><button class="portal-button danger" data-action="reject-payment" data-id="${esc(p.id)}">Reject</button>`}`)).join('')||'<div class="empty-state">No manual payment requests are awaiting confirmation.</div>'}</div><h3 class="collector-subheading">Maya Checkout payments to verify</h3><p class="muted">Maya Checkout payments confirm automatically when Maya reports a successful payment. Use Verify Maya to retry a status check if needed.</p><div id="collectorMayaList" class="portal-list">${billRows(pendingMaya)||'<div class="empty-state">No Maya checkouts are pending confirmation.</div>'}</div></section><section class="portal-section"><div class="portal-section-title"><h2>Search rent bills</h2></div><div class="collector-bill-filters"><label>Search stall, vendor, section<input id="collectorSearch" type="search" placeholder="e.g. C-09" /></label><label>Status<select id="collectorStatus"><option value="">All statuses</option><option>unpaid</option><option>pending</option><option>paid</option><option>failed</option></select></label></div><div id="collectorBillList" class="portal-list">${billRows(bills)||'<div class="empty-state">No rent bills found.</div>'}</div></section><dialog id="collectorQrDialog" class="qr-dialog" aria-labelledby="qrDialogTitle"></dialog>`;
    const reload=async()=>{const q=$('#collectorSearch').value,status=$('#collectorStatus').value;bills=await api('/api/collector/bills?'+new URLSearchParams({q,status}));$('#collectorBillList').innerHTML=billRows(bills)||'<div class="empty-state">No matching bills.</div>';};
    const copyLink=async(path)=>{const value=new URL(path,location.origin).href;try{if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(value);else throw new Error('Clipboard API unavailable');}catch(_){const input=document.createElement('textarea');input.value=value;input.style.position='fixed';input.style.opacity='0';document.body.appendChild(input);input.select();const copied=document.execCommand('copy');input.remove();if(!copied)throw new Error('Copy is unavailable in this browser.');}toast('Bill link copied.');};
    $('#collectorSearch').addEventListener('input',reload);$('#collectorStatus').addEventListener('change',reload);
    const qrDialog=$('#collectorQrDialog');
    const openQrDialog=ref=>{
      const b=bills.find(item=>item.reference_no===ref);if(!b||!qrDialog)return;
      const due=Math.max(0,Number(b.amount)-Number(b.paid||0));
      const payPath=`/pay/${encodeURIComponent(b.reference_no)}`;
      qrDialog.innerHTML=`<div class="qr-dialog-head"><h2 id="qrDialogTitle">Payment QR · ${esc(b.stall_number||'Bill')}</h2><button class="portal-button" type="button" data-close-qr aria-label="Close">Close</button></div><div class="qr-dialog-code"><img src="/api/collector/bills/${encodeURIComponent(b.reference_no)}/qr.svg" alt="Payment QR code for ${esc(b.vendor_name)}" width="220" height="220" /></div><dl class="qr-dialog-details"><dt>Vendor</dt><dd>${esc(b.vendor_name)}</dd><dt>Stall</dt><dd>${esc(b.stall_number||'—')}${b.section?` · ${esc(b.section)}`:''}</dd><dt>Bill</dt><dd>${esc(b.type||'Rent')} · ${esc(b.period)}</dd><dt>Amount due</dt><dd>${peso(due)}</dd><dt>Status</dt><dd>${esc(b.payment_status||b.status||'unpaid')}</dd><dt>Reference</dt><dd>${esc(b.reference_no)}</dd></dl><div class="qr-dialog-actions"><button class="portal-button" type="button" data-copy-link="${payPath}">Copy bill link</button><a class="portal-button primary" href="${payPath}" target="_blank" rel="noopener">Open bill page</a></div>`;
      qrDialog.showModal();
    };
    qrDialog?.addEventListener('click',async e=>{
      if(e.target===qrDialog){qrDialog.close();return;}
      const btn=e.target.closest('button');if(!btn)return;
      if(btn.hasAttribute('data-close-qr')){qrDialog.close();return;}
      if(btn.dataset.copyLink){try{await copyLink(btn.dataset.copyLink);}catch(error){fail(error);}}
    });
    const mayaClick=async e=>{const button=e.target.closest('button');if(!button)return;try{if(button.dataset.viewQr){openQrDialog(button.dataset.viewQr);return;}if(button.dataset.copyLink){await copyLink(button.dataset.copyLink);return;}if(button.dataset.approveMaya){button.disabled=true;const d=await api(`/api/collector/bills/${encodeURIComponent(button.dataset.approveMaya)}/confirm-maya`,{method:'POST'});toast(`Maya status checked. Receipt ${d.receipt_no||'issued'}.`);await load('billing');}if(button.dataset.rejectMaya){const note=prompt('Reason for rejecting this pending Maya checkout (e.g. payment never received):','Payment was not received.');if(note===null)return;button.disabled=true;await api(`/api/collector/bills/${encodeURIComponent(button.dataset.rejectMaya)}/reject-maya`,{method:'POST',body:{note}});toast('Pending Maya checkout rejected.');await load('billing');}}catch(error){fail(error);button.disabled=false;}};
    $('#collectorBillList').addEventListener('click',mayaClick);$('#collectorMayaList').addEventListener('click',mayaClick);
  }

  async function renderPayments() {
    state.payments = await api('/api/payments');
    const rows = state.payments.map(p=>`<tr><td>${date(p.date)}</td><td>${esc(p.receipt_no || 'Pending')}</td><td>${esc(p.vendor_name || 'You')}</td><td>${esc(p.display_period||'—')}</td><td>${esc(p.type || 'Rent')}</td><td>${peso(p.amount)}</td><td>${esc(p.method)}</td><td>${statusPill(p.status)}</td><td>${p.status==='Confirmed'?`<button class="portal-button" data-action="receipt" data-id="${esc(p.id)}">Receipt</button>`:state.user.role==='vendor'&&p.status==='Rejected'&&p.bill_id?`<button class="portal-button primary" data-action="retry-payment" data-id="${esc(p.bill_id)}">Resubmit payment</button>`:''}</td></tr>`).join('');
    main.innerHTML = heading(state.user.role==='vendor' ? 'Payment history' : 'Rental payment history', 'Cashier confirmation issues your receipt. Pending and rejected requests remain visible here.') + table(['Date','Receipt','Vendor','Period / through','Type','Amount','Method','Status',''], rows, 'No payments recorded yet.');
  }

  async function renderReports() {
    state.reports = await api('/api/reports');
    await renderReportsWithData(state.reports);
  }

  async function renderReportsWithData(data) {
    let html = heading('Reports and summaries', 'Rental collections, outstanding balances, stall occupancy, vendors, applications, and leases.');
    html += `<div class="portal-actions"><button type="button" id="refreshReport" class="btn-primary">Refresh report</button><button type="button" class="portal-button" data-action="report-downloads">Download reports</button></div>`;
    html += `<div class="portal-cards">${stat('Collections',peso(data.total),`${data.transactions} confirmed payments`)}${stat('Cash',peso(data.cash),'All recorded cash')}${stat('Non-cash',peso(data.nonCash),'All recorded non-cash')}${stat('Overall collected',peso(data.allTimeTotal),'All recorded time')}${stat('Outstanding',peso(data.outstandingBalance),'Unpaid and overdue rent')}${data.overdueBills?stat('Overdue bills',data.overdueBills.count,peso(data.overdueBills.balance)+' outstanding'):''}</div>`;
    if (data.occupancy) {
      html += `<section class="portal-section"><div class="portal-section-title"><h2>Stall occupancy</h2><span>${data.vendorCount} active vendors</span></div><div class="portal-cards">${data.occupancy.map(x=>stat(x.status,x.count,'Stalls')).join('')}</div></section>`;
      html += `<section class="portal-section"><h2>Vendor status</h2><div class="portal-cards">${data.vendors.map(x=>stat(x.status,x.count,'Vendor records')).join('')}</div></section>`;
      html += `<section class="portal-section"><h2>Application status</h2><div class="portal-cards">${data.applications.map(x=>stat(x.status,x.count,'Applications')).join('')}</div></section>`;
      html += `<section class="portal-section"><h2>Lease status</h2><div class="portal-cards">${data.leases.map(x=>stat(x.status,x.count,'Lease records')).join('')}</div></section>`;
    }
    const periodTable=(title,items,label)=>`<section class="portal-section"><div class="portal-section-title"><h2>${title}</h2></div>${table([label,'Transactions','Total'],items.map(x=>`<tr><td>${esc(x.date||x.week||x.month||x.year)}</td><td>${x.transactions}</td><td>${peso(x.total)}</td></tr>`).join(''),'No collections in this period.')}</section>`;
    html += periodTable('Daily collections',data.byDay,'Date')+periodTable('Weekly collections',data.byWeek,'Week')+periodTable('Monthly collections',data.byMonth,'Month')+periodTable('Annual collections',data.byYear,'Year');
    main.innerHTML = html;
    $('#refreshReport').addEventListener('click', async ()=>{try { state.reports=await api('/api/reports'); await renderReportsWithData(state.reports); } catch(err){fail(err);} });
  }

  function accountStatusSelect(userId, current, {disabled=false}={}) {
    const options=['Active','Suspended','Inactive'].map(status=>`<option value="${status}" ${current===status?'selected':''}>${status}</option>`).join('');
    return `<label class="portal-inline-control"><span class="sr-only">Account status</span><select data-user-status data-id="${esc(userId)}" data-previous="${esc(current||'Active')}" aria-label="Account status" ${disabled?'disabled':''}>${options}</select></label>`;
  }

  async function renderUsers() {
    const isAdmin=state.user.role==='supervisor', archived=state.view==='archived-users';
    state.users=await api('/api/users');
    const vendors=await api('/api/vendors');
    state.vendors=vendors;
    const vendorByUser=new Map(vendors.map(v=>[v.userId,v]));
    const visible=state.users.filter(u=>u.role!=='supervisor' && Boolean(u.is_archived)===archived);
    const accountRows=(role)=>visible.filter(u=>u.role===role).map(u=>{
      const vendor=vendorByUser.get(u.id);
      const statusControl=statusPill(u.status||'Active');
      return `<tr><td><input type="checkbox" data-user-select data-role="${esc(role)}" value="${esc(u.id)}" aria-label="Select ${esc(u.name)}" /></td><td>${esc(u.name)}</td><td>${esc(u.username)}</td>${role==='vendor'?`<td>${esc(vendor?.shopType||'—')}</td><td>${esc(vendor?.stallNumber||'Unassigned')}</td>`:''}<td>${esc(u.contact||'—')}</td><td>${statusControl}</td><td><button class="portal-button" data-action="view-account" data-id="${esc(u.id)}">View</button></td></tr>`;
    }).join('');
    const tables=[['Leasing officers','staff',accountRows('staff'),['Select','Name','Username','Contact','Status','Documents / Action']],['Collectors','collector',accountRows('collector'),['Select','Name','Username','Contact','Status','Documents / Action']],['Vendors','vendor',accountRows('vendor'),['Select','Name','Username','Business type','Stall','Contact','Status','Documents / Action']]];
    const form=`<form id="userForm" class="portal-form" enctype="multipart/form-data"><label>Full name<input name="name" required /></label><label>Username<input name="username" minlength="3" maxlength="40" autocomplete="username" required /></label><label>Role<select name="role"><option value="staff">Leasing Officer</option><option value="collector">Cashier / Collector</option></select></label><label>Temporary password<div class="password-field"><input id="newAccountPassword" name="password" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="newAccountPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Confirm password<div class="password-field"><input id="confirmAccountPassword" name="confirmPassword" type="password" minlength="8" required /><button type="button" class="password-toggle" data-action="password-preview" data-target="confirmAccountPassword" aria-label="Show password" aria-pressed="false"><i class="ri-eye-line" aria-hidden="true"></i></button></div></label><label>Contact<input name="contact" type="tel" inputmode="numeric" pattern="[0-9]{7,15}" minlength="7" maxlength="15" required /></label><label>Email<input name="email" type="email" required /></label><label class="full">Address<input name="address" required /></label><label>Valid ID photo<input name="validId" type="file" accept="image/*" required /></label><label>Appointment / employment papers (PDF)<input name="papers" type="file" accept=".pdf,application/pdf" required /></label><div class="portal-actions"><button class="btn-primary">Create account</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></div></form>`;
    const createDialog=isAdmin&&!archived?`<div class="portal-review-overlay" id="createStaffDialog" hidden><article class="portal-card"><div class="portal-section-title"><h2>Create staff account</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div>${form}</article></div>`:'';
    const headerActions=`<div class="portal-actions">${isAdmin&&!archived?'<button class="portal-button primary" data-action="create-staff">Staff accounts</button>':''}${isAdmin?`<button class="portal-button" data-view="${archived?'users':'archived-users'}">${archived?'Back to accounts':'Archived accounts'}</button>`:''}</div>`;
    const bulkTools=isAdmin?`<div class="portal-actions"><button class="portal-button" data-action="toggle-role-users" data-role="__ROLE__">Select all</button><label class="portal-inline-control"><span class="sr-only">Bulk status</span><select data-bulk-status-role="__ROLE__" aria-label="Status for selected accounts"><option value="Active">Active</option><option value="Suspended">Suspended</option><option value="Inactive">Inactive</option></select></label><button class="portal-button" data-action="bulk-role-user-status" data-role="__ROLE__">Apply status</button><button class="portal-button ${archived?'':'danger'}" data-action="bulk-role-user-archive" data-role="__ROLE__" data-archived="${archived?'0':'1'}">${archived?'Restore selected':'Archive selected'}</button></div>`:'';
    const sections=tables.map(([title,role,rows,headers])=>`<section class="portal-section account-role-section" data-account-role="${role}"><div class="portal-section-title"><h2>${title}</h2></div><div class="portal-account-tools"><label>Search by name<input type="search" data-account-search="${role}" placeholder="Search ${title.toLowerCase()}" autocomplete="off" /></label>${bulkTools.replaceAll('__ROLE__',role)}</div>${table(headers,rows,`No ${title.toLowerCase()} found.`)}<p class="empty-state" data-search-empty hidden>No matching names in this table.</p></section>`).join('');
    main.innerHTML=heading(archived?'Archived accounts':'People and accounts',archived?'Literal archive of account records. Restore keeps the previous Active, Suspended, or Inactive status.':'Open View to manage account status, documents, access, and archive actions.')+headerActions+sections+createDialog;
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

  function notificationDestination(n) {
    const type=String(n.type||'').toLowerCase();
    const role=state.user?.role;
    const hasView=key=>(menus[role]||[]).some(([k])=>k===key);
    if(type==='user_registered')return ['supervisor','staff'].includes(role)?'users':'vendors';
    if(type==='payment_confirmation_needed'||type.startsWith('advance_payment_request'))return 'billing';
    if(type.startsWith('admin_notice_')){const page=type.slice('admin_notice_'.length);return hasView(page)?page:'dashboard';}
    if(type.includes('application'))return 'applications';
    if(type.includes('lease')||type.includes('renewal'))return 'leases';
    if(type.includes('bill'))return 'billing';
    if(type.includes('payment')||type.includes('receipt'))return hasView('payments')?'payments':'billing';
    if(type.includes('report')||type.includes('notice'))return 'vendor-reports';
    if(type.includes('user')||type.includes('staff'))return ['supervisor','staff'].includes(role)?'users':'dashboard';
    return 'dashboard';
  }

  async function renderNotifications() {
    state.notifications=await api('/api/notifications');
    const rows=state.notifications.map(n=>`<article class="portal-row notification-row ${n.is_read?'is-read':''}"><button class="notification-link" type="button" data-view="${notificationDestination(n)}" data-notification-id="${esc(n.id)}" aria-label="Open related page for notification: ${esc(n.message)}"><strong>${esc(n.message)}</strong><small>${date(n.created_at)} \u00B7 ${n.is_read?'Read':'Unread'}</small></button><div class="portal-row-actions"><button class="portal-button" type="button" data-action="view-notification" data-id="${esc(n.id)}">View</button><button class="portal-button" type="button" data-action="archive-notification" data-id="${esc(n.id)}">Archive</button></div></article>`).join('');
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
      else if (form.id==='rentalTermsForm') { await api('/api/rental-terms',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({terms:formData.get('terms')})}); $('.portal-review-overlay')?.remove(); savedMessage='Vendor terms saved. New leases will use the updated terms.'; }
      else if (form.id==='vendorReportForm') await api('/api/vendor-reports',{method:'POST',body:formData});
      else if (form.id==='forceEndLeaseForm') { const result=await api(`/api/leases/${encodeURIComponent(form.dataset.id)}/end`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason:String(formData.get('reason')||'').trim()})});form.closest('.portal-review-overlay')?.remove();savedMessage=`Lease force stopped effective ${date(result.effective_end_date)}. No future rent bills will be generated.`; }
      else if (form.id==='adminNotificationForm') {await api('/api/notifications',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});$('.portal-review-overlay')?.remove();savedMessage='Notification sent.';}
      else if (form.id==='reportNoticeForm') { const [targetKind,targetId]=String(formData.get('recipient')||'').split(':'); await api(`/api/vendor-reports/${encodeURIComponent(form.dataset.id)}/notice`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({description:formData.get('description'),targetKind,targetId})}); }
      else if (form.id==='reportStatusForm') { await api(`/api/vendor-reports/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:formData.get('status'),staffNote:formData.get('staffNote')})}); $('.portal-review-overlay')?.remove(); savedMessage='Issue report updated.'; }
      else if (form.id==='categoryEditForm') await api(`/api/business-categories/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:formData.get('name'),isActive:Number(formData.get('isActive'))})});
      else if (form.id==='paymentForm') await api('/api/payments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.id==='advancePaymentRequestForm') {const method=formData.get('method');const request=await api('/api/advance-payment-requests',{method:'POST',body:formData});if(method==='Maya'||method==='Maya Checkout'){const checkout=await api(`/api/advance-payment-requests/${encodeURIComponent(request.id)}/checkout`,{method:'POST'});location.assign(checkout.redirect_url);return;}$('.portal-review-overlay')?.remove();savedMessage='Advance payment request submitted. A Collector must confirm it.';}
      else if (form.id==='vendorPaymentForm') { await api('/api/payments',{method:'POST',body:formData}); savedMessage='Cash collection request sent to the Collector.'; }
      else if (form.id==='userForm') await api('/api/users',{method:'POST',body:formData});
      else if (form.id==='categoryForm') await api('/api/business-categories',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.id==='passwordResetForm') await api(`/api/users/${encodeURIComponent(form.dataset.userId)}/password-reset`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      else if (form.id==='profileForm') {
        const updated=await api('/api/auth/profile',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
        if (updated.user) state.user=updated.user;
      }
      else if (form.id==='passwordForm') { await api('/api/auth/change-password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))}); form.reset(); }
      else if (form.classList.contains('vendorEditForm')) await api(`/api/vendors/${encodeURIComponent(form.dataset.id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.fromEntries(formData.entries()))});
      toast(savedMessage); await load(state.view);
    } catch(error) { fail(error); }
  }

  async function action(button) {
    const id=button.dataset.id;
    if(button.dataset.action==='cancel-review'){button.closest('.portal-review-overlay')?.remove();return;}
    try {
      if(button.dataset.action==='remove-stall-photo'){const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card" role="dialog" aria-modal="true" aria-labelledby="removeStallPhotoTitle"><h2 id="removeStallPhotoTitle">Remove this stall photo?</h2><p>It will no longer appear in the stall gallery. The photo record will be retained in the archive.</p><div class="portal-actions"><button class="portal-button danger" data-action="confirm-remove-stall-photo" data-id="${esc(id)}" data-stall-id="${esc(button.dataset.stallId)}">Remove photo</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);modal.querySelector('[data-action="cancel-review"]')?.focus();return;}
      else if(button.dataset.action==='confirm-remove-stall-photo'){await api(`/api/stalls/${encodeURIComponent(button.dataset.stallId)}/photos/${encodeURIComponent(id)}`,{method:'DELETE'});$('.portal-review-overlay')?.remove();state.selectedStall=button.dataset.stallId;toast('Stall photo removed.');await load('stalls');return;}
      else if(button.dataset.action==='create-staff'){const dialog=$('#createStaffDialog');if(dialog)dialog.hidden=false;return;}
      else if(button.dataset.action==='create-collector'){const dialog=$('#createCollectorDialog');if(dialog)dialog.hidden=false;return;}
      else if(button.dataset.action==='edit-rental-terms'){await showRentalTermsEditor();return;}
      else if(button.dataset.action==='review-vendor-terms'){await showVendorTermsDialog();return;}
      else if(button.dataset.action==='view-vendor'){await showVendorView(id);return;}
      else if(button.dataset.action==='vendor-search-detail'){await showVendorTrace(id);return;}
      else if(button.dataset.action==='vendor-search-back'){await renderVendorSearch();return;}
      else if(button.dataset.action==='view-account'){await showAccountDetails(id);return;}
      else if(button.dataset.action==='show-business-types'){await showBusinessTypes();return;}
      else if(button.dataset.action==='view-report'){await showReportDetails(id);return;}
      else if(button.dataset.action==='report-downloads'){
        const links=[['collections','Export collections CSV']];
        if(state.reports?.occupancy)links.push(['occupancy','Occupancy CSV'],['vendors','Vendor CSV'],['applications','Applications CSV'],['leases','Leases CSV'],['overdue','Overdue balances CSV']);
        const exports=links.map(([kind,title])=>`<a class="portal-button" href="/api/reports/export.csv?kind=${kind}">${title}</a>`).join('');
        const backup=state.user.role==='supervisor'?'<a class="portal-button" href="/api/maintenance/backup">Download SQLite backup</a>':'';
        const modal=document.createElement('div');modal.className='portal-review-overlay';
        modal.innerHTML=`<article class="portal-card" role="dialog" aria-modal="true" aria-labelledby="reportDownloadsTitle"><div class="portal-section-title"><div><p class="eyebrow">Reports</p><h2 id="reportDownloadsTitle">Download reports</h2></div><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><p>Choose a CSV export${state.user.role==='supervisor'?' or download a SQLite backup.':'.'}</p><div class="portal-actions report-download-actions">${exports}${backup}</div></article>`;
        main.appendChild(modal);modal.querySelector('[data-action="cancel-review"]')?.focus();return;
      }
      if (button.dataset.action==='open-vendor-edit') { document.getElementById(button.dataset.target)?.showModal(); return; }
      else if (button.dataset.action==='close-vendor-edit') { document.getElementById(button.dataset.target)?.close(); return; }
      else if (button.dataset.action==='category-status') await api(`/api/business-categories/${encodeURIComponent(id)}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:button.dataset.name,isActive:Number(button.dataset.active)})});
      else if (button.dataset.action==='category-edit') { const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Edit business type</h2><form id="categoryEditForm" class="portal-form" data-id="${esc(id)}"><label>Business type name<input name="name" value="${esc(button.dataset.name)}" maxlength="80" required /></label><label>Status<select name="isActive"><option value="1" ${button.dataset.active==='1'?'selected':''}>Active</option><option value="0" ${button.dataset.active==='0'?'selected':''}>Archived</option></select></label><div class="portal-actions"><button class="btn-primary">Save changes</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></div></form></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='reset-user-password') { showPasswordReset(id,button.dataset.name); return; }
      else if (button.dataset.action==='vendor-history') { await showVendorHistory(id,button.dataset.name); return; }
      else if (button.dataset.action==='view-lease') { showLeaseDetails(id); return; }
      else if (button.dataset.action==='retry-payment') { state.retryBillId=id; await load('billing'); return; }
      else if (button.dataset.action==='pay-advance-rent') {const leases=state.vendorCurrentLeases||[];if(!leases.length){toast('There are no future months left in your active lease.');return;}const now=new Date(),nextMonth=new Date(now.getFullYear(),now.getMonth()+1,1),nextPeriod=`${nextMonth.getFullYear()}-${String(nextMonth.getMonth()+1).padStart(2,'0')}`;const options=leases.map(l=>`<option value="${esc(l.id)}" data-start="${esc(l.start_date.slice(0,7))}" data-end="${esc(l.end_date.slice(0,7))}">Stall ${esc(l.stall_number)} \u00B7 ${date(l.start_date)} to ${date(l.end_date)}</option>`).join('');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Request advance payment</h2><p>Pay rent ahead for unbilled months in your active lease. A Collector confirms cash; Maya Checkout payments confirm automatically. You can pay the full eligible limit or a lower amount.</p><form id="advancePaymentRequestForm" class="portal-form" enctype="multipart/form-data"><label>Lease<select name="leaseId" required>${options}</select></label><label>Pay rent through<input name="throughPeriod" type="month" min="${nextPeriod}" max="${esc(leases[0].end_date.slice(0,7))}" value="${nextPeriod}" required /></label><label class="full">Advance amount<input name="amount" type="number" min="0.01" step="0.01" required /><small id="advancePaymentLimitHelp">Calculating the eligible lease amount…</small></label><label>Payment method<select name="method"><option value="Cash">Cash (Collector will confirm receipt)</option><option value="Maya Checkout">Maya Checkout</option></select></label><div class="advance-payment-actions"><button class="btn-primary">Submit advance payment request</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></div></form></article>`;main.appendChild(modal);const form=modal.querySelector('#advancePaymentRequestForm'),leaseSelect=form.elements.leaseId,period=form.elements.throughPeriod,amount=form.elements.amount,method=form.elements.method,submitButton=form.querySelector('button.btn-primary');const refreshLimit=async(reset=false)=>{const option=leaseSelect.selectedOptions[0];period.min=option.dataset.start>nextPeriod?option.dataset.start:nextPeriod;period.max=option.dataset.end;if(period.value<period.min)period.value=period.min;if(period.value>period.max)period.value=period.max;try{const result=await api(`/api/advance-payment-limit?leaseId=${encodeURIComponent(leaseSelect.value)}&throughPeriod=${encodeURIComponent(period.value)}`);const limit=Number(result.limit||0);amount.max=limit.toFixed(2);if(reset||!amount.value)amount.value=limit.toFixed(2);else if(Number(amount.value)>limit)amount.value=limit.toFixed(2);$('#advancePaymentLimitHelp',form).textContent=`Available advance balance: ${peso(limit)} through ${period.value}. Choose this amount or a lower amount.`;amount.disabled=limit<=0;submitButton.disabled=limit<=0;}catch(error){amount.value='';amount.removeAttribute('max');amount.disabled=true;submitButton.disabled=true;$('#advancePaymentLimitHelp',form).textContent=error.status===404?'Advance payment service is not loaded by the running server. Restart Flask, then reopen My bills.':error.message;}};const updateMethod=()=>{const maya=method.value==='Maya'||method.value==='Maya Checkout';submitButton.textContent=maya?'Pay with Maya':'Submit cash request';};leaseSelect.addEventListener('change',()=>refreshLimit(true));period.addEventListener('change',()=>refreshLimit(true));method.addEventListener('change',updateMethod);updateMethod();await refreshLimit(true);return;}
      else if (button.dataset.action==='save-report-status') { await showReportDetails(id); return; }
      else if (button.dataset.action==='issue-vendor-notice') { const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Issue vendor notice</h2><p>Formal notices are limited to vendors with an assigned stall.</p><form id="reportNoticeForm" class="portal-form" data-id="${esc(id)}"><label class="full">Notice details<textarea name="description" minlength="10" required></textarea></label><button class="btn-primary">Issue notice</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='review-application') await showReview(id);
      else if (button.dataset.action==='toggle-archived-applications') {state.showArchivedApplications=!state.showArchivedApplications;await renderApplications();return;}
      else if (button.dataset.action==='archive-application') {await api(`/api/applications/${encodeURIComponent(id)}/archive`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});}
      else if (button.dataset.action==='restore-application') {await api(`/api/applications/${encodeURIComponent(id)}/archive`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({restore:true})});}
      else if (button.dataset.action==='cancel-application') {const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Cancel application?</h2><p>The selected application will be marked cancelled and its temporary stall hold will be released if no other application needs it.</p><div class="portal-actions"><button class="portal-button danger" data-action="confirm-cancel-application" data-id="${esc(id)}">Cancel application</button><button class="portal-button" data-action="cancel-review">Keep application</button></div></article>`;main.appendChild(modal);return;}
      else if (button.dataset.action==='confirm-cancel-application') {await api(`/api/applications/${encodeURIComponent(id)}/cancel`,{method:'POST'});$('.portal-review-overlay')?.remove();}
      else if (button.dataset.action==='compose-notification') {const users=await api('/api/users');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Send notification</h2><form id="adminNotificationForm" class="portal-form"><label>Recipients<select name="recipient" required><option value="all">All active users</option><option value="role:vendor">All vendors</option><option value="role:staff">All leasing officers</option><option value="role:collector">All collectors</option><option value="role:supervisor">All administrators</option>${users.filter(u=>u.status==='Active').map(u=>`<option value="user:${esc(u.id)}">${esc(u.name)} \u00B7 ${esc(u.role)}</option>`).join('')}</select></label><label>Open page<select name="page"><option value="dashboard">Dashboard</option><option value="applications">Applications</option><option value="users">People and accounts</option><option value="vendor-reports">Vendor wall</option><option value="stalls">Stall inventory</option><option value="leases">Leases</option><option value="billing">Rent and payments</option><option value="reports">Reports</option><option value="notifications">Notifications</option></select></label><label class="full">Message<textarea name="message" minlength="3" maxlength="1000" required></textarea></label><button class="btn-primary">Send notification</button><button class="portal-button" type="button" data-action="cancel-review">Cancel</button></form></article>`;main.appendChild(modal);return;}
      else if (button.dataset.action==='edit-application') await showApplicationEdit(id);
      else if (button.dataset.action==='review-renewal') showRenewalReview(id);
      else if (button.dataset.action==='cancel-review') button.closest('.portal-review-overlay')?.remove();
      else if (button.dataset.action==='stall-history') await showStallHistory(id);
      else if (button.dataset.action==='apply-stall') { await showApplicationForm(id); return; }
      else if (button.dataset.action==='add-stall') { showStallCreateForm(); return; }
      else if (button.dataset.action==='archive-stall') { const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Remove stall ${esc(button.dataset.number)}?</h2><p>The stall dot will be removed from the active map. Its history and linked records will be kept in Archived stalls. Stalls with an active lease or application cannot be removed.</p><div class="portal-actions"><button class="portal-button danger" data-action="confirm-archive-stall" data-id="${esc(id)}">Remove stall</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='confirm-archive-stall') { await api(`/api/stalls/${encodeURIComponent(id)}`,{method:'DELETE'});state.selectedStall=null;$('.portal-review-overlay')?.remove(); }
      else if (button.dataset.action==='show-archived-stalls') { const archived=await api('/api/stalls?archived=1');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Archived stalls</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-list">${archived.map(s=>`<article class="portal-row"><div class="portal-row-main"><strong>${esc(s.number)} \u00B7 ${esc(s.section)}</strong><small>${esc(s.category)} \u00B7 ${esc(s.length)} \u00B7 ${esc(s.width)} m \u00B7 ${peso(s.rate)}/month</small></div><button class="portal-button primary" data-action="restore-stall" data-id="${esc(s.id)}">Restore</button></article>`).join('')||'<div class="empty-state">No archived stalls.</div>'}</div></article>`;main.appendChild(modal);return; }
      else if (button.dataset.action==='restore-stall') { await api(`/api/stalls/${encodeURIComponent(id)}/archive`,{method:'PUT'});$('.portal-review-overlay')?.remove(); }
      else if (button.dataset.action==='end-lease') { showForceEndLeaseConfirmation(id); return; }
      else if (button.dataset.action==='renew-lease') { showRenewalRequest(id); return; }
      else if (button.dataset.action==='select-bill') { const form=$('#vendorPaymentForm');const select=form?.querySelector('[name="billId"]');if(select){select.value=id;select.dispatchEvent(new Event('change'));select.focus();form.scrollIntoView({behavior:'smooth',block:'center'});} }
      else if (button.dataset.action==='user-archive') {
        const archiving=button.dataset.archived==='1';
        const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>${archiving?'Archive':'Restore'} account?</h2><p>${archiving?'This moves the account into Archived accounts. Status is unchanged; only Active accounts can sign in, and archived accounts cannot sign in until restored.':'The account returns to People and accounts with its existing status.'}</p><div class="portal-actions"><button class="portal-button ${archiving?'danger':'primary'}" data-action="confirm-user-archive" data-id="${esc(id)}" data-archived="${esc(button.dataset.archived)}">${archiving?'Archive account':'Restore from archive'}</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);return;
      }
      else if (button.dataset.action==='toggle-role-users') { const section=button.closest('[data-account-role]');const boxes=[...section.querySelectorAll('[data-user-select]')];const select=boxes.some(box=>!box.checked);boxes.forEach(box=>box.checked=select);return; }
      else if (button.dataset.action==='bulk-role-user-status') {
        const role=button.dataset.role,section=main.querySelector(`[data-account-role="${CSS.escape(role)}"]`);
        const ids=[...(section?.querySelectorAll('[data-user-select]:checked')||[])].map(box=>box.value);
        if(!ids.length){toast('Select at least one account in this table first.');return;}
        const status=section.querySelector(`[data-bulk-status-role="${CSS.escape(role)}"]`)?.value||'Active';
        const roleLabel=({staff:'leasing officer',collector:'collector',vendor:'vendor'})[role]||'account';
        const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>Set ${ids.length} ${roleLabel}${ids.length===1?'':'s'} to ${esc(status)}?</h2><p>Only Active accounts can sign in. Suspended and Inactive accounts stay in the list with the new status.</p><div class="portal-actions"><button class="portal-button primary" data-action="confirm-bulk-user-status" data-status="${esc(status)}" data-ids="${esc(JSON.stringify(ids))}">Apply status</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);return;
      }
      else if (button.dataset.action==='bulk-role-user-archive') {
        const role=button.dataset.role,section=main.querySelector(`[data-account-role="${CSS.escape(role)}"]`);
        const ids=[...(section?.querySelectorAll('[data-user-select]:checked')||[])].map(box=>box.value);
        if(!ids.length){toast('Select at least one account in this table first.');return;}
        const archiving=button.dataset.archived==='1';
        const roleLabel=({staff:'leasing officer',collector:'collector',vendor:'vendor'})[role]||'account';
        const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><h2>${archiving?'Archive':'Restore'} ${ids.length} ${roleLabel}${ids.length===1?'':'s'}?</h2><p>${archiving?'Selected accounts move to Archived accounts. Their Active / Suspended / Inactive status is not changed by archiving.':'Selected accounts return to People and accounts with their existing status.'}</p><div class="portal-actions"><button class="portal-button ${archiving?'danger':'primary'}" data-action="confirm-bulk-user-archive" data-archived="${esc(button.dataset.archived)}" data-ids="${esc(JSON.stringify(ids))}">${archiving?'Archive selected':'Restore selected'}</button><button class="portal-button" data-action="cancel-review">Cancel</button></div></article>`;main.appendChild(modal);return;
      }
      else if (button.dataset.action==='confirm-user-status') await api(`/api/users/${encodeURIComponent(id)}/status`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:button.dataset.status})});
      else if (button.dataset.action==='confirm-bulk-user-status') await api('/api/users/status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:JSON.parse(button.dataset.ids),status:button.dataset.status})});
      else if (button.dataset.action==='confirm-user-archive') await api(`/api/users/${encodeURIComponent(id)}/archive`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({archived:button.dataset.archived==='1'})});
      else if (button.dataset.action==='confirm-bulk-user-archive') await api('/api/users/archive',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:JSON.parse(button.dataset.ids),archived:button.dataset.archived==='1'})});
      else if (button.dataset.action==='password-preview') { const input=document.getElementById(button.dataset.target); if(input){const reveal=input.type==='password';input.type=reveal?'text':'password';const icon=button.querySelector('i');icon?.classList.toggle('ri-eye-line',!reveal);icon?.classList.toggle('ri-eye-off-line',reveal);button.setAttribute('aria-label',reveal?'Hide password':'Show password');button.setAttribute('aria-pressed',String(reveal));} return; }
      else if (button.dataset.action==='view-notification') {
        const item=[...state.notifications,...state.archivedNotifications].find(n=>String(n.id)===String(id)); if(!item)return;
        if(!Number(item.is_read)){await api(`/api/notifications/${encodeURIComponent(id)}/read`,{method:'POST'});item.is_read=1;updateNotificationBadge();}
        const destination=notificationDestination(item);
        const modal=document.createElement('div');modal.className='portal-review-overlay notification-dialog-overlay';modal.innerHTML=`<article class="portal-card notification-dialog" role="dialog" aria-modal="true" aria-labelledby="notificationDialogTitle"><div class="portal-section-title"><div><p class="eyebrow">Notification</p><h2 id="notificationDialogTitle">Message</h2></div></div><p class="notification-dialog-message">${esc(item.message)}</p><p class="notification-dialog-date">${date(item.created_at)} \u00B7 Read</p><div class="portal-actions notification-dialog-actions"><button class="portal-button" type="button" data-action="cancel-review">Close</button><button class="portal-button primary" type="button" data-view="${destination}">Open related page</button></div></article>`;main.appendChild(modal);modal.querySelector('[data-action="cancel-review"]')?.focus();return;
      }
      else if (button.dataset.action==='read-notification') await api(`/api/notifications/${encodeURIComponent(id)}/read`,{method:'POST'});
      else if (button.dataset.action==='read-all-notifications') await api('/api/notifications/read-all',{method:'POST'});
      else if (button.dataset.action==='archive-notification') await api(`/api/notifications/${encodeURIComponent(id)}/archive`,{method:'POST'});
      else if (button.dataset.action==='show-archived-notifications') {state.archivedNotifications=await api('/api/notifications/archived');const modal=document.createElement('div');modal.className='portal-review-overlay';modal.innerHTML=`<article class="portal-card"><div class="portal-section-title"><h2>Archived notifications</h2><button class="portal-button" type="button" data-action="cancel-review">Close</button></div><div class="portal-list">${state.archivedNotifications.map(n=>`<article class="portal-row notification-row is-read"><div class="portal-row-main"><strong>${esc(n.message)}</strong><small>${date(n.created_at)} \u00B7 Read</small></div><div class="portal-row-actions"><button class="portal-button" type="button" data-action="view-notification" data-id="${esc(n.id)}">View</button></div></article>`).join('')||'<div class="empty-state">No archived notifications.</div>'}</div></article>`;main.appendChild(modal);return;}
      else if (button.dataset.action==='receipt') { const receipt=await api(`/api/payment-receipt/${encodeURIComponent(id)}`); printReceipt(receipt); return; }
      else if (button.dataset.action==='verify-advance-payment') { const result=await api(`/api/advance-payment-requests/${encodeURIComponent(id)}/verify`,{method:'POST'});toast(result.payment_status==='paid'?`Maya confirmed payment. Receipt ${result.receipt_no||'issued'}.`:`Maya payment status: ${result.payment_status}`);await load('billing');return; }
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
  main.addEventListener('input',event=>{const leaseInput=event.target.closest('[data-lease-search]');if(leaseInput){const query=leaseInput.value.trim().toLocaleLowerCase();main.querySelectorAll('.portal-table tbody tr').forEach(tr=>{tr.hidden=!tr.textContent.toLocaleLowerCase().includes(query);});return;}const input=event.target.closest('[data-account-search]');if(!input)return;const section=input.closest('[data-account-role]');const query=input.value.trim().toLocaleLowerCase();let matches=0;section.querySelectorAll('tbody tr').forEach(tr=>{const name=tr.querySelector('td:nth-child(2)')?.textContent.trim().toLocaleLowerCase()||'';const visible=name.includes(query);tr.hidden=!visible;if(visible)matches++;});const empty=section.querySelector('[data-search-empty]');if(empty)empty.hidden=matches>0||query==='';});
  main.addEventListener('change',async event=>{
    const select=event.target.closest('[data-user-status]');
    if(!select)return;
    const next=select.value, previous=select.dataset.previous||'Active';
    if(next===previous)return;
    const modal=document.createElement('div');modal.className='portal-review-overlay';
    modal.innerHTML=`<article class="portal-card"><h2>Change status to ${esc(next)}?</h2><p>Only Active accounts can sign in. Suspended and Inactive keep the account in People and accounts without logging in.</p><div class="portal-actions"><button class="portal-button primary" data-action="confirm-user-status" data-id="${esc(select.dataset.id)}" data-status="${esc(next)}">Save status</button><button class="portal-button" data-action="cancel-user-status" data-id="${esc(select.dataset.id)}" data-previous="${esc(previous)}">Cancel</button></div></article>`;
    main.appendChild(modal);
  });
  main.addEventListener('click',async event=>{const button=event.target.closest('[data-action],[data-stall],[data-view]'); if(!button) return; if(button.dataset.action==='cancel-user-status'){const select=main.querySelector(`[data-user-status][data-id="${CSS.escape(button.dataset.id)}"]`);if(select){select.value=button.dataset.previous||'Active';select.dataset.previous=button.dataset.previous||'Active';}$('.portal-review-overlay')?.remove();return;} if(button.dataset.view){if(button.dataset.notificationId){const item=state.notifications.find(n=>n.id===button.dataset.notificationId);if(item&&!Number(item.is_read)){item.is_read=1;button.closest('.notification-row')?.classList.add('is-read');const readLabel=button.querySelector('small');if(readLabel)readLabel.textContent=`${readLabel.textContent.split(' \u00B7 ')[0]} \u00B7 Read`;updateNotificationBadge();try{await api(`/api/notifications/${encodeURIComponent(item.id)}/read`,{method:'POST'});}catch(error){item.is_read=0;button.closest('.notification-row')?.classList.remove('is-read');if(readLabel)readLabel.textContent=`${readLabel.textContent.split(' \u00B7 ')[0]} \u00B7 Unread`;updateNotificationBadge();fail(error);return;}}}await load(button.dataset.view);return;} action(button);});
  main.addEventListener('submit',event=>{const form=event.target.closest('form'); if(!form) return; event.preventDefault(); if(form.id==='vendorSearchForm'){const button=form.querySelector('button[type="submit"]');button.disabled=true;button.textContent='Searching…';renderVendorSearch(new FormData(form).get('query')).catch(error=>{button.disabled=false;button.textContent='Search';fail(error);});return;} submitForm(form);});
  const profileButton=$('#profileButton'), accountDropdown=$('#accountDropdown');
  const setAccountMenu=(open)=>{accountDropdown.hidden=!open;profileButton.setAttribute('aria-expanded',String(open));};
  profileButton.addEventListener('click',()=>setAccountMenu(accountDropdown.hidden));
  accountDropdown.querySelector('[data-account-profile]').addEventListener('click',()=>{setAccountMenu(false);load('profile');});
  accountDropdown.querySelector('[data-account-signout]').addEventListener('click',async()=>{try{await api('/api/auth/logout',{method:'POST'});}finally{location.replace('/html/login.html');}});
  document.addEventListener('click',event=>{if(!event.target.closest('.portal-account-menu'))setAccountMenu(false);});
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!accountDropdown.hidden){setAccountMenu(false);profileButton.focus();}});
  (async()=>{try { const result=await api('/api/session'); state.user=result.user; const params=new URLSearchParams(location.search),requestedStall=params.get('applyStall'),requestedView=params.get('view'); if(requestedStall && state.user.role==='vendor'){await load('stalls');await showApplicationForm(requestedStall);}else if(requestedView&&(menus[state.user.role]||[]).some(([view])=>view===requestedView))await load(requestedView);else await load('dashboard'); } catch(error){ location.replace('/html/login.html'); }})();
})();
