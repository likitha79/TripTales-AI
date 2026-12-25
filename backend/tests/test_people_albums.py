"""Tests for People Albums: local face detection, DBSCAN clustering, privacy, and isolation."""

from collections.abc import Generator
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings, get_settings
from app.database.mongodb import get_database, mongodb_manager
from app.models.people import TRIP_FACE_RECORDS_COLLECTION, TRIP_PERSON_GROUPS_COLLECTION
from app.services.people.dependencies import get_people_service
from app.services.people.face_engine import DetectedFace, InsightFaceEngine
from app.services.people.people_repository import (
    PEOPLE_FACES_TRIP_GROUP_INDEX,
    PEOPLE_FACES_TRIP_MEM_INDEX,
    PEOPLE_GROUPS_TRIP_USER_INDEX,
    ensure_people_indexes,
)
from app.services.people.people_service import PeopleService
from app.services.trips.dependencies import get_trip_service
from main import create_app
from tests.test_journals import FakeCollection, FakeDatabase, _create_jpeg_bytes


class PeopleFakeCollection(FakeCollection):
    """FakeCollection extended with delete_many support for People Albums tests."""

    def delete_many(self, query: dict[str, Any]) -> Any:
        from unittest.mock import MagicMock

        to_delete = [
            oid
            for oid, doc in self.docs.items()
            if all(doc.get(k) == v for k, v in query.items())
        ]
        for oid in to_delete:
            del self.docs[oid]
        return MagicMock(deleted_count=len(to_delete))


class PeopleFakeDatabase(FakeDatabase):
    """FakeDatabase extended with People Albums collections."""

    def __init__(self) -> None:
        super().__init__()
        self.person_groups = PeopleFakeCollection()
        self.face_records = PeopleFakeCollection()

    def __getitem__(self, name: str) -> Any:
        if name == TRIP_PERSON_GROUPS_COLLECTION:
            return self.person_groups
        if name == TRIP_FACE_RECORDS_COLLECTION:
            return self.face_records
        return super().__getitem__(name)


def _unit_vec(seed: int, dim: int = 512) -> np.ndarray:
    rng = np.random.default_rng(seed)
    v = rng.normal(size=dim).astype(np.float32)
    return v / np.linalg.norm(v)


def _perturbed_vec(base: np.ndarray, noise_scale: float, seed: int) -> list[float]:
    rng = np.random.default_rng(seed)
    v = base + rng.normal(scale=noise_scale, size=base.shape).astype(np.float32)
    v = v / np.linalg.norm(v)
    return [float(x) for x in v.tolist()]


def _similar_but_different_vec(base: np.ndarray, target_cosine_sim: float, seed: int) -> list[float]:
    """Construct an L2 vector with controlled cosine similarity to `base`."""
    orth = _unit_vec(seed, dim=base.shape[0])
    orth = orth - float(np.dot(orth, base)) * base
    orth = orth / np.linalg.norm(orth)
    alpha = target_cosine_sim
    beta = float(np.sqrt(max(0.0, 1.0 - alpha * alpha)))
    vec = alpha * base + beta * orth
    vec = vec / np.linalg.norm(vec)
    return [float(x) for x in vec.tolist()]


class SyntheticFaceEngine:
    """Deterministic synthetic FaceEngine keyed by the image's RGB color."""

    def __init__(self, faces_by_color: dict[tuple[int, int, int], list[DetectedFace]]) -> None:
        self.faces_by_color = faces_by_color

    def detect_faces(self, image_path: Path) -> list[DetectedFace]:
        with Image.open(image_path) as img:
            r, g, b = img.convert("RGB").getpixel((5, 5))
        best_key = min(
            self.faces_by_color.keys(),
            key=lambda c: abs(c[0] - r) + abs(c[1] - g) + abs(c[2] - b),
        )
        dist = abs(best_key[0] - r) + abs(best_key[1] - g) + abs(best_key[2] - b)
        if dist > 30:
            return []
        return self.faces_by_color[best_key]


def _make_settings(upload_root: Path) -> Settings:
    return Settings(
        app_env="test",
        mongodb_uri=None,
        jwt_secret_key="test-people-secret-key-at-least-32-bytes!",
        upload_dir=str(upload_root),
        groq_api_key=None,
    )


