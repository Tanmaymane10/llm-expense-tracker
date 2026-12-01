"""Streamlit dashboard.  Run with:  streamlit run app.py"""
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import analytics as an
import core
import passkey
import ui
from auth import require_pin
from core import (
    CATEGORIES,
    FREQUENCIES,
    INCOME_SOURCES,
    MAX_AMOUNT_INR,
    MAX_INPUT_CHARS,
    _short,
    add_income,
    budget_status,
    card_cycle,
    card_status,
    chat_turn,
    delete_income,
    due_line,
    get_conn,
    init_db,
    inr,
    list_cards,
    manage_subscription,
    post_due_recurring,
    register_card,
    savings,
    set_budget,
    set_paid_through,
    subscription_status,
)

# "Install as app": Caddy serves /pwa/ on the server (README). st.html is not iframed, so the
# script writes the top-level <head>; each tag is added once, never duplicated on reruns.
PWA_HEAD = """<script>
(() => {
  const tags = [
    ["link", {rel: "manifest", href: "/pwa/manifest.webmanifest"}],
    ["link", {rel: "apple-touch-icon", href: "/pwa/apple-touch-icon.png"}],
    ["meta", {name: "theme-color", content: "#0B0E13"}],
    ["meta", {name: "mobile-web-app-capable", content: "yes"}],
    ["meta", {name: "apple-mobile-web-app-capable", content: "yes"}],
    ["meta", {name: "apple-mobile-web-app-status-bar-style", content: "black-translucent"}],
    ["meta", {name: "apple-mobile-web-app-title", content: "QORVIAN"}],
  ];
  for (const [tag, attrs] of tags) {
    const sel = tag === "link" ? `link[rel="${attrs.rel}"]` : `meta[name="${attrs.name}"]`;
    if (document.head.querySelector(sel)) continue;
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    document.head.appendChild(el);
  }
})();
</script>"""

