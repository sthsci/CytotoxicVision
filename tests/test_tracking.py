from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from cytotoxicvision.tracking import (backend_info, detections, edit_tracks,
                                     endpoint_suggestions, quality, track,
                                     track_labels, validate_nodes)


@pytest.fixture
def masks():
    values = np.zeros((5, 24, 24), np.uint32)
    for frame in range(5):
        values[frame, 2:5, 2 + frame:5 + frame] = 11
        values[frame, 14:17, 14 - frame:17 - frame] = 19
    return values


def metadata(population="A"):
    return dict(source_id="synthetic", population=population, frames=list(range(5)),
                pixel_size=[.4, .6], z=0)


def test_baseline_preserves_geometry_and_separate_labels(masks):
    original = masks.copy()
    result = track(masks, "nearest", max_distance=5)
    assert np.array_equal(masks, original)
    assert np.array_equal(result["masks"], original)
    assert result["geometry_preserved"]
    assert {n["track"] for n in result["nodes"]} == {1, 2}
    assert {n["label"] for n in result["nodes"]} == {11, 19}
    assert set(np.unique(track_labels(masks, result["nodes"]))) == {0, 1, 2}
    json.dumps({k: v for k, v in result.items() if k != "masks"}, allow_nan=False)


@pytest.mark.parametrize("method", ["btrack", "trackpy", "trackmate"])
def test_installed_backend_preserves_all_detections(masks, method):
    if not backend_info()[method]["available"]:
        pytest.skip(f"Actual {method} backend is not installed")
    result = track(masks, method, max_distance=5)
    assert np.array_equal(result["masks"], masks)
    assert len(result["nodes"]) == 10
    assert len({n["track"] for n in result["nodes"]}) == 2
    validate_nodes(result["nodes"], masks)


def test_missing_detection_stays_missing(masks):
    masks[2][masks[2] == 11] = 0
    result = track(masks, "nearest", max_distance=5, memory=1)
    assert len(result["nodes"]) == 9
    assert len({n["track"] for n in result["nodes"]}) == 2
    assert any(q["kind"] == "missing_detection" for q in result["quality"])
    assert np.array_equal(result["masks"], masks)


def test_btrack_honours_zero_gap_and_single_observation(masks):
    pytest.importorskip("btrack")
    masks[2][masks[2] == 11] = 0
    strict = track(masks, "btrack", max_distance=5, memory=0)
    assert len({n["track"] for n in strict["nodes"] if n["label"] == 11}) == 2
    permissive = track(masks, "btrack", max_distance=5, memory=1)
    assert len({n["track"] for n in permissive["nodes"] if n["label"] == 11}) == 1
    single = track(masks[:1], "btrack", max_distance=5)
    assert len(single["nodes"]) == 2
    assert single["solver"]["status"] == "NO_TEMPORAL_LINKS"


@pytest.mark.parametrize("changed,error", [
    ({"population": "B"}, "population"),
    ({"source_id": "other"}, "source_id"),
    ({"frames": [0, 2, 3, 4, 5]}, "frames"),
    ({"pixel_size": [.4, .4]}, "pixel_size"),
    ({"z": "max"}, "z"),
    ({"field": "other"}, "field"),
])
def test_misaligned_candidates_rejected_before_backend(masks, changed, error):
    with pytest.raises(ValueError, match=error):
        track([masks, masks], "ultrack", candidate_metadata=[metadata(), {**metadata(), **changed}])


def test_multiple_candidates_require_provenance(masks):
    with pytest.raises(ValueError, match="provenance"):
        track([masks, masks], "ultrack")
    with pytest.raises(ValueError, match="dimensions"):
        track([masks, masks[:4]], "ultrack", candidate_metadata=[metadata()] * 2)
    for invalid in [{**metadata(), 'source_id': None}, {**metadata(), 'pixel_size': [-1, .5]},
                    {**metadata(), 'frames': [0, 1, 2, 3, True]}]:
        with pytest.raises(ValueError):
            track([masks, masks], "ultrack", candidate_metadata=[invalid, invalid])


