import csv
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np
import pytest
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.dataset_contract_service import (
    DatasetIntegrityError,
    VIEWS,
    validate_capture_session,
    verify_stored_image,
)
from app.services.pose_service import POSE_CONNECTIONS

FORMAT_CHECKER = FormatChecker()


def load_schema(filename):
    schema = json.loads((ROOT / filename).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def validate(schema, instance):
    Draft202012Validator(schema, format_checker=FORMAT_CHECKER).validate(instance)


def csv_value(value, property_schema):
    if value is None or value.strip() == "":
        return None

    field_type = property_schema.get("type")
    if isinstance(field_type, list):
        field_type = next((item for item in field_type if item != "null"), None)

    if field_type == "boolean":
        return value.lower() == "true"
    if field_type == "integer":
        return int(value)
    if field_type == "number":
        return float(value)
    return value


def load_manifest_rows():
    schema = load_schema("manifest.schema.json")
    with (ROOT / "manifest_example.csv").open(
        encoding="utf-8", newline=""
    ) as csv_file:
        return [
            {
                key: csv_value(value, schema["properties"][key])
                for key, value in row.items()
            }
            for row in csv.DictReader(csv_file)
        ]


def make_annotation():
    return {
        "schema_version": "1.0.0-draft",
        "annotation_id": "40000000-0000-4000-8000-000000000001",
        "participant_id": "P-EXAMPLE-001",
        "session_id": "20000000-0000-4000-8000-000000000001",
        "scope": "four_view",
        "view": None,
        "source_captures": [
            {
                "capture_id": f"10000000-0000-4000-8000-00000000000{index}",
                "view": view,
                "image_sha256": f"{index:x}" * 64,
            }
            for index, view in enumerate(VIEWS, 1)
        ],
        "criterion_id": None,
        "rubric_version": None,
        "review_status": "pending",
        "label_code": None,
        "reviewer_id_pseudonymous": None,
        "reviewer_role": "not_assigned",
        "reviewed_at_utc": None,
        "reason_code": None,
        "notes": None,
    }


def write_jpeg(root, relative_path):
    pixel_bytes = hashlib.sha256(relative_path.encode("utf-8")).digest()
    pixels = np.resize(
        np.frombuffer(pixel_bytes, dtype=np.uint8),
        (16, 12, 3),
    )
    success, encoded = cv2.imencode(
        ".jpg", pixels
    )
    assert success
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded.tobytes())
    return encoded.tobytes()


def materialize_test_session(root, landmark_statuses=None):
    rows = load_manifest_rows()[:4]
    template = json.loads(
        (ROOT / "landmarks_example.json").read_text(encoding="utf-8")
    )
    for row in rows:
        if landmark_statuses is not None:
            row["landmark_status"] = landmark_statuses[row["view"]]
            row["landmark_error_code"] = (
                "pose_service_error" if row["landmark_status"] == "error" else None
            )
        image_path = f"images/{row['view']}.jpg"
        image_bytes = write_jpeg(root, image_path)
        digest = hashlib.sha256(image_bytes).hexdigest()
        row.update(
            image_path=image_path,
            sha256=digest,
            integrity_observed_sha256=digest,
            width=12,
            height=16,
            size_bytes=len(image_bytes),
            integrity_status="verified",
        )

        if row["landmark_status"] == "error":
            row["landmarks_path"] = None
            continue

        payload = deepcopy(template)
        payload.update(
            participant_id=row["participant_id"],
            session_id=row["session_id"],
            capture_id=row["capture_id"],
            view=row["view"],
        )
        payload["image"].update(
            path=image_path,
            sha256=digest,
            width=12,
            height=16,
        )
        if row["landmark_status"] == "no_pose":
            payload["pose_result"] = {
                "pose_detected": False,
                "landmarks": [],
                "connections": [list(connection) for connection in POSE_CONNECTIONS],
                "readiness": {
                    "ready": False,
                    "state": "no_person",
                    "message": "No se detectó una persona en la captura.",
                },
            }
        landmarks_path = f"landmarks/{row['view']}.json"
        payload_path = root / landmarks_path
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        payload_path.write_text(json.dumps(payload), encoding="utf-8")
        row["landmarks_path"] = landmarks_path
    return rows


