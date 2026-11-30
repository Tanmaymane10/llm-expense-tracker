"""Fingerprint unlock: options, single-use 60 s challenges, verification inputs, lockout, and the
login screen with and without a registered device. py_webauthn's crypto checks are mocked: the
tests pin what we pass to them and what we do with their answer."""
import json
from types import SimpleNamespace

import pytest
from helpers import query
from streamlit.testing.v1 import AppTest
from test_app_smoke import APP, _walk
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse

import auth
import core
import passkey
import ui

RP, ORIGIN = "aienabledexpensetracker.duckdns.org", "https://aienabledexpensetracker.duckdns.org"
XSS = "<script>alert(1)</script>"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("QORVIAN_RP_ID", RP)
    monkeypatch.setenv("QORVIAN_ORIGIN", ORIGIN)
    auth._attempts.clear()  # shared lockout state: start every test unlocked
    # the browser's JSON is parsed by py_webauthn; here it is passed through as is
    monkeypatch.setattr(passkey, "parse_registration_credential_json", lambda c: c)
    monkeypatch.setattr(passkey, "parse_authentication_credential_json",
                        lambda c: SimpleNamespace(raw_id=bytes.fromhex(c["rawId"]), **c))
    yield
    auth._attempts.clear()


@pytest.fixture
def clock(monkeypatch):
    now = [1_000_000.0]
    monkeypatch.setattr(passkey.time, "time", lambda: now[0])
    monkeypatch.setattr(auth.time, "time", lambda: now[0])
    return now


def fake_verify_registration(calls):
    def verify(*, credential, expected_challenge, expected_rp_id, expected_origin,
               require_user_verification):
        calls.append(dict(challenge=expected_challenge, rp=expected_rp_id,
                          origin=expected_origin, uv=require_user_verification))
        if credential["origin"] != expected_origin:  # what py_webauthn checks in clientData
            raise InvalidRegistrationResponse("Unexpected client data origin")
        return SimpleNamespace(credential_id=b"\x01\x02", credential_public_key=b"pk",
                               sign_count=0)
    return verify


def fake_verify_authentication(calls, new_count=7):
    def verify(*, credential, expected_challenge, expected_rp_id, expected_origin,
               credential_public_key, credential_current_sign_count, require_user_verification):
        calls.append(dict(challenge=expected_challenge, rp=expected_rp_id, origin=expected_origin,
                          key=credential_public_key, count=credential_current_sign_count,
                          uv=require_user_verification))
        if credential.origin != expected_origin:
            raise InvalidAuthenticationResponse("Unexpected client data origin")
        return SimpleNamespace(new_sign_count=new_count)
    return verify


def register(monkeypatch, session=None, label="Pixel phone"):
    session = {} if session is None else session
    calls = []
    monkeypatch.setattr(passkey, "verify_registration_response", fake_verify_registration(calls))
    passkey.registration_options(session)
    passkey.finish_registration(session, {"origin": ORIGIN}, label)
    return calls


# ---------------------------------------------------------------- registration
def test_registration_options_and_success(monkeypatch):
    session = {}
    opts = passkey.registration_options(session)
    o = json.loads(opts["options"])
    assert o["rp"]["id"] == RP and o["authenticatorSelection"]["userVerification"] == "required"
    assert o["authenticatorSelection"]["authenticatorAttachment"] == "platform"
    assert 59_000 < opts["ttl_ms"] <= 60_000
    assert passkey.registration_options(session)["options"] == opts["options"]  # reused

    calls = []
    monkeypatch.setattr(passkey, "verify_registration_response", fake_verify_registration(calls))
    assert passkey.finish_registration(session, {"origin": ORIGIN}, "  Pixel   phone ") == \
        "Pixel phone"
    from webauthn import base64url_to_bytes
    assert calls[0]["challenge"] == base64url_to_bytes(o["challenge"])  # the one sent
    assert len(calls[0]["challenge"]) == 32
    assert (calls[0]["rp"], calls[0]["origin"], calls[0]["uv"]) == (RP, ORIGIN, True)
    assert query("SELECT credential_id, public_key, sign_count, label FROM passkeys") == [
        (b"\x01\x02", b"pk", 0, "Pixel phone")]
    assert passkey.has_credentials() and "passkey_register" not in session


def test_registration_bad_origin_stores_nothing(monkeypatch):
    calls, session = [], {}
    monkeypatch.setattr(passkey, "verify_registration_response", fake_verify_registration(calls))
    passkey.registration_options(session)
    with pytest.raises(passkey.PasskeyError):
        passkey.finish_registration(session, {"origin": "https://evil.example"}, "x")
    assert not passkey.has_credentials()


def test_registration_challenge_is_single_use_and_expires(monkeypatch, clock):
    calls, session = [], {}
    monkeypatch.setattr(passkey, "verify_registration_response", fake_verify_registration(calls))
    passkey.registration_options(session)
    passkey.finish_registration(session, {"origin": ORIGIN}, "a")
    with pytest.raises(passkey.PasskeyError, match="no pending"):  # replay
        passkey.finish_registration(session, {"origin": ORIGIN}, "b")
    passkey.registration_options(session)
    clock[0] += 60
    with pytest.raises(passkey.PasskeyError, match="expired"):
        passkey.finish_registration(session, {"origin": ORIGIN}, "c")
    assert len(calls) == 1 and len(query("SELECT * FROM passkeys")) == 1


def test_new_challenge_after_60_seconds(clock):
    session = {}
    first = passkey.authentication_options(session)["options"]
    clock[0] += 59
    assert passkey.authentication_options(session)["options"] == first
    clock[0] += 1
    assert passkey.authentication_options(session)["options"] != first


