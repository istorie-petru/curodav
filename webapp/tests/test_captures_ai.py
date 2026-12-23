"""Captures' local AI with stand-in models: smart search by words, faces gathered into people, look-alikes by look, the schedule,
the admin's switch, the AI worker's socket and the model download's hash check. No real model is ever loaded or downloaded here;
the stand-in engine reads a picture's colour.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import hashlib
import io
import json
import threading
from datetime import datetime
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener

import pytest

from src.apps.captures import search as captures_search, similar as captures_similar
from src.apps.captures.ai import client as ai_client, models, people, runner, smart, vectors, work
from src.apps.kit import devices
from tests.captures_helpers import cap, jpeg_bytes, upload  # noqa: F401

COLOURS = {"red": (1.0, 0.0, 0.0), "green": (0.0, 1.0, 0.0), "blue": (0.0, 0.0, 1.0)}
WORDS = {"something red": (1.0, 0.05, 0.0), "o pădure verde": (0.0, 1.0, 0.05)}  # any language: the stand-in knows these two


class FakeEngine:
    """Reads a picture's main colour: its look vector, and one face whose vector is that colour (so red pictures are one person)."""

    def __init__(self) -> None:
        self.calls = 0

    def _colour(self, image):
        r, g, b = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
        return [r / 255, g / 255, b / 255, 0.01]

    def image_vector(self, image):
        self.calls += 1
        return self._colour(image)

    def text_vector(self, text):
        return [*WORDS.get(text, (0.3, 0.3, 0.3)), 0.0]

    def faces(self, image):
        self.calls += 1
        return [{"box": (0.25, 0.25, 0.75, 0.75), "score": 0.9, "vector": self._colour(image)}]

    def tidy(self):
        pass


@pytest.fixture
def ai(cap, monkeypatch):
    """Both models look installed (empty stand-in files), the packages present, the AI worker running and answering with FakeEngine."""
    for name, model in models.MODELS.items():
        for f in model.files:
            path = models.folder(cap.data, name) / f
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"stand-in")
    engine = FakeEngine()
    monkeypatch.setattr(models, "libraries", lambda: [])
    monkeypatch.setattr(ai_client, "running", lambda: True)
    monkeypatch.setattr(ai_client, "text_vector", lambda data, text: engine.text_vector(" ".join(text.lower().split())))
    return engine


_made = iter(range(10_000))


def _pictures(cap, account, colours):
    """Photos of these colours, each on a day of its own (so each file is new)."""
    browser = cap.signed_in(account)
    out = []
    for c in colours:
        n = next(_made)
        out.append(upload(browser, jpeg_bytes(c, taken=f"20{10 + n // 300}:{1 + n // 28 % 12:02d}:{1 + n % 28:02d} 10:00:00"), f"{c}{n}.jpg")["uid"])
    return browser, out


def _look(cap, account, engine):
    conn = cap.conn()
    try:
        return work.round_(conn, cap.data, engine, True, True, limit=50)
    finally:
        conn.close()


# ---------------------------------------------------------------- the models

def test_without_models_captures_hides_the_ai(cap):
    assert not models.installed(cap.data, "clip") and not models.ready(cap.data, "faces")
    browser, _ = _pictures(cap, cap.admin(), ["red"])
    assert all(g["kind"] not in ("look", "person") for g in browser.get("/api/v1/captures/suggest", params={"q": "red things"}).json()["groups"])
    assert browser.get("/api/v1/captures", params={"look": "red things"}).json()["items"] == []
    assert browser.get("/api/v1/captures/similar").json()["by_look"] is False
    assert "curodav-ctl apps captures ai install" in browser.get("/captures/settings").text


