// Public Leaflet stall directory aligned to the supplied market site-plan image.
var StallMap = (function () {
  var PLAN_WIDTH = 1252;
  var PLAN_HEIGHT = 594;
  var MARKET_BOUNDS = null;
  var STATUS_CLASS = {
    'Available': 'available',
    'Occupied': 'occupied',
    'Reserved': 'reserved',
    'For Application': 'for-application',
    'Maintenance': 'maintenance'
  };
  var _containerId = 'stallMapContainer';
  var _panelId = 'stallDetailPanel';
  var _stalls = [];
  var _map = null;
  var _markers = [];
  var _filter = { section: '', status: '' };
  var _selectedId = null;
  var _options = {};

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (char) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char];
    });
  }

  function init(options) {
    options = options || {};
    _options = options;
    _containerId = options.containerId || _containerId;
    _panelId = options.detailPanelId || _panelId;
    _stalls = Array.isArray(options.stalls) ? options.stalls.slice() : [];
    _filter = { section: '', status: '' };
    var container = document.getElementById(_containerId);
    if (!container) return;
    if (!window.L) {
      container.innerHTML = '<div class="map-offline-fallback"><p class="map-load-error">Interactive stall selection is unavailable offline. Use this saved market plan to view the stall layout.</p><img src="/image/market-stall-plan-clean.png" alt="Minglanilla Public Market stall plan" loading="eager"/><p class="map-image-caption">Saved market plan. Connect to the network to view live stall availability and select a stall.</p></div>';
      return;
    }
    MARKET_BOUNDS = L.latLngBounds([0, 0], [PLAN_HEIGHT, PLAN_WIDTH]);

    container.innerHTML = '<div class="map-toolbar"><label>Section<select id="mapSectionFilter" aria-label="Filter stalls by section"><option value="">All sections</option></select></label><label>Status<select id="mapStatusFilter" aria-label="Filter stalls by status"><option value="">All statuses</option><option>Available</option><option>Occupied</option><option>Reserved</option><option>For Application</option><option>Maintenance</option></select></label><span class="map-zoom-hint">Use + / − or pinch to zoom</span></div><div id="marketLeafletMap" role="region" aria-label="Zoomable Minglanilla Public Market site plan"></div><p class="map-image-caption">Stall dots follow the supplied market site plan and current stall records.</p><div class="map-legend" aria-label="Stall status legend"><span class="legend-item"><i class="legend-dot available"></i>Available</span><span class="legend-item"><i class="legend-dot occupied"></i>Occupied</span><span class="legend-item"><i class="legend-dot reserved"></i>Reserved</span><span class="legend-item"><i class="legend-dot for-application"></i>For application</span><span class="legend-item"><i class="legend-dot maintenance"></i>Maintenance</span></div>';

    var sections = Array.from(new Set(_stalls.map(function (stall) { return stall.section; }).filter(Boolean))).sort();
    var sectionSelect = document.getElementById('mapSectionFilter');
    sections.forEach(function (section) {
      var option = document.createElement('option'); option.value = section; option.textContent = section;
      sectionSelect.appendChild(option);
    });
    sectionSelect.addEventListener('change', function () { _filter.section = sectionSelect.value; renderMarkers(); });
    document.getElementById('mapStatusFilter').addEventListener('change', function (event) { _filter.status = event.target.value; renderMarkers(); });

    if (_map) _map.remove();
    _map = L.map('marketLeafletMap', {
      crs: L.CRS.Simple,
      center: [PLAN_HEIGHT / 2, PLAN_WIDTH / 2],
      zoom: 0,
      minZoom: -3,
      maxZoom: 2,
      maxBounds: MARKET_BOUNDS,
      maxBoundsViscosity: 1,
      zoomControl: true,
      scrollWheelZoom: true,
      doubleClickZoom: true,
      touchZoom: true,
      keyboard: true,
      zoomSnap: 0.25
    });
    L.imageOverlay('/image/market-stall-plan-clean.png', MARKET_BOUNDS).addTo(_map);
    _map.setMaxBounds(MARKET_BOUNDS);
    _map.fitBounds(MARKET_BOUNDS);
    _map.on('zoomend', resizeMarkers);
    renderMarkers();
    renderCounts();
    showEmptyDetails();
    if (['supervisor','staff'].includes(_options.role) && _options.onAddLocation) {
      _map.on('click', function (event) {
        var x=event.latlng.lng, y=PLAN_HEIGHT-event.latlng.lat;
        var blocks=[{left:35,right:470,top:120,bottom:310,section:'West Block'},{left:515,right:760,top:115,bottom:325,section:'Central Block'},{left:815,right:1240,top:120,bottom:290,section:'East Block'}];
        var block=blocks.find(function(area){return x>=area.left&&x<=area.right&&y>=area.top&&y<=area.bottom;});
        if(!block){if(_options.onAddLocationError)_options.onAddLocationError('Click inside one of the three stall blocks on the map.');return;}
        var occupied=_markers.some(function(marker){var p=marker.getLatLng();return Math.hypot(p.lng-x,(PLAN_HEIGHT-p.lat)-y)<26;});
        if(occupied){if(_options.onAddLocationError)_options.onAddLocationError('That point is too close to an existing stall dot. Choose another spot.');return;}
        _options.onAddLocation({x:Math.round(x),y:Math.round(y),section:block.section});
      });
    }
    var panel = document.getElementById(_panelId);
    panel.addEventListener('click', function (event) {
      var link = event.target.closest('[data-apply-stall]');
      if (!link) return;
      event.preventDefault();
      var stallId = link.getAttribute('data-apply-stall');
      var intent = link.getAttribute('data-apply-intent');
      fetch('/api/session').then(function (response) { return response.ok ? response.json() : null; }).then(function (result) {
        if (result && result.user && result.user.role === 'vendor') {
          window.location.assign('/portal?applyStall=' + encodeURIComponent(stallId));
        } else if (result && result.user) {
          window.location.assign('/portal');
        } else {
          window.location.assign('/html/' + (intent === 'login' ? 'login.html' : 'register.html') + '?stall=' + encodeURIComponent(stallId));
        }
      }).catch(function () {
        window.location.assign('/html/register.html?stall=' + encodeURIComponent(stallId));
      });
    });
    window.setTimeout(function () { if (_map) _map.invalidateSize(); }, 100);
  }

  // Slot centers are aligned to the three stall blocks in the supplied site plan.
  // Existing seed map_x/map_y values (12..52 and 15/35/55) map to five representative
  // columns and three rows; new records without a position use the next open dot slot.
  function positionStalls() {
    var left = { x: [69, 116, 173, 220, 278, 325, 389, 436], y: [169, 225, 281] };
    var middle = { x: [546, 593, 641, 688, 737], y: [138, 194, 251, 297] };
    var right = { x: [840, 887, 943, 990, 1060, 1108, 1165, 1212], y: [144, 202, 258] };
    var slots = [];
    [left, middle, right].forEach(function (block) {
      block.y.forEach(function (y) { block.x.forEach(function (x) { slots.push({ x: x, y: y }); }); });
    });
    var positioned = {}, used = {};
    _stalls.slice().sort(function (a, b) { return String(a.id).localeCompare(String(b.id)); }).forEach(function (stall) {
      var x = Number(stall.mapX), y = Number(stall.mapY), point = null;
      if (x > 0 && x <= 100 && y > 0 && y <= 100) {
        var col = Math.max(0, Math.min(4, Math.round((x - 12) / 10)));
        var row = Math.max(0, Math.min(2, Math.round((y - 15) / 20)));
        var legacyX = [69, 325, 641, 943, 1212][col];
        var legacyY = col < 2 ? left.y[row] : col === 2 ? middle.y[row] : right.y[row];
        point = { x: legacyX, y: legacyY };
      } else if (x > 0 && x < PLAN_WIDTH && y > 0 && y < PLAN_HEIGHT) {
        point = { x: x, y: y };
      }
      if (point && !used[point.x + ':' + point.y]) {
        positioned[stall.id] = point;
        used[point.x + ':' + point.y] = true;
      }
    });
    var freeSlots = slots.filter(function (slot) { return !used[slot.x + ':' + slot.y]; });
    _stalls.slice().sort(function (a, b) { return String(a.id).localeCompare(String(b.id)); }).forEach(function (stall) {
      if (positioned[stall.id]) return;
      var next = freeSlots.shift();
      if (!next) return;
      positioned[stall.id] = next;
    });
    return positioned;
  }

  function filteredStalls() {
    return _stalls.filter(function (stall) {
      return (!_filter.section || stall.section === _filter.section) && (!_filter.status || stall.status === _filter.status);
    });
  }

  function markerSize() {
    return Math.max(12, Math.min(28, 14 + Math.round((_map.getZoom() + 0.5) * 5)));
  }

  function iconFor(stall) {
    var size = markerSize();
    var status = STATUS_CLASS[stall.status] || 'maintenance';
    var selected = stall.id === _selectedId ? ' is-selected' : '';
    var label = 'Stall ' + stall.number + ', ' + stall.status + '. Select for details.';
    return L.divIcon({
      className: 'stall-marker-shell',
      html: '<span class="stall-marker-dot ' + status + selected + '" style="--dot-size:' + size + 'px"><span class="stall-marker-number">' + esc(stall.number) + '</span></span>',
      iconSize: [size, size],
      iconAnchor: [size / 2, size / 2]
    });
  }

  function renderMarkers() {
    if (!_map) return;
    _markers.forEach(function (marker) { _map.removeLayer(marker); });
    _markers = [];
    var positions = positionStalls();
    filteredStalls().forEach(function (stall) {
      var label = 'Stall ' + stall.number + ', ' + stall.status + ', ' + stall.section + '. Select for details.';
      var point = positions[stall.id];
      if (!point) return;
      var marker = L.marker([PLAN_HEIGHT - point.y, point.x], {
        icon: iconFor(stall),
        stallId: stall.id,
        keyboard: true,
        title: label,
        alt: label,
        riseOnHover: true
      }).addTo(_map);
      marker.on('click', function () {
        _selectedId = stall.id;
        _markers.forEach(function (item) {
          var selectedStall = _stalls.find(function (candidate) { return candidate.id === item.options.stallId; });
          if (selectedStall) item.setIcon(iconFor(selectedStall));
        });
        showDetail(stall);
        if (_options.onStallClick) _options.onStallClick(stall.id);
      });
      _markers.push(marker);
    });
    if (_selectedId && !filteredStalls().some(function (stall) { return stall.id === _selectedId; })) {
      _selectedId = null;
      showEmptyDetails();
    }
  }

  function resizeMarkers() {
    _markers.forEach(function (marker) {
      var stall = _stalls.find(function (item) { return item.id === marker.options.stallId; });
      if (stall) marker.setIcon(iconFor(stall));
    });
  }

  function renderCounts() {
    var countEl = document.getElementById('mapCountBadges');
    if (!countEl) return;
    var counts = { Available: 0, Occupied: 0, Reserved: 0, 'For Application': 0, Maintenance: 0 };
    _stalls.forEach(function (stall) { if (Object.prototype.hasOwnProperty.call(counts, stall.status)) counts[stall.status] += 1; });
    countEl.innerHTML = '<span class="map-count-badge map-count-green">' + counts.Available + ' Available</span>' +
      '<span class="map-count-badge map-count-red">' + counts.Occupied + ' Occupied</span>' +
      '<span class="map-count-badge map-count-yellow">' + counts.Reserved + ' Reserved</span>' +
      '<span class="map-count-badge map-count-blue">' + counts['For Application'] + ' For application</span>' +
      '<span class="map-count-badge map-count-gray">' + counts.Maintenance + ' Maintenance</span>';
  }

  function showEmptyDetails() {
    var panel = document.getElementById(_panelId);
    if (!panel) return;
    var signin = !_options.role || _options.role === 'public' ? '<a class="map-signin-link" href="/html/login.html">Already have an account? Sign in</a>' : '';
    panel.innerHTML = '<div class="map-empty-state"><span class="map-empty-icon" aria-hidden="true"><i class="ri-map-pin-2-line"></i></span><p class="eyebrow">STALL DETAILS</p><h3>Choose a stall dot</h3><p>Availability, stall size, and monthly rate will appear here. Select an available stall to apply.</p>' + signin + '</div>';
  }

  function showDetail(stall) {
    var panel = document.getElementById(_panelId);
    if (!panel) return;
    panel.dataset.stallId = stall.id;
    var status = STATUS_CLASS[stall.status] || 'maintenance';
    panel.innerHTML = '<div class="map-detail-inner"><p class="eyebrow">STALL DETAILS</p>' +
      '<div class="map-detail-header"><span class="map-detail-code">' + esc(stall.number) + '</span><span class="map-status-pill ' + status + '">' + esc(stall.status) + '</span></div>' +
      '<div class="map-detail-row"><span class="map-detail-label">Market section</span><strong class="map-detail-value">' + esc(stall.section) + '</strong></div>' +
      '<div class="map-detail-row"><span class="map-detail-label">Stall size</span><strong class="map-detail-value">' + esc(stall.length) + ' m × ' + esc(stall.width) + ' m</strong></div>' +
      '<div class="map-detail-row"><span class="map-detail-label">Monthly rate</span><strong class="map-detail-value">₱' + Number(stall.rate || 0).toLocaleString('en-PH', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '</strong></div>' +
      '<p class="map-detail-help">This stall is marked on the supplied Minglanilla Public Market plan.</p>' +
      (stall.status === 'Available' ? (_options.role === 'vendor' ? (_options.canApply === false ? '<p class="map-detail-help">' + esc(_options.applyUnavailableMessage || 'You already have a stall application or assignment.') + '</p>' : '<div class="map-apply-actions"><button class="btn-primary" type="button" data-action="apply-stall" data-id="' + esc(stall.id) + '">Apply for this stall</button></div>') : (!_options.role || _options.role === 'public' ? '<div class="map-apply-actions"><a class="btn-primary" href="/html/register.html?stall=' + encodeURIComponent(stall.id) + '" data-apply-stall="' + esc(stall.id) + '" data-apply-intent="register">Apply for this stall</a><a class="map-signin-link" href="/html/login.html?stall=' + encodeURIComponent(stall.id) + '" data-apply-stall="' + esc(stall.id) + '" data-apply-intent="login">Already have an account? Sign in</a></div>' : '')) : '') + '</div>';
    fetch('/api/public/stalls/' + encodeURIComponent(stall.id) + '/photos').then(function(r){return r.ok?r.json():null;}).then(function(result){
      if(!result||!result.data||panel.dataset.stallId!==stall.id||!result.data.length)return;
      var gallery='<section class="map-stall-photos"><h4>Stall photos</h4><div>' + result.data.map(function(photo){return '<figure><img src="' + esc(photo.url) + '" alt="' + esc(photo.caption||('Photo of stall '+stall.number)) + '" loading="lazy">' + (photo.caption?'<figcaption>'+esc(photo.caption)+'</figcaption>':'') + (_options.canManage?'<div class="map-stall-photo-actions"><button class="portal-button danger" type="button" data-action="remove-stall-photo" data-id="'+esc(photo.id)+'" data-stall-id="'+esc(stall.id)+'" aria-label="Remove photo of stall '+esc(stall.number)+'">Remove photo</button></div>':'') + '</figure>';}).join('') + '</div></section>';
      panel.querySelector('.map-detail-inner')?.insertAdjacentHTML('beforeend',gallery);
    }).catch(function(){});
  }

  function updateStalls(stalls) {
    if (!Array.isArray(stalls)) return;
    _stalls = stalls.slice();
    renderMarkers();
    renderCounts();
    // Preserve the selected detail DOM during background refreshes. Rebuilding it
    // every few seconds discards file selections and any partially entered edits.
  }

  return { init: init, updateStalls: updateStalls };
})();
