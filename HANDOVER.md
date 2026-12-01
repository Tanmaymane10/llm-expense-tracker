# Handover

> Generated: 2026-12-01 (IST)
> Project: QORVIAN expense tracker, `d:\tanmay\gpprac` (Windows laptop, Git Bash + PowerShell)
> Session summary: input styling, Plan redesign and fingerprint unlock were built, tested,
> pushed and deployed. The user confirmed fingerprint unlock works on the phone. Then a Home "Total unbilled" row
> (`ui.cards_total_row`) shipped as `6768113`, pushed and deployed
> 2026-12-01 ~14:55 IST (Drive backup first; no schema change). Live check: total ₹11,664 across
> 4 cards, all statements paid. Live figures differ from the laptop `expenses.db` (₹15,830).
> Then "Best card today" on Home (`core.purchase_pay_by`, `ui.best_card_row`): `44b824a`,
> pushed and deployed 2026-12-01 ~15:17 IST (Drive backup first). Server TZ is Asia/Kolkata, so
> Home's `date.today()` is IST. Live pick: SBI Cashback, pay by 11 Jan (41 days); the other
> three pay by 2 Jan (32 days). All four still have a due day stored (Slice 2, HDFC 2, Swiggy 2,
> SBI 11), none on month-end yet.
> Then a clean-up pass, committed locally (not pushed or deployed): `ac9f513` undated cards
> sort last on Home, `1e06f3f` Plan recurring "None (UPI / cash / bank)" always offered (clears
> card and method), `77b9d2f` the Enter hint hidden app-wide.

Read `CLAUDE.md` first. It is current as of `d225bbe` and has the layout, commands, working rules,
deploy steps and Streamlit 1.67 gotchas. This file adds what CLAUDE.md does not.

## Goal

The app is a personal one-user INR expense tracker: Streamlit 1.67 UI + Gemini + SQLite, behind
Caddy at https://aienabledexpensetracker.duckdns.org and installed as a PWA on the user's Android
phone. The user wants it to match the dark-lime redesign mockups in `docs/design/*.dc.html` and
to be pleasant on the phone. The latest feature, fingerprint unlock (WebAuthn passkey) next to the
6-digit PIN, is done and confirmed on the phone. Wait for the user's next request.

## Current state

- **Git:** `main` = `origin/main` = `d225bbe` (CLAUDE.md update). The working tree is clean
  except this file.
- **Server:** on `d1dc4d7`, deployed 2026-12-01 ~00:36 IST.
  - Service `app` is active and serves HTTP 200.
  - The `passkeys` table holds the user's phone.
  - Live DB: 86 expenses, integrity ok.

**Working (verified):**
- **Fingerprint unlock, in headless Chrome with a CDP virtual authenticator** (real WebAuthn
  ceremonies, real py_webauthn verification):
  - Setup from Plan → Security.
  - The auto prompt on login load, which fails quietly when the finger is "not verified".
  - The "Use fingerprint" button, and auto-unlock on a fresh page load.
  - The challenge refresh after 60 s.
  - No fingerprint button during the lockout.
- **Live HTTPS login page:** loads in a secure context with WebAuthn available and no
  exception. With no device registered, the screen is pixel-identical to before.
- **Plan redesign:** all 16 saves were verified in the browser with a read-only DB check each.
  No horizontal scroll and no 3-across rows at 360/390/1440, and the page clears the bottom nav.
- **Input styling:** applied app-wide; the PIN screen's own look is unchanged.
- **Tests:** ruff clean; 385 pytest tests pass (~2 min).

**Confirmed by the user on the Android PWA (2026-12-01):**
- Fingerprint setup and unlock, the no-tap auto prompt on reopen, and a tap after the login sat
  open over a minute (the challenge refresh). One device is now in `passkeys`.

**Still unverified:** the Plan redesign on a real phone, and the 60 s refresh on Plan setup.

## Active files

