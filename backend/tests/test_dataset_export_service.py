import csv
import hashlib
import json
from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np
import pytest
from jsonschema import Draft202012Validator, FormatChecker

from app.services.dataset_export_service import (
    DatasetExportService,
    DatasetExportStorageError,
    DatasetExportValidationError,
    DatasetSessionConflictError,
)
from app.services.pose_service import PoseModelUnavailableError, POSE_CONNECTIONS

ROOT = Path(__file__).resolve().parents[2]
VIEWS = ("front", "left_profile", "back", "right_profile")


class FakePoseService:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.received_images = []

    def detect(self, image_bytes):
        self.received_images.append(image_bytes)
        response = self.responses.pop(0) if self.responses else valid_pose_result()
        if isinstance(response, Exception):
            raise response
        return deepcopy(response)


def valid_pose_result():
    return json.loads(
        (ROOT / "landmarks_example.json").read_text(encoding="utf-8")
    )["pose_result"]


def no_pose_result():
    return {
        "pose_detected": False,
        "landmarks": [],
        "connections": [list(connection) for connection in POSE_CONNECTIONS],
        "readiness": {
            "ready": False,
            "state": "no_person",
            "message": "No se detectó una persona.",
        },
    }


def make_jpeg(value):
    image = np.full((32, 24, 3), value, dtype=np.uint8)
    encoded, buffer = cv2.imencode(".jpg", image)
    assert encoded
    return buffer.tobytes()


def metadata(*, select_for_view=True):
    return {
        "capture_quality_status": "usable",
        "orientation_confirmation_source": "operator",
        "select_for_view": select_for_view,
        "setup_measurement_status": "provisional",
        "camera_distance_m": 3.0,
        "camera_height_m": 1.0,
        "camera_pitch_deg": 0.0,
        "camera_roll_deg": 0.0,
        "lighting_note": "Luz difusa.",
        "background_note": "Fondo liso.",
        "clothing_or_occlusion_note": None,
    }


def create_exporter(root, pose_service):
    return DatasetExportService(
        root,
        pose_service,
        root / "pose_landmarker.task",
    )


def create_session(exporter):
    consent = exporter.create_consent_record(
        "P-PILOT-001", "consent-form-v1", True
    )
    return exporter.create_session(
        "P-PILOT-001",
        consent["consent_id"],
        "capture-v1-draft",
    )


def test_exporter_stores_original_jpegs_landmarks_and_valid_session(tmp_path):
    pose = FakePoseService()
    exporter = create_exporter(tmp_path / "dataset", pose)
    session = create_session(exporter)
    images = [make_jpeg(index * 30) for index in range(1, 5)]

    for view, image_bytes in zip(VIEWS, images, strict=True):
        row = exporter.capture(
            session["session_id"], view, metadata(), image_bytes
        )
        assert row["capture_status"] == "captured"
        assert row["storage_status"] == "stored"
        assert row["integrity_status"] == "verified"
        assert row["landmark_status"] == "succeeded"
        assert row["selected_for_view"] is True
        assert (tmp_path / "dataset" / row["image_path"]).read_bytes() == image_bytes
        assert hashlib.sha256(image_bytes).hexdigest() == row["sha256"]
        assert pose.received_images[-1] == image_bytes

    closed = exporter.close_session(session["session_id"])
    summary = closed["summary"]
    assert closed["is_valid"] is True
    assert summary["capture_session_complete"] is True
    assert summary["posture_evaluation_status"] == "ready"
    assert [capture["view"] for capture in summary["selected_captures"]] == list(VIEWS)

    manifest_path = tmp_path / "dataset" / "metadata" / "manifest.csv"
    with manifest_path.open(encoding="utf-8", newline="") as file:
        manifest_rows = list(csv.DictReader(file))
    assert len(manifest_rows) == 4
    for row in manifest_rows:
        landmarks_path = tmp_path / "dataset" / row["landmarks_path"]
        record = json.loads(landmarks_path.read_text(encoding="utf-8"))
        schema = json.loads((ROOT / "landmarks.schema.json").read_text())
        Draft202012Validator(
            schema, format_checker=FormatChecker()
        ).validate(record)
        assert record["capture_id"] == row["capture_id"]
        assert record["image"]["sha256"] == row["sha256"]
        assert record["image"]["path"] == row["image_path"]