def make_session_record(rows):
    selected = [row for row in rows if row["selected_for_view"]]
    selected.sort(key=lambda row: VIEWS.index(row["view"]))
    complete = (
        len(selected) == len(VIEWS)
        and {row["view"] for row in selected} == set(VIEWS)
    )
    reasons = set()
    if not complete:
        status = "not_assessable"
        reasons.add("capture_session_incomplete")
    else:
        if any(row["landmark_status"] == "no_pose" for row in selected):
            reasons.add("pose_not_detected")
        if any(row["landmark_status"] == "error" for row in selected):
            reasons.add("landmark_processing_error")
        if any(
            row["landmark_status"] in {"not_run", "pending"} for row in selected
        ):
            reasons.add("landmark_processing_pending")
        status = (
            "not_assessable"
            if {"pose_not_detected", "landmark_processing_error"} & reasons
            else "pending"
            if "landmark_processing_pending" in reasons
            else "ready"
        )
    return {
        "schema_version": "1.0.0-draft",
        "participant_id": rows[0]["participant_id"],
        "session_id": rows[0]["session_id"],
        "capture_session_complete": complete,
        "selected_captures": [
            {
                "capture_id": row["capture_id"],
                "view": row["view"],
                "sha256": row["sha256"],
            }
            for row in selected
        ],
        "posture_evaluation_status": status,
        "reason_codes": sorted(reasons),
    }


def test_schemas_and_examples_validate():
    for filename in (
        "manifest.schema.json",
        "landmarks.schema.json",
        "annotations.schema.json",
        "session.schema.json",
    ):
        load_schema(filename)

    manifest_schema = load_schema("manifest.schema.json")
    for row in load_manifest_rows():
        validate(manifest_schema, row)

    landmarks_schema = load_schema("landmarks.schema.json")
    landmarks = json.loads(
        (ROOT / "landmarks_example.json").read_text(encoding="utf-8")
    )
    validate(landmarks_schema, landmarks)

    session_schema = load_schema("session.schema.json")
    session = json.loads(
        (ROOT / "session_example.json").read_text(encoding="utf-8")
    )
    validate(session_schema, session)


def test_selected_photo_is_independent_of_pose_detection_and_processing():
    schema = load_schema("manifest.schema.json")
    rows = load_manifest_rows()
    no_pose = deepcopy(rows[0])
    no_pose["landmark_status"] = "no_pose"
    validate(schema, no_pose)

    processing_error = deepcopy(rows[0])
    processing_error["landmark_status"] = "error"
    processing_error["landmark_error_code"] = "pose_service_error"
    validate(schema, processing_error)

    assert no_pose["capture_status"] == "captured"
    assert processing_error["storage_status"] == "stored"
    assert processing_error["integrity_status"] == "verified"


def test_manifest_rejects_stage_errors_on_successful_states():
    schema = load_schema("manifest.schema.json")
    template = load_manifest_rows()[0]

    inconsistent_states = (
        ("integrity_error_code", "sha256_mismatch"),
        ("storage_error_code", "write_failed"),
        ("capture_error_code", "invalid_jpeg"),
        ("session_error_code", "incomplete_session"),
    )
    for field, code in inconsistent_states:
        row = deepcopy(template)
        row[field] = code
        with pytest.raises(ValidationError):
            validate(schema, row)


def test_storage_write_failure_does_not_change_successful_capture():
    schema = load_schema("manifest.schema.json")
    row = deepcopy(load_manifest_rows()[5])
    validate(schema, row)
    assert row["capture_status"] == "captured"
    assert row["storage_status"] == "write_failed"
    assert row["integrity_status"] == "not_applicable"
    assert row["selected_for_view"] is False


