// ================================================
// PMSVS - Shared Application State & Utilities
// Minglanilla Public Market Stall Vendor System
// ================================================

// ---- Storage Keys ----
const KEYS = {
  users:            'pmsvs_users',
  session:          'pmsvs_session',
  stalls:           'pmsvs_stalls',
  vendors:          'pmsvs_vendors',
  payments:         'pmsvs_payments',
  bills:            'pmsvs_bills',
  collectors:       'pmsvs_collectors',
  utilities:        'pmsvs_utilities',
  violations:       'pmsvs_violations',
  leases:           'pmsvs_leases',
  notifications:    'pmsvs_notifications',
  audit_logs:       'pmsvs_audit_logs',
  vendor_ids:       'pmsvs_vendor_ids',
  receipts:         'pmsvs_receipts',
  daily_reports:    'pmsvs_daily_reports',
  vendor_reports:   'pmsvs_vendor_reports',
  utility_rates:    'pmsvs_utility_rates',
  violation_types:  'pmsvs_violation_types',
  notif_settings:   'pmsvs_notif_settings'
};

// ---- Default seed data ----
const SEED_USERS = [
  { id:'U-001', name:'Perez Visor',    username:'perezvisor',   password:'perez123',  role:'supervisor', status:'Active', createdAt:'2026-01-01', contact:'0912-001-0001', email:'perez@market.gov.ph',   address:'Minglanilla, Cebu' },
  { id:'U-002', name:'Jet Collector',  username:'jetcollector', password:'jet123',    role:'collector',  status:'Active', createdAt:'2026-01-01', contact:'0912-001-0002', email:'jet@market.gov.ph',     address:'Minglanilla, Cebu' },
  { id:'U-003', name:'Gimang Vendor',  username:'gimangvendor', password:'gimang123', role:'vendor',     status:'Active', createdAt:'2026-01-01', contact:'0912-111-2222', email:'genemark@mail.com',     address:'Cebu City' },
  { id:'U-004', name:'Ana Staff',      username:'anastaff',     password:'ana123',    role:'staff',      status:'Active', createdAt:'2026-01-01', contact:'0912-001-0004', email:'ana@market.gov.ph',     address:'Minglanilla, Cebu' },
  { id:'U-005', name:'Nikka Vendor2',  username:'nikkavendor',  password:'nikka123',  role:'vendor',     status:'Active', createdAt:'2026-01-15', contact:'0934-333-4444', email:'nikka@mail.com',        address:'Talisay City' }
];

const SEED_STALLS = [
  { id:'STL-001', number:'A-01', section:'Wet Section',       length:3, width:3, rate:150, status:'Occupied',  vendorId:'VND-001', map_x:12,  map_y:15 },
  { id:'STL-002', number:'A-02', section:'Wet Section',       length:3, width:3, rate:150, status:'Occupied',  vendorId:'VND-002', map_x:22,  map_y:15 },
  { id:'STL-003', number:'A-03', section:'Wet Section',       length:3, width:3, rate:150, status:'Occupied',  vendorId:'VND-003', map_x:32,  map_y:15 },
  { id:'STL-004', number:'B-01', section:'Dry Section',       length:3, width:3, rate:120, status:'Available', vendorId:null,      map_x:12,  map_y:35 },
  { id:'STL-005', number:'B-02', section:'Dry Section',       length:3, width:3, rate:120, status:'Occupied',  vendorId:'VND-004', map_x:22,  map_y:35 },
  { id:'STL-006', number:'B-03', section:'Dry Section',       length:3, width:3, rate:120, status:'Available', vendorId:null,      map_x:32,  map_y:35 },
  { id:'STL-007', number:'C-01', section:'Cooked Food',       length:4, width:3, rate:200, status:'Occupied',  vendorId:'VND-005', map_x:12,  map_y:55 },
  { id:'STL-008', number:'C-02', section:'Cooked Food',       length:4, width:3, rate:200, status:'Occupied',  vendorId:'VND-006', map_x:22,  map_y:55 },
  { id:'STL-009', number:'D-01', section:'Vegetable Section', length:3, width:3, rate:100, status:'Occupied',  vendorId:'VND-001', map_x:42,  map_y:15 },
  { id:'STL-010', number:'D-02', section:'Vegetable Section', length:3, width:3, rate:100, status:'Available', vendorId:null,      map_x:52,  map_y:15 },
  { id:'STL-011', number:'E-01', section:'Dry Section',       length:3, width:3, rate:120, status:'Reserved',  vendorId:null,      map_x:42,  map_y:35 },
  { id:'STL-012', number:'E-02', section:'Cooked Food',       length:4, width:3, rate:200, status:'Available', vendorId:null,      map_x:52,  map_y:55 }
];