| File | Why it matters |
|------|----------------|
| `passkey.py` | **New.** Server WebAuthn logic: options, challenges in `st.session_state` (32 bytes, reused while fresh, single use, 60 s), `finish_registration`, `finish_authentication`, `refresh`, `has_credentials` (tolerates a missing table, because the PIN screen runs before `init_db`). Also the browser element `FINGERPRINT` (Custom Components v2) with its JS/CSS. |
| `auth.py` | PIN gate. Added `fingerprint_unlock(result, session=None)`. In `require_pin`, the fingerprint element mounts after the Unlock form only if a device exists, and reruns on unlock or `refresh`. PIN logic and lockout (5 tries, 15 min) are untouched. |
| `app.py` | `render_security()` (Plan → Security card) and all Plan render functions (`render_d2d_settings`, `render_budgets`, `render_subscriptions`, `render_cards`, `render_income`). Plan CSS and the input "wells" CSS are in `THEME_CSS`. |
| `ui.py` | Pure, escaped HTML builders: Plan (`plan_head`, `d2d_range`, `budget_row`, `sub_row`, `card_plan_row`, `committed`, `due_label`, `statement_text`, `form_head`) and Security (`security_head`, `passkey_row`). `_icon(shapes, color, size=14)`. The PIN screen (`PIN_CSS` etc.) must not change. |
| `core.py` | `init_db` creates the `passkeys` table. `month_spend(today)` gives per-category spend for the Plan rows. |
| `tests/test_passkey.py` | 14 tests with py_webauthn's verifiers and parsers mocked: success, bad origin, unknown credential, replay, expiry, lockout, cancel/refresh, login screen with and without a device, Plan Security set up / remove, escaping. |
| `tests/test_app_smoke.py`, `tests/test_cards.py`, `tests/test_ui.py` | Plan tests drive the tap-to-edit flow (`subedit_<id>`, `cardedit_<id>` button keys). |
| `requirements.txt`, `pyproject.toml`, `uv.lock` | `webauthn==3.0.1` pinned in all three. |
| `docs/design/plan.dc.html` | Plan mockup, implemented. Ignore `docs/design/lock.dc.html`: the user does not want it. |
| Server `/home/ubuntu/app/.env` | Has `QORVIAN_RP_ID=aienabledexpensetracker.duckdns.org` and `QORVIAN_ORIGIN=https://aienabledexpensetracker.duckdns.org`. The previous copy is `.env.bak-pre-passkeys`. |

## Changes made (oldest first)

| Commit | Change |
|--------|--------|
| `67030b3`, `43d02f0` | Inputs use the PIN-field "well" style through `:where()` selectors on Streamlit 1.67 react-aria roots. The dead `[data-baseweb=…]` rule was removed. |
| `1c414ac` | Plan redesign to the mockup. |
| `bf89052` | Fingerprint unlock (`passkey.py`, auth, Plan Security card, `passkeys` table). |
| `d1dc4d7` | The Security subtitle is neutral ("On. The PIN still works."), because Plan may be open on a device other than the registered one. |
| `d225bbe` | CLAUDE.md brought up to date. |

**Deploy (2026-12-01):**
1. Drive backup `expenses-2026-12-01.db.gz` and VM copy `expenses-pre-passkeys.db` (integrity
   ok, 86 rows).
2. `git pull`, then `pip install -r requirements.txt` (webauthn 3.0.1, cryptography 50.0.2).
3. The two `.env` lines added.
4. `systemctl restart app`, then `core.init_db()`.

## What failed and why (do not repeat)

1. **Budget field could not be emptied.**
   - *What happened:* `number_input(value=4000, key=…)` puts the old number back when cleared,
     both in AppTest and in Chrome.
   - *Fix:* create the field with `value=None` and seed it with
     `st.session_state.setdefault(key, budget)`. Streamlit only warns when the default is not
     None.
2. **The overlay row button missed taps.**
   - *What happened:* the absolute element container covered the row, but `.stButton` was only
     44px tall, so a tap at the row center hit an empty DIV.
   - *Fix:* give `.stButton` and the button `height:100%`.
   - *Rule:* test with real CDP mouse events plus `elementFromPoint`, never JS `.click()`.
3. **Budget rows wrapped the ₹ field below the text on phones.**
   - *Cause:* the horizontal container wraps because `st.html` has no shrink basis.
   - *Fix:* `flex-wrap: nowrap` on the row, and `flex:1 1 0; min-width:0` on its first child.
