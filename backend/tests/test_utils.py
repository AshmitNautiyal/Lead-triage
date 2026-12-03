from app.extract_utils import find_amounts, is_plain_number, pick_email


def test_pick_email_prefers_cued_address():
    text = "Sample Logistics (ashmit@gmail.com). Reach me at priya.sharma@gmail.com"
    assert pick_email(text) == "priya.sharma@gmail.com"
    assert pick_email("a@x.com and b@y.com") == "a@x.com"
    assert pick_email("no address") is None


def test_amounts_compare_by_value():
    assert find_amounts("budget $12k.") == [(12000.0, "$12k")]
    assert find_amounts("$10,000")[0][0] == find_amounts("10000")[0][0] == 10000.0
    assert find_amounts("Rs 1,00,000")[0][0] == 100000.0
    assert find_amounts("5 lakh")[0][0] == 500000.0
    assert find_amounts("5 meetings")[0][0] == 5.0
    assert is_plain_number("10000") and not is_plain_number("$10,000")