@pytest.fixture
def fake_db() -> PeopleFakeDatabase:
    return PeopleFakeDatabase()


@pytest.fixture
def upload_root(tmp_path: Path) -> Path:
    root = tmp_path / "uploads"
    root.mkdir()
    return root


def _build_people_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
    engine: SyntheticFaceEngine,
) -> TestClient:
    settings = _make_settings(upload_root)
    get_settings.cache_clear()
    mongodb_manager.close()
    monkeypatch.setattr("main.get_settings", lambda: settings)
    monkeypatch.setattr("app.database.mongodb.get_settings", lambda: settings)

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_database] = lambda: fake_db
    app.dependency_overrides[get_people_service] = lambda: PeopleService(
        database=fake_db,  # type: ignore[arg-type]
        trip_service=get_trip_service(database=fake_db, settings=settings),  # type: ignore[arg-type]
        settings=settings,
        face_engine=engine,
    )
    return TestClient(app)


def _register_and_login(client: TestClient, email: str, name: str) -> dict[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={"full_name": name, "email": email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _create_trip(client: TestClient, headers: dict[str, str], title: str) -> dict[str, Any]:
    resp = client.post(
        "/api/trips",
        json={
            "title": title,
            "destination": "Goa",
            "start_date": "2026-12-10",
            "end_date": "2026-12-12",
        },
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def test_ensure_people_indexes(fake_db: FakeDatabase) -> None:
    names = ensure_people_indexes(fake_db)  # type: ignore[arg-type]
    assert names == [
        PEOPLE_GROUPS_TRIP_USER_INDEX,
        PEOPLE_FACES_TRIP_MEM_INDEX,
        PEOPLE_FACES_TRIP_GROUP_INDEX,
    ]
    assert len(fake_db[TRIP_PERSON_GROUPS_COLLECTION].indexes) == 1
    assert len(fake_db[TRIP_FACE_RECORDS_COLLECTION].indexes) == 2


def test_five_people_clustering_solo_group_similar_uncertain_and_undetected(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """Tests 5 people across combinations, 1-photo person, 3-person photo, similar-different, uncertain, and empty photos."""
    crop_bytes = _create_jpeg_bytes((120, 120, 120))
    p1 = _unit_vec(101)
    p2 = _unit_vec(202)
    p3 = _unit_vec(303)
    p4 = _unit_vec(404)
    # Person 5 is somewhat similar to Person 1 (cosine sim ~0.40 -> distance 0.60 > cluster_eps 0.42)
    p5_similar = np.asarray(_similar_but_different_vec(p1, 0.40, seed=505), dtype=np.float32)

    engine = SyntheticFaceEngine(
        {
            # Photo A: Person 1, Person 2, Person 3 together
            (20, 40, 60): [
                DetectedFace([10, 10, 90, 90], 0.96, _perturbed_vec(p1, 0.01, 1), crop_bytes),
                DetectedFace([110, 10, 190, 90], 0.95, _perturbed_vec(p2, 0.01, 2), crop_bytes),
                DetectedFace([210, 10, 290, 90], 0.94, _perturbed_vec(p3, 0.01, 3), crop_bytes),
            ],
            # Photo B: Person 1 and Person 4
            (80, 40, 60): [
                DetectedFace([15, 15, 95, 95], 0.97, _perturbed_vec(p1, 0.01, 4), crop_bytes),
                DetectedFace([120, 15, 200, 95], 0.93, _perturbed_vec(p4, 0.01, 5), crop_bytes),
            ],
            # Photo C: Person 2 solo
            (140, 40, 60): [
                DetectedFace([20, 20, 100, 100], 0.92, _perturbed_vec(p2, 0.01, 6), crop_bytes),
            ],
            # Photo D: Person 5 only (single-photo person, similar-looking to Person 1)
            (200, 40, 60): [
                DetectedFace([25, 25, 105, 105], 0.91, [float(x) for x in p5_similar.tolist()], crop_bytes),
            ],
            # Photo E: Uncertain low-confidence face (det_score 0.58 < confident 0.65)
            (40, 120, 60): [
                DetectedFace([30, 30, 90, 90], 0.58, _perturbed_vec(p1, 0.01, 7), crop_bytes),
            ],
            # Photo F: Landscape with no faces
            (40, 200, 60): [],
        }
    )

    client = _build_people_client(monkeypatch, fake_db, upload_root, engine)
    headers = _register_and_login(client, "alice@example.com", "Alice")
    trip = _create_trip(client, headers, "Five Friends Trip")

    up = client.post(
        f"/api/trips/{trip['id']}/memories/photos",
        files=[
            ("files", ("photo_a.jpg", _create_jpeg_bytes((20, 40, 60)), "image/jpeg")),
            ("files", ("photo_b.jpg", _create_jpeg_bytes((80, 40, 60)), "image/jpeg")),
            ("files", ("photo_c.jpg", _create_jpeg_bytes((140, 40, 60)), "image/jpeg")),
            ("files", ("photo_d.jpg", _create_jpeg_bytes((200, 40, 60)), "image/jpeg")),
            ("files", ("photo_e.jpg", _create_jpeg_bytes((40, 120, 60)), "image/jpeg")),
            ("files", ("photo_f.jpg", _create_jpeg_bytes((40, 200, 60)), "image/jpeg")),
        ],
        headers=headers,
    )
    assert up.status_code == 201
    m_a, m_b, m_c, m_d, m_e, m_f = up.json()

    scan = client.post(f"/api/trips/{trip['id']}/people/scan", json={}, headers=headers)
    assert scan.status_code == 200
    overview = scan.json()

    # Exactly 5 distinct person groups (Person 1..5), and 1 uncertain face left ungrouped!
    assert len(overview["groups"]) == 5
    assert len(overview["ungrouped_faces"]) == 1
    assert overview["ungrouped_faces"][0]["memory_id"] == m_e["id"]
    assert sorted(g["photo_count"] for g in overview["groups"]) == [1, 1, 1, 2, 2]

    # Verify photo_a (3 people) appears in 3 albums, while photo_c (solo) appears in only 1
    groups_containing_a = 0
    groups_containing_c = 0
    groups_containing_d = 0
    for g in overview["groups"]:
        detail = client.get(
            f"/api/trips/{trip['id']}/people/{g['id']}", headers=headers
        ).json()
        photo_ids = {p["id"] for p in detail["photos"]}
        if m_a["id"] in photo_ids:
            groups_containing_a += 1
        if m_c["id"] in photo_ids:
            groups_containing_c += 1
        if m_d["id"] in photo_ids:
            groups_containing_d += 1
        assert m_f["id"] not in photo_ids

    assert groups_containing_a == 3
    assert groups_containing_c == 1
    assert groups_containing_d == 1


def test_rename_merge_separate_exclude_delete_and_privacy_isolation(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeDatabase,
    upload_root: Path,
) -> None:
    """Tests manual rename, merge, separate, exclude, memory deletion, trip isolation, and privacy wipe."""
    crop_bytes = _create_jpeg_bytes((100, 140, 180))
    p1 = _unit_vec(11)
    p2 = _unit_vec(22)

    engine = SyntheticFaceEngine(
        {
            (20, 100, 180): [DetectedFace([10, 10, 80, 80], 0.95, _perturbed_vec(p1, 0.01, 1), crop_bytes)],
            (180, 100, 20): [DetectedFace([10, 10, 80, 80], 0.95, _perturbed_vec(p2, 0.01, 2), crop_bytes)],
            (20, 180, 100): [DetectedFace([10, 10, 80, 80], 0.95, _perturbed_vec(p1, 0.01, 3), crop_bytes)],
        }
    )

    client = _build_people_client(monkeypatch, fake_db, upload_root, engine)
    alice_headers = _register_and_login(client, "alice@example.com", "Alice")
    bob_headers = _register_and_login(client, "bob@example.com", "Bob")

    trip1 = _create_trip(client, alice_headers, "Trip One")
    trip2 = _create_trip(client, alice_headers, "Trip Two")

    up1 = client.post(
        f"/api/trips/{trip1['id']}/memories/photos",
        files=[
            ("files", ("m1.jpg", _create_jpeg_bytes((20, 100, 180)), "image/jpeg")),
            ("files", ("m2.jpg", _create_jpeg_bytes((180, 100, 20)), "image/jpeg")),
        ],
        headers=alice_headers,
    )
    assert up1.status_code == 201
    m1, m2 = up1.json()

    scan1 = client.post(f"/api/trips/{trip1['id']}/people/scan", json={}, headers=alice_headers)
    assert scan1.status_code == 200
    g1, g2 = scan1.json()["groups"]

    # Trip isolation: Trip Two has no groups, and Bob gets 403 on Trip One
    assert client.get(f"/api/trips/{trip2['id']}/people", headers=alice_headers).json()["groups"] == []
    assert client.get(f"/api/trips/{trip1['id']}/people", headers=bob_headers).status_code == 403

    # Rename g1
    ren = client.patch(
        f"/api/trips/{trip1['id']}/people/{g1['id']}",
        json={"name": "Aarav"},
        headers=alice_headers,
    )
    assert ren.status_code == 200
    assert ren.json()["name"] == "Aarav"

    # Merge g2 into g1
    merged = client.post(
        f"/api/trips/{trip1['id']}/people/merge",
        json={"source_group_id": g2["id"], "target_group_id": g1["id"]},
        headers=alice_headers,
    )
    assert merged.status_code == 200
    assert merged.json()["photo_count"] == 2

    # Separate m2's face back out into a new group
    detail = client.get(f"/api/trips/{trip1['id']}/people/{g1['id']}", headers=alice_headers).json()
    m2_face = next(f for f in detail["faces"] if f["memory_id"] == m2["id"])
    sep = client.post(
        f"/api/trips/{trip1['id']}/people/faces/{m2_face['id']}/separate",
        json={"new_name": "Meera"},
        headers=alice_headers,
    )
    assert sep.status_code == 200
    assert sep.json()["name"] == "Meera"
    assert sep.json()["photo_count"] == 1

    # Exclude m2_face -> Meera group drops to 0 and is removed
    exc = client.post(
        f"/api/trips/{trip1['id']}/people/faces/{m2_face['id']}/exclude",
        json={"exclude_entire_photo": False},
        headers=alice_headers,
    )
    assert exc.status_code == 200
    assert len(exc.json()["groups"]) == 1

    # Upload m3 (same person as m1) and scan incrementally -> Aarav now has 2 photos
    up_m3 = client.post(
        f"/api/trips/{trip1['id']}/memories/photos",
        files=[("files", ("m3.jpg", _create_jpeg_bytes((20, 180, 100)), "image/jpeg"))],
        headers=alice_headers,
    )
    assert up_m3.status_code == 201
    m3 = up_m3.json()[0]
    scan2 = client.post(f"/api/trips/{trip1['id']}/people/scan", json={}, headers=alice_headers)
    assert scan2.status_code == 200
    aarav = next(g for g in scan2.json()["groups"] if g["name"] == "Aarav")
    assert aarav["photo_count"] == 2

    # Delete m3 memory -> Aarav drops back to 1 photo
    del_m3 = client.delete(f"/api/trips/{trip1['id']}/memories/{m3['id']}", headers=alice_headers)
    assert del_m3.status_code == 204
    after_del = client.get(f"/api/trips/{trip1['id']}/people", headers=alice_headers).json()
    assert after_del["groups"][0]["photo_count"] == 1

    # Disable People grouping -> deletes all face records, groups, and face crops
    priv = client.post(
        f"/api/trips/{trip1['id']}/people/privacy",
        json={"enabled": False},
        headers=alice_headers,
    )
    assert priv.status_code == 200
    assert priv.json()["enabled"] is False
    assert priv.json()["groups"] == []
    assert len(fake_db[TRIP_PERSON_GROUPS_COLLECTION].docs) == 0
    assert len(fake_db[TRIP_FACE_RECORDS_COLLECTION].docs) == 0
    assert client.post(f"/api/trips/{trip1['id']}/people/scan", json={}, headers=alice_headers).status_code == 400


def test_real_insightface_engine_handles_non_face_image(upload_root: Path) -> None:
    """Verify the real local InsightFaceEngine loads and processes an image cleanly."""
    img_path = upload_root / "blank.jpg"
    Image.new("RGB", (320, 240), (180, 200, 220)).save(img_path, format="JPEG")
    engine = InsightFaceEngine(model_name="buffalo_l", min_det_score=0.55, min_size_px=28)
    faces = engine.detect_faces(img_path)
    assert faces == []