4. **The challenge refresh race (fingerprint).**
   - *First attempt:* the server dropped the challenge on a `refresh` request. But the run that
     handles the refresh has already mounted the element with a newly generated challenge (the
     server regenerates expired ones itself). Dropping it made the browser prompt with a
     challenge the server no longer held, so verification failed.
   - *Fix:* the browser sends back its stale challenge (base64url).
     `passkey.refresh()` drops the session challenge only if it is that same one, then the page
     reruns. The JS prompts again only when the options actually change.
5. **The refresh request did nothing at first.**
   - *Cause:* `auth.py` only reran on success, so the new options never reached the browser.
   - *Fix:* `if fp and (fingerprint_unlock(fp) or fp.get("refresh")): st.rerun()`.
6. **A false "login screen changed" alarm (1px shift at 390).**
   - *Cause:* an artifact of the e2e script (virtual authenticator enabled, viewport resized
     from 1440), not of the page.
   - *Proof:* the same simple screenshot script against a `git worktree` of the previous HEAD
     gave identical pixels.
   - *Rule:* compare like with like.
7. **A stale scratch DB in browser tests.**
   - *Cause 1:* `cp demo.db` leaves or replays `-wal` files.
   - *Cause 2:* Python can't open Git Bash `/c/...` paths.
   - *Fix:* copy with sqlite `backup()` from PowerShell using Windows paths, and delete
     `<copy>.db-wal/-shm` first.
8. **`git stash -- <paths>` with an untracked path aborted the whole stash.**
   - Nothing was lost.
   - *Rule:* use `git worktree add --detach <scratch>/wt HEAD` to run an older version.
9. **Gave up on Chrome's native blue segment highlight** when editing a View all date cell.
   - `::-webkit-datetime-edit-*-field:focus` rules could not be verified headless, so none
     shipped. It is a known gap.

## Next steps

1. Nothing is in progress. Ask the user what they want next.
2. Remaining open items (only when asked) are in CLAUDE.md "Open items":
   - card billing days (ask whether they're done);
   - the Home card sort;
   - the "Press Enter to submit form" overlap on Plan number fields;
   - the View all date-cell highlight;
   - "Paid with: None" not being offered for UPI/cash rules.
3. If fingerprint unlock ever breaks on the phone:
   - Check that the server `.env` `QORVIAN_*` values exactly match the URL the PWA opens.
   - Check `journalctl -u app`.
   - Inspect `passkeys` with a read-only query.
   - Never log credential or challenge bytes.

## Key constraints

- **User rules:**
  - Run ruff + full pytest before every commit.
  - Commit locally; push and deploy only when asked. When deploying, follow CLAUDE.md's deploy
    steps, back up first, and take a named DB copy for any schema change.
  - Never touch the real `expenses.db` locally. Migrations are additive only.
- **Keep the login screen design and the PIN logic exactly as they are.** Without a registered
  device the login must look identical to before.
- **Security:** escape every data value in HTML (`ui.e()`), and never log credentials or
  challenges.
- **Browser checks:** demo app on a scratch DB copy, e.g.
  `EXPENSE_DB=<scratch>.db APP_PIN=123456 GEMINI_API_KEY= QORVIAN_RP_ID=localhost QORVIAN_ORIGIN=http://localhost:8599 .venv/Scripts/streamlit run app.py --server.port 8599 --server.headless true`.
  Then drive headless Chrome over CDP with `websockets`. The first cold load takes ~30 s.
- **Session scratchpad:** CDP helper scripts (`drv.py`, `fp_check.py`, `plan_saves.py`,
  `plan_layout.py`) are in
  `C:\Users\tanma\AppData\Local\Temp\claude\52f76670d1415211\c68b7666-ea95-48d5-9763-be810655571a\scratchpad\`.
  They may have been cleared; the patterns are described above.
- **The user is on Android** (Chrome PWA); earlier notes also mention an iPhone keyboard. They
  want short, plain answers.

## Memory pointers

- Searches worth re-running (claude-mem `search`, project gpprac): "fingerprint unlock WebAuthn
  passkey", "Plan redesign overlay rows budgets", "input styling THEME_CSS wells".
- Session-start observations #1527 (Streamlit 1.67 gotchas recorded in CLAUDE.md) and #1528
  (CLAUDE.md commit) are the earlier context. This session's work is summarized above and in
  CLAUDE.md.