const SEED_VENDORS = [
  { id:'VND-001', name:'Genemark Reyes',    contact:'0912-111-2222', email:'genemark@mail.com', address:'Cebu City',    shopType:'Fish & Seafood',   stallId:'STL-001', status:'Active',   userId:'U-003', idStatus:'Approved', leaseStart:'2026-01-01', leaseEnd:'2026-12-31' },
  { id:'VND-002', name:'Uyus Bebe Cruz',    contact:'0923-222-3333', email:'uyus@mail.com',     address:'Minglanilla',  shopType:'Vegetables',       stallId:'STL-002', status:'Active',   userId:null,    idStatus:'Approved', leaseStart:'2026-02-01', leaseEnd:'2026-12-31' },
  { id:'VND-003', name:'Nikka Deleon',      contact:'0934-333-4444', email:'nikka@mail.com',    address:'Talisay City', shopType:'Dry Goods',        stallId:'STL-003', status:'Active',   userId:'U-005', idStatus:'Approved', leaseStart:'2026-01-15', leaseEnd:'2026-12-31' },
  { id:'VND-004', name:'Perez Enterprises', contact:'0945-444-5555', email:'perez@mail.com',    address:'Naga, Cebu',   shopType:'General Merchandise', stallId:'STL-005', status:'Active', userId:null, idStatus:'Approved', leaseStart:'2026-03-01', leaseEnd:'2026-12-31' },
  { id:'VND-005', name:'Haystt Kapoya',     contact:'0956-555-6666', email:'haystt@mail.com',   address:'Carcar City',  shopType:'Cooked Food',      stallId:'STL-007', status:'Active',   userId:null,    idStatus:'Approved', leaseStart:'2026-01-01', leaseEnd:'2026-12-31' },
  { id:'VND-006', name:'Don Rikko Foods',   contact:'0967-666-7777', email:'donrikko@mail.com', address:'Minglanilla',  shopType:'Cooked Food',      stallId:'STL-008', status:'Inactive', userId:null,    idStatus:'Approved', leaseStart:'2026-01-01', leaseEnd:'2026-06-30' },
  { id:'VND-007', name:'Maria Santos',      contact:'0978-777-8888', email:'maria@mail.com',    address:'Minglanilla',  shopType:'Poultry',          stallId:null,      status:'Active',   userId:null,    idStatus:'Pending',  leaseStart:null,         leaseEnd:null }
];

const SEED_LEASES = [
  { id:'LS-001', vendorId:'VND-001', stallId:'STL-001', startDate:'2026-01-01', endDate:'2026-12-31', monthlyRate:150, status:'Active',   renewalRequested:false, createdBy:'U-001', createdAt:'2026-01-01', notes:'' },
  { id:'LS-002', vendorId:'VND-002', stallId:'STL-002', startDate:'2026-02-01', endDate:'2026-12-31', monthlyRate:150, status:'Active',   renewalRequested:false, createdBy:'U-001', createdAt:'2026-02-01', notes:'' },
  { id:'LS-003', vendorId:'VND-003', stallId:'STL-003', startDate:'2026-01-15', endDate:'2026-12-31', monthlyRate:150, status:'Active',   renewalRequested:false, createdBy:'U-001', createdAt:'2026-01-15', notes:'' },
  { id:'LS-004', vendorId:'VND-004', stallId:'STL-005', startDate:'2026-03-01', endDate:'2026-12-31', monthlyRate:120, status:'Active',   renewalRequested:false, createdBy:'U-001', createdAt:'2026-03-01', notes:'' },
  { id:'LS-005', vendorId:'VND-005', stallId:'STL-007', startDate:'2026-01-01', endDate:'2026-12-31', monthlyRate:200, status:'Active',   renewalRequested:false, createdBy:'U-001', createdAt:'2026-01-01', notes:'' },
  { id:'LS-006', vendorId:'VND-006', stallId:'STL-008', startDate:'2026-01-01', endDate:'2026-06-30', monthlyRate:200, status:'Expired',  renewalRequested:false, createdBy:'U-001', createdAt:'2026-01-01', notes:'Lease expired, not renewed.' }
];

const SEED_BILLS = [
  { id:'BL-001', vendorId:'VND-001', stallId:'STL-001', type:'Rent', period:'2026-10', dueDate:'2026-10-15', amount:150, paid:150, status:'Paid',           createdAt:'2026-10-01' },
  { id:'BL-002', vendorId:'VND-002', stallId:'STL-002', type:'Rent', period:'2026-10', dueDate:'2026-10-15', amount:150, paid:0,   status:'Overdue',         createdAt:'2026-10-01' },
  { id:'BL-003', vendorId:'VND-003', stallId:'STL-003', type:'Rent', period:'2026-10', dueDate:'2026-10-15', amount:150, paid:100, status:'Partially Paid',  createdAt:'2026-10-01' },
  { id:'BL-004', vendorId:'VND-004', stallId:'STL-005', type:'Rent', period:'2026-10', dueDate:'2026-10-15', amount:120, paid:120, status:'Paid',            createdAt:'2026-10-01' },
  { id:'BL-005', vendorId:'VND-005', stallId:'STL-007', type:'Rent', period:'2026-10', dueDate:'2026-10-15', amount:200, paid:0,   status:'Unpaid',          createdAt:'2026-10-01' },
  { id:'BL-006', vendorId:'VND-001', stallId:'STL-001', type:'Rent', period:'2026-09', dueDate:'2026-09-15', amount:150, paid:150, status:'Paid',            createdAt:'2026-09-01' },
  { id:'BL-007', vendorId:'VND-002', stallId:'STL-002', type:'Rent', period:'2026-09', dueDate:'2026-09-15', amount:150, paid:150, status:'Paid',            createdAt:'2026-09-01' },
  { id:'BL-008', vendorId:'VND-001', stallId:'STL-001', type:'Market Fee', period:'2026-10', dueDate:'2026-10-31', amount:50, paid:50, status:'Paid',        createdAt:'2026-10-01' },
  { id:'BL-009', vendorId:'VND-003', stallId:'STL-003', type:'Market Fee', period:'2026-10', dueDate:'2026-10-31', amount:50, paid:0,  status:'Unpaid',      createdAt:'2026-10-01' }
];