def test_verify_stored_image_rehashes_real_jpeg_without_modifying_it(tmp_path):
    row = materialize_test_session(tmp_path)[0]
    image_path = tmp_path / row["image_path"]
    original_bytes = image_path.read_bytes()

    assert verify_stored_image(row, tmp_path) == hashlib.sha256(original_bytes).hexdigest()
    assert image_path.read_bytes() == original_bytes


def test_verify_stored_image_classifies_altered_jpeg_as_hash_mismatch(tmp_path):
    row = materialize_test_session(tmp_path)[0]
    image_path = tmp_path / row["image_path"]
    image_path.write_bytes(image_path.read_bytes() + b"changed")

    with pytest.raises(DatasetIntegrityError) as raised:
        verify_stored_image(row, tmp_path)
    assert raised.value.status == "sha256_mismatch"


def test_verify_stored_image_classifies_empty_file_as_verification_error(
    tmp_path,
):
    row = materialize_test_session(tmp_path)[0]
    image_path = tmp_path / row["image_path"]
    image_path.write_bytes(b"")
    empty_digest = hashlib.sha256(b"").hexdigest()
    row.update(
        sha256=empty_digest,
        integrity_observed_sha256=empty_digest,
        size_bytes=0,
    )

    with pytest.raises(DatasetIntegrityError) as raised:
        verify_stored_image(row, tmp_path)
    assert raised.value.status == "verification_error"


@pytest.mark.parametrize(
    "hash_field",
    ["sha256", "integrity_observed_sha256"],
)
def test_verify_stored_image_rejects_malformed_hashes(tmp_path, hash_field):
    row = materialize_test_session(tmp_path)[0]
    row[hash_field] = "not-a-sha256"

    with pytest.raises(DatasetIntegrityError) as raised:
        verify_stored_image(row, tmp_path)
    assert raised.value.status == "verification_error"


def test_verify_stored_image_classifies_missing_file_as_verification_error(
    tmp_path,
):
    row = materialize_test_session(tmp_path)[0]
    (tmp_path / row["image_path"]).unlink()

    with pytest.raises(DatasetIntegrityError) as raised:
        verify_stored_image(row, tmp_path)
    assert raised.value.status == "verification_error"


def test_verify_stored_image_classifies_read_failure_as_verification_error(
    tmp_path, monkeypatch
):
    row = materialize_test_session(tmp_path)[0]
    image_path = (tmp_path / row["image_path"]).resolve()
    original_read_bytes = Path.read_bytes

    def fail_image_read(path):
        if path.resolve() == image_path:
            raise PermissionError("lectura denegada en prueba")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", fail_image_read)
    with pytest.raises(DatasetIntegrityError) as raised:
        verify_stored_image(row, tmp_path)
    assert raised.value.status == "verification_error"


def test_verify_stored_image_classifies_non_jpeg_as_verification_error(tmp_path):
    row = materialize_test_session(tmp_path)[0]
    image_path = tmp_path / row["image_path"]
    invalid_bytes = b"not a jpeg"
    image_path.write_bytes(invalid_bytes)
    digest = hashlib.sha256(invalid_bytes).hexdigest()
    row.update(
        sha256=digest,
        integrity_observed_sha256=digest,
        size_bytes=len(invalid_bytes),
    )

    with pytest.raises(DatasetIntegrityError) as raised:
        verify_stored_image(row, tmp_path)
    assert raised.value.status == "verification_error"


