# Minglanilla Market Stall and Vendor Management

This capstone build focuses on stall inventory, vendor applications and leasing, and rental payment monitoring. The browser interface is HTML, CSS, and JavaScript; Flask runs the application and SQLite stores its records. The browser does not act as the database.

## Run locally

1. Install Python 3.10 or newer and enable the Python Launcher (`py`).
2. From this complete project folder, run `setup.bat` in Command Prompt or `.\setup.bat` in PowerShell. It installs everything listed in `requirements.txt`.
3. Run `run.bat`, or run `py -3 -m backend.app` from this project folder.
4. Open `http://127.0.0.1:5000`.

If Python reports `No module named backend`, the command was run outside the project folder or the copied folder is missing `backend`. Use the folder that contains both `backend\app.py` and `requirements.txt`, and copy the full project before running setup.

On first start, the schema, defense demo accounts, business categories, and 68 stall positions matching the supplied site plan are initialized in `backend/publicmarket.db`. The rest of the application reads and writes SQLite records. Set `PMSVS_SECRET_KEY` to a private random value before using the system outside a local demonstration.

## Reset test data

Stop the server, then run `py -3 -m backend.app resetD` from this folder. Review the database path and record counts; the reset proceeds only if you type `RESETD` exactly at the confirmation prompt. Any other input cancels without changing records.

The reset preserves the existing `perezvisor` administrator account and password, and each stall's ID, number, section, dimensions, rate, and map position. It removes vendor and other accounts, operational records, notifications, and files in `backend/uploads`; sets all stalls to Available with no owner; and creates one unread welcome notification for the administrator. It retains reference catalogs. The reset is not run automatically when the server starts.

## Defense accounts

| Role | Username | Password |
| --- | --- | --- |
| Administrator | `perezvisor` | `perez123` |
<!-- | Leasing Officer | `anastaff` | `ana123` |
| Cashier / Collection Officer | `jetcollector` | `jet123` |
| Vendor / Applicant | `gimangvendor` | `gimang123` | -->

These are seeded demonstration credentials. Create new vendor/applicant accounts from the registration page. An applicant submits an application after signing in.

## Role boundaries

- Administrator: user accounts, all operational records, reports, audit trail, and vendor terms.
- Leasing Officer: stall inventory, applications, vendor and collector accounts, leases, rental bills, and vendor terms.
- Cashier / Collection Officer: rental bills, payment recording, receipts, and collection reports.
- Vendor / Applicant: own profile-linked applications, available stalls, lease, rent bills, and payment history.

All record-changing endpoints enforce role permissions on the server. The interface hides sections outside a user's role as a usability aid; it is not the security boundary.

Administrators and Leasing Officers can remove stall photos from public galleries. Photos are archived rather than physically deleted, consistent with the system's record-retention policy.

Administrators, Leasing Officers, and Collectors can use Vendor search to browse the vendor list or search for a vendor, then open a name to review its profile, applications, lease and renewal history, bills, payments, ID verification, stall assignments, reports, notices, notifications, and recorded account activity.

## UI layout guidelines

- These requirements apply to every page and component, not only the reported examples. Before making a UI change, read and apply this section, then review the other controls and layouts on the affected page for the same issues. Add any newly discovered recurring UI rule here and in `DESIGN.md`.
- Use the shared control tokens for conventional action buttons across pages: 40px minimum height, 13px text, 16px horizontal padding, and pill-shaped corners. Primary, secondary, and danger variants may change color, not size or shape. Icon-only actions must have a 40 x 40px hit area.
- Selects and other controls displayed beside buttons must use the same height, typography, and alignment. Keep at least 12px between neighboring buttons or interactive controls, and 16px between a control group and adjacent content. Controls must not touch, overlap, or look unintentionally grouped together.
- Controls must have a flat, matte appearance; avoid metallic or embossed browser chrome, glossy gradients, bevels, hover lift, and heavy shadows. Style native selects consistently with the shared colors, borders, and radii, using a custom chevron when suppressing their native appearance, and preserve a visible focus indicator.
- Align related controls and content consistently, including form fields, buttons, cards, tables, and section headings. Keep repeated cards and controls on a consistent grid when rows wrap.
- Check every affected page at desktop and narrow/mobile widths. Confirm that controls do not overlap, touch, clip, or become misaligned when content wraps; action groups must use explicit CSS gaps and align related buttons/selects on a shared baseline. Reflow mobile headers into clear rows instead of squeezing branding, account actions, and navigation into narrow columns. Keep mobile navigation links on one line when they fit with the required spacing; wrap them only when needed at narrower widths. Prefer shared component styles so fixes apply consistently; do not rely on whitespace between inline elements for control spacing. Purpose-built map markers, stall-selection tiles, grouped zoom controls, and input accessory buttons may have distinct shapes only when their grouping is deliberate and they do not crowd unrelated content.
- When portal stylesheets change, increment their query version in `html/portal.html` so browsers on the market network load the updated controls instead of a cached copy.