THEME_CSS = """
<style>
/* Tokens: docs/design/DESIGN-SPEC.md. Accent is the only accent. */
:root {
  --bg: #0B0E13;
  --surface: #151A21;
  --surface-2: #1C222B;
  --inset: #0F1318;
  --border: #232A33;
  --border-2: #2A323D;
  --text: #EEF2F6;
  --muted: #8C97A6;
  --accent: #C8F25A;
  --on-accent: #0B0E13;
  --warn: #F5B84B;
  --warn-ink: #F7C873;
  --danger: #FF7A7A;
  --danger-ink: #FF9A9A;
  --credit: #9BE88A;
}
.stApp { background: var(--bg); color: var(--text); }
/* stMain is what scrolls: reserve the scrollbar on both sides so the column centers on the
   window, like the fixed nav does */
[data-testid="stMain"] { scrollbar-gutter: stable both-edges; }
[data-testid="stHeader"] { background: transparent; }
/* one centered column, also on desktop; room at the bottom for the fixed nav */
[data-testid="stMainBlockContainer"] {
  max-width: 560px;
  /* nav 72px + 16px offset + 24px, plus the phone's home-indicator inset */
  padding: 22px 20px calc(132px + env(safe-area-inset-bottom));
}
[data-testid="stMetricValue"], .num { font-variant-numeric: tabular-nums; }
h1 {
  font-size: 26px !important;
  font-weight: 700 !important;
  padding-top: 0 !important;
}
h2, h3 { font-size: 17px !important; font-weight: 600 !important; }
[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p {
  color: var(--muted) !important;
}
a { color: var(--accent); }

/* cards */
[data-testid="stForm"], [data-testid="stChatMessage"], [data-testid="stMetric"],
[data-testid="stExpander"] details, [data-testid="stDataFrame"],
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 18px;
}
[data-testid="stForm"], [data-testid="stChatMessage"] { padding: 14px 16px; }
[data-testid="stMetric"] {
  padding: 12px 14px;
  border-radius: 14px;
  background: var(--surface-2);
  border: 0;
}
[data-testid="stMetricLabel"] p { color: var(--muted); font-size: 12px; }
[data-testid="stMetricValue"] { font-size: 22px; font-weight: 700; }
[data-testid="stDataFrame"] { padding: 4px; overflow: hidden; }
[data-testid="stVegaLiteChart"],
[data-testid="stArrowVegaLiteChart"] {
  padding: 14px 12px 6px;
  overflow: hidden;
}

.st-key-daily_card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 24px;
  padding: 18px 18px 12px;
  gap: 10px;
}
.st-key-daily_card [data-testid="stVegaLiteChart"],
.st-key-daily_card [data-testid="stArrowVegaLiteChart"] {
  background: transparent;
  border: 0;
  padding: 0;
}
.st-key-tiles [data-testid="stMetric"] {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 20px;
  padding: 14px 16px;
}
.st-key-tiles > div { flex: 1 1 0; min-width: 0; }
.st-key-tiles [data-testid="stMetricValue"] { font-size: 18px; }
.st-key-usage_tiles > div { flex: 1 1 140px; min-width: 0; }
/* buttons: secondary = surface pill, primary = lime */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  min-height: 44px;
  border-radius: 999px;
  border: 1px solid var(--border-2);
  background: var(--surface-2);
  color: var(--text);
  font-weight: 600;
}
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
  border-color: var(--accent);
  color: var(--text);
}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
  background: var(--accent) !important;
  border-color: var(--accent) !important;
  color: var(--on-accent) !important;
}
[data-testid="stBaseButton-primary"] *,
[data-testid="stBaseButton-primaryFormSubmit"] * {
  color: inherit !important;
}
button:focus-visible { outline: 2px solid var(--accent) !important; outline-offset: 2px; }

/* inputs: wells, like the PIN field (ui.PIN_CSS). :where() = 0 specificity, so the PIN
   screen's own rules still win there. Roots are Streamlit 1.67's react-aria markup. */
:where([data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
  [data-testid="stNumberInputContainer"], [data-testid="stDateInputField"],
  [data-testid="stTimeInputTimeDisplay"], [data-testid="stSelectbox"] [role="group"],
  [data-testid="stMultiSelect"] [role="group"], [data-testid="stChatInput"] > div,
  #portal .gdg-style) {
  background: var(--inset) !important;
  border: 1px solid var(--border-2) !important;
  border-radius: 16px !important;
  box-shadow: none !important;
  color: var(--text);
}
:where([data-testid="stTextInputRootElement"], [data-testid="stTextAreaRootElement"],
  [data-testid="stNumberInputContainer"], [data-testid="stDateInputField"],
  [data-testid="stTimeInputTimeDisplay"], [data-testid="stSelectbox"] [role="group"],
  [data-testid="stMultiSelect"] [role="group"], [data-testid="stChatInput"] > div,
  #portal .gdg-style):focus-within {
  border-color: var(--accent) !important;
  box-shadow: 0 0 0 4px rgba(200,242,90,0.10) !important;
}
:where(input, textarea):not(.st-key-pin_gate *)::placeholder {
  color: var(--muted) !important; opacity: 1;
}
:where([data-testid="stDateInputField"], [data-testid="stTimeInputTimeDisplay"])
  [data-placeholder="true"] { color: var(--muted) !important; }
:where([data-testid="stDateInputField"], [data-testid="stTimeInputTimeDisplay"])
  [role="spinbutton"]:focus { color: var(--on-accent) !important; }  /* on the lime highlight */
/* +/- : Streamlit's hover is a lime block with a white icon; keep it a soft tint instead */
:where([data-testid="stNumberInputStepUp"], [data-testid="stNumberInputStepDown"]):is(
  :hover, :active):not(:disabled) {
  background: rgba(200,242,90,0.12) !important; color: var(--accent) !important;
}
hr { border-color: var(--border); }

/* bottom nav: fixed bar. Fallback: delete this rule and the bar is a normal row. */
.st-key-bottomnav {
  position: fixed;
  left: 50%;
  bottom: calc(16px + env(safe-area-inset-bottom));
  transform: translateX(-50%);
  width: min(520px, calc(100% - 40px));  /* = the column's 560px minus its 20px sides */
  height: 72px;
  z-index: 999990;  /* above all page content; this stHorizontalBlock is what paints */
  background: #151A21;
  border: 1px solid #262D37;
  border-radius: 24px;
  padding: 0 4px;
  gap: 0 !important;
  flex-wrap: nowrap !important;
}
/* five equal slots, so the middle "+" sits at the bar's center */
.st-key-bottomnav > div { flex: 1 1 0 !important; min-width: 0; width: auto !important; }
.st-key-bottomnav .stButton { display: flex; justify-content: center; width: 100%; }
.st-key-bottomnav button {
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  max-width: 100%;
  min-height: 56px;
  padding: 4px 2px !important;
  border: 0 !important;
  background: transparent !important;
  color: var(--muted) !important;
  box-shadow: none !important;
}
.st-key-bottomnav button span[data-has-shortcut] {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
}
.st-key-bottomnav button p {
  font-size: 11px !important; font-weight: 500; margin: 0;
  white-space: nowrap; overflow: visible; text-overflow: clip;
}
.st-key-bottomnav button span[data-testid="stIconMaterial"] { font-size: 22px; }
.st-key-bottomnav [data-testid="stBaseButton-primary"] { color: var(--accent) !important; }
/* PWA_HEAD: a script-only st.html would still take a flex gap (16px) above the next element */
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"] > script:only-child) {
  display: none;
}
/* Home card rows: the "Set billing dates" button overlays the row's due slot (top right) */
[class*="st-key-cardrow_"] { position: relative; gap: 0; }
[class*="st-key-carddates_"] {
  position: absolute; right: 14px; top: 10px; width: auto !important;
}
[class*="st-key-carddates_"] button {
  min-height: 24px !important; padding: 0 !important; font-size: 12px;
  color: var(--accent) !important; background: transparent !important; border: 0 !important;
}
[class*="st-key-carddates_"] button p { font-size: 12px !important; }
.st-key-nav_add button {
  /* inside the bar: 48px in a 72px bar leaves 12px each side, enough for an 8px glow */
  width: 48px; height: 48px; min-height: 48px; border-radius: 50% !important;
  padding: 0 !important;
  background: var(--accent) !important;
  color: var(--on-accent) !important;
  box-shadow: 0 0 8px rgba(200, 242, 90, 0.28) !important;
}
/* Home header: lock button as a 44px circle */
.st-key-lock button {
  width: 44px;
  height: 44px;
  min-height: 44px;
  padding: 0 !important;
  border-radius: 50% !important;
  border-color: #262D37 !important;
  background: var(--surface) !important;
}
[class*="st-key-sec_"] { justify-content: space-between; }
[class*="st-key-sec_"] h3 { padding: 0; margin: 0; }
[class*="st-key-sec_"] button { color: var(--accent) !important; min-height: 44px; }
/* the label stays for screen readers only */
.st-key-lock button p,
.st-key-nav_add button p {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0);
}
.st-key-nav_add span[data-testid="stIconMaterial"] { font-size: 26px; }
/* quick-add sheet: anchored to the bottom on phones. Fallback: delete this block and it is
   Streamlit's centered dialog with the same contents. */
[data-testid="stDialog"] [role="dialog"] {
  background: var(--surface) !important;
  border: 1px solid #262D37;
}
/* pills: unselected = surface-2, selected = lime with dark text */
button[data-variant="pills"] {
  min-height: 36px;
  background: var(--surface-2);
  border: 1px solid var(--border-2);
  color: var(--text);
}
button[data-variant="pills"][aria-checked="true"],
button[data-variant="pills"][aria-pressed="true"] {
  background: var(--accent) !important;
  border-color: var(--accent) !important;
  color: var(--on-accent) !important;
  font-weight: 600;
}
button[data-variant="pills"][aria-checked="true"] *,
button[data-variant="pills"][aria-pressed="true"] * { color: inherit !important; }
[class*="st-key-qa_amount"] input { font-size: 32px; font-weight: 700; }

/* ---- Plan (docs/design/plan.dc.html) */
.st-key-plan_d2d [data-testid="stForm"] {
  background: var(--surface); border: 1px solid var(--border); border-radius: 24px;
  padding: 20px;
}
/* side by side fields: equal shares, never wider than the column */
.st-key-d2d_inputs > div, [class*="_row1"] > div, [class*="_row2"] > div,
[class*="st-key-cardrow1_"] > div { flex: 1 1 0; min-width: 0; }
.st-key-d2d_inputs [data-testid="stNumberInputContainer"] { height: 56px; }
.st-key-d2d_inputs [data-testid="stNumberInputContainer"]::before {
  content: "₹"; align-self: center; padding-left: 14px; color: var(--muted); font-size: 18px;
}
.st-key-d2d_inputs input { font-size: 24px; font-weight: 700; padding-left: 4px; }
/* compact ₹ fields (budgets, day-to-day): typed, no +/- */
:is(.st-key-d2d_inputs, .st-key-plan_total, .st-key-plan_budgets)
  :is([data-testid="stNumberInputStepUp"], [data-testid="stNumberInputStepDown"]) {
  display: none;
}
:is(.st-key-plan_total, .st-key-plan_budgets) input {
  text-align: right; font-weight: 600; padding-right: 12px;
}
.st-key-plan_total {
  background: linear-gradient(135deg, rgba(200,242,90,0.12), var(--surface) 60%);
  border: 1px solid rgba(200,242,90,0.28); border-radius: 20px; padding: 16px;
}
/* list cards: rows split by hairlines, like the Home recent list */
:is(.st-key-plan_budgets, .st-key-plan_subs, .st-key-plan_cards) {
  background: var(--surface); border: 1px solid var(--border); border-radius: 20px;
  padding: 4px 16px;
}
[class*="st-key-budrow_"] { padding: 12px 0; border-bottom: 1px solid var(--border); }
[class*="st-key-subrow_"], [class*="st-key-cardplan_"],
[class*="st-key-subpanel_"], [class*="st-key-cardpanel_"] {
  border-bottom: 1px solid var(--border);
}
:is(.st-key-plan_subs, .st-key-plan_cards) > :last-child,
:is(.st-key-plan_subs, .st-key-plan_cards) > :last-child > * { border-bottom: 0; }
[class*="st-key-subpanel_"], [class*="st-key-cardpanel_"] { padding: 4px 0 18px; }
/* text + ₹ field stay on one line: the text shrinks, the field keeps its 104px */
[class*="st-key-budrow_"], .st-key-plan_total_row { flex-wrap: nowrap !important; }
:is([class*="st-key-budrow_"], .st-key-plan_total_row) > :first-child { flex: 1 1 0; min-width: 0; }
.st-key-budgets_more_btn button {
  background: transparent !important; border: 0 !important; color: var(--accent) !important;
  font-weight: 500;
}
/* tappable rows: a transparent button covers the row (not the editor below it) */
[class*="st-key-subrow_"], [class*="st-key-cardplan_"] { position: relative; gap: 0; }
[class*="st-key-subedit_"], [class*="st-key-cardedit_"] {
  position: absolute; inset: 0; width: auto !important;
}
:is([class*="st-key-subedit_"], [class*="st-key-cardedit_"]) :is(.stButton, button) {
  width: 100%; height: 100%; opacity: 0; cursor: pointer;
}
:is([class*="st-key-subrow_"], [class*="st-key-cardplan_"]):has(button:focus-visible) {
  outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 12px;
}
.st-key-plan_subadd {
  background: var(--surface); border: 1px solid rgba(200,242,90,0.35); border-radius: 20px;
  padding: 18px 16px;
}
.st-key-add_card button {
  min-height: 48px; border-radius: 16px; border: 1px dashed var(--accent) !important;
  background: transparent !important; color: var(--accent) !important;
}
.st-key-add_card button * { color: inherit !important; }
.st-key-plan_security {
  background: var(--surface); border: 1px solid var(--border); border-radius: 20px;
  padding: 16px;
}
[class*="st-key-passkey_"] { flex-wrap: nowrap !important; }
[class*="st-key-passkey_"] > :first-child { flex: 1 1 0; min-width: 0; }
.st-key-plan_addcard {
  background: var(--surface); border: 1px solid var(--border); border-radius: 20px;
  padding: 16px;
}
/* full-width saves: taller, 16px corners like the inputs */
:is(.st-key-plan_d2d, .st-key-save_budgets, .st-key-plan_subs, .st-key-plan_subadd,
    .st-key-plan_cards, .st-key-plan_addcard, .st-key-plan_income, .st-key-plan_security)
  :is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"]) {
  min-height: 50px; border-radius: 16px;
}
@media (max-width: 640px) {
  [data-testid="stDialog"] { align-items: flex-end !important; padding: 0 !important; }
  [data-testid="stDialog"] > div { width: 100% !important; max-width: 100% !important; }
  [data-testid="stDialog"] [role="dialog"] {
    width: 100% !important;
    max-width: 100% !important;
    max-height: 92dvh;
    margin: 0 !important;
    border-radius: 28px 28px 0 0 !important;
  }
}
/* the "Press Enter to submit form / apply" hint overlaps narrow fields; Enter still works */
[data-testid="InputInstructions"] { display: none; }
/* on phones, the keyboard owns the bottom of the screen while typing */
@media (pointer: coarse) {
  body:has(textarea:focus, input:focus) .st-key-bottomnav { display: none; }
}
</style>
"""