def test_four_selected_views_with_valid_landmarks_are_ready(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    rows.append(deepcopy(load_manifest_rows()[4]))
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "ready"
    assert result.is_valid is True


def test_sha256_references_compare_hex_values_without_case_sensitivity(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    for row in rows:
        row["sha256"] = row["sha256"].upper()
        row["integrity_observed_sha256"] = row["integrity_observed_sha256"].upper()
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "ready"
    assert result.is_valid is True


def test_missing_view_makes_session_incomplete(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    rows.pop()
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is False
    assert result.posture_evaluation_status == "not_assessable"
    assert "capture_session_incomplete" in result.reason_codes


def test_duplicate_selected_view_is_rejected(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    rows[-1]["view"] = "back"
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is False
    assert any(issue.code == "duplicate_or_invalid_view" for issue in result.issues)


def test_duplicate_capture_id_is_rejected(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    rows[-1]["capture_id"] = rows[-2]["capture_id"]
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is False
    assert any(
        issue.code in {"duplicate_capture_id", "duplicate_manifest_capture_id"}
        for issue in result.issues
    )


def test_two_view_references_cannot_share_capture_id(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    session = make_session_record(rows)
    duplicate_id = session["selected_captures"][0]["capture_id"]
    session["selected_captures"][1]["capture_id"] = duplicate_id

    result = validate_capture_session(rows, session, tmp_path)

    assert result.capture_session_complete is False
    assert any(
        issue.code == "duplicate_capture_reference"
        and issue.capture_id == duplicate_id
        for issue in result.issues
    )


def test_different_participant_in_same_session_is_rejected(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    rows[-1]["participant_id"] = "P-OTHER"
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is False
    assert any(issue.code == "participant_mismatch" for issue in result.issues)


def test_different_session_in_reference_is_rejected(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    rows[-1]["session_id"] = "30000000-0000-4000-8000-000000000001"
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is False
    assert any(issue.code == "session_mismatch" for issue in result.issues)


def test_missing_manifest_capture_reference_is_rejected(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    session = make_session_record(rows)
    session["selected_captures"][0]["capture_id"] = (
        "90000000-0000-4000-8000-000000000099"
    )
    result = validate_capture_session(rows, session, tmp_path)

    assert result.capture_session_complete is False
    assert any(issue.code == "capture_not_found" for issue in result.issues)


def test_reference_view_must_match_manifest_view(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    session = make_session_record(rows)
    session["selected_captures"][1]["view"] = "back"
    session["selected_captures"][2]["view"] = "left_profile"
    result = validate_capture_session(rows, session, tmp_path)

    assert result.capture_session_complete is False
    assert any(issue.code == "view_mismatch" for issue in result.issues)


def test_reference_sha_must_match_manifest_sha(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    session = make_session_record(rows)
    session["selected_captures"][0]["sha256"] = "0" * 64
    result = validate_capture_session(rows, session, tmp_path)

    assert result.capture_session_complete is False
    assert any(issue.code == "sha256_mismatch" for issue in result.issues)


def test_swapped_hashes_between_existing_capture_references_are_rejected(
    tmp_path,
):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    session = make_session_record(rows)
    first_id = session["selected_captures"][0]["capture_id"]
    second_id = session["selected_captures"][1]["capture_id"]
    assert session["selected_captures"][0]["sha256"] != session[
        "selected_captures"
    ][1]["sha256"]
    session["selected_captures"][0]["sha256"], session["selected_captures"][1][
        "sha256"
    ] = (
        session["selected_captures"][1]["sha256"],
        session["selected_captures"][0]["sha256"],
    )

    result = validate_capture_session(rows, session, tmp_path)
    mismatched_capture_ids = {
        issue.capture_id
        for issue in result.issues
        if issue.code == "sha256_mismatch"
    }

    assert result.capture_session_complete is False
    assert mismatched_capture_ids == {first_id, second_id}


def test_existing_capture_not_selected_cannot_be_referenced(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    unselected_capture = deepcopy(load_manifest_rows()[6])
    assert unselected_capture["view"] == "left_profile"
    assert unselected_capture["selected_for_view"] is False
    rows.append(unselected_capture)
    session = make_session_record(rows)
    session["selected_captures"][1].update(
        capture_id=unselected_capture["capture_id"],
        sha256=unselected_capture["sha256"],
    )

    result = validate_capture_session(rows, session, tmp_path)

    assert result.capture_session_complete is False
    assert any(
        issue.code == "capture_not_selected"
        and issue.capture_id == unselected_capture["capture_id"]
        for issue in result.issues
    )


@pytest.mark.parametrize(
    ("non_evaluable_status", "expected_reason"),
    [
        ("no_pose", "pose_not_detected"),
        ("error", "landmark_processing_error"),
    ],
)
def test_pose_failure_keeps_four_photo_session_complete_but_not_assessable(
    tmp_path, non_evaluable_status, expected_reason
):
    statuses = {view: "succeeded" for view in VIEWS}
    statuses["left_profile"] = non_evaluable_status
    rows = materialize_test_session(tmp_path, statuses)
    session = make_session_record(rows)
    result = validate_capture_session(rows, session, tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "not_assessable"
    assert expected_reason in result.reason_codes
    assert result.is_valid is True


def test_four_photo_session_cannot_claim_ready_when_landmarks_are_no_pose(
    tmp_path,
):
    statuses = {view: "succeeded" for view in VIEWS}
    statuses["left_profile"] = "no_pose"
    rows = materialize_test_session(tmp_path, statuses)
    session = make_session_record(rows)
    session["posture_evaluation_status"] = "ready"
    session["reason_codes"] = []

    result = validate_capture_session(rows, session, tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "not_assessable"
    assert result.is_valid is False
    assert any(
        issue.code == "posture_evaluation_status_mismatch"
        for issue in result.issues
    )


def test_landmarks_json_must_match_manifest_image_and_capture(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    row = rows[0]
    payload_path = tmp_path / row["landmarks_path"]
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["capture_id"] = "90000000-0000-4000-8000-000000000099"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "not_assessable"
    assert any(
        issue.code == "landmarks_reference_mismatch"
        for issue in result.issues
    )


def test_landmarks_json_with_wrong_image_sha256_cannot_be_ready(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    row = rows[0]
    payload_path = tmp_path / row["landmarks_path"]
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["image"]["sha256"] = "0" * 64
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "not_assessable"
    assert any(
        issue.code == "landmarks_image_sha256_mismatch"
        and issue.capture_id == row["capture_id"]
        for issue in result.issues
    )


def test_landmarks_json_with_wrong_image_path_cannot_be_ready(tmp_path):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    row = rows[0]
    payload_path = tmp_path / row["landmarks_path"]
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["image"]["path"] = "images/another-capture.jpg"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "not_assessable"
    assert any(
        issue.code == "landmarks_image_path_mismatch"
        and issue.capture_id == row["capture_id"]
        for issue in result.issues
    )


@pytest.mark.parametrize(
    "landmark_mutation",
    ["missing_coordinate", "invalid_coordinate_type"],
)
def test_landmarks_json_must_match_full_schema_before_ready(
    tmp_path, landmark_mutation
):
    rows = materialize_test_session(
        tmp_path, {view: "succeeded" for view in VIEWS}
    )
    row = rows[0]
    payload_path = tmp_path / row["landmarks_path"]
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    landmark = payload["pose_result"]["landmarks"][0]
    if landmark_mutation == "missing_coordinate":
        del landmark["x"]
    else:
        landmark["x"] = "not-a-number"
    payload_path.write_text(json.dumps(payload), encoding="utf-8")

    result = validate_capture_session(rows, make_session_record(rows), tmp_path)

    assert result.capture_session_complete is True
    assert result.posture_evaluation_status == "not_assessable"
    assert "landmarks_schema_invalid" in result.reason_codes
    assert any(
        issue.code == "landmarks_schema_invalid"
        and issue.capture_id == row["capture_id"]
        for issue in result.issues
    )
    session = make_session_record(rows)
    session["posture_evaluation_status"] = result.posture_evaluation_status
    session["reason_codes"] = list(result.reason_codes)
    validate(load_schema("session.schema.json"), session)


def test_pose_service_error_mapping_is_shared_between_schemas():
    manifest = load_schema("manifest.schema.json")
    landmarks = load_schema("landmarks.schema.json")
    manifest_codes = set(manifest["$defs"]["errorCode"]["enum"])
    landmarks_codes = set(
        landmarks["properties"]["error"]["oneOf"][1]["properties"]["code"]["enum"]
    )
    assert manifest_codes == landmarks_codes
    assert {
        "pose_model_unavailable",
        "invalid_pose_image",
        "pose_service_error",
    } <= manifest_codes


def test_landmarks_schema_accepts_no_pose_and_processing_error():
    schema = load_schema("landmarks.schema.json")
    template = json.loads(
        (ROOT / "landmarks_example.json").read_text(encoding="utf-8")
    )
    no_pose = deepcopy(template)
    no_pose["pose_result"] = {
        "pose_detected": False,
        "landmarks": [],
        "connections": [list(connection) for connection in POSE_CONNECTIONS],
        "readiness": {
            "ready": False,
            "state": "no_person",
            "message": "No se detectó una persona en la captura.",
        },
    }
    validate(schema, no_pose)

    processing_error = deepcopy(template)
    processing_error.update(
        processing_status="error",
        pose_result=None,
        error={"code": "pose_service_error", "message": "Fallo sintético."},
    )
    validate(schema, processing_error)


def test_landmarks_schema_rejects_presence_and_world_landmarks():
    schema = load_schema("landmarks.schema.json")
    instance = json.loads(
        (ROOT / "landmarks_example.json").read_text(encoding="utf-8")
    )
    with_presence = deepcopy(instance)
    with_presence["pose_result"]["landmarks"][0]["presence"] = 0.99
    with_world = deepcopy(instance)
    with_world["pose_result"]["world_landmarks"] = []

    with pytest.raises(ValidationError):
        validate(schema, with_presence)
    with pytest.raises(ValidationError):
        validate(schema, with_world)


def test_four_view_annotation_requires_each_view_once():
    schema = load_schema("annotations.schema.json")
    validate(schema, make_annotation())

    duplicated_view = make_annotation()
    duplicated_view["source_captures"][2]["view"] = "left_profile"
    with pytest.raises(ValidationError):
        validate(schema, duplicated_view)

    invalid_view = make_annotation()
    invalid_view["source_captures"][0]["view"] = "profile"
    with pytest.raises(ValidationError):
        validate(schema, invalid_view)


def test_contract_schemas_reject_legacy_view_aliases():
    manifest_schema = load_schema("manifest.schema.json")
    manifest_row = load_manifest_rows()[0]
    manifest_row["view"] = "left"
    with pytest.raises(ValidationError):
        validate(manifest_schema, manifest_row)

    session_schema = load_schema("session.schema.json")
    session = json.loads(
        (ROOT / "session_example.json").read_text(encoding="utf-8")
    )
    session["selected_captures"][1]["view"] = "left"
    with pytest.raises(ValidationError):
        validate(session_schema, session)

    landmarks_schema = load_schema("landmarks.schema.json")
    landmarks = json.loads(
        (ROOT / "landmarks_example.json").read_text(encoding="utf-8")
    )
    landmarks["view"] = "right"
    with pytest.raises(ValidationError):
        validate(landmarks_schema, landmarks)

    annotation_schema = load_schema("annotations.schema.json")
    annotation = make_annotation()
    annotation["source_captures"][1]["view"] = "left"
    with pytest.raises(ValidationError):
        validate(annotation_schema, annotation)


def test_per_view_annotation_reference_must_match_declared_view():
    schema = load_schema("annotations.schema.json")
    annotation = make_annotation()
    annotation["scope"] = "per_view"
    annotation["view"] = "front"
    annotation["source_captures"] = [annotation["source_captures"][1]]

    with pytest.raises(ValidationError):
        validate(schema, annotation)