## Initial scope and workflow

1. Vendor creates an account, opens Stall inventory, selects an available dot on the plan, then submits business/contact details and a government ID photo. An optional supporting document can also be attached. Newly registered vendors and staff/cashier accounts created by an administrator receive a welcome notification.
2. Leasing Officer reviews it, requests corrections, rejects it, or approves it. Approval creates a lease and assigns the stall in one database transaction.
3. Each vendor may hold one stall assignment at a time. Rent bills are generated automatically on lease start-date anniversaries: the first bill covers the start date to the next monthly anniversary and is due on that anniversary. Each rental period that begins before the lease end is charged at the full monthly rate, including a short final period. The application shows an estimated total, and lease records show scheduled rent and current balance. Admins and Leasing Officers can edit vendor terms from their dashboards; newly approved leases save the current terms, while existing lease records keep their saved copy. New lease terms include a PHP 50 late fee for every full month a rent bill remains unpaid after its due date; existing recorded lease terms are not changed. Admins and Leasing Officers can issue documented damage or other approved charges; rent is not manually issued. Confirm the fee with the teacher/market authority before real-world use.
4. Vendors may submit cash or online advance-rent payment requests up to the value of unbilled months within their active lease. Scheduled rent Maya Checkout payments are verified automatically on the return page and by webhook; only `PAYMENT_SUCCESS` in PHP for the exact checkout amount creates the receipt. The Collector's **Verify Maya** action is a retry/backup. Maya advance payments are credited automatically when Maya confirms them. Cash and off-system transfers still require Collector confirmation. Online payments are excluded from collector cash-on-hand totals.
5. Vendors, Collectors, and Leasing Officers can report relevant stall, market-area, and conduct issues, optionally anonymously where supported and with a photo. Administrators and Leasing Officers review reports; Administrators may issue a documented notice to an active lessee, Leasing Officer, or Collector.
6. Applications with no activity for seven days are automatically cancelled and the held stall is released when no other open application holds it. Reports summarize occupancy, collections, and outstanding balances. Record changes write to the audit trail. SQLite database backups are available to Administrators.

The public landing page and vendor/staff inventory share a zoomable Leaflet plan based on the supplied Minglanilla Public Market layout. Its 68 initial dots represent 24 west, 20 central, and 24 east block stalls; the persistent details panel uses those SQLite stall records. Administrators can edit stall details and rental rates or add dots by clicking an open location inside a stall block. The plan is bounded to the supplied market area. Records are retained; archive/status changes are used instead of physical deletion. Maya processing is Sandbox-only for this capstone unless the market completes merchant onboarding and production approval. Enforcement actions, utility billing, and unrelated municipal workflows are outside the initial approved scope.

## Maya Sandbox setup

1. Copy `.env.example` to `.env` and enter the Maya Sandbox public and secret keys. Keep `.env` private; it is ignored by Git.
2. Set `APP_BASE_URL` to the computer's current address on the market Wi-Fi (for example `http://<computer-lan-ip>:5000`). Use the actual address and port shown by the running app; update it if either changes.
3. Run `setup.bat`, then `run.bat`. The collector screen generates an offline-capable SVG QR code containing the local bill link; opening it starts the hosted Maya Sandbox checkout.
4. Use Maya's Sandbox testing instructions and a Sandbox wallet. Production wallets cannot pay a Sandbox checkout. A webhook needs a publicly reachable HTTPS URL; for a local classroom demo, the return page verifies automatically and the Collector's **Verify Maya** action can retry. If GET checkout status returns HTTP 403, the app records Maya's response code and message without changing the bill to paid. Use that provider message to tell an invalid/inactive key from an explicit checkout retrieval permission restriction.
5. Run the checks with `py -3 -m unittest discover -s tests -v`.

## Important project paths

- `backend/app.py`: Flask app and page/static routes.
- `backend/api/core.py`: role-scoped business endpoints.
- `backend/auth.py`: login, registration, logout, and profile authentication endpoints.
- `backend/db.py`: SQLite schema, indexes, and demonstration seed data.
- `html/portal.html` and `js/portal.js`: unified role-based working interface.
- `backend/publicmarket.db`: created at runtime and excluded from source changes.

- Long navigation button rows must remain on one line and support horizontal touch swiping and trackpad/keyboard scrolling, with clear spacing and no page-level horizontal overflow.

- Load interface icons from project-local assets so dashboard navigation and account actions remain visible without internet access. Profile menus expose only Profile and Sign out, and must support keyboard dismissal and outside-click closing.
