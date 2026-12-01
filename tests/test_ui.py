"""ui.py builders: every value from data is escaped, and the Home rules for cards and days."""
from datetime import date, datetime, timedelta

import pandas as pd

import ui

XSS = "<script>alert(1)</script>"
TODAY = date(2026, 11, 26)


def _safe(out):
    assert "&lt;script&gt;" in out and "<script" not in out


def test_recent_escapes_item_category_and_payment():
    df = pd.DataFrame([{"id": 1, "spent_at": datetime(2026, 11, 26, 19, 5), "item": XSS,
                        "amount_inr": -130.0, "category": XSS, "payment": XSS, "auto": False}])
    out = ui.recent(df, TODAY)
    _safe(out)
    assert "&lt;s" in out  # the 2-letter tile is escaped too
    assert "+₹130" in out and "Today" in out and "7:05 pm" in out


def _card(**over):
    c = {"card": XSS, "statement_day": 1, "due_day": 20, "spent_cycle": 500.0,
         "limit": 10000.0, "utilisation": 25.0, "paid": False, "amount_due": 2000.0,
         "days_to_due": 3, "due_date": date(2026, 11, 30), "prev_end": date(2026, 11, 13)}
    return {**c, **over}


def test_card_row_escapes_and_shows_utilisation():
    out = ui.card_row(_card())
    _safe(out)
    assert "width:25.0%" in out and "Due in 3 days" in out
    assert "Statement due ₹2,000 · pay by 30 Nov" in out and "Unbilled ₹500 since 14 Nov" in out
    paid = ui.card_row(_card(paid=True, utilisation=5.0))
    assert "Statement due" not in paid and "width:5.0%" in paid and "Unbilled ₹500" in paid
    assert ui.due_text(-2)[0] == "Overdue 2 days" and ui.due_text(9)[1] == ui.MUTED


def test_card_tile_color_by_name():
    assert ui.card_art("SBI Cashback") == "linear-gradient(135deg, #7B5CD6, #4A3590)"
    assert ui.card_art("swiggy HDFC") == ui.CARD_ART["swiggy hdfc"]  # any casing
    assert ui.card_art("Slice UPI") == ui.card_art("SLICE")
    assert ui.card_art("Amex Gold") == ui.card_art(None) == ui.CARD_ART_OTHER
    assert "#C8F25A" not in "".join(ui.CARD_ART.values()) + ui.CARD_ART_OTHER
    assert ui.CARD_ART["hdfc moneyback"] in ui.card_row(_card(card="HDFC MoneyBack"))


def test_all_cards_shown_sorted_with_quiet_and_undated_rows():
    rows = [
        _card(card="b quiet", spent_cycle=0, paid=True, days_to_due=2, utilisation=12.0),
        _card(card="Undated", statement_day=None, due_day=None, spent_cycle=None, paid=None,
              amount_due=None, days_to_due=None, utilisation=None),
        _card(card="late", days_to_due=9, spent_cycle=100.0),
        _card(card="big", days_to_due=4, spent_cycle=900.0),
        _card(card="small", days_to_due=4, spent_cycle=50.0),
        _card(card="A quiet", spent_cycle=0, paid=True, amount_due=0, days_to_due=1),
        _card(card="overdue", days_to_due=-1, spent_cycle=0),  # unpaid bill, no new spend
    ]
    order = [c["card"] for c in ui.sort_cards(rows)]
    assert order == ["overdue", "big", "small", "late", "A quiet", "b quiet", "Undated"]
    quiet = ui.card_row(rows[0])
    assert "No bill due" in quiet and "Unbilled ₹0 since" in quiet and "width:12.0%" in quiet
    assert "Overdue 1 day" in ui.card_row(rows[6])
    undated = ui.card_row(rows[1])
    assert "No bill due" not in undated and "Due in" not in undated  # the app's button says it
    assert "Unbilled" not in undated
    assert ui.has_dates(_card(due_day=None))  # month-end pay-by needs no due day


def test_hero_escapes_category_alert():
    fig = {"status": "near limit", "target": 5000, "limit": 7000, "d2d": 6240, "today": 290,
           "pace": 7200, "left": 760,
           "near": [{"category": XSS, "spent": 4695, "budget": 4000, "pct": 117}]}
    out = ui.hero(fig, TODAY)
    _safe(out)
    assert "Near limit" in out and "₹5k target" in out and "left:62.5%" in out


def test_day_labels():
    assert ui.day_label(date(2026, 11, 25), TODAY) == "Yesterday · Wed 25 Nov"
    assert ui.day_label(date(2026, 11, 22), TODAY) == "Sun 22 Nov"


def test_analytics_bars_and_payments_escape():
    out = ui.bars("Where it went", "vs budget",
                  [{"name": XSS, "spent": 4696, "of": "of ₹4,000", "pct": 117, "state": "over"}])
    _safe(out)
    assert "width:100.0%" in out and ui.DANGER in out  # capped at full width, red
    _safe(ui.by_payment([(XSS, 2060, 33.0)]))
    assert "Biggest day: Sun 22, ₹1,288" in ui.daily_foot(date(2026, 11, 1), TODAY,
                                                         (date(2026, 11, 22), 1288))
    assert "▲ ₹1,180 vs same days in Oct" in ui.daily_head(6240, 5060, "same days in Oct",
                                                          date(2026, 11, 1), TODAY)