# ---- chart helpers: transparent background, no grid clutter, the THEME_CSS tokens
ACCENT, ACCENT_SOFT = "#C8F25A", "rgba(200,242,90,0.45)"  # = --accent in THEME_CSS
MUTED = "#8C97A6"
WARN, DANGER = "#F5B84B", "#FF7A7A"


def _style(chart):
    return (chart.configure(background="transparent")
            .configure_view(stroke=None, fill="transparent")
            .configure_axis(domain=False, ticks=False, grid=False, labelColor=MUTED,
                            titleColor=MUTED, labelFontSize=12, labelPadding=6)
            .configure_legend(labelColor=MUTED, titleColor=MUTED, orient="top",
                              symbolType="stroke", title=None, labelFontSize=12))


def glass_line_chart(df: pd.DataFrame, date_format: str = "%d %b"):
    """df: datetime index, one column per series. The first series gets a soft area under it."""
    long = (df.rename_axis("date").reset_index()
            .melt("date", var_name="series", value_name="Rs"))
    names = list(df.columns)
    colors = [ACCENT, ACCENT_SOFT, MUTED][:len(names)]
    color = alt.Color("series:N", scale=alt.Scale(domain=names, range=colors), title=None)
    x = alt.X("date:T", title=None, axis=alt.Axis(format=date_format, grid=False, tickCount=7),
              scale=alt.Scale(nice=False))
    low = min(0.0, float(long["Rs"].min()))  # savings can go negative
    y = alt.Y("Rs:Q", title=None, scale=alt.Scale(domainMin=low, nice=True),
              axis=alt.Axis(format="~s"))
    lines = alt.Chart(long).encode(x=x, y=y, color=color).mark_line(
        strokeWidth=2.5, interpolate="monotone")
    if len(names) == 1:  # a fill under one of several lines reads as that series' band
        lines = alt.Chart(long).mark_area(opacity=0.15, interpolate="monotone",
                                          color=colors[0]).encode(x=x, y=y) + lines
    # right padding keeps the last x label from being cut off
    return _style(lines.properties(height=280, padding={"left": 5, "top": 5, "bottom": 5,
                                                        "right": 28}))


def daily_chart(daily: pd.DataFrame):
    """daily: an.daily_series() frame. No axes: the card's caption names the dates."""
    data = daily.rename_axis("date").reset_index().rename(columns={"Daily": "v",
                                                                   "7-day avg": "avg"})
    x = alt.X("date:T", axis=None, scale=alt.Scale(nice=False))
    y = alt.Y("v:Q", axis=None, scale=alt.Scale(domainMin=0, nice=True))
    base = alt.Chart(data).encode(x=x)
    fill = base.mark_area(interpolate="monotone", line=False, color=alt.Gradient(
        gradient="linear", x1=1, x2=1, y1=1, y2=0,
        stops=[alt.GradientStop(color="rgba(200,242,90,0)", offset=0),
               alt.GradientStop(color="rgba(200,242,90,0.28)", offset=1)])).encode(y=y)
    line = base.mark_line(color=ACCENT, strokeWidth=2.2, interpolate="monotone").encode(
        y=y, tooltip=[alt.Tooltip("date:T", format="%a %d %b"),
                      alt.Tooltip("v:Q", format=",.0f", title="₹")])
    avg = base.mark_line(color=MUTED, strokeWidth=1.6, strokeDash=[4, 4],
                         interpolate="monotone").encode(y=alt.Y("avg:Q", axis=None))
    peak = alt.Chart(data.nlargest(1, "v").query("v > 0")).mark_point(
        filled=True, fill="#0B0E13", stroke=ACCENT, strokeWidth=2, size=70).encode(x=x, y=y)
    return (fill + line + avg + peak).properties(
        height=130, padding={"left": 0, "top": 6, "right": 0, "bottom": 0}).configure(
        background="transparent").configure_view(stroke=None, fill="transparent")


def glass_bar_chart(df: pd.DataFrame, color: str = ACCENT):
    """df: one value column, index = labels (text or dates). Keeps the row order."""
    col = df.columns[0]
    labels = df.index
    if pd.api.types.is_datetime64_any_dtype(labels):
        labels = labels.strftime("%d %b")
    labels = [str(lbl).split(" ", 1)[1] if str(lbl)[:1].isdigit() and " " in str(lbl)
              and str(lbl).split(" ", 1)[0].isdigit() else str(lbl) for lbl in labels]
    data = pd.DataFrame({"label": labels, "value": df[col].to_numpy()})
    chart = (alt.Chart(data)
             .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, color=color, size=22)
             .encode(x=alt.X("label:N", sort=None, title=None,
                             axis=alt.Axis(labelAngle=0, grid=False)),
                     y=alt.Y("value:Q", title=None, axis=alt.Axis(format="~s")),
                     tooltip=["label", alt.Tooltip("value:Q", format=",.0f", title=col)])
             .properties(height=240))
    return _style(chart)


# ---- cached reads: heavy reads are cached for 60 s, so writes from Telegram or the recurring
# job show up within that. The DB path is part of the key, so each test DB gets its own
# entries. Every UI write clears the cache.
def _recent_rows() -> pd.DataFrame:
    with get_conn() as conn:
        df = pd.read_sql_query(
            "SELECT e.id, e.spent_at, e.item, e.amount_inr, e.category, e.payment_method, "
            "c.card_name, e.recurring_id IS NOT NULL AS auto, e.counts_d2d FROM expenses e "
            "LEFT JOIN credit_cards c ON c.id = e.card_id ORDER BY e.id DESC LIMIT 50", conn)
    df["payment"] = [core.payment_label(m, c) for m, c in
                     zip(df.pop("payment_method"), df.pop("card_name"), strict=True)]
    df["spent_at"] = pd.to_datetime(df["spent_at"], errors="coerce")
    df["auto"] = df["auto"].astype(bool)
    df["counts_d2d"] = df["counts_d2d"].map({1: "yes", 0: "no"}).fillna("default")
    return df[["id", "spent_at", "item", "amount_inr", "category", "payment", "counts_d2d",
               "auto"]]


_READS = {
    "expenses": an.load_expenses, "income": an.load_income, "llm_calls": an.load_llm_calls,
    "budget_status": budget_status,
    "card_status": card_status, "subscription_status": subscription_status,
    "savings": savings, "list_cards": list_cards, "recent": _recent_rows,
    "local_saves": an.local_saves, "quick_items": core.quick_items,
    "payment_options": core.payment_options, "month_figures": core.month_figures,
    "month_spend": core.month_spend,
}


@st.cache_data(ttl=60, show_spinner=False)
def _cached(name: str, db_path: str, *args):
    return _READS[name](*args)


def read(name: str, *args):
    return _cached(name, core.DB_PATH, *args)


def _money(df: pd.DataFrame, *cols):
    """Show `cols` as ₹ text; the data stays numeric underneath, so sorting still works."""
    return df.style.format(inr, subset=[c for c in cols if c in df.columns], na_rep="")


def _after_write(msg: str):
    """Toast, drop cached reads so the redraw shows the change, then rerun."""
    st.toast(msg)
    st.cache_data.clear()
    st.rerun()


def _bill(c: dict) -> str:
    return f"{c['prev_start']:%d %b}-{c['prev_end']:%d %b} ({inr(c['amount_due'])})"


def _mark_paid_controls(c: dict):
    """Plan tab: mark the closed statement paid (with a confirm step), and Undo right after."""
    name, key = c["card"], str(c["id"])
    if c["paid"] is False:
        if st.button("Mark bill paid", key=f"markpaid_{key}"):
            st.session_state.confirm_paid = key
        if st.session_state.get("confirm_paid") == key:
            st.warning(f"Mark the {name} bill for {_bill(c)} as paid? "
                       "This logs no expense or income.")
            yes, no = st.columns(2)
            if yes.button("Yes, mark paid", type="primary", key=f"yespaid_{key}"):
                st.session_state.undo_paid = (key, c["id"], c["paid_through"])
                del st.session_state.confirm_paid
                _after_write(register_card(name, bill_paid=True))
            if no.button("Cancel", key=f"cancelpaid_{key}"):
                del st.session_state.confirm_paid
                st.rerun()
    undo = st.session_state.get("undo_paid")
    if undo and undo[0] == key and st.button("Undo paid", key=f"undopaid_{key}"):
        set_paid_through(undo[1], undo[2])
        del st.session_state.undo_paid
        _after_write(f"{name}: bill marked unpaid again.")


