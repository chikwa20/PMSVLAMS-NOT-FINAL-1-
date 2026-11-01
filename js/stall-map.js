// ================================================
// PMSVS – Stall Map Component
// Reusable SVG-based stall map with role-aware detail panel
// Usage: StallMap.init({ containerId, detailPanelId, role, onStallClick })
// ================================================

var StallMap = (function () {

  // Section layout config – columns per section, base coords
  var SECTIONS = [
    { name: 'Wet Section',       color: '#0ea5e9', col: 0 },
    { name: 'Dry Section',       color: '#f97316', col: 1 },
    { name: 'Cooked Food',       color: '#a855f7', col: 2 },
    { name: 'Vegetable Section', color: '#22c55e', col: 3 }
  ];

  var DOT_R     = 14;   // dot radius px
  var COL_W     = 160;  // px per section column
  var ROW_H     = 40;   // px per row
  var PAD_X     = 60;
  var PAD_Y     = 60;
  var LEGEND_H  = 36;

  // Status → fill colors
  var STATUS_COLOR = {
    'Occupied':  '#ef4444',   // red
    'Available': '#22c55e',   // green
    'Reserved':  '#eab308'    // yellow
  };

  var _role        = 'public';
  var _containerId = '';
  var _panelId     = '';
  var _onStallClick = null;
  var _currentFilter = { section: '', status: '' };

  // ---- Public API ----
  function init(opts) {
    _role         = opts.role         || 'public';
    _containerId  = opts.containerId  || 'stallMapContainer';
    _panelId      = opts.detailPanelId || 'stallDetailPanel';
    _onStallClick = opts.onStallClick || null;
    render();
  }

  function render() {
    var container = document.getElementById(_containerId);
    if (!container) return;

    var stalls  = dbGet(KEYS.stalls,  SEED_STALLS);
    var vendors = dbGet(KEYS.vendors, SEED_VENDORS);
    var bills   = dbGet(KEYS.bills,   SEED_BILLS);
    var today   = todayISO();

    // Apply filters
    var filtered = stalls.filter(function (s) {
      var secOk = !_currentFilter.section || s.section === _currentFilter.section;
      var stOk  = !_currentFilter.status  || s.status  === _currentFilter.status;
      return secOk && stOk;
    });

    // Group stalls per section
    var groups = {};
    SECTIONS.forEach(function (sec) { groups[sec.name] = []; });
    filtered.forEach(function (s) {
      if (!groups[s.section]) groups[s.section] = [];
      groups[s.section].push(s);
    });

    // Compute SVG dims
    var maxRows = 0;
    SECTIONS.forEach(function (sec) {
      if (groups[sec.name].length > maxRows) maxRows = groups[sec.name].length;
    });
    var svgW = PAD_X * 2 + SECTIONS.length * COL_W;
    var svgH = PAD_Y + LEGEND_H + Math.max(maxRows, 1) * ROW_H + PAD_Y;

    var svgParts = [
      '<svg id="stallMapSVG" width="100%" viewBox="0 0 '+svgW+' '+svgH+'" style="display:block;max-width:100%;cursor:default;" xmlns="http://www.w3.org/2000/svg">'
    ];

    // Section column headers
    SECTIONS.forEach(function (sec, ci) {
      var cx = PAD_X + ci * COL_W + COL_W / 2;
      svgParts.push(
        '<rect x="'+(PAD_X + ci*COL_W - 4)+'" y="'+(PAD_Y - 26)+'" width="'+(COL_W - 8)+'" height="20" rx="4" fill="'+sec.color+'" opacity="0.15"/>' +
        '<text x="'+cx+'" y="'+(PAD_Y - 10)+'" text-anchor="middle" font-size="11" font-weight="700" fill="'+sec.color+'">'+sec.name+'</text>'
      );
    });

    // Stall dots
    SECTIONS.forEach(function (sec, ci) {
      var sectionStalls = groups[sec.name] || [];
      sectionStalls.forEach(function (s, ri) {
        var cx = PAD_X + ci * COL_W + COL_W / 2;
        var cy = PAD_Y + LEGEND_H + ri * ROW_H;
        var fill = STATUS_COLOR[s.status] || '#94a3b8';

        // Payment ring color (collector/supervisor only)
        var ringColor = '';
        if ((_role === 'collector' || _role === 'supervisor') && s.vendorId) {
          var ps = stallPaymentStatus(s.vendorId);
          if      (ps === 'Overdue')       ringColor = '#dc2626';
          else if (ps === 'Unpaid')        ringColor = '#f97316';
          else if (ps === 'Partially Paid')ringColor = '#eab308';
          else if (ps === 'Paid')          ringColor = '#16a34a';
        }

        svgParts.push(
          '<g class="stall-dot-g" data-id="'+s.id+'" style="cursor:pointer;">' +
          /* outer payment ring */
          (ringColor ? '<circle cx="'+cx+'" cy="'+cy+'" r="'+(DOT_R+4)+'" fill="none" stroke="'+ringColor+'" stroke-width="2.5" stroke-dasharray="4 2"/>' : '') +
          /* main dot */
          '<circle cx="'+cx+'" cy="'+cy+'" r="'+DOT_R+'" fill="'+fill+'" stroke="#fff" stroke-width="2" class="stall-dot"/>' +
          /* stall number label */
          '<text x="'+cx+'" y="'+(cy+4)+'" text-anchor="middle" font-size="9" font-weight="700" fill="#fff" pointer-events="none">'+escHtml(s.number)+'</text>' +
          /* tooltip rect (shown on hover via CSS) */
          '<title>'+escHtml(s.number)+' – '+escHtml(s.section)+'</title>' +
          '</g>'
        );
      });
    });

    svgParts.push('</svg>');

    // Legend
    var legendHtml =
      '<div class="map-legend">' +
      '<span class="legend-item"><span class="legend-dot" style="background:#22c55e;"></span>Available</span>' +
      '<span class="legend-item"><span class="legend-dot" style="background:#ef4444;"></span>Occupied</span>' +
      '<span class="legend-item"><span class="legend-dot" style="background:#eab308;"></span>Reserved</span>' +
      ((_role==='collector'||_role==='supervisor') ?
        '<span class="legend-item"><span class="legend-dot" style="border:2px solid #dc2626;background:transparent;width:12px;height:12px;border-radius:50%;display:inline-block;"></span>Overdue</span>' +
        '<span class="legend-item"><span class="legend-dot" style="border:2px solid #f97316;background:transparent;width:12px;height:12px;border-radius:50%;display:inline-block;"></span>Unpaid</span>'
        : '') +
      '</div>';

    // Filters
    var sections = SECTIONS.map(function (s) { return s.name; });
    var filterHtml =
      '<div class="map-filters" style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">' +
      '<select id="mapSectionFilter" class="form-input" style="width:160px;" onchange="StallMap.setFilter(\'section\',this.value)">' +
        '<option value="">All Sections</option>' +
        sections.map(function(s){ return '<option value="'+s+'"'+(s===_currentFilter.section?' selected':'')+'>'+s+'</option>'; }).join('') +
      '</select>' +
      '<select id="mapStatusFilter" class="form-input" style="width:140px;" onchange="StallMap.setFilter(\'status\',this.value)">' +
        '<option value="">All Statuses</option>' +
        ['Available','Occupied','Reserved'].map(function(s){ return '<option value="'+s+'"'+(s===_currentFilter.status?' selected':'')+'>'+s+'</option>'; }).join('') +
      '</select>' +
      '</div>';

    container.innerHTML = filterHtml + svgParts.join('') + legendHtml;

    // Attach click handlers
    container.querySelectorAll('.stall-dot-g').forEach(function (g) {
      g.addEventListener('click', function () {
        var sid = g.getAttribute('data-id');
        showDetail(sid, stalls, vendors, bills, today);
        if (_onStallClick) _onStallClick(sid);
      });
    });

    // Count badges
    var countEl = document.getElementById('mapCountBadges');
    if (countEl) {
      var avCount = stalls.filter(function(s){ return s.status==='Available'; }).length;
      var ocCount = stalls.filter(function(s){ return s.status==='Occupied'; }).length;
      var reCount = stalls.filter(function(s){ return s.status==='Reserved'; }).length;
      countEl.innerHTML =
        '<span class="map-count-badge map-count-green">'+avCount+' Available</span>' +
        '<span class="map-count-badge map-count-red">'+ocCount+' Occupied</span>' +
        '<span class="map-count-badge map-count-yellow">'+reCount+' Reserved</span>';
    }
  }

  function setFilter(key, val) {
    _currentFilter[key] = val;
    render();
  }

  function showDetail(stallId, stalls, vendors, bills, today) {
    var panel = document.getElementById(_panelId);
    if (!panel) return;
    var s = stalls.find(function (x) { return x.id === stallId; });
    if (!s) return;

    var v   = s.vendorId ? vendors.find(function (x) { return x.id === s.vendorId; }) : null;
    var clr = STATUS_COLOR[s.status] || '#94a3b8';
    var stCls = s.status==='Occupied' ? 'badge-occupied' : s.status==='Reserved' ? 'badge-warning' : 'badge-active';

    var html = '<div class="map-detail-inner">';
    html += '<div class="map-detail-header" style="border-left:4px solid '+clr+';">';
    html += '<span class="map-detail-code">'+escHtml(s.number)+'</span>';
    html += '<span class="badge '+stCls+'" style="margin-left:8px;">'+escHtml(s.status)+'</span>';
    html += '</div>';
    html += mapDr('Section',    s.section);
    html += mapDr('Size',       s.length+'m × '+s.width+'m');
    html += mapDr('Monthly Rate', formatPeso(s.rate));

    // Role-gated vendor info
    if (_role !== 'public') {
      html += '<hr style="margin:10px 0;border:none;border-top:1px solid var(--border);">';
      html += mapDr('Vendor',    v ? escHtml(v.name) : '—');
      if (_role === 'supervisor' || _role === 'collector') {
        html += mapDr('Shop Type',   v ? escHtml(v.shopType||'—') : '—');
        html += mapDr('Contact',     v ? escHtml(v.contact||'—') : '—');

        if (v) {
          // Payment status
          var ps = stallPaymentStatus(v.id);
          var psCls = ps==='Paid'?'badge-active': ps==='Overdue'?'badge-inactive': ps==='Unpaid'?'badge-pending':'badge-warning';
          html += '<div class="map-detail-row"><span class="map-detail-label">Payment</span><span class="map-detail-value"><span class="badge '+psCls+'">'+ps+'</span></span></div>';

          // Outstanding balance
          var vBills = bills.filter(function(b){ return b.vendorId===v.id && b.status!=='Paid'; });
          var balance = vBills.reduce(function(sum,b){ return sum+(b.amount-b.paid); },0);
          if (balance > 0) html += mapDr('Balance Due', '<span style="color:#dc2626;font-weight:700;">'+formatPeso(balance)+'</span>');
        }

        if (_role === 'supervisor') {
          html += mapDr('Lease Start', v ? escHtml(v.leaseStart||'—') : '—');
          html += mapDr('Lease End',   v ? escHtml(v.leaseEnd||'—') : '—');
          if (v && v.leaseEnd) {
            var ls = leaseStatus(v.leaseEnd);
            var lsCls = ls==='Active'?'badge-active':ls==='Expiring Soon'?'badge-warning':'badge-inactive';
            html += '<div class="map-detail-row"><span class="map-detail-label">Lease Status</span><span class="map-detail-value"><span class="badge '+lsCls+'">'+ls+'</span></span></div>';
          }
        }
      }
    }

    html += '</div>';
    panel.innerHTML = html;
    panel.style.display = 'block';
  }

  function mapDr(label, val) {
    return '<div class="map-detail-row"><span class="map-detail-label">'+label+'</span><span class="map-detail-value">'+val+'</span></div>';
  }

  function refreshCounts() {
    var stalls = dbGet(KEYS.stalls, SEED_STALLS);
    var countEl = document.getElementById('mapCountBadges');
    if (!countEl) return;
    var avCount = stalls.filter(function(s){ return s.status==='Available'; }).length;
    var ocCount = stalls.filter(function(s){ return s.status==='Occupied'; }).length;
    var reCount = stalls.filter(function(s){ return s.status==='Reserved'; }).length;
    countEl.innerHTML =
      '<span class="map-count-badge map-count-green">'+avCount+' Available</span>' +
      '<span class="map-count-badge map-count-red">'+ocCount+' Occupied</span>' +
      '<span class="map-count-badge map-count-yellow">'+reCount+' Reserved</span>';
  }

  return { init: init, render: render, setFilter: setFilter, refreshCounts: refreshCounts };

})();