def test_a_downloaded_model_file_is_kept_only_when_its_hash_matches(cap, monkeypatch):
    good, bad = b"the real model", b"something else"
    listing = {"sha": "abc123", "files": [{"type": "file", "path": p, "size": len(good), "lfs": {"oid": hashlib.sha256(good).hexdigest(), "size": len(good)}}
                                          for p in models.MODELS["faces"].files]}
    served = {"body": good}

    def fake_get(url, timeout=60):
        if "/api/models/" in url and "/revision/" in url:
            return io.BytesIO(json.dumps({"sha": listing["sha"]}).encode())
        if "/tree/" in url:
            return io.BytesIO(json.dumps(listing["files"]).encode())
        assert "/resolve/abc123/" in url  # always the pinned commit, never a moving branch
        return io.BytesIO(served["body"])

    monkeypatch.setattr(models, "_get", fake_get)
    served["body"] = bad
    with pytest.raises(RuntimeError, match="did not match"):
        models.install(cap.data, "faces", say=lambda _: None)
    assert not models.installed(cap.data, "faces") and not list(models.folder(cap.data, "faces").rglob("*.part"))
    served["body"] = good
    record = models.install(cap.data, "faces", say=lambda _: None)
    assert record["revision"] == "abc123" and models.installed(cap.data, "faces")
    assert models.status(cap.data)["faces"]["revision"] == "abc123"
    assert models.remove(cap.data, "faces") and not models.installed(cap.data, "faces")


def _word_table_model() -> tuple[bytes, list[list[float]]]:
    """A stand-in text model: a word table looked up by Gather, the part the install makes 8-bit."""
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    table = np.random.default_rng(3).standard_normal((300, 16)).astype(np.float32)
    graph = helper.make_graph([helper.make_node("Gather", ["table", "ids"], ["out"])], "words",
                              [helper.make_tensor_value_info("ids", TensorProto.INT64, [None])],
                              [helper.make_tensor_value_info("out", TensorProto.FLOAT, [None, 16])], [numpy_helper.from_array(table, "table")])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)])
    return model.SerializeToString(), table.tolist()


def test_the_install_makes_the_light_search_model_and_keeps_the_original_if_it_cannot(cap, monkeypatch):
    import numpy as np
    import onnxruntime as ort

    text, table = _word_table_model()
    bodies = {p: (text if p == models.TEXT else b"stand-in " + p.encode()) for p in models.MODELS["clip"].files}
    fetched = []

    def fake_get(url, timeout=60):
        if "/revision/" in url:
            return io.BytesIO(json.dumps({"sha": "abc123"}).encode())
        if "/tree/" in url:
            return io.BytesIO(json.dumps([{"type": "file", "path": p, "size": len(b), "lfs": {"oid": hashlib.sha256(b).hexdigest(), "size": len(b)}}
                                          for p, b in bodies.items()]).encode())
        path = url.split("/resolve/abc123/", 1)[1]
        fetched.append(path)
        return io.BytesIO(bodies[path])

    monkeypatch.setattr(models, "_get", fake_get)
    models.install(cap.data, "clip", say=lambda _: None)
    root = models.folder(cap.data, "clip")
    assert (root / models.LIGHT).is_file() and not (root / models.TEXT).exists(), "the light copy replaces the original"
    assert models.installed(cap.data, "clip") and models.text_model(cap.data) == root / models.LIGHT and models.status(cap.data)["clip"]["light"]
    ids = np.array([0, 7, 299], dtype=np.int64)
    light = ort.InferenceSession(str(root / models.LIGHT), providers=["CPUExecutionProvider"]).run(None, {"ids": ids})[0]
    assert np.allclose(light, np.array(table, dtype=np.float32)[ids], atol=0.05), "the same words, in 8 bits"

    fetched.clear()
    models.install(cap.data, "clip", say=lambda _: None)
    assert models.TEXT not in fetched and (root / models.LIGHT).is_file(), "installing again does not fetch the original again"

    assert models.remove(cap.data, "clip") and not root.exists(), "remove takes both"
    bodies[models.TEXT] = b"not a model"
    said = []
    models.install(cap.data, "clip", say=said.append)
    assert (root / models.TEXT).is_file() and not (root / models.LIGHT).exists() and models.installed(cap.data, "clip")
    assert models.text_model(cap.data) == root / models.TEXT and any("kept as it is" in s for s in said)


# ---------------------------------------------------------------- the worker's rounds and the schedule

def test_a_round_looks_at_each_photo_once_and_per_account(cap, ai):
    admin, ana = cap.admin(), cap.make("ana")
    _pictures(cap, admin, ["red", "green"])
    _pictures(cap, ana, ["blue"])
    assert _look(cap, admin, ai) == 6  # three photos, each once for its look and once for faces
    calls = ai.calls
    assert _look(cap, admin, ai) == 0 and ai.calls == calls
    conn = cap.conn()
    try:
        per_owner = dict(conn.execute("SELECT owner, COUNT(*) FROM captures_vectors GROUP BY owner").fetchall())
        assert per_owner == {admin["id"]: 2, ana["id"]: 1}
        assert work.progress(conn, cap.data)["clip_waiting"] == 0
    finally:
        conn.close()