FIRST_BUDGETS = ["food", "groceries", "transport", "shopping", "entertainment", "health"]


def _toggle(key: str, value):
    """Open `value` in the `key` panel, or close it when it is already open. Each open gets
    fresh widget keys (`<key>_v`), so the panel shows the saved values, not stale edits."""
    opening = st.session_state.get(key) != value
    st.session_state[key] = value if opening else None
    if opening:
        st.session_state[f"{key}_v"] = st.session_state.get(f"{key}_v", 0) + 1


def render_d2d_settings(fig: dict):
    with st.container(key="plan_d2d"):
        with st.form("d2d_form", border=False):
            st.html(ui.d2d_head())
            with st.container(horizontal=True, key="d2d_inputs"):
                new_target = st.number_input("Target", 1.0, float(MAX_AMOUNT_INR), fig["target"],
                                             step=500.0, format="%.0f")
                new_limit = st.number_input("Limit", 1.0, float(MAX_AMOUNT_INR), fig["limit"],
                                            step=500.0, format="%.0f")
            st.html(ui.d2d_range(fig))
            st.caption("Changing these also applies to past months.")
            if st.form_submit_button("Save target and limit", type="primary", width="stretch"):
                try:
                    _after_write(core.set_d2d_limits(new_target, new_limit))
                except ValueError as e:
                    st.error(str(e))


def _budget_input(category: str, budget, label: str):
    """Compact ₹ field; empty or 0 = no budget. The key holds the saved value, so a budget
    changed elsewhere (chat) shows fresh instead of the old widget state. Created with
    value=None and seeded via session state: only then can a set budget be emptied (a widget
    created with a number puts the old number back)."""
    key = f"bud_{category}_{budget or 0:g}"
    st.session_state.setdefault(key, budget or None)
    return st.number_input(label, 0.0, float(MAX_AMOUNT_INR), value=None, step=500.0,
                           format="%.0f", placeholder="Set", label_visibility="collapsed",
                           key=key, width=104)


def _toggle_more():
    st.session_state.budgets_more = not st.session_state.get("budgets_more", False)


def render_budgets(commit: float, today: date):
    st.html(ui.section_head("Monthly budgets", "Empty = no budget"))
    budgets = {r["category"]: r["budget"] for r in read("budget_status")}
    spend = read("month_spend", today)
    inputs = {}  # only the rows shown this run are compared on Save
    with st.container(key="plan_total", gap="small"):
        with st.container(horizontal=True, vertical_alignment="center", key="plan_total_row"):
            st.html(ui.total_budget_head())
            inputs["overall"] = _budget_input("overall", budgets.get("overall"),
                                              core.budget_label("overall"))
        st.html(ui.total_budget_foot(spend.get("overall", 0.0), budgets.get("overall"), commit))
    more = st.session_state.get("budgets_more", False)
    rest = [c for c in CATEGORIES if c not in FIRST_BUDGETS]
    with st.container(key="plan_budgets", gap=None):
        for cat in FIRST_BUDGETS + (rest if more else []):
            with st.container(horizontal=True, vertical_alignment="center", key=f"budrow_{cat}"):
                st.html(ui.budget_row(cat, spend.get(cat, 0.0), budgets.get(cat)))
                inputs[cat] = _budget_input(cat, budgets.get(cat), f"{cat.capitalize()} budget")
        st.button("Show fewer" if more else f"Show {', '.join(rest)}", key="budgets_more_btn",
                  type="tertiary", width="stretch", on_click=_toggle_more)
    if st.button("Save budgets", type="primary", width="stretch", key="save_budgets"):
        changed = {c: v or 0.0 for c, v in inputs.items() if (v or 0.0) != budgets.get(c, 0.0)}
        if not changed:
            st.toast("No changes.")
            return
        try:
            for cat, amount in changed.items():
                set_budget(cat, float(amount))
        except ValueError as e:
            st.error(str(e))
            return
        _after_write(f"Saved {len(changed)} budget change(s).")


NO_CARD = "None (UPI / cash / bank)"


def _sub_fields(cur, k: str) -> dict:
    """The recurring form, one column on phones: item + amount, category, repeats, then the
    day (or a date) + paid with. `cur` is the rule being edited, None to add."""
    today = date.today()
    opts = dict(read("payment_options"))
    cur_label = cur and core.payment_label(cur["payment_method"], cur["card_name"])
    if cur_label and cur_label not in opts:  # a method no expense uses yet: keep it
        opts[cur_label] = (cur["payment_method"], cur["card_name"])
    paid_opts = [NO_CARD, *opts]  # NO_CARD clears the card and the method
    with st.container(horizontal=True, key=f"{k}_row1"):
        item = st.text_input("Item", value=cur["item"] if cur else "", disabled=bool(cur),
                             max_chars=80, placeholder="e.g. Netflix", key=f"{k}_item")
        amount = st.number_input("Amount (₹)", 0.0, float(MAX_AMOUNT_INR),
                                 value=float(cur["amount_inr"]) if cur else None, step=100.0,
                                 format="%.0f", placeholder="₹ 0", key=f"{k}_amount")
    category = st.pills("Category", CATEGORIES, required=True, key=f"{k}_cat",
                        default=cur["category"] if cur else "entertainment")
    freq = st.segmented_control("Repeats", FREQUENCIES, format_func=str.capitalize,
                                default=cur["frequency"] if cur else "monthly", required=True,
                                key=f"{k}_freq")
    with st.container(horizontal=True, key=f"{k}_row2"):
        if freq == "monthly":
            when = st.number_input("On day", 1, 31, value=(cur and cur["day"]) or today.day,
                                   step=1, key=f"{k}_day")
        else:
            when = st.date_input("Payment date", key=f"{k}_date",
                                 value=date.fromisoformat(cur["start_date"]) if cur else today)
        paid = st.selectbox("Paid with", paid_opts, key=f"{k}_paid",
                            index=paid_opts.index(cur_label) if cur_label else 0)
    return {"item": item, "amount": amount, "category": category, "freq": freq,
            "when": when, "paid": paid, "opts": opts, "cur_label": cur_label}


def _save_sub(cur, f: dict):
    if f["amount"] is None:
        st.error("Enter an amount")
        return
    monthly = f["freq"] == "monthly"
    kw = {"amount_inr": f["amount"], "category": f["category"], "frequency": f["freq"],
          "day": f["when"] if monthly else None,
          "start_date": None if monthly else f["when"].isoformat()}
    if f["paid"] == NO_CARD:
        kw["remove_card"] = bool(cur and (cur["card_name"] or cur["payment_method"]))
    elif not cur or f["paid"] != f["cur_label"]:  # unchanged: leave method and card alone
        kw["payment_method"], kw["card_name"] = f["opts"][f["paid"]]
    try:
        msg = manage_subscription("update" if cur else "add", cur["item"] if cur else f["item"],
                                  **kw)
    except ValueError as e:
        st.error(str(e))
        return
    if not cur:  # a fresh, empty add form
        st.session_state.subadd_v = st.session_state.get("subadd_v", 0) + 1
    _after_write(msg)


def _sub_editor(rule: dict):
    """The tapped row's editor: save changes, pause/resume, cancel with a confirm."""
    target = rule["item"]
    f = _sub_fields(rule, f"sub{rule['id']}_{st.session_state.get('edit_sub_v', 0)}")
    if st.button("Save subscription", type="primary", width="stretch",
                 key=f"savesub_{rule['id']}"):
        _save_sub(rule, f)
    with st.container(horizontal=True, key=f"subactions_{rule['id']}"):
        if st.button("Pause" if rule["status"] == "active" else "Resume",
                     key=f"pausesub_{rule['id']}"):
            _after_write(manage_subscription(
                "pause" if rule["status"] == "active" else "resume", target))
        if st.button("Cancel subscription", key=f"cancelsub_{rule['id']}"):
            st.session_state.confirm_cancel = target
    if st.session_state.get("confirm_cancel") == target:
        st.warning(f"Cancel {target}? No more payments are logged; past ones stay.")
        yes, no = st.columns(2)
        if yes.button("Yes, cancel it", type="primary"):
            del st.session_state.confirm_cancel
            _after_write(manage_subscription("cancel", target))
        if no.button("Keep it"):
            del st.session_state.confirm_cancel
            st.rerun()


