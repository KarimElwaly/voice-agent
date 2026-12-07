"""Unit tests for bilingual SOP & FAQ matching, Arabic normalization, and single-step gating."""

from __future__ import annotations

from pathlib import Path

from agent.sop_engine import SopEngine, normalize_text

SOPS_DIR = Path(__file__).resolve().parents[1] / "data" / "sops"
FAQS_PATH = Path(__file__).resolve().parents[1] / "data" / "faqs.yaml"


def test_arabic_normalization():
    assert normalize_text("أهلاً إسلام آمن") == "اهلا اسلام امن"
    assert normalize_text("مشكلة في التفعيل و التصفح") == "مشكله في التفعيل و التصفح"
    assert normalize_text("الشبكـة بطيئـــة ١٢٣") == "الشبكه بطيئه 123"


def test_matches_arabic_login_sop():
    engine = SopEngine(SOPS_DIR, FAQS_PATH)
    match = engine.match_sop("مش عارف أدخل على الحساب")
    assert match is not None
    assert match.sop.id == "login_issues"


def test_matches_code_switching_login_sop():
    engine = SopEngine(SOPS_DIR, FAQS_PATH)
    match = engine.match_sop("الـ app بيعمل freeze ومش راضي يعمل login")
    assert match is not None
    assert match.sop.id == "login_issues"


def test_matches_english_internet_sop():
    engine = SopEngine(SOPS_DIR, FAQS_PATH)
    match = engine.match_sop("My router is offline and internet disconnected")
    assert match is not None
    assert match.sop.id == "internet_connectivity"


def test_matches_arabic_billing_sop_with_normalization():
    engine = SopEngine(SOPS_DIR, FAQS_PATH)
    match = engine.match_sop("الفلوس اتخصمت مرتين والدفع اترفض")
    assert match is not None
    assert match.sop.id == "billing_and_payment"


def test_unmatched_query_returns_none():
    engine = SopEngine(SOPS_DIR, FAQS_PATH)
    assert engine.match_sop("عايز احجز تذكرة طيران للقاهرة") is None


def test_get_step_returns_strictly_one_step():
    engine = SopEngine(SOPS_DIR, FAQS_PATH)
    step1 = engine.get_step("login_issues", 1)
    assert step1 is not None
    assert step1["step_number"] == 1
    assert step1["total_steps"] == 3
    assert "instruction_ar" in step1
    assert "instruction_en" in step1
    assert "steps" not in step1
    assert engine.get_step("login_issues", 4) is None


def test_search_faq_bilingual():
    engine = SopEngine(SOPS_DIR, FAQS_PATH)
    ar_hits = engine.search_faq("مواعيد العمل عندكم إيه؟")
    assert ar_hits
    assert ar_hits[0]["id"] == "working_hours"

    en_hits = engine.search_faq("How long do refunds take?")
    assert en_hits
    assert en_hits[0]["id"] == "refund_timeline"
