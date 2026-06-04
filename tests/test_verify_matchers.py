"""Pure-matcher tests covering pass / near-miss / stale-timestamp / ambiguous."""

from __future__ import annotations

from mss.torn.client import LogEntry, _normalize_log
from mss.verify import attack, bounty, payment, revive
from mss.verify.common import VerifyStatus

CLAIM_TS = 1_700_000_000


def _entry(entry_id, ts, data, log_type=1, title="x"):
    return LogEntry(id=entry_id, log_type=log_type, category=1, timestamp=ts, title=title, data=data)


# --- bounty ---------------------------------------------------------------

def test_bounty_pass_exact_target_and_amount():
    entries = [_entry("a", CLAIM_TS + 60, {"user": 222, "cost_total": 1_000_000})]
    out = bounty.match_bounty(entries, target_id=222, amount=1_000_000, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PASS
    assert out.matched_id == "a"
    assert out.proof["amount"] == 1_000_000


def test_bounty_wrong_amount_is_pending():
    entries = [_entry("a", CLAIM_TS + 60, {"user": 222, "cost_total": 999})]
    out = bounty.match_bounty(entries, target_id=222, amount=1_000_000, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PENDING


def test_bounty_stale_timestamp_ignored():
    entries = [_entry("a", CLAIM_TS - 5, {"user": 222, "cost_total": 1_000_000})]
    out = bounty.match_bounty(entries, target_id=222, amount=1_000_000, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PENDING


def test_bounty_amount_optional():
    entries = [_entry("a", CLAIM_TS + 60, {"target": 222})]
    out = bounty.match_bounty(entries, target_id=222, amount=None, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PASS


def test_bounty_ambiguous_two_matches_is_review():
    entries = [
        _entry("a", CLAIM_TS + 60, {"user": 222, "cost_total": 1_000_000}),
        _entry("b", CLAIM_TS + 90, {"user": 222, "cost_total": 1_000_000}),
    ]
    out = bounty.match_bounty(entries, target_id=222, amount=1_000_000, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.REVIEW
    assert out.matched_id == "b"  # latest shown as proof


# --- revive ---------------------------------------------------------------

def test_revive_pass():
    entries = [_entry("r", CLAIM_TS + 30, {"target": 333})]
    out = revive.match_revive(entries, target_id=333, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PASS


def test_revive_failed_outcome_skipped():
    entries = [_entry("r", CLAIM_TS + 30, {"target": 333, "result": "failure"})]
    out = revive.match_revive(entries, target_id=333, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PENDING


def test_revive_wrong_target_pending():
    entries = [_entry("r", CLAIM_TS + 30, {"target": 999})]
    out = revive.match_revive(entries, target_id=333, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PENDING


# --- attack (faction-sourced dicts) --------------------------------------

def test_attack_pass_hospitalized():
    attacks = [
        {"id": "99", "attacker_id": 111, "defender_id": 222, "ended": CLAIM_TS + 10, "result": "Hospitalized"}
    ]
    out = attack.match_attack(attacks, attacker_id=111, target_id=222, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PASS
    assert out.matched_id == "99"


def test_attack_nested_id_shape():
    attacks = [
        {
            "id": "99",
            "attacker": {"id": 111, "name": "W"},
            "defender": {"id": 222, "name": "T"},
            "ended": CLAIM_TS + 10,
            "result": "Mugged",
        }
    ]
    out = attack.match_attack(attacks, attacker_id=111, target_id=222, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PASS


def test_attack_wrong_attacker_pending():
    attacks = [{"id": "1", "attacker_id": 555, "defender_id": 222, "ended": CLAIM_TS + 10, "result": "Hospitalized"}]
    out = attack.match_attack(attacks, attacker_id=111, target_id=222, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PENDING


def test_attack_stalemate_result_excluded():
    attacks = [{"id": "1", "attacker_id": 111, "defender_id": 222, "ended": CLAIM_TS + 10, "result": "Stalemate"}]
    out = attack.match_attack(attacks, attacker_id=111, target_id=222, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PENDING


# --- payment --------------------------------------------------------------

def test_personal_payment_pass():
    entries = [_entry("p", CLAIM_TS + 5, {"user": 444, "money": 500_000})]
    out = payment.match_personal_payment(entries, recipient_id=444, amount=500_000, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PASS


def test_vault_payment_parses_news_body():
    news = [
        {
            "id": "n1",
            "timestamp": CLAIM_TS + 5,
            "news": 'Worker <a href="profiles.php?XID=444">W</a> was given $500,000 by Admin',
        }
    ]
    out = payment.match_vault_payment(news, recipient_id=444, amount=500_000, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PASS
    assert out.proof["amount"] == 500_000


def test_vault_payment_wrong_amount_pending():
    news = [
        {"id": "n1", "timestamp": CLAIM_TS + 5, "news": 'XID=444 was given $9,999 by Admin'}
    ]
    out = payment.match_vault_payment(news, recipient_id=444, amount=500_000, after_ts=CLAIM_TS)
    assert out.status is VerifyStatus.PENDING


# --- normalization --------------------------------------------------------

def test_normalize_dict_and_list_log_shapes():
    dict_shape = {"log": {"abc": {"log": 5, "timestamp": 123, "title": "t", "data": {"user": 1}}}}
    list_shape = {"log": [{"id": "abc", "log": 5, "timestamp": 123, "title": "t", "data": {"user": 1}}]}
    a = _normalize_log(dict_shape)
    b = _normalize_log(list_shape)
    assert len(a) == len(b) == 1
    assert a[0].id == b[0].id == "abc"
    assert a[0].data["user"] == 1