const SEED_PAYMENTS = [
  { id:'PAY-001', billId:'BL-001', vendorId:'VND-001', collectorId:'CT-001', amount:150, method:'Cash',          ref:'REC-001',  date:'2026-10-05', time:'7:05 AM',  stall:'A-01', type:'Rent',       status:'Confirmed', proofFile:null, receiptId:'RCP-001' },
  { id:'PAY-002', billId:'BL-003', vendorId:'VND-003', collectorId:'CT-001', amount:100, method:'Cash',          ref:'REC-002',  date:'2026-10-05', time:'7:12 AM',  stall:'A-03', type:'Rent',       status:'Confirmed', proofFile:null, receiptId:'RCP-002' },
  { id:'PAY-003', billId:'BL-004', vendorId:'VND-004', collectorId:'CT-002', amount:120, method:'Cash',          ref:'REC-003',  date:'2026-10-05', time:'7:20 AM',  stall:'B-02', type:'Rent',       status:'Confirmed', proofFile:null, receiptId:'RCP-003' },
  { id:'PAY-004', billId:'BL-006', vendorId:'VND-001', collectorId:'CT-001', amount:150, method:'Cash',          ref:'REC-004',  date:'2026-09-10', time:'8:00 AM',  stall:'A-01', type:'Rent',       status:'Confirmed', proofFile:null, receiptId:'RCP-004' },
  { id:'PAY-005', billId:'BL-007', vendorId:'VND-002', collectorId:'CT-002', amount:150, method:'GCash',         ref:'GC-12345', date:'2026-09-11', time:'9:30 AM',  stall:'A-02', type:'Rent',       status:'Confirmed', proofFile:null, receiptId:'RCP-005' },
  { id:'PAY-006', billId:'BL-008', vendorId:'VND-001', collectorId:'CT-001', amount:50,  method:'Cash',          ref:'REC-006',  date:'2026-10-06', time:'8:30 AM',  stall:'A-01', type:'Market Fee', status:'Confirmed', proofFile:null, receiptId:'RCP-006' },
  { id:'PAY-007', billId:'BL-005', vendorId:'VND-005', collectorId:'CT-001', amount:0,   method:'GCash',         ref:'GC-99001', date:'2026-10-20', time:'10:00 AM', stall:'C-01', type:'Rent',       status:'Pending',   proofFile:null, receiptId:null }
];

const SEED_RECEIPTS = [
  { id:'RCP-001', paymentId:'PAY-001', receiptNo:'OR-2026-0001', vendorId:'VND-001', vendorName:'Genemark Reyes', stallNo:'A-01', billId:'BL-001', billType:'Rent', period:'2026-10', amount:150, method:'Cash', ref:'REC-001', collectorId:'CT-001', collectorName:'Roberto Garcia', date:'2026-10-05', time:'7:05 AM', voided:false, voidReason:'' },
  { id:'RCP-002', paymentId:'PAY-002', receiptNo:'OR-2026-0002', vendorId:'VND-003', vendorName:'Nikka Deleon',   stallNo:'A-03', billId:'BL-003', billType:'Rent', period:'2026-10', amount:100, method:'Cash', ref:'REC-002', collectorId:'CT-001', collectorName:'Roberto Garcia', date:'2026-10-05', time:'7:12 AM', voided:false, voidReason:'' },
  { id:'RCP-003', paymentId:'PAY-003', receiptNo:'OR-2026-0003', vendorId:'VND-004', vendorName:'Perez Enterprises', stallNo:'B-02', billId:'BL-004', billType:'Rent', period:'2026-10', amount:120, method:'Cash', ref:'REC-003', collectorId:'CT-002', collectorName:'Ana Reyes', date:'2026-10-05', time:'7:20 AM', voided:false, voidReason:'' },
  { id:'RCP-004', paymentId:'PAY-004', receiptNo:'OR-2026-0004', vendorId:'VND-001', vendorName:'Genemark Reyes', stallNo:'A-01', billId:'BL-006', billType:'Rent', period:'2026-09', amount:150, method:'Cash', ref:'REC-004', collectorId:'CT-001', collectorName:'Roberto Garcia', date:'2026-09-10', time:'8:00 AM', voided:false, voidReason:'' },
  { id:'RCP-005', paymentId:'PAY-005', receiptNo:'OR-2026-0005', vendorId:'VND-002', vendorName:'Uyus Bebe Cruz', stallNo:'A-02', billId:'BL-007', billType:'Rent', period:'2026-09', amount:150, method:'GCash', ref:'GC-12345', collectorId:'CT-002', collectorName:'Ana Reyes', date:'2026-09-11', time:'9:30 AM', voided:false, voidReason:'' },
  { id:'RCP-006', paymentId:'PAY-006', receiptNo:'OR-2026-0006', vendorId:'VND-001', vendorName:'Genemark Reyes', stallNo:'A-01', billId:'BL-008', billType:'Market Fee', period:'2026-10', amount:50, method:'Cash', ref:'REC-006', collectorId:'CT-001', collectorName:'Roberto Garcia', date:'2026-10-06', time:'8:30 AM', voided:false, voidReason:'' }
];