def test_duplicates_have_no_extra_weight(masks):
    result = track([masks, masks.astype(np.uint64)], "nearest",
                   candidate_metadata=[metadata(), metadata()], preserve_masks=True)
    assert result["candidates"]["unique_count"] == 1
    assert result["candidates"]["input_to_unique"] == [0, 0]


def test_invalid_geometry_and_options(masks):
    for a in [masks.astype(float), masks[0], np.full((1, 2, 2), -1), np.zeros((0, 2, 2), np.uint32)]:
        with pytest.raises(ValueError):
            track(a, "nearest")
    for options in [dict(max_distance=float("nan")), dict(memory=True), dict(memory=-1),
                    dict(divisions=True), dict(unrecognised=True), dict(preserve_masks=False)]:
        with pytest.raises(ValueError):
            track(masks, "nearest", **options)
    for options in [dict(min_area=0), dict(max_area=-1), dict(solution_gap=float('nan')), dict(time_limit=-1)]:
        with pytest.raises(ValueError):
            track(masks, "ultrack", **options)


def test_empty_frames_have_no_invented_masks():
    result = track(np.zeros((4, 7, 9), np.uint32), "nearest")
    assert result["nodes"] == []
    assert result["quality"] == []


def test_split_join_and_swap_round_trip(masks):
    nodes = track(masks, "nearest")["nodes"]
    before = deepcopy(nodes)
    split = edit_tracks(nodes, "split", 1, 2)
    assert {n["track"] for n in split} == {1, 2, 3}
    assert len(split) == len(nodes) and nodes == before
    reopened = json.loads(json.dumps(split))
    joined = edit_tracks(reopened, "join", 1, 2, other=3)
    assert [n["track"] for n in joined] == [n["track"] for n in nodes]
    swapped = edit_tracks(nodes, "swap", 1, 2, other=2)
    assert next(n for n in swapped if n["frame"] == 2 and n["label"] == 11)["track"] == 2
    undone = edit_tracks(swapped, "swap", 1, 2, other=2)
    assert [n["track"] for n in undone] == [n["track"] for n in nodes]
    assert np.array_equal(track_labels(masks, undone), track_labels(masks, nodes))


def test_invalid_edits_leave_input_unchanged(masks):
    nodes = track(masks, "nearest")["nodes"]
    before = deepcopy(nodes)
    for action, track_id, frame, other in [("split", 1, 0, None), ("split", 1, 5, None),
                                         ("join", 1, 2, 2), ("swap", 1, 2, 1),
                                         ("division", 1, 2, [2, 2]), ("reject", 1, 9, None)]:
        with pytest.raises(ValueError):
            edit_tracks(nodes, action, track_id, frame, other=other)
        assert nodes == before


def test_division_is_explicit_and_topology_checked():
    nodes = [dict(frame=0, label=1, track=1, x=1., y=1., parent=None),
             dict(frame=1, label=1, track=2, x=0., y=1., parent=None),
             dict(frame=1, label=2, track=3, x=2., y=1., parent=None)]
    result = edit_tracks(nodes, "division", 1, 1, other=[2, 3])
    assert [n["parent"] for n in result] == [None, 1, 1]
    with pytest.raises(ValueError, match="division"):
        edit_tracks(result, "join", 1, 1, other=2)
    malformed = deepcopy(result)
    malformed[0]["parent"] = 2
    with pytest.raises(ValueError, match="before"):
        validate_nodes(malformed)


def test_duplicate_identities_and_fabricated_masks_rejected(masks):
    nodes = track(masks, "nearest")["nodes"]
    invalid = deepcopy(nodes)
    invalid[1]["track"] = 1
    with pytest.raises(ValueError, match="twice"):
        validate_nodes(invalid)
    with pytest.raises(ValueError, match="every supplied"):
        track_labels(masks, nodes[:-1])


