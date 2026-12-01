# CLAUDE.md

Personal INR expense tracker "QORVIAN": Streamlit UI + Gemini function calling + SQLite,
running on an Oracle free VM behind Caddy (`https://aienabledexpensetracker.duckdns.org`).
One user. Read this first; deeper history is in `docs/PLAN.md` and `docs/plan-*.md` (both
gitignored, local only; consult only when relevant). Latest: `docs/plan-phase4-cards-quickadd-pwa.md`.

## Layout
- `core.py`: DB schema/migrations (`init_db`), validators, tools (`add_expenses`,
  `register_card`, `manage_subscription`, `get_status`, ...), card cycles, `chat_turn`.
- `app.py`: Streamlit views (Home, Analytics, Plan, Chat) and all CSS (`THEME_CSS`).
- `ui.py`: pure HTML builders for Home/Analytics/Plan cards. Escape every data value with `e()`.
  Plan helpers with tests: `committed()` (monthly equivalent of active recurring rules),
  `due_label()`, `statement_text()` (bill day = `prev_end + 1`).
  Also the PIN screen: `pin_head`/`pin_error`/`pin_footer`, `PIN_CSS` (scoped to the
  `pin_gate` container, art as SVG data URIs) and `PIN_KEYPAD_JS`; `auth.py` renders them only
  on the PIN screen, so none of it ships after login. Mockups: `docs/design/login-*.dc.html`.
- `passkey.py`: fingerprint unlock (WebAuthn platform passkey, py_webauthn 3.0.1). Options with
  a 32-byte challenge in `st.session_state`, reused while fresh, single use, 60 s; verifies
  origin, RP ID, user verification and sign count. `passkeys` table. Browser side is the
  `qorvian_fingerprint` Custom Components v2 element (`st.components.v2.component`, trigger
  value `result`: `credential` / `error` / `refresh`). Env: `QORVIAN_RP_ID`, `QORVIAN_ORIGIN`
  (defaults `localhost`, `http://localhost:8501`). Never log credentials or challenges.
- `analytics.py`, `api.py` (FastAPI), `auth.py` (6-digit PIN gate, fails closed; with a
  registered device also "Use fingerprint" + one auto prompt per page load, none during the
  lockout; `fingerprint_unlock()` sets the same `authed` flag and never counts a PIN try),
  `backup.py` (rclone crypt to Google Drive), `weekly_digest.py` (Telegram), `eval.py`.
- `deploy/`: systemd units for backup (nightly 02:30 IST) and digest (Sun 23:00 IST).
- `pwa/`: manifest and icons for "install as app"; Caddy serves them at `/pwa/` from
  `/var/www/qorvian-pwa` (README "Install on your phone"). No local route, so they 404 locally.
- `tests/`: pytest, temp DBs per test; `test_app_smoke.py` drives Streamlit via AppTest.

## Commands (Windows laptop, Git Bash)
- Lint: `.venv/Scripts/ruff check .` (line length 100). Tests: `.venv/Scripts/python -m pytest -q`
  (~385 tests, ~2 min). CI runs `uv run ruff check .` and `uv run pytest`.
- Demo app: `EXPENSE_DB=<scratch copy>.db streamlit run app.py`. Never point it at the real
  `expenses.db`: `init_db` migrates whatever DB it opens. For a real browser check, run with
  `APP_PIN=123456 GEMINI_API_KEY=` on a scratch DB and drive headless Chrome over CDP
  (`websockets` is in the venv; `--virtual-time-budget` screenshots come out blank because
  Streamlit renders over a websocket). Or render `ui.*` HTML to a file and screenshot that.

## Working rules (from the user)
- Run ruff + full pytest before every commit. Commit locally; push and deploy only when asked.
- Show the diff and stop before any deploy.
- Back up the DB before any schema change or deploy. Never edit live data unless asked;
  read-only queries (`file:...?mode=ro`) are fine.
- Migrations are additive only (`CREATE TABLE IF NOT EXISTS`, `_add_column`); never drop rows.

## Streamlit 1.67 notes
- `components.v1.html` is deprecated; use `st.html(..., unsafe_allow_javascript=True)` (not
  iframed, runs in the top-level page). `PWA_HEAD` in `app.py` does this before `require_pin()`
  to add manifest/icon/meta tags to `<head>`; a CSS `:has()` rule hides the script-only element
  so it adds no flex gap. `test_home_escapes_data_in_html` skips that one trusted script.