def test_a_picture_that_cannot_be_read_is_tried_three_times(cap, ai):
    admin = cap.admin()
    _pictures(cap, admin, ["red"])

    class Broken(FakeEngine):
        def image_vector(self, image):
            self.calls += 1
            raise OSError("truncated")

        def faces(self, image):
            self.calls += 1
            raise OSError("truncated")

    broken = Broken()
    for _ in range(3):
        assert _look(cap, admin, broken) == 2, "tried again on the next round"
    assert _look(cap, admin, broken) == 0 and broken.calls == 6, "given up on after three tries"
    conn = cap.conn()
    try:
        assert work.progress(conn, cap.data)["failed"] == 2
        assert conn.execute("SELECT COUNT(*) FROM captures_vectors").fetchone()[0] == 0
    finally:
        conn.close()
    assert "could not be read after three tries" in cap.signed_in(admin).get("/captures/settings").text


def test_the_schedule():
    night, day = datetime(2026, 12, 20, 3, 0), datetime(2026, 12, 20, 15, 0)
    assert work.allowed("night", night) and not work.allowed("night", day, load=0.0)
    assert work.allowed("quiet", day, load=0.1) and not work.allowed("quiet", day, load=2.0) and work.allowed("quiet", night, load=2.0)
    assert work.allowed("always", day, load=9.0)


def test_the_admin_switches_the_ai_and_a_person_cannot(cap, ai, monkeypatch):
    monkeypatch.setattr(ai_client, "ensure", lambda data, db: True)
    admin, ana = cap.signed_in(cap.admin()), cap.signed_in(cap.make("ana"))
    page = admin.get("/captures/settings").text
    assert "Smart search and faces" in page and "Strong: all cores but one" in page and "Your photos and AI" in page
    assert admin.post("/captures/settings/ai", data={"on": "1", "intensity": "light", "search": "1", "faces": "0"}, follow_redirects=False).status_code == 303
    conn = cap.conn()
    try:
        assert work.settings(conn) == {"on": True, "intensity": "light", "when": "night", "search": True, "faces": False}
        assert ai_client.wanted(cap.data, cap.db_path) == "light"
        work.save_settings(conn, False)
        assert ai_client.wanted(cap.data, cap.db_path) == ""
    finally:
        conn.close()
    assert admin.post("/captures/settings/ai", data={"intensity": "wild"}).status_code == 400
    assert ana.post("/captures/settings/ai", data={"on": "1", "intensity": "strong"}, follow_redirects=False).status_code == 403
    page = ana.get("/captures/settings").text
    assert "Smart search and faces" not in page and "Your photos and AI" in page


def test_a_feature_the_admin_turned_off_is_never_worked_on_and_shows_nowhere(cap, ai):
    admin = cap.admin()
    browser, _ = _pictures(cap, admin, ["red"] * 3)
    conn = cap.conn()
    work.save_settings(conn, True, "normal", search=True, faces=False)
    conn.close()
    _look(cap, admin, ai)
    conn = cap.conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM captures_faces").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM captures_vectors").fetchone()[0] == 3
    finally:
        conn.close()
    assert browser.get("/api/v1/captures/people").json()["off"] is True
    assert browser.get("/api/v1/captures/summary").json()["ai"] == {"search": True, "faces": False, "alike": True}
    assert "Turned off on this server" in browser.get("/captures/settings").text