def test_no_pose_preserves_selected_image_but_session_is_not_assessable(tmp_path):
    pose = FakePoseService(
        [no_pose_result(), valid_pose_result(), valid_pose_result(), valid_pose_result()]
    )
    exporter = create_exporter(tmp_path / "dataset", pose)
    session = create_session(exporter)

    rows = []
    for view_index, view in enumerate(VIEWS):
        row = exporter.capture(
            session["session_id"], view, metadata(), make_jpeg(view_index * 40)
        )
        rows.append(row)
    assert all(row["selected_for_view"] is True for row in rows)
    assert rows[0]["landmark_status"] == "no_pose"

    closed = exporter.close_session(session["session_id"])
    assert closed["is_valid"] is True
    assert closed["summary"]["capture_session_complete"] is True
    assert closed["summary"]["posture_evaluation_status"] == "not_assessable"
    assert "pose_not_detected" in closed["summary"]["reason_codes"]


def test_pose_processing_error_does_not_invalidate_capture(tmp_path):
    pose = FakePoseService(
        [
            PoseModelUnavailableError("missing"),
            valid_pose_result(),
            valid_pose_result(),
            valid_pose_result(),
        ]
    )
    exporter = create_exporter(tmp_path / "dataset", pose)
    session = create_session(exporter)

    rows = []
    for view_index, view in enumerate(VIEWS):
        row = exporter.capture(
            session["session_id"], view, metadata(), make_jpeg(view_index * 40)
        )
        rows.append(row)
    assert all(row["selected_for_view"] is True for row in rows)
    assert rows[0]["landmark_status"] == "error"

    closed = exporter.close_session(session["session_id"])
    assert closed["is_valid"] is True
    assert closed["summary"]["capture_session_complete"] is True
    assert closed["summary"]["posture_evaluation_status"] == "not_assessable"
    assert "landmark_processing_error" in closed["summary"]["reason_codes"]