- `number_input` renders `<input type="number">` with no `inputmode` (no API for it).
  Quick add uses `value=None, placeholder="0", format="%g"` for "+" / "+ Other"; chips prefill
  the last-used amount; an empty amount blocks Save with "Enter an amount".
- `st.html` sanitizes with DOMPurify's html profile: inline `<svg>` is stripped. Use
  `<img src="data:image/svg+xml,...">` (see `ui._icon`) or a CSS background. A style-only
  `st.html` goes to the event container and takes no layout space.
- `text_input` is react-aria markup now: root `[data-testid="stTextInputRootElement"]`, field
  `[data-testid="stTextInputField"]`. `[data-baseweb="input"]` selectors match nothing.
  THEME_CSS "wells" target the 1.67 roots (`stNumberInputContainer`, `stDateInputField`,
  `stTimeInputTimeDisplay`, `stSelectbox [role=group]`, ...) inside `:where()`, so the PIN
  screen's own `!important` rules win (its focus ring comes from THEME_CSS, same values).
- Streamlit's file watcher did not always pick up `ui.py` edits in a running demo app;
  restart it before a browser check.
- A `number_input` created with a number can't be emptied (it puts the old value back). Plan
  budget fields use `value=None` and seed the saved amount via `st.session_state.setdefault`
  so "empty = no budget" works. Keys carry the saved value so chat edits show fresh.
- The "Press Enter to submit form / apply" hint (`[data-testid="InputInstructions"]`) is hidden
  app-wide in THEME_CSS; Enter still submits. Streamlit only renders it on a focused, edited
  field wider than its `hideWidgetDetails` breakpoint, so half-width fields on phones never show it.
- Plan recurring "Paid with": `None (UPI / cash / bank)` is always first and clears the card and
  the method (`remove_card`, Plan only). Posted expenses keep their card.
- Tappable rows (Plan recurring/cards): HTML row + a transparent `st.button` overlaid with
  `position:absolute; inset:0` (`.stButton` needs `height:100%` too). Render the editor panel as
  a sibling after the row container, never inside it, or the overlay swallows its taps.
- AppTest shows a v2 component as `UnknownElement` with the component's key. WebAuthn can be
  tested for real in headless Chrome: CDP `WebAuthn.enable` + `addVirtualAuthenticator`
  (ctap2, internal, `hasUserVerification`), `setUserVerified` to simulate a failed finger.
- Demo DB copies: use sqlite `backup()`, not `cp` (`demo.db` has a live `-wal`; a stale
  `-wal` next to a copied file gets replayed).

## Deploy (only when the user says go)
`ssh expense` (app dir `/home/ubuntu/app`, service `app`, port 8501 on localhost):
1. `sudo systemctl start expense-backup` and check `journalctl -u expense-backup -n 8`.
   Same-day uploads share one name (`expenses-YYYY-MM-DD.db.gz`) and overwrite each other.
2. For schema changes, also a named copy via Python's sqlite3 `backup()`, e.g.
   `expenses-pre-<change>.db`, then check its integrity and row count.
3. `git pull --ff-only`; `.venv/bin/pip install -r requirements.txt` only if requirements
   changed. Server `.env` (app dir, read by `load_dotenv`) holds `APP_PIN`, the Gemini and
   Telegram keys and `QORVIAN_RP_ID=aienabledexpensetracker.duckdns.org`,
   `QORVIAN_ORIGIN=https://aienabledexpensetracker.duckdns.org`.
4. `sudo systemctl restart app`; check `is-active` and HTTP 200.
5. `init_db` runs on the first browser session, not at startup. To apply a migration right
   away: `.venv/bin/python -c "import core; core.init_db()"` in the app dir (after backups).

## Credit card model (easy to misread)
- `credit_cards.statement_day` is the **last day included in a bill**; the bill is generated
  the next day. The UI labels it "Last day of billing cycle". Days 29-31 clamp to month-end.
