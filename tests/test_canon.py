from app.services.canon_service import apply_visual_bible, default_style_profile, mode_from_format, normalize_style_profile
from app.services.director_service import SHOT_TEMPLATE


def test_mode_from_format():
    assert mode_from_format("ANIMATION") == "animation"
    assert mode_from_format("SHORT_FILM") == "cinematic"


def test_normalize_style_profile_locks():
    p = normalize_style_profile({"mode": "anime", "locks": {"character": True, "unknown": True}})
    assert p["mode"] == "anime"
    assert p["locks"]["character"] is True
    assert p["locks"]["style"] is False
    assert "unknown" not in p["locks"]


def test_apply_visual_bible_injects_mode():
    prompt = apply_visual_bible("palace at night", default_style_profile("ANIMATION"))
    assert "palace at night" in prompt
    assert "animation" in prompt.lower()


def test_director_template_has_variety():
    sizes = {row["shot_size"] for row in SHOT_TEMPLATE}
    assert "WIDE" in sizes
    assert "POV" in sizes
    assert "CLOSE_UP" in sizes
