from types import SimpleNamespace

from app.services.story_doctor import StoryDoctorService
from app.services.timeline_talk import ImportService, TimelineTalkService


def test_story_doctor_flags_missing_stakes_and_look():
    svc = StoryDoctorService.__new__(StoryDoctorService)
    story = SimpleNamespace(stakes="", conflict="", logline="A prince returns")
    char = SimpleNamespace(id="c1", name="Kael", motivation="", arc="", references=[])
    issues = svc._heuristic(story, [char], [], [])
    codes = {i["code"] for i in issues}
    assert "unclear_stakes" in codes
    assert "weak_motivation" in codes
    assert "no_look" in codes


def test_import_guesses_repeated_names():
    svc = ImportService.__new__(ImportService)
    names = svc._guess_names("Kael walked in. Kael saw Mira. Mira wept. Kael froze.")
    assert "Kael" in names
    assert "Mira" in names


def test_timeline_plan_shorten():
    talk = TimelineTalkService.__new__(TimelineTalkService)
    shot = SimpleNamespace(id="s1", number=1, title="Open")
    clip = SimpleNamespace(id="c1", shot_id="s1", start_sec=0, end_sec=6, label="Open", transition_in=None)
    video = SimpleNamespace(track_type="VIDEO", clips=[clip], id="tv")
    music = SimpleNamespace(track_type="MUSIC", clips=[], id="tm")
    timeline = SimpleNamespace(tracks=[video, music])
    plan = talk._plan("Make shot 1 two seconds shorter", timeline, [shot])
    assert plan["ops"]
    assert plan["ops"][0]["fields"]["end_sec"] == 4.0
    assert plan["undo"]