def render_subscriptions(subs: list, commit: float, today: date):
    st.html(ui.section_head("Recurring", f"{inr(commit)} / month"))
    if subs:
        with st.container(key="plan_subs", gap=None):
            for r in subs:
                with st.container(key=f"subrow_{r['id']}"):
                    st.html(ui.sub_row(r, today))
                    st.button(f"Edit {r['item']}", key=f"subedit_{r['id']}", on_click=_toggle,
                              args=("edit_sub", r["id"]))
                if st.session_state.get("edit_sub") == r["id"]:  # outside the row's overlay
                    with st.container(key=f"subpanel_{r['id']}"):
                        _sub_editor(r)
    with st.container(key="plan_subadd"):
        st.html(ui.form_head("Add recurring", "Logged automatically on its day"))
        f = _sub_fields(None, f"subadd_{st.session_state.get('subadd_v', 0)}")
        if st.button("Add recurring", type="primary", width="stretch", key="add_sub"):
            _save_sub(None, f)
        st.caption("Or say \"netflix 649 every month on the 5th\" on Home.")


def _card_editor(c: dict):
    """Billing cycle, due day and limit of one card, with a live preview, then Mark paid."""
    name, k = c["card"], c["id"]  # per-card keys, so values don't carry over between cards
    with st.container(horizontal=True, key=f"cardrow1_{k}"):
        sday = st.number_input("Last day of billing cycle", 1, 31, value=c["statement_day"],
                               step=1, key=f"sday_{k}",
                               help="The last day whose spends are on a bill, e.g. 13 when the "
                               "bill is generated on the 14th. Days 29-31 fall on the month's "
                               "last day when shorter.")
        dday = st.number_input("Due day", 1, 31, value=c["due_day"], step=1, key=f"dday_{k}",
                               help="Leave empty to pay by month-end")
    limit = st.number_input("Credit limit (₹)", 1.0, float(MAX_AMOUNT_INR), value=c["limit"],
                            step=5000.0, format="%.0f", key=f"limit_{k}",
                            help="Total limit, not available limit")
    month_end = st.checkbox("Pay by month-end (no due day)", value=c["due_day"] is None,
                            key=f"monthend_{k}")
    if sday:  # recomputed on every edit, so a wrong day shows before saving
        cy = card_cycle(sday, None if month_end else dday, date.today())
        nxt = cy["cur_end"] + timedelta(days=1)
        st.caption(f"Last bill: {_short(cy['prev_start'])} – {_short(cy['prev_end'])}, "
                   f"generated on {_short(cy['cur_start'])}, pay by "
                   f"{_short(cy['due_date'])} · Current cycle {_short(cy['cur_start'])} – "
                   f"{_short(cy['cur_end'])}, bill generated on {_short(nxt)}")
        if sday > 28:
            st.caption("In shorter months the cycle ends on the month's last day.")
    if st.button("Save card", type="primary", width="stretch", key=f"savecard_{k}"):
        try:
            _after_write(register_card(name, sday, 0 if month_end else dday, limit))
        except ValueError as e:
            st.error(str(e))
    if c["paid"] is False:
        st.caption(f"Closed cycle {_bill(c)} unpaid.")
    _mark_paid_controls(c)


def render_cards(today: date):
    cards = read("card_status", today)
    pay_by_month_end = cards and all(c["statement_day"] and c["due_day"] is None for c in cards)
    st.html(ui.section_head("Cards & billing",
                            "You pay by month-end" if pay_by_month_end else ""))
    st.caption("The billing cycle's last day and the due day drive the bill reminders. "
               "Without a due day the bill is due on the last day of the month it is "
               "generated in.")
    if cards:
        with st.container(key="plan_cards", gap=None):
            for c in cards:
                with st.container(key=f"cardplan_{c['id']}"):
                    st.html(ui.card_plan_row(c))
                    st.button(f"Edit {c['card']}", key=f"cardedit_{c['id']}", on_click=_toggle,
                              args=("edit_card", c["id"]))
                if st.session_state.get("edit_card") == c["id"]:
                    with st.container(key=f"cardpanel_{c['id']}"):
                        _card_editor(c)
    st.button("+ Add card", key="add_card", width="stretch", on_click=_toggle,
              args=("adding_card", True))
    if st.session_state.get("adding_card"):
        with st.container(key="plan_addcard"):
            name = st.text_input("Card name", max_chars=40, placeholder="e.g. Amazon Pay ICICI",
                                 key=f"newcard_{st.session_state.get('adding_card_v', 0)}")
            if st.button("Add card", type="primary", width="stretch", key="save_new_card"):
                try:
                    msg = register_card(name)
                except ValueError as e:
                    st.error(str(e))
                else:
                    st.session_state.adding_card = None
                    _after_write(msg)


def render_security():
    """Fingerprint unlock (passkey.py): set up one device, or remove it after a confirm."""
    st.html(ui.section_head("Security"))
    creds = passkey.list_credentials()
    with st.container(key="plan_security"):
        st.html(ui.security_head(bool(creds)))
        for c in creds:
            with st.container(horizontal=True, vertical_alignment="center",
                              key=f"passkey_{c['id']}"):
                st.html(ui.passkey_row(c))
                if st.button("Remove", key=f"pkremove_{c['id']}"):
                    st.session_state.confirm_passkey = c["id"]
            if st.session_state.get("confirm_passkey") == c["id"]:
                st.warning(f"Remove fingerprint unlock for {c['label']}? "
                           "You can set it up again; the PIN still works.")
                yes, no = st.columns(2)
                if yes.button("Yes, remove", type="primary", key=f"pkyes_{c['id']}"):
                    del st.session_state.confirm_passkey
                    passkey.remove_credential(c["id"])
                    _after_write("Fingerprint unlock removed.")
                if no.button("Cancel", key=f"pkno_{c['id']}"):
                    del st.session_state.confirm_passkey
                    st.rerun()
        if creds:
            return
        label = st.text_input("Device name", value="This phone", max_chars=passkey.MAX_LABEL,
                              key="passkey_label")
        res = passkey.widget("create", passkey.registration_options(st.session_state),
                             "Set up", "primary", key="fp_setup")
        if not res:
            return
        if res.get("refresh"):
            passkey.refresh(st.session_state, "register", res["refresh"])
            st.rerun()
        if isinstance(res.get("credential"), dict):
            try:
                saved = passkey.finish_registration(st.session_state, res["credential"], label)
            except passkey.PasskeyError:
                st.error("Fingerprint unlock could not be set up. Try again.")
            else:
                _after_write(f"Fingerprint unlock is on for {saved}.")
        elif res.get("error") == "failed":  # "cancelled" stays quiet
            st.caption("This browser could not set up fingerprint unlock.")


def render_income():
    st.html(ui.section_head("Income"))
    st.caption("Salary, freelance or other money received. Refunds and cashback are not income.")
    with st.container(key="plan_income"):
        with st.form("income_form", clear_on_submit=True):
            with st.container(horizontal=True, key="income_row1"):
                amount = st.number_input("Amount (₹)", min_value=0.0, step=1000.0,
                                         max_value=float(MAX_AMOUNT_INR), format="%.0f")
                source = st.selectbox("Source", INCOME_SOURCES)
            with st.container(horizontal=True, key="income_row2"):
                received = st.date_input("Received on", value=date.today(), max_value=date.today())
                note = st.text_input("Note (optional)", max_chars=80)
            if st.form_submit_button("Add income", type="primary", width="stretch"):
                try:
                    _after_write(add_income(amount, source, received.isoformat(), note, "plan tab"))
                except ValueError as e:
                    st.error(str(e))

    rows = read("income").head(10)
    if rows.empty:
        return
    st.caption("Last 10 entries")
    st.dataframe(_money(rows.drop(columns="month").fillna({"note": ""}), "amount_inr"),
                 hide_index=True,
                 width="stretch",
                 column_config={"id": "Id", "source": "Source", "note": "Note",
                                "received_at": st.column_config.DatetimeColumn(
                                    "Received", format="YYYY-MM-DD"),
                                "amount_inr": "Amount (₹)"})
    labels = {int(r.id): f"#{r.id} {r.received_at:%Y-%m-%d} {r.source} {inr(r.amount_inr)}"
              for r in rows.itertuples()}
    pick = st.selectbox("Delete an entry", list(labels), format_func=labels.get, index=None,
                        placeholder="Choose an entry")
    if pick is not None and st.button("Delete"):
        st.session_state.confirm_income = pick
    if st.session_state.get("confirm_income") in labels:
        target = st.session_state.confirm_income
        st.warning(f"Delete {labels[target]}? This cannot be undone.")
        yes, no = st.columns(2)
        if yes.button("Yes, delete", type="primary"):
            delete_income(target)
            del st.session_state.confirm_income
            _after_write("Income entry deleted.")
        if no.button("Cancel"):
            del st.session_state.confirm_income
            st.rerun()