- `card_cycle()`: closed cycle `[prev_start, prev_end]` inclusive, current cycle starts
  `prev_end + 1`. With a `due_day` set, due follows it (≤ statement day means next month).
  Without one, pay-by = last day of the month the bill is generated in.
- Paid flag = `paid_through >= prev_end` (or nothing due). Marking paid (Plan tab button or
  chat `register_card(bill_paid=True)`) sets `paid_through` and inserts into `card_payments`
  (card_id, cycle_start, cycle_end, amount, paid_on) in one transaction. Plan's "Undo paid"
  (`set_paid_through`) reverts both. Chat has no undo. `due_day=0` clears the due day.
- Home card row: "Statement due ₹X · pay by <date>" while unpaid, "Unbilled ₹Y since <bill
  date>", bar = X + Y vs limit. No Mark-paid button on Home (removed on purpose).
  `sort_cards`: cards without a statement day always last.
- Home "Total unbilled" row (`ui.cards_total_row`, above the card rows): sum of the rows'
  `spent_cycle` for cards with a statement day, "across N cards". Statement due is left out;
  no bar or combined limit (the two HDFC cards share one limit). Hidden when no card has dates.
- `purchase_pay_by(sday, dday, today)` (core): pay-by of the bill a purchase today lands on
  (on the statement day that is today's closing bill, else `cur_end`'s), via `card_cycle()`.
  Home "Best card today" row (`ui.best_card`/`best_card_row`, under Total unbilled): most days
  to pay-by, tie = more limit left, then Home order; skips no statement day and bar >= 90%.

## Current state (2026-12-01)
- `main` at `d1dc4d7`, pushed and deployed (server on `d1dc4d7`). Latest: fingerprint unlock
  (`bf89052`, `d1dc4d7`). Deploy: webauthn 3.0.1 + cryptography 50.0.2 installed, the two
  `QORVIAN_` lines added to `.env` (old copy `.env.bak-pre-passkeys`), `init_db` run, service
  active. The user registered the phone and fingerprint unlock works on it.
- Before that: Plan redesign to `docs/design/plan.dc.html` (`1c414ac`): day-to-day card with
  3-zone bar, Total out + category budget rows (six first, rest behind "Show ..."), recurring
  and card rows that open their editors on tap, "+ Add card", income in pairs. Then input
  styling (`67030b3`, `43d02f0`), login redesign (`e3761dc`, `5730146`), Phase 4 (cards,
  quick add, install as app).
- Live DB (2026-12-01): 86 expenses, integrity ok, `passkeys` table holds the phone.
  Backups: Drive `expenses-2026-12-01.db.gz` (replaced on each same-day run); VM
  `expenses-pre-passkeys.db`, `expenses-pre-card-payments.db`, `expenses-pre-phase3.db`.
- All `/pwa/` files return 200 over HTTPS; the manifest is served with no Content-Type (fix
  in Caddy only if install isn't offered). All systemd units clean.

## Open items
- User to set card cycle days in Plan → Cards: HDFC MoneyBack 13, Swiggy HDFC 13, Slice UPI 20,
  SBI Cashback 21 (already), and tick "Pay by month-end" on each (all four still have a due
  day stored: 2, 2, 11, 2). SBI and Slice were marked paid through October, so November
  statements may show unpaid after the change.
- Not yet checked on a real phone: card rows, Plan cycle preview, quick-add amount and
  keyboard (iPhone shows the numbers-and-symbols keyboard, not the digit pad), install as app,
  the new login screen (digit keypad, glass blur in iOS Safari). Live login was checked in
  headless Chrome only (centered, art, heading color); wrong PIN / unlock not tried live.
  New input styling also unchecked on a phone and behind the PIN on the live site.
- Input styling gaps: editing a View all date cell still shows Chrome's native blue segment
  highlight (a CSS fix could not be verified, so none shipped); a red error state was never
  triggered to observe; text area / multiselect checked on a scratch page only (app has none).
- Fingerprint unlock: confirmed by the user on the Android PWA (2026-12-01): setup, unlock,
  the no-tap auto prompt on reopen, and a tap after the login sat open over a minute. The
  60 s refresh on Plan setup was not tried.
- Plan redesign not yet checked on a real phone.
- Older open items (eval runs, subscriptions to enter, cleanup) are listed in `docs/PLAN.md`.