def test_failed_capture_is_recorded_and_missing_views_are_explicit(tmp_path):
    exporter = create_exporter(tmp_path / "dataset", FakePoseService())
    session = create_session(exporter)

    failed = exporter.record_capture_failure(
        session["session_id"],
        "front",
        metadata(select_for_view=False),
        "camera_timeout",
    )
    assert failed["capture_status"] == "failed"
    assert failed["capture_error_code"] == "camera_timeout"
    closed = exporter.close_session(session["session_id"])

    assert closed["summary"]["capture_session_complete"] is False
    assert closed["summary"]["posture_evaluation_status"] == "not_assessable"
    with (tmp_path / "dataset" / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        rows = list(csv.DictReader(file))
    missing_rows = [row for row in rows if row["capture_status"] == "missing"]
    assert {row["view"] for row in missing_rows} == set(VIEWS) - {"front"}


def test_selecting_retry_replaces_previous_selected_capture(tmp_path):
    exporter = create_exporter(tmp_path / "dataset", FakePoseService())
    session = create_session(exporter)
    first = exporter.capture(
        session["session_id"], "front", metadata(), make_jpeg(20)
    )
    second = exporter.capture(
        session["session_id"], "front", metadata(), make_jpeg(80)
    )

    assert first["selected_for_view"] is True
    assert second["selected_for_view"] is True
    assert first["capture_id"] != second["capture_id"]
    assert first["image_path"] != second["image_path"]
    assert (
        tmp_path / "dataset" / first["image_path"]
    ).is_file()
    with (tmp_path / "dataset" / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        rows = list(csv.DictReader(file))
    selected_front = [
        row for row in rows
        if row["view"] == "front" and row["selected_for_view"] == "True"
    ]
    assert [row["capture_id"] for row in selected_front] == [
        second["capture_id"]
    ]


def test_closed_dataset_session_rejects_additional_capture(tmp_path):
    exporter = create_exporter(tmp_path / "dataset", FakePoseService())
    session = create_session(exporter)
    exporter.close_session(session["session_id"])

    with pytest.raises(DatasetSessionConflictError):
        exporter.capture(
            session["session_id"], "front", metadata(), make_jpeg(20)
        )


def test_unregistered_consent_reference_cannot_create_session(tmp_path):
    exporter = create_exporter(tmp_path / "dataset", FakePoseService())

    with pytest.raises(DatasetExportValidationError, match="autorización"):
        exporter.create_session(
            "P-PILOT-001", "CONSENT-PILOT-001", "capture-v1-draft"
        )


def test_consent_record_must_belong_to_session_participant(tmp_path):
    exporter = create_exporter(tmp_path / "dataset", FakePoseService())
    consent = exporter.create_consent_record(
        "P-OTHER-001", "consent-form-v1", True
    )

    with pytest.raises(DatasetExportValidationError, match="participante"):
        exporter.create_session(
            "P-PILOT-001", consent["consent_id"], "capture-v1-draft"
        )


def test_journal_write_failure_creates_no_capture_artifacts(tmp_path, monkeypatch):
    root = tmp_path / "dataset"
    exporter = create_exporter(root, FakePoseService())
    session = create_session(exporter)
    original_write = exporter._atomic_write_bytes

    def fail_journal_write(path, content):
        if path.parent.name == "pending_captures":
            raise OSError("simulated journal write failure")
        original_write(path, content)

    monkeypatch.setattr(exporter, "_atomic_write_bytes", fail_journal_write)
    with pytest.raises(DatasetExportStorageError, match="transacción"):
        exporter.capture(
            session["session_id"], "front", metadata(), make_jpeg(20)
        )

    assert not list((root / "images").rglob("*.jpg"))
    assert not list((root / "landmarks").rglob("*.json"))
    assert not list((root / "metadata" / "pending_captures").glob("*.json"))
    assert not (root / "metadata" / "manifest.csv").exists()


def test_capture_write_failure_is_recorded_without_an_image(tmp_path, monkeypatch):
    exporter = create_exporter(tmp_path / "dataset", FakePoseService())
    session = create_session(exporter)
    original_write = exporter._atomic_write_bytes

    def fail_jpeg_write(path, content):
        if path.suffix == ".jpg":
            raise OSError("simulated image write failure")
        original_write(path, content)

    monkeypatch.setattr(exporter, "_atomic_write_bytes", fail_jpeg_write)
    row = exporter.capture(
        session["session_id"], "front", metadata(), make_jpeg(20)
    )

    assert row["capture_status"] == "captured"
    assert row["storage_status"] == "write_failed"
    assert row["selected_for_view"] is False
    assert not list((tmp_path / "dataset" / "images").rglob("*.jpg"))
    assert not list(
        (tmp_path / "dataset" / "metadata" / "pending_captures").glob("*.json")
    )


def test_landmarks_write_failure_keeps_original_image_and_manifest(tmp_path, monkeypatch):
    exporter = create_exporter(tmp_path / "dataset", FakePoseService())
    session = create_session(exporter)
    original_write = exporter._atomic_write_json

    def fail_landmarks_write(path, payload):
        if "landmarks" in path.parts:
            raise OSError("simulated landmarks write failure")
        original_write(path, payload)

    monkeypatch.setattr(exporter, "_atomic_write_json", fail_landmarks_write)
    image = make_jpeg(20)
    row = exporter.capture(
        session["session_id"], "front", metadata(), image
    )

    assert row["storage_status"] == "stored"
    assert row["integrity_status"] == "verified"
    assert row["landmark_status"] == "error"
    assert row["landmarks_path"] is None
    assert (tmp_path / "dataset" / row["image_path"]).read_bytes() == image
    assert not list((tmp_path / "dataset" / "landmarks").rglob("*.json"))


def test_manifest_failure_is_recovered_after_service_restart(tmp_path, monkeypatch):
    root = tmp_path / "dataset"
    pose = FakePoseService()
    exporter = create_exporter(root, pose)
    session = create_session(exporter)
    original_write = exporter._write_manifest_rows

    def fail_manifest_write(rows):
        raise DatasetExportStorageError("simulated manifest write failure")

    monkeypatch.setattr(exporter, "_write_manifest_rows", fail_manifest_write)
    image = make_jpeg(20)
    with pytest.raises(DatasetExportStorageError, match="manifest"):
        exporter.capture(session["session_id"], "front", metadata(), image)

    monkeypatch.setattr(exporter, "_write_manifest_rows", original_write)
    restarted_exporter = create_exporter(root, pose)
    recovered = restarted_exporter.get_session(session["session_id"])
    with (root / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as manifest_file:
        rows = list(csv.DictReader(manifest_file))

    assert recovered["session_id"] == session["session_id"]
    assert len(rows) == 1
    assert rows[0]["storage_status"] == "stored"
    assert (root / rows[0]["image_path"]).read_bytes() == image
    assert pose.received_images == [image]
    assert not list((root / "metadata" / "pending_captures").glob("*.json"))


def test_complete_temporary_jpeg_is_promoted_after_interruption(tmp_path, monkeypatch):
    root = tmp_path / "dataset"
    pose = FakePoseService()
    exporter = create_exporter(root, pose)
    session = create_session(exporter)
    image = make_jpeg(20)
    original_write = exporter._atomic_write_bytes

    def interrupt_after_temporary_image(path, content):
        if path.suffix == ".jpg":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.with_name(path.name + ".tmp").write_bytes(content)
            raise KeyboardInterrupt
        original_write(path, content)

    monkeypatch.setattr(
        exporter, "_atomic_write_bytes", interrupt_after_temporary_image
    )
    with pytest.raises(KeyboardInterrupt):
        exporter.capture(session["session_id"], "front", metadata(), image)

    restarted_exporter = create_exporter(root, pose)
    with (root / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as manifest_file:
        rows = list(csv.DictReader(manifest_file))

    assert len(rows) == 1
    assert rows[0]["storage_status"] == "stored"
    assert rows[0]["integrity_status"] == "verified"
    assert (root / rows[0]["image_path"]).read_bytes() == image
    assert not list((root / "images").rglob("*.tmp"))
    assert pose.received_images == [image]
    assert restarted_exporter.get_session(session["session_id"])["status"] == "open"


def test_partial_temporary_jpeg_is_preserved_and_marked_failed(tmp_path, monkeypatch):
    root = tmp_path / "dataset"
    exporter = create_exporter(root, FakePoseService())
    session = create_session(exporter)
    partial_image = make_jpeg(20)[:-2]
    original_write = exporter._atomic_write_bytes

    def interrupt_with_partial_image(path, content):
        if path.suffix == ".jpg":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.with_name(path.name + ".tmp").write_bytes(partial_image)
            raise KeyboardInterrupt
        original_write(path, content)

    monkeypatch.setattr(
        exporter, "_atomic_write_bytes", interrupt_with_partial_image
    )
    with pytest.raises(KeyboardInterrupt):
        exporter.capture(
            session["session_id"], "front", metadata(), make_jpeg(20)
        )

    create_exporter(root, FakePoseService())
    temp_files = list((root / "images").rglob("*.tmp"))
    with (root / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as manifest_file:
        row = next(csv.DictReader(manifest_file))

    assert len(temp_files) == 1
    assert temp_files[0].read_bytes() == partial_image
    assert row["storage_status"] == "write_failed"
    assert row["selected_for_view"] == "False"


def test_unreferenced_artifacts_are_reported_and_preserved(tmp_path, caplog):
    root = tmp_path / "dataset"
    orphan_image = root / "images" / "P-ORPHAN" / "session" / "front-capture.jpg"
    orphan_temp = orphan_image.with_name(orphan_image.name + ".tmp")
    orphan_image.parent.mkdir(parents=True)
    orphan_image.write_bytes(b"unreferenced image")
    orphan_temp.write_bytes(b"unfinished image")

    create_exporter(root, FakePoseService())

    assert "images/P-ORPHAN/session/front-capture.jpg" in caplog.text
    assert "front-capture.jpg.tmp" in caplog.text
    assert orphan_image.read_bytes() == b"unreferenced image"
    assert orphan_temp.read_bytes() == b"unfinished image"


def test_interrupted_capture_with_missing_image_is_reconciled(tmp_path, monkeypatch):
    root = tmp_path / "dataset"
    exporter = create_exporter(root, FakePoseService())
    session = create_session(exporter)

    original_write = exporter._atomic_write_bytes

    def interrupt_before_image(path, content):
        if path.suffix == ".jpg":
            raise KeyboardInterrupt
        original_write(path, content)

    monkeypatch.setattr(exporter, "_atomic_write_bytes", interrupt_before_image)
    with pytest.raises(KeyboardInterrupt):
        exporter.capture(
            session["session_id"], "front", metadata(), make_jpeg(20)
        )

    restarted_exporter = create_exporter(root, FakePoseService())
    with (root / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as manifest_file:
        rows = list(csv.DictReader(manifest_file))

    assert len(rows) == 1
    assert rows[0]["capture_status"] == "captured"
    assert rows[0]["storage_status"] == "write_failed"
    assert rows[0]["selected_for_view"] == "False"
    assert rows[0]["image_path"] == ""
    assert not list((root / "metadata" / "pending_captures").glob("*.json"))
    assert restarted_exporter.get_session(session["session_id"])["status"] == "open"


def test_closed_session_is_revalidated_and_close_is_repeatable(tmp_path):
    root = tmp_path / "dataset"
    exporter = create_exporter(root, FakePoseService())
    session = create_session(exporter)
    rows = [
        exporter.capture(
            session["session_id"], view, metadata(), make_jpeg(index * 30)
        )
        for index, view in enumerate(VIEWS, start=1)
    ]
    first_close = exporter.close_session(session["session_id"])
    assert first_close["summary"]["posture_evaluation_status"] == "ready"
    assert exporter.close_session(session["session_id"]) == first_close

    image_path = root / rows[0]["image_path"]
    image_path.write_bytes(b"changed")
    restarted_exporter = create_exporter(root, FakePoseService())
    refreshed = restarted_exporter.get_session(session["session_id"])

    assert refreshed["summary"]["capture_session_complete"] is False
    assert refreshed["summary"]["posture_evaluation_status"] == "not_assessable"
    assert refreshed["is_valid"] is True
    with (root / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as manifest_file:
        manifest_rows = list(csv.DictReader(manifest_file))
    changed_row = next(row for row in manifest_rows if row["capture_id"] == rows[0]["capture_id"])
    assert changed_row["integrity_status"] == "sha256_mismatch"
    assert changed_row["selected_for_view"] == "False"


def test_old_manifest_header_is_read_and_upgraded_without_losing_rows(
    tmp_path,
):
    root = tmp_path / "dataset"
    exporter = create_exporter(root, FakePoseService())
    session = create_session(exporter)
    exporter.capture(
        session["session_id"], "front", metadata(), make_jpeg(20)
    )
    manifest_path = root / "metadata" / "manifest.csv"
    with manifest_path.open(encoding="utf-8", newline="") as manifest_file:
        reader = csv.DictReader(manifest_file)
        old_fields = [
            field
            for field in reader.fieldnames or ()
            if field
            not in {
                "camera_model_source",
                "firmware_version_source",
                "capture_software_version_source",
                "setup_metadata_source",
            }
        ]
        rows = list(reader)
    with manifest_path.open("w", encoding="utf-8", newline="") as manifest_file:
        writer = csv.DictWriter(manifest_file, fieldnames=old_fields)
        writer.writeheader()
        writer.writerows(
            {
                key: value
                for key, value in row.items()
                if key in old_fields
            }
            for row in rows
        )

    restarted_exporter = create_exporter(root, FakePoseService())
    restarted_exporter.close_session(session["session_id"])

    with manifest_path.open(encoding="utf-8", newline="") as manifest_file:
        reader = csv.DictReader(manifest_file)
        upgraded_rows = list(reader)
    assert set(exporter._manifest_fields) <= set(reader.fieldnames or ())
    assert len(upgraded_rows) == 4
    assert upgraded_rows[0]["camera_model_source"] == ""