# ---------------------------------------------------------------- unlock
def login_with(monkeypatch, session, origin=ORIGIN, raw="0102", calls=None):
    calls = [] if calls is None else calls
    monkeypatch.setattr(passkey, "verify_authentication_response",
                        fake_verify_authentication(calls))
    return auth.fingerprint_unlock({"credential": {"rawId": raw, "origin": origin}}, session)


def test_unlock_success_sets_the_pin_flag_and_sign_count(monkeypatch):
    register(monkeypatch)
    session, calls = {}, []
    o = json.loads(passkey.authentication_options(session)["options"])
    assert o["userVerification"] == "required" and o["rpId"] == RP
    assert [c["id"] for c in o["allowCredentials"]] == ["AQI"]  # base64url of 01 02
    auth._attempts()["fails"] = 3
    assert login_with(monkeypatch, session, calls=calls) is True
    assert session["authed"] is True and auth._attempts()["fails"] == 0
    assert (calls[0]["rp"], calls[0]["origin"], calls[0]["uv"]) == (RP, ORIGIN, True)
    assert (calls[0]["key"], calls[0]["count"]) == (b"pk", 0)
    assert query("SELECT sign_count FROM passkeys") == [(7,)]


def test_unlock_bad_origin_unknown_credential_and_replay(monkeypatch):
    register(monkeypatch)
    session = {}
    passkey.authentication_options(session)
    assert login_with(monkeypatch, session, origin="https://evil.example") is False
    passkey.authentication_options(session)
    assert login_with(monkeypatch, session, raw="0909") is False  # not registered
    passkey.authentication_options(session)
    assert login_with(monkeypatch, session) is True
    session.pop("authed")
    assert login_with(monkeypatch, session) is False  # same response again: challenge used
    assert "authed" not in session and auth._attempts()["fails"] == 0  # no PIN tries used


def test_unlock_expired_challenge(monkeypatch, clock):
    register(monkeypatch)
    session = {}
    passkey.authentication_options(session)
    clock[0] += 61
    assert login_with(monkeypatch, session) is False and "authed" not in session


def test_no_fingerprint_unlock_during_lockout(monkeypatch, clock):
    register(monkeypatch)
    session, calls = {}, []
    passkey.authentication_options(session)
    auth._attempts()["locked_until"] = clock[0] + 600
    assert login_with(monkeypatch, session, calls=calls) is False
    assert not calls and "authed" not in session and "passkey_login" not in session


def test_cancelled_or_refresh_changes_nothing(monkeypatch):
    register(monkeypatch)
    session = {}
    passkey.authentication_options(session)
    auth._attempts()["fails"] = 2
    assert auth.fingerprint_unlock({"error": "cancelled"}, session) is False
    assert auth._attempts()["fails"] == 2 and "passkey_login" in session  # still usable
    # refresh: drop the browser's stale challenge, but never a newer one already rendered
    assert auth.fingerprint_unlock({"refresh": "some-older-challenge"}, session) is False
    assert "passkey_login" in session
    current = json.loads(session["passkey_login"]["options"])["challenge"]
    assert auth.fingerprint_unlock({"refresh": current}, session) is False
    assert "passkey_login" not in session and auth._attempts()["fails"] == 2


# ---------------------------------------------------------------- screens
def _keys(at):
    return [getattr(n, "key", None) for n in _walk(at.main)]


def test_login_screen_unchanged_without_a_credential(monkeypatch):
    monkeypatch.setenv("APP_PIN", "123456")
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert "fp_login" not in _keys(at)
    assert [type(n).__name__ for n in _walk(at.main)
            if type(n).__name__ not in ("Block", "ElementContainer")] == [
        "Markdown", "Html", "Html", "TextInput", "UnknownElement", "Button", "Html", "Html"]


def test_login_screen_offers_fingerprint_when_registered(monkeypatch):
    monkeypatch.setenv("APP_PIN", "123456")
    register(monkeypatch)
    at = AppTest.from_file(APP, default_timeout=60).run()
    keys = _keys(at)
    assert keys.index("fp_login") > keys.index("FormSubmitter:pin_form-Unlock")  # under Unlock
    auth._attempts()["locked_until"] = 9e18  # locked out: no fingerprint button at all
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert "fp_login" not in _keys(at)


def test_plan_security_card_set_up_and_remove(monkeypatch):
    from test_app_smoke import run_app
    at = run_app("Plan")
    assert "fp_setup" in _keys(at) and at.text_input(key="passkey_label").value == "This phone"
    register(monkeypatch, label=XSS)
    at = run_app("Plan")
    assert "fp_setup" not in _keys(at)
    bodies = " ".join(h.proto.body for h in at.get("html")
                      if "/pwa/manifest.webmanifest" not in h.proto.body)
    assert "&lt;script&gt;" in bodies and "<script" not in bodies
    pid = query("SELECT id FROM passkeys")[0][0]
    at.button(key=f"pkremove_{pid}").click().run()
    assert any("Remove fingerprint unlock" in w.value for w in at.warning)
    at.button(key=f"pkno_{pid}").click().run()
    assert passkey.has_credentials()
    at.button(key=f"pkremove_{pid}").click().run()
    at.button(key=f"pkyes_{pid}").click().run()
    assert not passkey.has_credentials() and not at.exception


def test_passkey_row_escapes_label():
    out = ui.passkey_row({"label": XSS, "created_at": "2026-12-01T10:00:00"})
    assert "&lt;script&gt;" in out and "<script" not in out and "Added 1 Dec 2026" in out


def test_table_is_created_by_init_db():
    core.init_db()  # twice is safe
    cols = [r[1] for r in query("PRAGMA table_info(passkeys)")]
    assert cols == ["id", "credential_id", "public_key", "sign_count", "label", "created_at"]
