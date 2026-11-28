from dispatch.editorial.linter import apply_overrides, lint_script


def test_flags_long_turn_and_unexplained_acronym():
    turns = [
        {"id": "t01", "speaker": "devon", "text": "WCAG " + "word " * 80},
    ]
    result = lint_script(turns, [])
    codes = {issue["code"] for issue in result["issues"]}
    assert "turn-too-long" in codes
    assert "unexplained-acronym" in codes


def test_numeric_turn_requires_a_claim():
    turns = [{"id": "t01", "speaker": "maya", "text": "Eight of the ninety-nine pages failed."}]
    result = lint_script(turns, [])
    assert any(issue["code"] == "number-without-claim" for issue in result["issues"])


def test_overrides_preserve_history():
    turns = [{"id": "t01", "speaker": "maya", "text": "Nine pages failed."}]
    result = lint_script(turns, [])
    fixed = apply_overrides(result, [{"code": "number-without-claim", "turn_id": "t01",
                                     "reason": "Human added the number in a caption", "reviewer": "editor"}])
    assert fixed["ok"] is True
    assert any(issue.get("overridden") for issue in fixed["issues"])