def test_an_account_turns_its_own_features_off_and_what_was_found_goes(cap, ai):
    admin, ana = cap.admin(), cap.make("ana")
    _pictures(cap, admin, ["red"] * 3)
    ana_browser, _ = _pictures(cap, ana, ["red"] * 3)
    _look(cap, admin, ai)
    ana_browser.patch("/api/v1/captures/people/" + str(ana_browser.get("/api/v1/captures/people").json()["people"][0]["id"]), json={"name": "Mama"})
    assert ana_browser.post("/captures/settings/my-ai", data={"search": "0", "faces": "0", "alike": "day"}, follow_redirects=False).status_code == 303
    conn = cap.conn()
    try:
        counts = lambda who: [conn.execute(f"SELECT COUNT(*) FROM {t} WHERE owner = ?", (who["id"],)).fetchone()[0]  # noqa: S608
                              for t in ("captures_vectors", "captures_faces", "captures_people")]
        assert counts(ana) == [0, 0, 0] and counts(admin) == [3, 3, 1]  # the admin's own stay
        assert work.prefs(conn, cap.owner(ana)) == {"search": False, "faces": False, "alike": "day"}
    finally:
        conn.close()
    assert _look(cap, admin, ai) == 0  # ana's photos are skipped from now on
    assert ana_browser.get("/api/v1/captures", params={"look": "something red"}).json()["items"] == []
    assert all(g["kind"] not in ("look", "person") for g in ana_browser.get("/api/v1/captures/suggest", params={"q": "mama red"}).json()["groups"])
    assert ana_browser.get("/api/v1/captures/similar").json()["by_look"] is False
    ana_browser.post("/captures/settings/my-ai", data={"search": "1", "faces": "1", "alike": "ai"})
    assert _look(cap, admin, ai) == 6  # turned on again: looked at afresh


def test_look_alikes_can_stay_same_day_while_search_is_on(cap, ai):
    admin = cap.admin()
    browser, _ = _pictures(cap, admin, ["red", "red"])
    _look(cap, admin, ai)
    assert browser.get("/api/v1/captures/similar").json()["by_look"] is True
    browser.post("/captures/settings/my-ai", data={"search": "1", "faces": "1", "alike": "day"})
    assert browser.get("/api/v1/captures/similar").json()["by_look"] is False
    assert browser.get("/api/v1/captures", params={"look": "something red"}).json()["count"] == 2


# ---------------------------------------------------------------- smart search

def test_words_in_any_language_find_the_pictures_they_describe(cap, ai):
    admin, ana = cap.admin(), cap.make("ana")
    browser, uids = _pictures(cap, admin, ["red", "green", "red"])
    _, ana_uids = _pictures(cap, ana, ["red"])
    _look(cap, admin, ai)
    groups = browser.get("/api/v1/captures/suggest", params={"q": "something red"}).json()["groups"]
    assert groups[0]["kind"] == "look" and groups[0]["entries"][0]["filter"] == {"look": "something red"}
    found = browser.get("/api/v1/captures", params={"look": "something red"}).json()
    assert {i["uid"] for i in found["items"]} == {uids[0], uids[2]} and found["count"] == 2
    green = browser.get("/api/v1/captures", params={"look": "o pădure verde"}).json()
    assert [i["uid"] for i in green["items"]] == [uids[1]]
    ana_browser = cap.signed_in(ana)
    assert [i["uid"] for i in ana_browser.get("/api/v1/captures", params={"look": "something red"}).json()["items"]] == ana_uids  # only her own


def test_the_main_search_never_starts_a_search_by_words(cap, ai):
    admin = cap.admin()
    _pictures(cap, admin, ["red"])
    _look(cap, admin, ai)
    conn = cap.conn()
    try:
        assert all(h["kind"] != "look" for h in captures_search.hits(conn, cap.owner(admin), "something red"))
    finally:
        conn.close()


def test_without_an_answer_from_the_ai_worker_a_search_by_words_finds_nothing(cap, ai, monkeypatch):
    admin = cap.admin()
    browser, _ = _pictures(cap, admin, ["red"])
    _look(cap, admin, ai)
    monkeypatch.setattr(ai_client, "text_vector", lambda data, text: None)
    assert browser.get("/api/v1/captures", params={"look": "something red"}).json()["items"] == []


# ---------------------------------------------------------------- people

def test_faces_become_a_person_from_three_on(cap, ai):
    admin = cap.admin()
    browser, uids = _pictures(cap, admin, ["red", "red", "green", "green", "green"])
    _look(cap, admin, ai)
    listed = browser.get("/api/v1/captures/people").json()["people"]
    assert len(listed) == 1 and listed[0]["count"] == 3 and listed[0]["name"] == ""  # two red faces are not enough for a person yet
    _pictures(cap, admin, ["red"])
    _look(cap, admin, ai)
    assert sorted(p["count"] for p in browser.get("/api/v1/captures/people").json()["people"]) == [3, 3]


