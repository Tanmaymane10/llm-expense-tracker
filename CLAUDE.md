# CLAUDE.md

Personal INR expense tracker "QORVIAN": Streamlit UI + Gemini function calling + SQLite,
running on an Oracle free VM behind Caddy (`https://aienabledexpensetracker.duckdns.org`).
One user. Read this first; deeper history is in `docs/PLAN.md` and `docs/plan-*.md` (both
gitignored, local only; consult only when relevant). Latest: `docs/plan-phase4-cards-quickadd-pwa.md`.

## Layout
- `core.py`: DB schema/migrations (`init_db`), validators, tools (`add_expenses`,
  `register_card`, `manage_subscription`, `get_status`, ...), card cycles, `chat_turn`.
- `app.py`: Streamlit views (Home, Analytics, Plan, Chat) and all CSS (`THEME_CSS`).
- `ui.py`: pure HTML builders for Home/Analytics cards. Escape every data value with `e()`.
  Also the PIN screen: `pin_head`/`pin_error`/`pin_footer`, `PIN_CSS` (scoped to the
  `pin_gate` container, art as SVG data URIs) and `PIN_KEYPAD_JS`; `auth.py` renders them only
  on the PIN screen, so none of it ships after login. Mockups: `docs/design/login-*.dc.html`.
- `analytics.py`, `api.py` (FastAPI), `auth.py` (6-digit PIN gate, fails closed),
  `backup.py` (rclone crypt to Google Drive), `weekly_digest.py` (Telegram), `eval.py`.
- `deploy/`: systemd units for backup (nightly 02:30 IST) and digest (Sun 23:00 IST).
- `pwa/`: manifest and icons for "install as app"; Caddy serves them at `/pwa/` from
  `/var/www/qorvian-pwa` (README "Install on your phone"). No local route, so they 404 locally.
- `tests/`: pytest, temp DBs per test; `test_app_smoke.py` drives Streamlit via AppTest.

## Commands (Windows laptop, Git Bash)
- Lint: `.venv/Scripts/ruff check .` (line length 100). Tests: `.venv/Scripts/python -m pytest -q`
  (~365 tests, ~2 min). CI runs `uv run ruff check .` and `uv run pytest`.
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

## Deploy (only when the user says go)
`ssh expense` (app dir `/home/ubuntu/app`, service `app`, port 8501 on localhost):
1. `sudo systemctl start expense-backup` and check `journalctl -u expense-backup -n 8`.
   Same-day uploads share one name (`expenses-YYYY-MM-DD.db.gz`) and overwrite each other.
2. For schema changes, also a named copy via Python's sqlite3 `backup()`, e.g.
   `expenses-pre-<change>.db`, then check its integrity and row count.
3. `git pull --ff-only`; `pip install` only if requirements changed.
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

## Current state (2026-11-30)
- `main` at `43d02f0`, pushed and deployed (server on `43d02f0`). Latest: input styling
  (`67030b3`, `43d02f0`): every text/number/date/time/select/chat input and the View all cell
  editor use the PIN field's well (#0F1318, #2A323D border, 16px radius, muted placeholder,
  lime border + soft ring on focus); number +/- hover is a soft lime tint. Checked locally in
  headless Chrome at 390/1440; live check was the login page only (new CSS served, PIN unchanged).
- Before that, login redesign: a centered glass PIN card over the light-streak art, red
  "Wrong PIN. N tries left." line, digit keypad on phones (`e3761dc`), heading in #E2FF8F
  (`5730146`). PIN logic unchanged.
- Phase 4 shipped before that: card statement/unbilled display + `card_payments` + month-end
  pay-by (`78890bb`, `31ee4fc`, `a8d71d0`), quick-add empty amount (`475e494`), install as
  app (`cc8d1e7`, `cf0aac8`).
- Live DB (as of 2026-11-27): 78 expenses, integrity ok, `card_payments` exists (empty).
  Backups: Drive `expenses-2026-11-30.db.gz` (replaced on each same-day run); VM
  `expenses-pre-card-payments.db` and `expenses-pre-phase3.db`.
- All `/pwa/` files return 200 over HTTPS and match the repo; the manifest is served with no
  Content-Type (fix in Caddy only if install isn't offered).
- `systemctl daemon-reload` done; all units clean.

## Open items
- User to set card cycle days in Plan → Cards: HDFC MoneyBack 13, Swiggy HDFC 13, Slice UPI 20,
  SBI Cashback 21 (already), and tick "Pay by month-end" on each (all four still have a due
  day stored: 2, 2, 11, 2). SBI and Slice were marked paid through October, so November
  statements may show unpaid after the change.
- Deferred: Home card sort puts cards without dates above quiet (paid, no spend) cards.
- Not yet checked on a real phone: card rows, Plan cycle preview, quick-add amount and
  keyboard (iPhone shows the numbers-and-symbols keyboard, not the digit pad), install as app,
  the new login screen (digit keypad, glass blur in iOS Safari). Live login was checked in
  headless Chrome only (centered, art, heading color); wrong PIN / unlock not tried live.
  New input styling also unchecked on a phone and behind the PIN on the live site.
- Input styling gaps: editing a View all date cell still shows Chrome's native blue segment
  highlight (a CSS fix could not be verified, so none shipped); a red error state was never
  triggered to observe; text area / multiselect checked on a scratch page only (app has none).
  "Press Enter to submit form" overlaps Plan number fields (pre-existing).
- Older open items (eval runs, subscriptions to enter, cleanup) are listed in `docs/PLAN.md`.