const SEED_COLLECTORS = [
  { id:'CT-001', name:'Roberto Garcia', position:'Market Collector', contact:'0912-345-6789', status:'Active', userId:'U-002' },
  { id:'CT-002', name:'Ana Reyes',      position:'Market Collector', contact:'0923-456-7890', status:'Active', userId:null }
];

const SEED_UTILITIES = [
  { id:'UTL-001', type:'Water',       vendorId:'VND-001', stallId:'STL-001', period:'2026-10', dueDate:'2026-10-20', prevReading:120, currReading:132, usage:12, rate:25, amount:300,  paid:300, status:'Paid',           createdAt:'2026-10-01' },
  { id:'UTL-002', type:'Electricity', vendorId:'VND-001', stallId:'STL-001', period:'2026-10', dueDate:'2026-10-20', prevReading:840, currReading:885, usage:45, rate:12, amount:540,  paid:0,   status:'Unpaid',          createdAt:'2026-10-01' },
  { id:'UTL-003', type:'Water',       vendorId:'VND-002', stallId:'STL-002', period:'2026-10', dueDate:'2026-10-20', prevReading:80,  currReading:88,  usage:8,  rate:25, amount:200,  paid:0,   status:'Unpaid',          createdAt:'2026-10-01' },
  { id:'UTL-004', type:'Electricity', vendorId:'VND-003', stallId:'STL-003', period:'2026-10', dueDate:'2026-10-20', prevReading:300, currReading:360, usage:60, rate:12, amount:720,  paid:300, status:'Partially Paid',  createdAt:'2026-10-01' },
  { id:'UTL-005', type:'Water',       vendorId:'VND-004', stallId:'STL-005', period:'2026-10', dueDate:'2026-10-20', prevReading:50,  currReading:60,  usage:10, rate:25, amount:250,  paid:250, status:'Paid',            createdAt:'2026-10-01' },
  { id:'UTL-006', type:'Electricity', vendorId:'VND-005', stallId:'STL-007', period:'2026-10', dueDate:'2026-10-20', prevReading:500, currReading:580, usage:80, rate:12, amount:960,  paid:0,   status:'Unpaid',          createdAt:'2026-10-01' }
];

const SEED_VIOLATIONS = [
  { id:'VIO-001', vendorId:'VND-002', stallId:'STL-002', type:'Unsanitary Stall',       description:'Stall found with accumulated garbage during inspection.', severity:'Minor',    fine:500,  finePaid:0,    status:'Open',         date:'2026-10-05', recordedBy:'Supervisor Perez', resolveNote:'' },
  { id:'VIO-002', vendorId:'VND-003', stallId:'STL-003', type:'Unauthorized Extension', description:'Vendor extended goods beyond assigned stall boundary.',   severity:'Moderate', fine:1000, finePaid:1000, status:'Resolved',     date:'2026-09-20', recordedBy:'Supervisor Perez', resolveNote:'Vendor removed extension and paid fine.' },
  { id:'VIO-003', vendorId:'VND-005', stallId:'STL-007', type:'Late Payment',           description:'Monthly rental not paid within the grace period.',        severity:'Minor',    fine:200,  finePaid:0,    status:'Open',         date:'2026-10-10', recordedBy:'Auto-System',      resolveNote:'' },
  { id:'VIO-004', vendorId:'VND-001', stallId:'STL-001', type:'Noise Violation',        description:'Vendor using amplified speakers during restricted hours.', severity:'Moderate', fine:750,  finePaid:0,    status:'Under Review', date:'2026-10-12', recordedBy:'Supervisor Perez', resolveNote:'' },
  { id:'VIO-005', vendorId:'VND-004', stallId:'STL-005', type:'Expired Permits',        description:'Business permit expired as of Oct 1, 2026.',              severity:'Major',    fine:2000, finePaid:0,    status:'Open',         date:'2026-10-15', recordedBy:'Supervisor Perez', resolveNote:'' }
];

const SEED_VENDOR_IDS = [
  { id:'VID-001', vendorId:'VND-001', userId:'U-003', frontFile:'id_front_sample.jpg', backFile:'id_back_sample.jpg', status:'Approved', reviewedBy:'U-001', reviewedAt:'2026-01-05', remarks:'Valid government ID verified.', submittedAt:'2026-01-03' },
  { id:'VID-002', vendorId:'VND-003', userId:'U-005', frontFile:'id_front_nikka.jpg',  backFile:null,                  status:'Approved', reviewedBy:'U-001', reviewedAt:'2026-01-18', remarks:'Valid postal ID.', submittedAt:'2026-01-16' },
  { id:'VID-003', vendorId:'VND-007', userId:null,    frontFile:'id_front_maria.jpg',  backFile:'id_back_maria.jpg',   status:'Pending',  reviewedBy:null,    reviewedAt:null,          remarks:'', submittedAt:'2026-10-20' }
];