def render_plan():
    today = date.today()
    subs = read("subscription_status", today)
    commit = ui.committed(subs)
    st.html(ui.plan_head(today))
    render_d2d_settings(read("month_figures", today))
    render_budgets(commit, today)
    render_subscriptions(subs, commit, today)
    render_cards(today)
    render_security()
    render_income()


UNDO_SECONDS = 120


@contextmanager
def _undoable():
    """Collect the ids a save creates so Undo can remove exactly those. Ends any older Undo."""
    st.session_state.pop("undo", None)
    ids = []
    token = core.saved_ids.set(ids)
    try:
        yield
    finally:
        core.saved_ids.reset(token)
        if ids:
            st.session_state.undo = {"rows": core.expense_snapshot(ids), "at": time.time()}


def render_undo():
    undo = st.session_state.get("undo")
    if not undo:
        return
    if time.time() - undo["at"] > UNDO_SECONDS:
        del st.session_state.undo
        if st.session_state.get("undo_btn"):  # clicked after the time ran out
            st.warning("Too late to undo; the entries are kept.")
        return
    n = len(undo["rows"])
    if st.button(f"Undo ({n} {'entry' if n == 1 else 'entries'})", key="undo_btn"):
        del st.session_state.undo
        deleted, edited, gone = core.undo_expenses(undo["rows"])
        notes = [f"Removed {deleted} {'entry' if deleted == 1 else 'entries'}."]
        if edited:
            notes.append(f"{edited} edited after saving, so kept.")
        if gone:
            notes.append(f"{gone} already deleted.")
        _after_write(" ".join(notes))


def _open_sheet(cur: dict):
    """Ask for the quick-add sheet on this run. `sheet` gives its widgets fresh keys, so a new
    tap is prefilled from `cur` instead of keeping the last sheet's values."""
    st.session_state.sheet = st.session_state.get("sheet", 0) + 1
    st.session_state.qa_open = cur


def _chip_picked(items: list, labels: list, key: str):
    pick = st.session_state[key]
    if pick is not None:
        _open_sheet({} if pick == "+ Other" else items[labels.index(pick)])
    st.session_state.qa_v = st.session_state.get("qa_v", 0) + 1  # unselect the chip


def render_quick_add():
    """Chips for the most frequent items; a tap opens the prefilled sheet. No model call."""
    items = read("quick_items")
    labels = [f"{r['item']} · {inr(r['amount_inr'])}" for r in items] + ["+ Other"]
    key = f"qa_pick_{st.session_state.get('qa_v', 0)}"
    st.pills("Quick add", labels, key=key, label_visibility="collapsed",
             on_change=_chip_picked, args=(items, labels, key))


def _close_sheet():
    st.session_state.pop("qa_open", None)


@st.dialog("Add expense", on_dismiss=_close_sheet)
def quick_add_sheet(cur: dict):
    """Bottom sheet on phones (CSS on role=dialog). Not a form, so the Save label and the
    day-to-day switch follow the other fields as they change."""
    sid, opts = st.session_state.get("sheet", 0), read("payment_options")
    item = st.text_input("Item", value=cur.get("item", ""), max_chars=80, key=f"qa_item_{sid}")
    last_amount = cur.get("amount_inr")  # chips prefill it; "+" and "+ Other" start empty
    amount = st.number_input("Amount (₹)", 0.0, float(MAX_AMOUNT_INR), step=10.0,
                             value=None if last_amount is None else float(last_amount),
                             placeholder="0", format="%g",  # %g: 20, 14.55 (no forced .00)
                             key=f"qa_amount_{sid}")
    amount_error = st.empty()  # filled on Save, so the message sits under the field
    last = core.payment_label(cur.get("payment_method"), cur.get("card_name"))
    if cur:
        st.caption(" · ".join(x for x in (f"Last time: {inr(cur['amount_inr'])}",
                                          cur["category"], last) if x))
    category = st.pills("Category", CATEGORIES, default=cur.get("category", "other"),
                        required=True, key=f"qa_cat_{sid}")
    method = st.pills("Paid with", list(opts), default=last if last in opts else None,
                      key=f"qa_pay_{sid}")
    at = st.time_input("Time (empty = now)", value=None, key=f"qa_time_{sid}")
    default = core.counts_by_default(category)
    counts = st.toggle("Counts toward day-to-day budget", value=default,
                       key=f"qa_d2d_{sid}_{category}")  # a new category starts at its default
    if not st.button("Save" if amount is None else f"Save {inr(amount)}", type="primary",
                     width="stretch", key=f"qa_save_{sid}"):
        return
    if amount is None:
        amount_error.error("Enter an amount")
        return
    payment_method, card_name = opts.get(method, (None, None))
    try:
        with _undoable():
            reply = core.quick_add(item, amount, category, payment_method, card_name,
                                   datetime.combine(date.today(), at) if at else None,
                                   counts_d2d=None if counts == default else counts)
    except ValueError as e:
        st.error(str(e))
        return
    st.session_state.history += [  # tagged: shown in the chat, never sent to the model
        {"role": "user", "content": f"Quick add: {item}", "source": "quick_add"},
        {"role": "assistant", "content": reply, "source": "quick_add"}]
    _close_sheet()
    _after_write("Saved")  # the full rerun closes the sheet


def _lock():
    st.session_state.pop("authed", None)  # require_pin() shows the PIN gate on the rerun


def _section(title: str, button: str = None, key: str = None, view: str = None):
    """A section title, with an optional text button on the right that opens `view`."""
    with st.container(horizontal=True, vertical_alignment="center", key=f"sec_{key or title}"):
        st.subheader(title)
        if button:
            st.button(button, key=key, type="tertiary", on_click=_go, args=(view,))


def render_home():
    if "history" not in st.session_state:
        st.session_state.history = []  # plain-text turns only
    if "sid" not in st.session_state:
        st.session_state.sid = uuid.uuid4().hex  # key for the per-user rate limit
    today = date.today()
    fig = read("month_figures", today)

    with st.container(horizontal=True, vertical_alignment="center", key="home_header"):
        st.html(ui.header(today))
        st.button("Lock app", icon=":material/lock:", key="lock", on_click=_lock)
    st.html(ui.hero(fig, today))
    st.html(ui.total_out(fig))

    _section("Cards")
    cards = read("card_status", today)
    with st.container(key="cardlist", gap="small"):
        if total := ui.cards_total_row(cards):
            st.html(total)
        if best := ui.best_card_row(cards, today):
            st.html(best)
        for card in ui.sort_cards(cards):
            with st.container(key=f"cardrow_{card['id']}"):
                st.html(ui.card_row(card))
                if not ui.has_dates(card):  # sits in the row's due slot (CSS)
                    st.button("Set billing dates in Plan", key=f"carddates_{card['id']}",
                              type="tertiary", on_click=_go, args=("Plan",))
        st.html(ui.non_card_row(fig["non_card"]))
    for card in cards:
        if line := due_line(card, today):
            st.warning(line)

    _section("Quick add")
    render_quick_add()
    with st.container(key="chat_box"):  # inside a container, so it doesn't dock to the bottom
        prompt = st.chat_input("Spent 20 on chai at 7 pm using UPI", max_chars=MAX_INPUT_CHARS)
    if prompt:
        slot = st.empty()  # removed after the reply, like the old spinner
        with slot.status("Working on it...") as box:
            token = core.status_hook.set(lambda text: box.update(label=text))
            try:
                with _undoable():
                    reply = chat_turn(st.session_state.history, prompt, st.session_state.sid)
            except Exception:  # model or network failure: show a clean message, not a trace
                reply = "The AI service is unavailable right now. Please try again shortly."
            finally:
                core.status_hook.reset(token)
        slot.empty()
        st.session_state.history += [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": reply},
        ]
        st.cache_data.clear()  # any turn may have written (expenses, budgets, cards...)
        st.rerun()  # redraw the cards above with the new numbers
    render_undo()
    render_history()

    _section("Recent", "View all", "view_all", "All")
    st.html(ui.recent(read("recent").head(15), today))


