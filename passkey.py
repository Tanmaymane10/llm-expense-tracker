"""Fingerprint unlock: WebAuthn platform passkeys for the one QORVIAN user, next to the PIN.

Server side (py_webauthn): options with a fresh random challenge kept in the Streamlit session
for 60 s and used once; responses verified for origin, RP ID, user verification (the fingerprint
or screen lock must really be checked) and sign count. Browser side: FINGERPRINT, a Streamlit
1.67 Custom Components v2 element (st.components.v2.component) that calls
navigator.credentials.create/get and sends the result back as a trigger value.

Never log credentials or challenges: errors carry only a short reason.
"""
import os
import secrets
import sqlite3
import time
from datetime import datetime

import streamlit as st
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import (
    bytes_to_base64url,
    parse_authentication_credential_json,
    parse_registration_credential_json,
)
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

import core

CHALLENGE_SECONDS = 60
USER_ID = b"qorvian-owner"  # one user, so a fixed handle: no usernames
MAX_LABEL = 40


class PasskeyError(Exception):
    """A rejected setup or unlock. The message is a short reason, never request data."""


def rp_id() -> str:
    return os.environ.get("QORVIAN_RP_ID", "localhost")


def origin() -> str:
    return os.environ.get("QORVIAN_ORIGIN", "http://localhost:8501")


# ---------------------------------------------------------------- storage (core.init_db table)
def list_credentials() -> list:
    with core.get_conn() as conn:
        rows = conn.execute("SELECT id, label, created_at FROM passkeys ORDER BY id").fetchall()
    return [{"id": i, "label": label, "created_at": created} for i, label, created in rows]


def has_credentials() -> bool:
    """The PIN screen runs before init_db: a database without the table has none."""
    try:
        with core.get_conn() as conn:
            return conn.execute("SELECT 1 FROM passkeys LIMIT 1").fetchone() is not None
    except sqlite3.OperationalError:
        return False


def remove_credential(passkey_id: int) -> bool:
    with core.get_conn() as conn:
        return conn.execute("DELETE FROM passkeys WHERE id = ?", (passkey_id,)).rowcount > 0


def _credential_ids() -> list:
    with core.get_conn() as conn:
        return [r[0] for r in conn.execute("SELECT credential_id FROM passkeys")]


def check_label(value) -> str:
    label = " ".join(str(value or "").split())[:MAX_LABEL]
    return label or "This device"


# ---------------------------------------------------------------- challenges
def _options(session, kind: str, build) -> dict:
    """The pending options for `kind` ('register' / 'login'), reused while the challenge is
    fresh so the browser and the session agree; a new random challenge after 60 s or use."""
    pending = session.get(f"passkey_{kind}")
    now = time.time()
    if not pending or now - pending["at"] >= CHALLENGE_SECONDS:
        challenge = secrets.token_bytes(32)
        pending = {"challenge": challenge, "at": now, "options": options_to_json(build(challenge))}
        session[f"passkey_{kind}"] = pending
    left = CHALLENGE_SECONDS - (now - pending["at"])
    return {"options": pending["options"], "ttl_ms": int(left * 1000)}


def _take_challenge(session, kind: str) -> bytes:
    """Single use: the challenge leaves the session before it is checked."""
    pending = session.pop(f"passkey_{kind}", None)
    if not pending:
        raise PasskeyError("no pending challenge")
    if time.time() - pending["at"] >= CHALLENGE_SECONDS:
        raise PasskeyError("challenge expired")
    return pending["challenge"]


def drop_challenge(session, kind: str) -> None:
    session.pop(f"passkey_{kind}", None)


def refresh(session, kind: str, stale) -> None:
    """The browser's challenge ran out. Drop it only if the session still holds that one: an
    expired challenge is already replaced at render, and that new one must stay."""
    pending = session.get(f"passkey_{kind}")
    if pending and isinstance(stale, str) and bytes_to_base64url(pending["challenge"]) == stale:
        drop_challenge(session, kind)