const SEED_NOTIFICATIONS = [
  { id:'NTF-001', userId:'U-003', role:null, type:'bill_posted',     message:'Your October rent bill of ₱150 is now due on Oct 15.', link:'vendor-dashboard.html', read:false, createdAt:'2026-10-01 08:00' },
  { id:'NTF-002', userId:'U-003', role:null, type:'payment_received', message:'Payment of ₱150 received for October Rent. Receipt OR-2026-0001.', link:'vendor-dashboard.html', read:true,  createdAt:'2026-10-05 07:05' },
  { id:'NTF-003', userId:'U-001', role:null, type:'id_pending',       message:'New vendor ID verification pending: Maria Santos (VND-007).', link:'verify-ids.html', read:false, createdAt:'2026-10-20 09:00' },
  { id:'NTF-004', userId:'U-002', role:null, type:'online_payment',   message:'New GCash payment pending confirmation from Haystt Kapoya.', link:'collector-dashboard.html', read:false, createdAt:'2026-10-20 10:00' }
];

const SEED_AUDIT_LOGS = [
  { id:'AUD-001', userId:'U-001', userName:'Perez Visor', action:'create_lease',    entity:'Lease',   entityId:'LS-001', detail:'Created lease for VND-001 / STL-001',             timestamp:'2026-01-01 08:00' },
  { id:'AUD-002', userId:'U-001', userName:'Perez Visor', action:'approve_vendor_id', entity:'VendorID', entityId:'VID-001', detail:'Approved ID for VND-001 Genemark Reyes',      timestamp:'2026-01-05 09:00' },
  { id:'AUD-003', userId:'U-002', userName:'Jet Collector', action:'record_payment', entity:'Payment', entityId:'PAY-001', detail:'Cash ₱150 for BL-001 (VND-001 A-01)',            timestamp:'2026-10-05 07:05' },
  { id:'AUD-004', userId:'U-002', userName:'Jet Collector', action:'record_payment', entity:'Payment', entityId:'PAY-002', detail:'Cash ₱100 for BL-003 (VND-003 A-03)',            timestamp:'2026-10-05 07:12' },
  { id:'AUD-005', userId:'U-001', userName:'Perez Visor', action:'log_violation',   entity:'Violation',entityId:'VIO-004', detail:'Noise violation logged for VND-001',             timestamp:'2026-10-12 10:00' }
];

const SEED_VENDOR_REPORTS = [
  { id:'VRP-001', vendorId:'VND-001', stallId:'STL-001', title:'Roof leak in stall', category:'Repair',      description:'There is a leak from the roof above my stall during rain.', photo:null, status:'Open',        submittedAt:'2026-10-15', updatedAt:'2026-10-15', staffNote:'' },
  { id:'VRP-002', vendorId:'VND-003', stallId:'STL-003', title:'Garbage not collected', category:'Cleanliness', description:'Garbage bins near B section have not been emptied for 2 days.', photo:null, status:'In Progress', submittedAt:'2026-10-18', updatedAt:'2026-10-19', staffNote:'Scheduled for pickup Oct 20.' }
];

const SEED_DAILY_REPORTS = [];

const SEED_UTILITY_RATES = [
  { id:'UR-001', type:'Water',       rate:25, unit:'m³',  effectiveDate:'2026-01-01', setBy:'U-001' },
  { id:'UR-002', type:'Electricity', rate:12, unit:'kWh', effectiveDate:'2026-01-01', setBy:'U-001' }
];

const SEED_VIOLATION_TYPES = [
  { id:'VT-001', name:'Unsanitary Stall',        defaultFine:500,  severity:'Minor'    },
  { id:'VT-002', name:'Unauthorized Extension',  defaultFine:1000, severity:'Moderate' },
  { id:'VT-003', name:'Late Payment',            defaultFine:200,  severity:'Minor',   autoApply:true },
  { id:'VT-004', name:'Noise Violation',         defaultFine:750,  severity:'Moderate' },
  { id:'VT-005', name:'Expired Permits',         defaultFine:2000, severity:'Major'    },
  { id:'VT-006', name:'Subletting Stall',        defaultFine:3000, severity:'Major'    },
  { id:'VT-007', name:'Obstruction of Passageway', defaultFine:500, severity:'Minor'   },
  { id:'VT-008', name:'Selling Prohibited Items', defaultFine:5000, severity:'Major'   }
];

// ================================================
// STORAGE HELPERS
// ================================================
function dbGet(key, seed) {
  try {
    var raw = localStorage.getItem(key);
    if (raw) return JSON.parse(raw);
  } catch(e) {}
  var data = seed ? seed.map(function(r){ return Object.assign({}, r); }) : [];
  localStorage.setItem(key, JSON.stringify(data));
  return data;
}

function dbSet(key, data) {
  localStorage.setItem(key, JSON.stringify(data));
}

// ================================================
// AUTH HELPERS
// ================================================
function getSession() {
  try { return JSON.parse(sessionStorage.getItem(KEYS.session)); } catch(e) { return null; }
}

function setSession(user) {
  sessionStorage.setItem(KEYS.session, JSON.stringify(user));
}

function clearSession() {
  sessionStorage.removeItem(KEYS.session);
}

function requireAuth(allowedRoles) {
  var session = getSession();
  if (!session) { window.location.href = 'login.html'; return null; }
  if (allowedRoles && allowedRoles.indexOf(session.role) === -1) {
    window.location.href = dashboardFor(session.role);
    return null;
  }
  return session;
}