def test_quality_flags_crossing_ambiguity_and_collisions():
    nodes = [dict(frame=0, label=1, track=1, x=0., y=0., parent=None),
             dict(frame=0, label=2, track=2, x=2., y=0., parent=None),
             dict(frame=1, label=1, track=1, x=1., y=0., parent=None),
             dict(frame=1, label=2, track=2, x=1., y=0., parent=None)]
    flags = quality(nodes, max_distance=3)
    assert any(f['kind'] == 'competing_link' and f['track'] == 1 and f['alternatives'] == [2] for f in flags)
    assert any(f['kind'] == 'coincident_centroids' and f['tracks'] == [1, 2] for f in flags)


def test_endpoint_previews_gap_and_distance(masks):
    nodes = edit_tracks(track(masks, "nearest")["nodes"], "break", 1, 3)
    proposals = endpoint_suggestions(nodes, max_distance=5, memory=1)
    assert proposals == [dict(track=1, other=3, frame=3, source_frame=2, gap_frames=0,
                              displacement_px=1., method="endpoint distance", review_status="unreviewed")]
    assert any(q["kind"] == "short_fragment" for q in quality(nodes))


def test_bayesian_endpoint_suggestions_require_current_geometry(masks):
    pytest.importorskip("btrack")
    nodes = edit_tracks(track(masks, "nearest")["nodes"], "break", 1, 3)
    proposals = endpoint_suggestions(nodes, method="btrack", masks=masks, max_distance=5)
    assert [(p["track"], p["other"], p["method"]) for p in proposals] == [(1, 3, "btrack endpoint proposal")]
    with pytest.raises(ValueError, match="frozen masks"):
        endpoint_suggestions(nodes, method="btrack")


@pytest.mark.parametrize("preserve", [True, False])
def test_actual_ultrack_geometry_and_candidates(masks, tmp_path, preserve):
    pytest.importorskip("ultrack")
    candidates = [masks] if preserve else [masks, masks.copy()]
    result = track(candidates, "ultrack", max_distance=5, preserve_masks=preserve,
                   candidate_metadata=[metadata()] * len(candidates), output_dir=tmp_path / "ultrack")
    validate_nodes(result["nodes"], result["masks"])
    assert result["solver"]["status"] in {"OPTIMAL", "FEASIBLE"}
    assert result["detection_graph"]["nodes"]
    assert result["candidates"]["unique_count"] == 1
    assert (tmp_path / "ultrack" / "data.db").is_file()
    if preserve:
        assert np.array_equal(result["masks"], masks)
    assert len(result["nodes"]) == 10


def test_ultrack_distinct_candidates_and_missing_frame(masks, tmp_path):
    pytest.importorskip("ultrack")
    alternate = masks.copy()
    alternate[:, 2:6, 2:7] = 11
    masks[2] = 0
    alternate[2] = 0
    before = [masks.copy(), alternate.copy()]
    result = track([masks, alternate], "ultrack", max_distance=5,
                   candidate_metadata=[metadata(), metadata()], output_dir=tmp_path / "joint")
    assert result["candidates"]["unique_count"] == 2
    assert not result["masks"][2].any()
    assert not any(n["frame"] == 2 for n in result["nodes"])
    assert all(n["parent"] is None for n in result["nodes"])
    assert all(np.array_equal(a, b) for a, b in zip(before, [masks, alternate]))
    assert len(result["detection_graph"]["nodes"]) >= len(result["nodes"])


def test_ultrack_single_frame_and_empty_input(masks, tmp_path):
    pytest.importorskip("ultrack")
    result = track(masks[:1], "ultrack", output_dir=tmp_path / "single")
    assert len(result["nodes"]) == 2
    assert np.array_equal(result["masks"], masks[:1])
    empty = track(np.zeros_like(masks), "ultrack", output_dir=tmp_path / "empty")
    assert empty["nodes"] == []
    assert empty["solver"]["status"] == "EMPTY"