def test_naming_merging_hiding_and_taking_a_face_away(cap, ai):
    admin = cap.admin()
    browser, uids = _pictures(cap, admin, ["red"] * 3 + ["green"] * 3)
    _look(cap, admin, ai)
    first, second = browser.get("/api/v1/captures/people").json()["people"]
    assert browser.patch(f"/api/v1/captures/people/{first['id']}", json={"name": "  Ana   Pop "}).json()["name"] == "Ana Pop"
    groups = browser.get("/api/v1/captures/suggest", params={"q": "ana"}).json()["groups"]
    entry = next(g for g in groups if g["kind"] == "person")["entries"][0]
    assert entry["filter"] == {"person": first["uid"]} and entry["face_uid"]
    assert browser.get("/api/v1/captures", params={"person": first["uid"]}).json()["items"] == browser.get("/api/v1/captures", params={"person": first["id"]}).json()["items"]
    assert browser.get(f"/api/v1/captures/faces/{entry['face']}").headers["content-type"] == "image/webp"
    assert len(browser.get("/api/v1/captures", params={"person": first["id"]}).json()["items"]) == 3
    merged = browser.post(f"/api/v1/captures/people/{first['id']}/merge", json={"others": [second["id"]]}).json()
    assert merged["name"] == "Ana Pop" and len(browser.get("/api/v1/captures/people").json()["people"]) == 1
    faces = browser.get(f"/api/v1/captures/people/{first['id']}").json()["faces"]
    assert len(faces) == 6
    assert browser.post(f"/api/v1/captures/faces/{faces[0]['id']}/apart").json() == {"ok": True}
    conn = cap.conn()
    try:
        people.gather(conn, cap.owner(admin))  # a face taken away is never put back by itself
        assert tuple(conn.execute("SELECT person, apart FROM captures_faces WHERE id = ?", (faces[0]["id"],)).fetchone()) == (None, 1)
    finally:
        conn.close()
    browser.patch(f"/api/v1/captures/people/{first['id']}", json={"hidden": True})
    assert browser.get("/api/v1/captures/people").json() | {"smart": None} == {"people": [], "hidden": 1, "smart": None, "off": False}
    assert browser.get("/api/v1/captures/people", params={"hidden": True}).json()["people"][0]["id"] == first["id"]


def test_people_never_cross_accounts(cap, ai):
    admin, ana = cap.admin(), cap.make("ana")
    _pictures(cap, admin, ["red"] * 2)
    ana_browser, _ = _pictures(cap, ana, ["red"] * 2)
    _look(cap, admin, ai)  # four identical red faces, two per account: neither account has three, so no one is a person
    for who in (admin, ana):
        assert cap.signed_in(who).get("/api/v1/captures/people").json()["people"] == []
    _pictures(cap, ana, ["red"])
    _look(cap, admin, ai)
    ana_people = ana_browser.get("/api/v1/captures/people").json()["people"]
    assert len(ana_people) == 1 and ana_people[0]["count"] == 3
    assert cap.signed_in(admin).get("/api/v1/captures/people").json()["people"] == []
    admin_browser = cap.signed_in(admin)
    mine = admin_browser.patch("/api/v1/captures/people/" + str(ana_people[0]["id"]), json={"name": "taken"})
    assert mine.status_code == 404


# ---------------------------------------------------------------- look-alikes by look

def test_look_alikes_by_look_span_days_and_keep_works(cap, ai):
    admin = cap.admin()
    browser, uids = _pictures(cap, admin, ["red", "green", "red"])  # the two reds are on different days
    assert browser.get("/api/v1/captures/similar").json()["by_look"] is False
    _look(cap, admin, ai)
    got = browser.get("/api/v1/captures/similar").json()
    assert got["by_look"] is True and got["waiting"] == 0
    assert [sorted(i["uid"] for i in g["items"]) for g in got["groups"]] == [sorted([uids[0], uids[2]])]
    browser.post("/api/v1/captures/similar/keep", json={"uids": [uids[0], uids[2]]})
    assert browser.get("/api/v1/captures/similar").json()["groups"] == []