# ---------------------------------------------------------------- registration (when unlocked)
def registration_options(session) -> dict:
    def build(challenge):
        return generate_registration_options(
            rp_id=rp_id(), rp_name="QORVIAN", user_id=USER_ID, user_name="owner",
            user_display_name="QORVIAN", challenge=challenge, timeout=CHALLENGE_SECONDS * 1000,
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.REQUIRED),
            exclude_credentials=[PublicKeyCredentialDescriptor(id=c) for c in _credential_ids()])
    return _options(session, "register", build)


def finish_registration(session, credential: dict, label) -> str:
    challenge = _take_challenge(session, "register")
    try:
        verified = verify_registration_response(
            credential=parse_registration_credential_json(credential),
            expected_challenge=challenge, expected_rp_id=rp_id(), expected_origin=origin(),
            require_user_verification=True)
    except (WebAuthnException, ValueError, TypeError, KeyError) as e:
        raise PasskeyError("registration not verified") from e
    label = check_label(label)
    with core.get_conn() as conn:
        conn.execute("INSERT INTO passkeys (credential_id, public_key, sign_count, label, "
                     "created_at) VALUES (?, ?, ?, ?, ?)",
                     (verified.credential_id, verified.credential_public_key,
                      verified.sign_count, label, datetime.now().isoformat(timespec="seconds")))
    return label


# ---------------------------------------------------------------- unlock
def authentication_options(session) -> dict:
    def build(challenge):
        return generate_authentication_options(
            rp_id=rp_id(), challenge=challenge, timeout=CHALLENGE_SECONDS * 1000,
            allow_credentials=[PublicKeyCredentialDescriptor(id=c) for c in _credential_ids()],
            user_verification=UserVerificationRequirement.REQUIRED)
    return _options(session, "login", build)


def finish_authentication(session, credential: dict) -> None:
    """Raises PasskeyError unless the response is a fresh, verified fingerprint unlock with a
    registered credential; then stores the new sign count."""
    challenge = _take_challenge(session, "login")
    try:
        parsed = parse_authentication_credential_json(credential)
    except (WebAuthnException, ValueError, TypeError, KeyError) as e:
        raise PasskeyError("bad response") from e
    with core.get_conn() as conn:
        row = conn.execute("SELECT id, public_key, sign_count FROM passkeys WHERE "
                           "credential_id = ?", (parsed.raw_id,)).fetchone()
    if row is None:
        raise PasskeyError("unknown credential")
    try:
        verified = verify_authentication_response(
            credential=parsed, expected_challenge=challenge, expected_rp_id=rp_id(),
            expected_origin=origin(), credential_public_key=row[1],
            credential_current_sign_count=row[2], require_user_verification=True)
    except (WebAuthnException, ValueError, TypeError, KeyError) as e:
        raise PasskeyError("unlock not verified") from e
    with core.get_conn() as conn:
        conn.execute("UPDATE passkeys SET sign_count = ? WHERE id = ?",
                     (verified.new_sign_count, row[0]))


# ---------------------------------------------------------------- browser element
FINGERPRINT_SVG = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M12 11v3a8 8 0 0 1-1.2 4.2"/><path d="M8.5 9.5A3.5 3.5 0 0 1 15.5 11v2a12 12 0 '
    '0 1-.9 4.6"/><path d="M5.6 7.2A7.5 7.5 0 0 1 19.5 11v1.5"/><path d="M4.5 11v1a11 11 0 0 '
    '0 1.2 5"/><path d="M8.5 13.5a10 10 0 0 1-1 4.5"/><path d="M19.2 16.5a14 14 0 0 1-.8 '
    '2.5"/></svg>')

CSS = """
button {
  width: 100%; min-height: 54px; border-radius: 16px; cursor: pointer;
  display: flex; align-items: center; justify-content: center; gap: 8px;
  font: 700 16px Inter, system-ui, sans-serif;
}
button.outline { background: transparent; border: 1px solid #C8F25A; color: #C8F25A; }
button.outline:hover { background: rgba(200,242,90,0.08); }
button.primary { min-height: 50px; background: #C8F25A; border: 0; color: #0B0E13;
  font-size: 15px; }
button:focus-visible { outline: 2px solid #C8F25A; outline-offset: 2px; }
button[hidden] { display: none; }
"""