def render_history():
    """Newest exchange first under the input (the model may be asking a question); older
    exchanges stay folded away so Home stays short."""
    history = st.session_state.history
    pairs = [history[i:i + 2] for i in range(0, len(history), 2)][::-1]
    for i, pair in enumerate(pairs):
        if i == 1:
            older = st.expander(f"Earlier messages ({len(pairs) - 1})")
        with older if i else st.container():
            for m in pair:
                with st.chat_message(m["role"]):
                    st.write(m["content"])


def render_all():
    st.button("Back", icon=":material/arrow_back:", key="back_home", type="tertiary",
              on_click=_go, args=("Home",))
    st.subheader("All expenses")
    render_recent()


def render_recent():
    """Last 50 entries, editable in place. Every write uses core's validation; no model call."""
    recent = read("recent")
    if recent.empty:
        st.info("No expenses yet.")
        return
    st.caption("Last 50 entries. Edit a cell and save, or tick rows to delete.")
    v = st.session_state.get("editor_v", 0)  # bumped after a write so old edits don't linger
    ids = recent["id"].astype(int).tolist()
    # edits are stored by row position: new ids (any save, Undo, Telegram) must start fresh
    key = f"recent_{v}_{hash(tuple(ids))}"
    edited = st.data_editor(
        recent.assign(delete=False), key=key, hide_index=True, width="stretch",
        num_rows="fixed", disabled=["id", "auto"],
        column_config={
            "id": "Id",
            "spent_at": st.column_config.DatetimeColumn("Time", format="YYYY-MM-DD HH:mm",
                                                        required=True),
            "item": st.column_config.TextColumn("Item", max_chars=80, required=True),
            "amount_inr": st.column_config.NumberColumn("Amount (₹)", required=True),
            "category": st.column_config.SelectboxColumn("Category", options=CATEGORIES,
                                                         required=True),
            "payment": st.column_config.SelectboxColumn(
                "Paid with", options=list(read("payment_options"))),
            "counts_d2d": st.column_config.SelectboxColumn(
                "Day-to-day", options=["default", "yes", "no"], required=True,
                help="Counts toward the day-to-day budget. Default follows the category."),
            "auto": st.column_config.CheckboxColumn("Auto", help="Posted by a subscription"),
            "delete": st.column_config.CheckboxColumn("Delete"),
        })
    changes = {ids[int(i)]: {k: val for k, val in ch.items() if k != "delete"}
               for i, ch in st.session_state[key]["edited_rows"].items()}
    changes = {i: ch for i, ch in changes.items() if ch}
    picked = edited.loc[edited["delete"], "id"].astype(int).tolist()

    c1, c2 = st.columns(2)
    if changes and c1.button(f"Save {len(changes)} change(s)"):
        st.session_state.pop("undo", None)
        errors = core.apply_edits(changes)
        if not errors:
            st.session_state.editor_v = v + 1
            _after_write(f"Saved {len(changes)} change(s).")
        st.cache_data.clear()  # valid rows were saved; the bad ones stay in the editor
        items = dict(zip(ids, recent["item"], strict=True))
        for eid, err in errors.items():
            st.error(f"#{eid} {items[eid]}: {err} Not saved.")
    if picked and c2.button(f"Delete {len(picked)} selected"):
        st.session_state.confirm_delete = picked
    pending = [i for i in st.session_state.get("confirm_delete", []) if i in ids]
    if pending:
        items = recent.set_index("id").loc[pending, "item"]
        st.warning(f"Delete {', '.join(f'#{i} {n}' for i, n in items.items())}? "
                   "This cannot be undone.")
        yes, no = st.columns(2)
        if yes.button("Yes, delete", type="primary", key="yes_delete_expenses"):
            for i in pending:
                core.delete_expense(i)
            del st.session_state.confirm_delete
            st.session_state.pop("undo", None)
            st.session_state.editor_v = v + 1
            _after_write(f"Deleted {len(pending)} entr{'y' if len(pending) == 1 else 'ies'}.")
        if no.button("Cancel", key="cancel_delete_expenses"):
            del st.session_state.confirm_delete
            st.session_state.editor_v = v + 1  # untick the boxes
            st.rerun()


PERIODS = ["Month", "30 days", "90 days", "Custom"]


def _period(preset: str, today: date):
    """(start, end, previous start, previous end, previous label) or None while the custom
    range is incomplete. Month compares with the same days of last month."""
    if preset == "Custom":
        picked = st.date_input("Date range", value=(today - timedelta(days=29), today),
                               key="period_range", persist_state="session")
        if not (isinstance(picked, (tuple, list)) and len(picked) == 2):
            return None
        start, end = picked
    else:
        start = today.replace(day=1) if preset == "Month" else \
            today - timedelta(days=int(preset.split()[0]) - 1)
        end = today
    n = (end - start).days + 1
    if preset == "Month":
        p_start = (start - timedelta(days=1)).replace(day=1)
        return start, end, p_start, min(p_start + timedelta(days=n - 1),
                                         start - timedelta(days=1)), f"same days in {p_start:%b}"
    return start, end, start - timedelta(days=n), start - timedelta(days=1), \
        f"previous {n} days"


def _where_it_went(spent: pd.DataFrame, month: bool) -> list:
    """Category bars: against the monthly budget for Month, else share of the period."""
    budgets = ({r["category"]: r["budget"] for r in read("budget_status") if
                r["category"] != "overall"} if month else {})
    total = float(spent["amount_inr"].sum()) or 1.0
    rows = []
    for cat, amount in spent.groupby("category")["amount_inr"].sum().sort_values(
            ascending=False).items():
        if budgets.get(cat):
            used = 100 * amount / budgets[cat]
            rows.append({"name": cat, "spent": amount, "of": f"of {inr(budgets[cat])}",
                         "pct": used, "state": "over" if used > 100 else
                         "near" if used >= 80 else "ok"})
        else:
            share = 100 * amount / total
            rows.append({"name": cat, "spent": amount, "pct": share, "state": "ok",
                         "of": "no budget" if month else f"{share:.0f}%"})
    return rows


def _by_payment(spent: pd.DataFrame) -> list:
    labels = [core.payment_label(m, c) or "Unknown" for m, c in
              zip(spent["payment_method"], spent["card_name"], strict=True)]
    sums = spent.groupby(pd.Series(labels, index=spent.index))["amount_inr"].sum()
    total = float(sums.sum()) or 1.0
    return [(k, v, 100 * v / total) for k, v in sums.sort_values(ascending=False).items()]