def test_vector_pairs_and_bank_agree_with_plain_python(monkeypatch):
    blobs = [("a", vectors.pack([1, 0, 0])), ("b", vectors.pack([0.99, 0.1, 0])), ("c", vectors.pack([0, 1, 0]))]
    with_numpy = (vectors.pairs(blobs, 0.9), vectors.top([1, 0, 0], blobs, 0.5, 5))
    monkeypatch.setattr(vectors, "np", None)
    plain = (vectors.pairs(blobs, 0.9), vectors.top([1, 0, 0], blobs, 0.5, 5))
    assert [p[:2] for p in with_numpy[0]] == [p[:2] for p in plain[0]] == [("a", "b")]
    assert [k for k, _ in with_numpy[1]] == [k for k, _ in plain[1]] == ["a", "b"]


# ---------------------------------------------------------------- the AI worker's socket

def test_the_ai_worker_answers_words_only_to_its_own_key(tmp_path):
    place = str(tmp_path / "ai.sock")
    listener = Listener(place, family="AF_UNIX", authkey=b"right key")
    threading.Thread(target=runner.answer, args=(FakeEngine(), listener), daemon=True).start()
    with Client(place, family="AF_UNIX", authkey=b"right key") as conn:
        conn.send({"text": "something red"})
        assert conn.poll(5) and conn.recv() == {"vector": [1.0, 0.05, 0.0, 0.0]}
    with pytest.raises((AuthenticationError, OSError, EOFError)):
        with Client(place, family="AF_UNIX", authkey=b"wrong key") as conn:
            conn.send({"text": "something red"})
            conn.recv()
    listener.close()


def test_the_runner_loop_rests_when_switched_off(cap, ai):
    admin = cap.admin()
    _pictures(cap, admin, ["red"])
    conn = cap.conn()
    work.save_settings(conn, False, "strong")
    conn.close()
    stop = threading.Event()
    stop.set()  # one round, then the loop ends
    runner.run(cap.data, cap.db_path, ai, stop)
    assert ai.calls == 0


# ---------------------------------------------------------------- the face maths, with numpy and no model

def test_a_face_already_upright_is_only_cut_out():
    np = pytest.importorskip("numpy")
    from PIL import Image

    from src.apps.captures.ai import engine

    picture = Image.new("RGB", (112, 112), "white")
    picture.paste((200, 0, 0), (40, 40, 72, 72))
    face = engine._upright(picture, np.asarray(engine.ARCFACE))
    assert face.size == (112, 112) and face.getpixel((56, 56)) == (200, 0, 0) and face.getpixel((5, 5)) == (255, 255, 255)


def test_overlapping_face_boxes_keep_the_surest_one():
    np = pytest.importorskip("numpy")
    from src.apps.captures.ai import engine

    boxes = np.asarray([[10, 10, 50, 50], [12, 12, 52, 52], [100, 100, 140, 140]], dtype=np.float32)
    assert sorted(engine._nms(boxes, np.asarray([0.8, 0.95, 0.9]))) == [1, 2]


def test_the_phone_names_and_merges_its_own_people_in_typed_answers(cap, ai):
    ana = cap.make("ana")
    _pictures(cap, ana, ["red"] * 3 + ["blue"] * 3)
    _look(cap, ana, ai)
    conn = cap.conn()
    try:
        token = devices.issue(conn, ana["id"], "Pixel")
    finally:
        conn.close()
    phone, h = cap.client(), {"Authorization": f"Bearer {token}"}
    got = phone.get("/api/v1/captures/people", headers=h).json()
    assert got["off"] is False and len(got["people"]) == 2
    first, second = (p["id"] for p in got["people"])
    assert phone.patch(f"/api/v1/captures/people/{first}", json={"name": "Ion"}, headers=h).status_code == 200
    assert phone.post(f"/api/v1/captures/people/{first}/merge", json={"others": [second]}, headers=h).status_code == 200
    one = phone.get(f"/api/v1/captures/people/{first}", headers=h).json()
    assert one["name"] == "Ion" and len(one["faces"]) == 6
    assert len(phone.get("/api/v1/captures", params={"person": first}, headers=h).json()["items"]) == 6
    schemas = phone.app.openapi()["components"]["schemas"]
    assert {"CapturesPeople", "CapturesPersonFaces", "CapturesAlbums", "CapturesAlbum", "PhoneSignedIn"} <= set(schemas), "the phone's answers are typed for the Kotlin client"