JS = """
const dec = (s) => {
  const b = atob(s.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - s.length % 4) % 4));
  return Uint8Array.from(b, (c) => c.charCodeAt(0)).buffer;
};
const enc = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)))
  .replace(/\\+/g, '-').replace(/\\//g, '_').replace(/=+$/, '');

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let btn = parentElement.querySelector('button');
  if (!btn) {
    btn = document.createElement('button');
    btn.type = 'button';
    parentElement.appendChild(btn);
  }
  btn.className = data.variant;
  btn.innerHTML = data.icon + '<span></span>';
  btn.querySelector('span').textContent = data.label;
  const s = parentElement.__fp || (parentElement.__fp = {});
  s.data = data;
  const fresh = s.options !== data.options;
  if (fresh) { s.options = data.options; s.at = Date.now(); }
  if (!window.PublicKeyCredential || !navigator.credentials) { btn.hidden = true; return; }
  // not supported here (no fingerprint / screen lock): hide quietly
  PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()
    .then((ok) => { btn.hidden = !ok; }).catch(() => { btn.hidden = true; });

  const run = async () => {
    const d = s.data;
    if (s.busy) return;
    if (Date.now() - s.at > d.ttl_ms - 5000) {  // challenge (nearly) expired: ask for a new one
      s.pending = true;
      setTriggerValue('result', { refresh: JSON.parse(d.options).challenge });
      return;
    }
    s.busy = true;
    try {
      const o = JSON.parse(d.options);
      o.challenge = dec(o.challenge);
      let out;
      if (d.mode === 'create') {
        o.user.id = dec(o.user.id);
        (o.excludeCredentials || []).forEach((c) => { c.id = dec(c.id); });
        const c = await navigator.credentials.create({ publicKey: o });
        out = { id: c.id, rawId: enc(c.rawId), type: c.type,
          authenticatorAttachment: c.authenticatorAttachment,
          clientExtensionResults: c.getClientExtensionResults(),
          response: { clientDataJSON: enc(c.response.clientDataJSON),
            attestationObject: enc(c.response.attestationObject),
            transports: c.response.getTransports ? c.response.getTransports() : [] } };
      } else {
        (o.allowCredentials || []).forEach((c) => { c.id = dec(c.id); });
        const c = await navigator.credentials.get({ publicKey: o });
        out = { id: c.id, rawId: enc(c.rawId), type: c.type,
          authenticatorAttachment: c.authenticatorAttachment,
          clientExtensionResults: c.getClientExtensionResults(),
          response: { clientDataJSON: enc(c.response.clientDataJSON),
            authenticatorData: enc(c.response.authenticatorData),
            signature: enc(c.response.signature),
            userHandle: c.response.userHandle ? enc(c.response.userHandle) : null } };
      }
      s.options = null;  // used: the next render brings a new challenge
      setTriggerValue('result', { credential: out });
    } catch (e) {  // cancelled, timed out or blocked: quiet, the button stays
      const why = e && e.name === 'NotAllowedError' ? 'cancelled' : 'failed';
      setTriggerValue('result', { error: why });
    } finally {
      s.busy = false;
    }
  };
  btn.onclick = run;
  if (s.pending && fresh) { s.pending = false; run(); }  // the new challenge is here
  else if (data.auto && !window.__qorvianFpAuto) { window.__qorvianFpAuto = true; run(); }
}
"""

FINGERPRINT = st.components.v2.component("qorvian_fingerprint", css=CSS, js=JS)


def widget(mode: str, options: dict, label: str, variant: str, key: str, auto: bool = False):
    """Mount the button; returns the trigger value dict (credential / error / refresh) or None
    on runs where nothing came back."""
    res = FINGERPRINT(key=key, on_result_change=lambda: None,
                      data={"mode": mode, "label": label, "variant": variant, "auto": auto,
                            "icon": FINGERPRINT_SVG, **options})
    return res.result