def _rule(**over):
    r = {"item": XSS, "amount_inr": 649.0, "category": "entertainment", "status": "active",
         "schedule": "monthly on the 5th", "payment_method": "upi", "card_name": None,
         "monthly": 649.0, "next_due": date(2026, 11, 27)}
    return {**r, **over}


def test_committed_counts_active_rules_monthly_and_rounds():
    subs = [_rule(monthly=10000.0), _rule(monthly=100 * 52 / 12),  # weekly ₹100
            _rule(monthly=1200 / 12), _rule(monthly=500.0, status="paused")]
    assert ui.committed(subs) == 10533  # 10000 + 433.33 + 100, paused left out
    assert ui.committed([]) == 0


def test_due_label_today_tomorrow_days_then_date():
    def text(days, status="active"):
        return ui.due_label(TODAY + timedelta(days=days), TODAY, status)[0]
    assert [text(0), text(1), text(2), text(7), text(8), text(19)] == [
        "Today", "Tomorrow", "In 2 days", "In 7 days", "4 Dec", "15 Dec"]
    assert ui.due_label(TODAY + timedelta(days=1), TODAY)[1] == ui.WARN_INK
    assert text(3, "paused") == "Paused" and ui.due_label(None, TODAY)[0] == ""


def test_statement_text_is_the_day_after_the_cycle_ends():
    assert ui.statement_text({"statement_day": 13, "prev_end": date(2026, 11, 13)}) == \
        "Statement on the 14th"
    assert ui.statement_text({"statement_day": 31, "prev_end": date(2026, 11, 30)}) == \
        "Statement on the 1st"  # 31 clamps to 30 Nov, so the bill is on 1 Dec
    assert ui.statement_text({"statement_day": None, "prev_end": None}) == \
        "No billing dates yet"


def test_plan_rows_escape_data():
    _safe(ui.sub_row(_rule(card_name=XSS), TODAY))
    _safe(ui.card_plan_row(_card(limit=None)))
    assert "Set limit" in ui.card_plan_row(_card(limit=None))
    out = ui.budget_row("food", 4696.0, 4000.0)
    assert "₹4,696 spent · ₹696 over" in out and ui.DANGER_INK in out
    assert "Nothing yet" in ui.budget_row("health", 0.0, None)
    assert "₹344 spent · no budget" in ui.budget_row("groceries", 344.0, None)
    foot = ui.total_budget_foot(26051.0, 28000.0, 19411)
    assert "₹26,051 of ₹28,000 used · ₹19,411 is already committed" in foot


def test_cards_total_row_sums_unbilled_of_dated_cards_only():
    cards = [_card(spent_cycle=150000.0), _card(spent_cycle=4000.0, amount_due=9999.0),
             _card(statement_day=None, spent_cycle=None)]  # no dates: no unbilled figure
    out = ui.cards_total_row(cards)
    assert "Total unbilled" in out and "₹1,54,000" in out and "across 2 cards" in out
    assert "9,999" not in out and XSS not in out
    assert "across 1 card<" in ui.cards_total_row([_card(spent_cycle=None)])
    assert "₹0" in ui.cards_total_row([_card(spent_cycle=0.0)])
    assert ui.cards_total_row([]) == "" == ui.cards_total_row([_card(statement_day=None)])


def test_best_card_most_days_then_limit_left_skips_full_and_undated():
    early = _card(card="Early", statement_day=13, due_day=None)   # pay by 31 Dec, 35 days
    late = _card(card="Late", statement_day=25, due_day=20)     # pay by 20 Jan, 55 days
    undated = _card(card="Undated", statement_day=None)
    c, pay_by, days = ui.best_card([undated, early, late], TODAY)
    assert (c["card"], str(pay_by), days) == ("Late", "2027-01-20", 55)
    full = {**late, "utilisation": 90.0}  # at the 90% bar: skipped
    assert ui.best_card([early, full], TODAY)[0]["card"] == "Early"
    roomy = {**early, "card": "Roomy", "limit": 50000.0}  # same dates, more limit left
    assert ui.best_card([early, roomy], TODAY)[0]["card"] == "Roomy"
    assert ui.best_card([full, undated], TODAY) is None
    assert ui.best_card_row([full, undated], TODAY) == ""


def test_best_card_row_shows_date_days_and_escapes():
    out = ui.best_card_row([_card(statement_day=25, due_day=20)], TODAY)
    _safe(out)
    assert "Best card today" in out and "pay by 20 Jan" in out and "55 days" in out


def test_cards_without_statement_day_sort_below_quiet_cards():
    quiet = _card(card="b quiet", spent_cycle=0, paid=True, amount_due=0, days_to_due=None)
    undated = _card(card="Aaa undated", statement_day=None, spent_cycle=None, paid=None,
                    amount_due=None, days_to_due=None, utilisation=None)
    due = _card(card="due", days_to_due=4)
    assert [c["card"] for c in ui.sort_cards([undated, quiet, due])] == \
        ["due", "b quiet", "Aaa undated"]