def render_analytics():
    st.title("Analytics")
    df_all = read("expenses")
    if df_all.empty:
        st.info("Log some expenses on Home and your analytics will appear here.")
        return

    today = date.today()
    preset = st.segmented_control("Period", PERIODS, default="Month", required=True,
                                  key="period", persist_state="session", width="stretch",
                                  label_visibility="collapsed")  # kept while another view shows
    span = _period(preset, today)
    if span is None:
        st.info("Pick both a start and an end date.")
        return
    start, end, p_start, p_end, p_label = span
    df = an.filter_range(df_all, start, end)
    if df.empty:
        st.warning("No expenses in this period.")
        return

    # day-to-day: the same money the Home hero tracks
    d2d = df[df["grp"] == "day-to-day"]
    prev = an.filter_range(df_all, p_start, p_end)
    daily = an.daily_series(d2d, start, end)
    with st.container(key="daily_card"):
        st.html(ui.daily_head(float(d2d["amount_inr"].sum()),
                              float(prev.loc[prev["grp"] == "day-to-day", "amount_inr"].sum()),
                              p_label, start, end))
        st.altair_chart(daily_chart(daily), width="stretch", theme=None)
        top = daily["Daily"].idxmax() if daily["Daily"].max() > 0 else None
        st.html(ui.daily_foot(start, end, top and (top.date(), daily["Daily"].max())))
    w = an.weekday_vs_weekend(d2d, start, end)
    with st.container(horizontal=True, key="tiles"):
        st.metric("Average per day", inr(round(daily["Daily"].mean())))
        st.metric("Weekend vs weekday",
                  f"{inr(round(w['weekend_avg']))} / {inr(round(w['weekday_avg']))}")

    # invested money is saved, never "spent"
    spent = df[df["grp"] != "invested"]
    invested = float(df.loc[df["grp"] == "invested", "amount_inr"].sum())
    foot = f"Invested {ui.money(invested)}, not counted as spent" if invested else ""
    st.html(ui.bars("Where it went", "vs budget" if preset == "Month" else "share",
                    _where_it_went(spent, preset == "Month"), foot))
    st.html(ui.by_payment(_by_payment(spent)))

    with st.expander("More"):
        # --- headline numbers
        k = an.kpis(df, start, end)
        mc = an.month_comparison(df_all, today)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total out", inr(k["total"]))
        c2.metric("Average per day", inr(round(k["avg_per_day"])))
        c3.metric("Purchases", k["transactions"])
        c4.metric("Top category", k["top_category"], inr(k["top_category_amount"]),
                  delta_color="off")
        c1, c2 = st.columns(2)
        if mc["has_prev"]:
            diff = mc["this"] - mc["prev_same_days"]
            c1.metric("This month so far vs same days last month",
                      inr(mc["this"]), ("+" if diff > 0 else "") + inr(diff),
                      delta_color="inverse")
        c2.metric("Projected month-end", inr(round(an.month_projection(df_all, today))),
                  help="Spending pace so far this month (subscriptions excluded), plus "
                       "subscriptions logged and still due this month.")

        # --- income and savings (per month, whatever the period above)
        st.subheader("Income and savings")
        s = read("savings", today.strftime("%Y-%m"))
        c1, c2, c3 = st.columns(3)
        c1.metric("Income this month", inr(s["income"]))
        c2.metric("Saved this month", inr(s["net"]))
        c3.metric("Savings rate", "n/a" if s["rate"] is None else f"{s['rate']:.0f}%")
        income = read("income")
        if income.empty:
            st.caption("No income yet. Add it in Plan or say \"got salary 50000\" on Home.")
        else:
            monthly = an.savings_by_month(df_all, income).tail(12)
            st.altair_chart(glass_line_chart(monthly, "%b %Y"), width="stretch", theme=None)

        with st.container():
            st.subheader("Monthly totals")
            st.altair_chart(glass_bar_chart(an.monthly_trend(df_all)),
                            width="stretch", theme=None)

        left, right = st.columns(2)
        with left:
            st.subheader("Weekdays vs weekends")
            w = an.weekday_vs_weekend(df, start, end)
            m1, m2 = st.columns(2)
            m1.metric("Weekday avg / day", inr(round(w["weekday_avg"])))
            m2.metric("Weekend avg / day", inr(round(w["weekend_avg"])))
            st.altair_chart(glass_bar_chart(an.by_weekday(df, start, end)),
                            width="stretch", theme=None)
        with right:
            st.subheader("Top items")
            st.dataframe(_money(an.top_items(df), "total"), hide_index=True, width="stretch",
                         column_config={"item": "Item", "total": "Total (₹)", "times": "Times"})
            st.subheader("Biggest single expenses")
            st.dataframe(_money(an.biggest_expenses(df), "amount_inr"), hide_index=True,
                         width="stretch",
                         column_config={"spent_at": "Time", "item": "Item",
                                        "amount_inr": "Amount (₹)", "category": "Category"})

        # --- credit-card spending for the selected period
        st.divider()
        st.subheader("Credit-card spending")

        card_summary, card_transactions = an.credit_card_spending(df)

        if card_summary.empty:
            st.info("No recorded credit-card purchases in this period.")
        else:
            total_card_spend = card_summary["total_spend"].sum()
            st.metric("Total credit-card spending", inr(total_card_spend))

            st.caption("Spending by card")
            st.dataframe(
                _money(card_summary.rename(columns={"card_name": "Credit card",
                                                    "total_spend": "Total spent (₹)",
                                                    "transactions": "Purchases"}),
                       "Total spent (₹)"),
                hide_index=True,
                width="stretch",
            )

            st.caption("Credit-card transactions")
            transaction_columns = [
                col for col in
                ["spent_at", "item", "amount_inr", "card_name"]
                if col in card_transactions.columns
            ]
            st.dataframe(
                _money(card_transactions[transaction_columns].rename(
                    columns={
                        "spent_at": "Date",
                        "item": "Item",
                        "amount_inr": "Amount (₹)",
                        "card_name": "Credit card",
                    }
                ), "Amount (₹)"),
                hide_index=True,
                width="stretch",
            )

        st.subheader("Card cycles")
        cards = pd.DataFrame(read("card_status"))
        cards = cards[cards["statement_day"].notna()] if not cards.empty else cards
        if cards.empty:
            st.caption("Set a card's statement day in Plan to see its cycle.")
        else:
            st.dataframe(
                _money(cards[["card", "amount_due", "due_date", "paid", "spent_cycle",
                              "utilisation"]], "amount_due", "spent_cycle"),
                hide_index=True, width="stretch",
                column_config={
                    "card": "Card", "paid": "Paid", "due_date": "Due",
                    "amount_due": "Amount due (₹)", "spent_cycle": "Spent this cycle (₹)",
                    "utilisation": st.column_config.ProgressColumn(
                        "Limit used", format="%.0f%%", min_value=0, max_value=100, color=ACCENT),
                })

        st.download_button(
            "Download this period as CSV",
            df.drop(columns=["date", "month"]).to_csv(index=False),
            file_name=f"expenses_{start}_{end}.csv",
            mime="text/csv",
        )


def render_llm_usage():
    st.title("Usage")
    include_eval = st.checkbox("Include evaluation runs", value=False)
    df = read("llm_calls", include_eval)
    if df.empty:
        st.info("No model calls recorded yet. Send a message on Home.")
        return

    s = an.llm_summary(df)
    with st.container(horizontal=True, key="usage_tiles"):  # wraps two per row on a phone
        st.metric("Calls today", s["calls_today"])
        st.metric("Tokens today", f"{s['tokens_today']:,}")
        st.metric("Median latency", f"{s['p50_ms'] / 1000:.1f} s")
        st.metric("95th percentile", f"{s['p95_ms'] / 1000:.1f} s")
        st.metric("Success rate", f"{s['success_rate']:.0f}%")
    st.caption(f"Saved without a model call today: {read('local_saves')} message(s). "
               "These are not counted above.")
    backup = (int((df["model"] == core.FALLBACK_MODEL).sum())
              if core.FALLBACK_MODEL and core.FALLBACK_MODEL != core.MODEL else 0)
    st.metric("Backup model calls", backup,
              help=f"Calls answered or tried by {core.FALLBACK_MODEL or 'no backup model'} "
                   f"after {core.MODEL} was busy or out of daily quota.")

    daily = an.llm_daily(df)
    left, right = st.columns(2)
    with left:
        st.subheader("Calls per day")
        st.altair_chart(glass_bar_chart(daily[["Calls"]]), width="stretch", theme=None)
    with right:
        st.subheader("Tokens per day")
        st.altair_chart(glass_bar_chart(daily[["Tokens"]]),
                        width="stretch", theme=None)

    st.subheader("Recent errors")
    errors = (df[df["status"] != "ok"].sort_values("ts", ascending=False).head(10)
              [["ts", "status", "error", "latency_ms"]])
    if errors.empty:
        st.caption("No errors recorded.")
    else:
        st.dataframe(errors, hide_index=True, width="stretch")


# Nav order; None is the raised "+" in the middle. Material Symbols are line icons, not emoji.
NAV = [("Home", ":material/home:"), ("Analytics", ":material/bar_chart:"), None,
       ("Plan", ":material/calendar_month:"), ("Usage", ":material/memory:")]


def _go(view: str):
    st.session_state.view = view


def render_nav():
    """Fixed bottom bar (CSS on .st-key-bottomnav). Without that CSS it is a plain row."""
    active = {"All": "Home"}.get(st.session_state.view, st.session_state.view)
    with st.container(key="bottomnav", horizontal=True, horizontal_alignment="distribute",
                      vertical_alignment="center", gap=None):
        for entry in NAV:
            if entry is None:
                st.button("Add expense", icon=":material/add:", key="nav_add",
                          on_click=_open_sheet, args=({},))
                continue
            name, icon = entry
            st.button(name, icon=icon, key=f"nav_{name}", on_click=_go, args=(name,),
                      type="primary" if name == active else "tertiary")


st.set_page_config(page_title="QORVIAN", layout="centered",
                   page_icon=str(Path(__file__).with_name("pwa") / "favicon-32.png"))
st.markdown(THEME_CSS, unsafe_allow_html=True)
st.html(PWA_HEAD, unsafe_allow_javascript=True)  # before the PIN gate: login can install too
require_pin()
init_db()
if post_due_recurring():
    st.cache_data.clear()

# Only the selected view runs, so a chat message no longer rebuilds every chart.
VIEWS = {"Home": render_home, "Analytics": render_analytics, "Plan": render_plan,
         "Usage": render_llm_usage, "All": render_all}
st.session_state.setdefault("view", "Home")
render_nav()
if (_cur := st.session_state.get("qa_open")) is not None:  # open until saved or dismissed
    quick_add_sheet(_cur)
VIEWS.get(st.session_state.view, render_home)()