function dashboardFor(role) {
  if (role === 'supervisor') return 'supervisor-dashboard.html';
  if (role === 'collector')  return 'collector-dashboard.html';
  if (role === 'vendor')     return 'vendor-dashboard.html';
  if (role === 'staff')      return 'staff-dashboard.html';
  return 'login.html';
}

function logout() {
  clearSession();
  window.location.href = 'login.html';
}

// ================================================
// SHARED UI HELPERS
// ================================================
function escHtml(str) {
  return String(str == null ? '' : str)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

function showModal(id)  { var el=document.getElementById(id); if(el) el.style.display='flex'; }
function closeModal(id) { var el=document.getElementById(id); if(el) el.style.display='none'; }

function showToast(msg, type) {
  var t = document.getElementById('toast');
  if (!t) return;
  t.textContent = msg;
  t.className = 'toast toast-' + (type || 'success') + ' show';
  setTimeout(function(){ t.className = t.className.replace(' show',''); }, 3200);
}

function setDate(id) {
  var el = document.getElementById(id);
  if (el) el.textContent = new Date().toLocaleDateString('en-PH',{year:'numeric',month:'long',day:'numeric'});
}

function setUserInfo(session) {
  var el = document.getElementById('userInfo');
  if (el && session) el.textContent = session.name;
}

function nextAutoId(prefix, list, field) {
  field = field || 'id';
  if (!list || !list.length) return prefix + '-001';
  var nums = list.map(function(r){
    var m = String(r[field]).match(/(\d+)$/);
    return m ? parseInt(m[1],10) : 0;
  });
  return prefix + '-' + String(Math.max.apply(null,nums)+1).padStart(3,'0');
}

function setSelect(id, val) {
  var sel = document.getElementById(id);
  if (!sel) return;
  for (var i=0; i<sel.options.length; i++) {
    if (sel.options[i].value === String(val)) { sel.selectedIndex = i; return; }
  }
}

// ================================================
// FORMATTING HELPERS
// ================================================
function formatPeso(amount) {
  return '₱' + Number(amount || 0).toLocaleString('en-PH', {minimumFractionDigits:2, maximumFractionDigits:2});
}

function formatDate(dateStr) {
  if (!dateStr) return '—';
  try {
    return new Date(dateStr + (dateStr.length === 10 ? 'T00:00:00' : '')).toLocaleDateString('en-PH',{year:'numeric',month:'short',day:'numeric'});
  } catch(e) { return dateStr; }
}

function todayISO() {
  return new Date().toISOString().slice(0,10);
}

function nowISO() {
  return new Date().toISOString().slice(0,16).replace('T',' ');
}

// ================================================
// RECEIPT NUMBER GENERATOR
// ================================================
function genReceiptNo() {
  var receipts = dbGet(KEYS.receipts, SEED_RECEIPTS);
  var year = new Date().getFullYear();
  var nums = receipts.map(function(r){
    var m = String(r.receiptNo||'').match(/(\d+)$/);
    return m ? parseInt(m[1],10) : 0;
  });
  var next = nums.length ? Math.max.apply(null,nums)+1 : 1;
  return 'OR-'+year+'-'+String(next).padStart(4,'0');
}

// ================================================
// NOTIFICATION HELPER
// ================================================
/**
 * notify(target, type, message, link)
 * target can be a userId string OR a role string ('supervisor','collector','staff','vendor')
 */
function resolveNotifyUserIds(target) {
  var users = dbGet(KEYS.users, SEED_USERS);
  var isRole = ['supervisor','collector','staff','vendor'].indexOf(target) !== -1;
  if (isRole) {
    return users.filter(function(u){ return u.role === target && u.status === 'Active'; }).map(function(u){ return u.id; });
  }
  if (users.some(function(u){ return u.id === target; })) return [target];
  // Accept vendor IDs (VND-###) and map them to the linked login
  var vendors = dbGet(KEYS.vendors, SEED_VENDORS);
  var vendor = vendors.find(function(v){ return v.id === target; });
  if (vendor && vendor.userId) return [vendor.userId];
  return [];
}

function notify(target, type, message, link) {
  var notifs = dbGet(KEYS.notifications, SEED_NOTIFICATIONS);
  var now    = nowISO();
  resolveNotifyUserIds(target).forEach(function(userId){
    notifs.push({ id:nextAutoId('NTF',notifs), userId:userId, role:null, type:type, message:message, link:link||'#', read:false, createdAt:now });
  });
  dbSet(KEYS.notifications, notifs);
}

function stallStatusClass(status) {
  if (status === 'Occupied') return 'badge-occupied';
  if (status === 'Available' || status === 'Vacant') return 'badge-available';
  if (status === 'Reserved') return 'badge-reserved';
  return 'badge-maintenance';
}

function stallSizeLabel(stall) {
  if (!stall) return '—';
  if (stall.length != null && stall.width != null) return stall.length + '×' + stall.width + 'm';
  return stall.dimensions || '—';
}

function parseStallSize(dim) {
  var m = String(dim || '').match(/(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)/i);
  if (m) return { length: parseFloat(m[1]), width: parseFloat(m[2]), dimensions: m[1] + 'x' + m[2] + 'm' };
  return { length: 3, width: 3, dimensions: (dim || '').trim() };
}

function buildRoleSidebar(session, active) {
  if (!session) return '';
  var role = session.role;
  if (role === 'collector') {
    return '' +
      '<div class="sidebar-header"><div class="sidebar-logo"><i class="ri-wallet-3-line"></i></div><div class="sidebar-brand"><span class="sidebar-title">MarketVend</span><span class="sidebar-sub">Collector</span></div></div>' +
      '<nav class="sidebar-nav">' +
      '<a href="collector-dashboard.html" class="nav-item'+(active==='dash'?' active':'')+'"><i class="ri-dashboard-line nav-icon"></i> Dashboard</a>' +
      '<a href="collector-dashboard.html#tabCollect" class="nav-item'+(active==='collect'?' active':'')+'"><i class="ri-receipt-line nav-icon"></i> Collect Payment</a>' +
      '<a href="payments.html" class="nav-item'+(active==='payments'?' active':'')+'"><i class="ri-bank-card-line nav-icon"></i> Payment &amp; Billing</a>' +
      '<a href="notifications.html" class="nav-item'+(active==='notifications'?' active':'')+'"><i class="ri-notification-3-line nav-icon"></i> Notifications</a>' +
      '<div class="nav-divider"></div>' +
      '<a href="#" class="nav-item nav-logout" onclick="logout()"><i class="ri-logout-box-line nav-icon"></i> Logout</a>' +
      '</nav>';
  }
  var isSup = role === 'supervisor';
  var dash = isSup ? 'supervisor-dashboard.html' : 'staff-dashboard.html';
  var label = isSup ? 'Supervisor' : 'Staff';
  return '' +
    '<div class="sidebar-header"><div class="sidebar-logo"><i class="ri-'+(isSup?'shield':'team')+'-line"></i></div><div class="sidebar-brand"><span class="sidebar-title">MarketVend</span><span class="sidebar-sub">'+label+'</span></div></div>' +
    '<nav class="sidebar-nav">' +
    '<a href="'+dash+'" class="nav-item'+(active==='dash'?' active':'')+'"><i class="ri-dashboard-line nav-icon"></i> Dashboard</a>' +
    '<div class="nav-divider"></div><span class="sidebar-section-label">Management</span>' +
    '<a href="vendors.html" class="nav-item'+(active==='vendors'?' active':'')+'"><i class="ri-group-line nav-icon"></i> Vendors</a>' +
    '<a href="stalls.html" class="nav-item'+(active==='stalls'?' active':'')+'"><i class="ri-store-line nav-icon"></i> Stalls</a>' +
    '<a href="leases.html" class="nav-item'+(active==='leases'?' active':'')+'"><i class="ri-file-text-line nav-icon"></i> Leases</a>' +
    ((isSup || role === 'collector') ? '<a href="payments.html" class="nav-item'+(active==='payments'?' active':'')+'"><i class="ri-bank-card-line nav-icon"></i> Payment &amp; Billing</a>' : '') +
    '<a href="utilities.html" class="nav-item'+(active==='utilities'?' active':'')+'"><i class="ri-flashlight-line nav-icon"></i> Utilities</a>' +
    '<a href="violations.html" class="nav-item'+(active==='violations'?' active':'')+'"><i class="ri-error-warning-line nav-icon"></i> Violations</a>' +
    '<div class="nav-divider"></div><span class="sidebar-section-label">'+(isSup?'Reports &amp; Staff':'Reports')+'</span>' +
    (isSup ? '<a href="verify-ids.html" class="nav-item'+(active==='verifyids'?' active':'')+'"><i class="ri-shield-check-line nav-icon"></i> Verify IDs</a>' : '') +
    (isSup ? '<a href="collector.html" class="nav-item'+(active==='collectors'?' active':'')+'"><i class="ri-user-star-line nav-icon"></i> Collectors</a>' : '') +
    (isSup ? '<a href="users.html" class="nav-item'+(active==='users'?' active':'')+'"><i class="ri-user-settings-line nav-icon"></i> Users</a>' : '') +
    '<a href="vendor-reports.html" class="nav-item'+(active==='vreports'?' active':'')+'"><i class="ri-flag-line nav-icon"></i> Vendor Reports</a>' +
    (isSup ? '<a href="reports.html" class="nav-item'+(active==='reports'?' active':'')+'"><i class="ri-bar-chart-line nav-icon"></i> LGU Reports</a>' : '') +
    (isSup ? '<a href="audit-log.html" class="nav-item'+(active==='audit'?' active':'')+'"><i class="ri-history-line nav-icon"></i> Audit Log</a>' : '') +
    '<div class="nav-divider"></div>' +
    '<a href="notifications.html" class="nav-item'+(active==='notifications'?' active':'')+'"><i class="ri-notification-3-line nav-icon"></i> Notifications</a>' +
    '<div class="nav-divider"></div>' +
    '<a href="#" class="nav-item nav-logout" onclick="logout()"><i class="ri-logout-box-line nav-icon"></i> Logout</a>' +
    '</nav>';
}

// ================================================
// AUDIT LOG HELPER
// ================================================
function auditLog(userId, userName, action, entity, entityId, detail) {
  var logs = dbGet(KEYS.audit_logs, SEED_AUDIT_LOGS);
  logs.push({
    id:        nextAutoId('AUD', logs),
    userId:    userId,
    userName:  userName,
    action:    action,
    entity:    entity,
    entityId:  entityId,
    detail:    detail,
    timestamp: nowISO()
  });
  dbSet(KEYS.audit_logs, logs);
}

// ================================================
// LEASE STATUS HELPER
// Returns 'Active' | 'Expiring Soon' | 'Expired'
// ================================================
function leaseStatus(endDate) {
  if (!endDate) return 'Unknown';
  var today = new Date(todayISO());
  var end   = new Date(endDate + 'T00:00:00');
  var diff  = Math.ceil((end - today) / (1000 * 60 * 60 * 24));
  if (diff < 0)  return 'Expired';
  if (diff <= 30) return 'Expiring Soon';
  return 'Active';
}

// ================================================
// STALL PAYMENT STATUS HELPER
// Returns 'Paid' | 'Unpaid' | 'Partially Paid' | 'Overdue'
// ================================================
function stallPaymentStatus(vendorId) {
  var bills = dbGet(KEYS.bills, SEED_BILLS);
  var today = todayISO();
  var myBills = bills.filter(function(b){ return b.vendorId === vendorId; });
  var hasOverdue = myBills.some(function(b){ return b.status !== 'Paid' && b.dueDate < today; });
  if (hasOverdue) return 'Overdue';
  var hasUnpaid = myBills.some(function(b){ return b.status === 'Unpaid'; });
  if (hasUnpaid) return 'Unpaid';
  var hasPartial = myBills.some(function(b){ return b.status === 'Partially Paid'; });
  if (hasPartial) return 'Partially Paid';
  return 'Paid';
}

// ================================================
// AUTO LATE-PAYMENT PENALTY
// Call on page load to auto-create violations for overdue bills
// ================================================
function checkAutoLatePenalties(performedByUserId, performedByName) {
  var bills      = dbGet(KEYS.bills,      SEED_BILLS);
  var violations = dbGet(KEYS.violations, SEED_VIOLATIONS);
  var today      = todayISO();
  var changed    = false;

  bills.forEach(function(b){
    if ((b.status === 'Unpaid' || b.status === 'Partially Paid') && b.dueDate < today) {
      // Mark bill as Overdue
      if (b.status !== 'Overdue') { b.status = 'Overdue'; changed = true; }

      // Check if auto late-payment violation already exists for this bill
      var exists = violations.some(function(v){
        return v.vendorId === b.vendorId && v.type === 'Late Payment' &&
               v.description && v.description.indexOf(b.id) !== -1;
      });
      if (!exists) {
        violations.push({
          id:         nextAutoId('VIO', violations),
          vendorId:   b.vendorId,
          stallId:    b.stallId,
          type:       'Late Payment',
          description:'Auto-generated: Bill '+b.id+' ('+b.type+' '+b.period+') overdue since '+b.dueDate+'.',
          severity:   'Minor',
          fine:       200,
          finePaid:   0,
          status:     'Open',
          date:       today,
          recordedBy: 'Auto-System',
          resolveNote:''
        });
        notify(b.vendorId, 'overdue', 'Bill '+b.id+' is overdue. A late-payment fine has been added.', 'vendor-dashboard.html');
        changed = true;
      }
    }
  });

  if (changed) {
    dbSet(KEYS.bills, bills);
    dbSet(KEYS.violations, violations);
  }
}

// ================================================
// UNREAD NOTIFICATION COUNT (for bell badge)
// ================================================
function getUnreadCount(userId) {
  var notifs = dbGet(KEYS.notifications, SEED_NOTIFICATIONS);
  return notifs.filter(function(n){ return n.userId === userId && !n.read; }).length;
}

// ================================================
// TOPBAR NOTIFICATION BELL UPDATER
// Call after DOM is ready
// ================================================
function updateNotifBell(session) {
  var bell = document.getElementById('notifBell');
  if (!bell || !session) return;
  var count = getUnreadCount(session.id);
  var badge = document.getElementById('notifBadge');
  if (badge) {
    badge.textContent = count > 9 ? '9+' : String(count);
    badge.style.display = count > 0 ? 'flex' : 'none';
  }
}

// ================================================
// PROFILE DROPDOWN (top-right)
// ================================================
function initProfileDropdown(session) {
  var trigger = document.getElementById('profileMenuTrigger');
  var menu    = document.getElementById('profileDropdownMenu');
  if (!trigger || !menu) return;

  trigger.addEventListener('click', function(e){
    e.stopPropagation();
    var open = menu.style.display === 'block';
    menu.style.display = open ? 'none' : 'block';
  });
  document.addEventListener('click', function(){
    if (menu) menu.style.display = 'none';
  });
}

// Close modal on backdrop click
document.addEventListener('click', function(e) {
  var modals = document.querySelectorAll('.modal-overlay');
  modals.forEach(function(m){
    if (e.target === m) m.style.display = 'none';
  });
});

// Set date on load and run auto-checks
document.addEventListener('DOMContentLoaded', function(){
  setDate('dateToday');
  var session = getSession();
  setUserInfo(session);
  if (session) {
    updateNotifBell(session);
    initProfileDropdown(session);
    // Run auto-penalty check silently on any authenticated page
    checkAutoLatePenalties(session.id, session.name);
  }
});
