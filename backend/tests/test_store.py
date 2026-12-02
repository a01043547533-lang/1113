from datetime import datetime, timedelta, timezone

import pytest

from app.store import MemoryStore, NotFound, SlugTaken

NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)


def guide(slug="my-guide", **over):
    return {"slug": slug, "title": "제목", "description": "설명", "body_md": "본문", "status": "draft", **over}


def test_create_fills_defaults_and_get_returns_it():
    s = MemoryStore()
    g = s.create_guide(guide())
    assert g["sort_order"] == 99 and g["cta_label"] == "" and g["ever_published"] is False
    assert g["published"] is None and g["saved_at"]
    assert s.get_guide("my-guide")["title"] == "제목"


def test_same_slug_twice_is_refused():
    s = MemoryStore()
    s.create_guide(guide())
    with pytest.raises(SlugTaken):
        s.create_guide(guide(title="다른 글"))
    assert s.get_guide("my-guide")["title"] == "제목"


def test_missing_guide_raises_not_found():
    s = MemoryStore()
    for call in (lambda: s.get_guide("nope"), lambda: s.update_guide("nope", {"title": "x"}), lambda: s.delete_guide("nope")):
        with pytest.raises(NotFound):
            call()


def test_update_can_rename_but_not_onto_an_existing_slug():
    s = MemoryStore()
    s.create_guide(guide("first-guide"))
    s.create_guide(guide("second-guide"))
    assert s.update_guide("first-guide", {"slug": "renamed-guide"})["slug"] == "renamed-guide"
    with pytest.raises(NotFound):
        s.get_guide("first-guide")
    with pytest.raises(SlugTaken):
        s.update_guide("renamed-guide", {"slug": "second-guide"})


def test_returned_guides_are_copies():
    s = MemoryStore()
    s.create_guide(guide())["title"] = "밖에서 고침"
    assert s.get_guide("my-guide")["title"] == "제목"


def test_failures_are_counted_per_ip_since_a_time():
    s = MemoryStore()
    s.add_failure("1.1.1.1", NOW - timedelta(minutes=20))
    s.add_failure("1.1.1.1", NOW - timedelta(minutes=5))
    s.add_failure("2.2.2.2", NOW)
    assert s.count_failures("1.1.1.1", NOW - timedelta(minutes=15)) == 1


def test_settings_round_trip():
    s = MemoryStore()
    assert s.get_setting("seeded") is None
    s.set_setting("seeded", "1")
    s.set_setting("seeded", "2")
    assert s.get_setting("seeded") == "2"
