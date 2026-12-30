import io
import json
from pathlib import Path

import numpy as np
import pytest

from cytotoxicvision.common import Conflict, atomic_json, sha256
from cytotoxicvision.scheduler import prepare_task
from cytotoxicvision.worker import completion, main, put_file, run, safe_path, task_spec


def cellpose_fixture(monkeypatch, *, dino=True):
    import sys
    from types import SimpleNamespace
    from cytotoxicvision import segmentation, worker
    monkeypatch.setitem(sys.modules,'torch',SimpleNamespace(cuda=SimpleNamespace(is_available=lambda:False),
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda:False))))
    def forbidden(*a,**k):
        pytest.fail('Preflight must not load or download model weights')
    monkeypatch.setitem(sys.modules,'cellpose',SimpleNamespace(models=SimpleNamespace(MODEL_NAMES=['cpsam','cpdino','cpdino-vitb'],CellposeModel=forbidden)))
    monkeypatch.setattr(segmentation,'backend_info',lambda:{'cellpose':{'available':True,'extra':'cellpose',
        'model_status':{'cpdino':{'available':dino,'missing':[] if dino else ['DINOv3 inference package']}}}})
    return worker


def test_dino_preflight_requires_declared_and_importable_dependency(tmp_path,monkeypatch):
    worker=cellpose_fixture(monkeypatch,dino=False)
    source=tmp_path/'source.npy';np.save(source,np.zeros((1,16,16),np.float32))
    directory=tmp_path/'dino'
    prepare_task(directory,'segmentation',{'images':source},options={'method':'cellpose','params':{'model':'cpdino','device':'cpu'}})
    with pytest.raises(ImportError,match='DINOv3'):
        worker.preflight(directory)
    worker=cellpose_fixture(monkeypatch,dino=True)
    def missing(name):
        assert name=='dinov3.hub.backbones'
        raise ImportError('missing transitive dependency')
    monkeypatch.setattr(worker,'import_module',missing)
    with pytest.raises(ImportError,match='dependencies'):
        worker.preflight(directory)


def test_cluster_device_probe_defers_hardware_only_and_never_claims_inference(monkeypatch):
    worker=cellpose_fixture(monkeypatch)
    options={'method':'cellpose','params':{'model':'cpsam','device':'cuda'}}
    with pytest.raises(ValueError,match='unavailable'):
        worker.check_backend('segmentation',options)
    result=worker.check_backend('segmentation',options,defer_device_check=True)
    assert not result['device_checked'] and not result['weights_checked'] and not result['inference_checked']
    assert result['weight_source']=='official_cache_or_download'


def test_process_liveness_and_windows_detachment_never_use_signal_zero(monkeypatch):
    import os
    from cytotoxicvision import worker
    assert worker._process_alive(os.getpid()) is True
    monkeypatch.setattr(worker.sys,'platform','win32')
    monkeypatch.setattr(worker,'_windows_process_alive',lambda pid:True)
    monkeypatch.setattr(worker.os,'kill',lambda *a:pytest.fail('Windows must not call os.kill(pid,0)'))
    assert worker._process_alive(42) is True
    monkeypatch.setattr(worker.subprocess,'DETACHED_PROCESS',8,raising=False)
    monkeypatch.setattr(worker.subprocess,'CREATE_NEW_PROCESS_GROUP',512,raising=False)
    assert worker._detach_options()=={'creationflags':520}


@pytest.mark.parametrize('final', ['cancelled', 'completed'])
def test_batch_inspection_rechecks_final_state_after_lock_release(tmp_path, monkeypatch, final):
    from contextlib import contextmanager
    from cytotoxicvision import worker
    task, _, _ = task_at(tmp_path)
    job = tmp_path / 'job'
    job.mkdir()
    atomic_json(job / 'tasks.json', dict(schema_version=1, tasks=[str(task)], concurrency=1))
    atomic_json(job / 'batch-state.json', dict(state='running'))
    atomic_json(task / 'state.json', dict(state=final))
    original_lock = worker.lock

    @contextmanager
    def finish_before_lock(path, **kwargs):
        if Path(path).name == '.batch.lock':
            atomic_json(job / 'batch-state.json', dict(state=final, task_states=[final]))
        with original_lock(path, **kwargs):
            yield

    monkeypatch.setattr(worker, 'lock', finish_before_lock)
    result = worker.inspect_batch(job / 'tasks.json')
    assert result['state'] == final
    assert result['task_states'] == [final]


def test_task_inspection_rechecks_completion_after_lock_release(tmp_path, monkeypatch):
    from cytotoxicvision import worker
    task, _, _ = task_at(tmp_path)
    run(task)
    job = tmp_path / 'job'
    job.mkdir()
    atomic_json(job / 'tasks.json', dict(schema_version=1, tasks=[str(task)], concurrency=1))
    atomic_json(job / 'batch-state.json', dict(state='completed'))
    atomic_json(task / 'state.json', dict(state='running'))
    original_completion = worker.completion
    calls = []

    def finish_after_snapshot(path):
        calls.append(path)
        return None if len(calls) == 1 else original_completion(path)

    monkeypatch.setattr(worker, 'completion', finish_after_snapshot)
    result = worker.inspect_batch(job / 'tasks.json')
    assert result['state'] == 'completed'
    assert result['tasks'][0]['state'] == 'completed'
    assert len(calls) == 2


def test_task_inspection_isolates_corruption_between_completion_snapshots(tmp_path, monkeypatch):
    from cytotoxicvision import worker
    bad, _, _ = task_at(tmp_path, 'bad')
    good, _, _ = task_at(tmp_path, 'good')
    run(good)
    job = tmp_path / 'job'
    job.mkdir()
    atomic_json(job / 'tasks.json', dict(schema_version=1, tasks=[str(bad), str(good)], concurrency=1))
    atomic_json(job / 'batch-state.json', dict(state='completed'))
    atomic_json(bad / 'state.json', dict(state='running'))
    original_completion = worker.completion
    calls = []

    def change_after_snapshot(path):
        if path == bad:
            calls.append(path)
            if len(calls) > 1:
                raise ValueError('Output changed during inspection')
            return None
        return original_completion(path)

    monkeypatch.setattr(worker, 'completion', change_after_snapshot)
    result = worker.inspect_batch(job / 'tasks.json')
    assert result['state'] == 'failed'
    assert [row['state'] for row in result['tasks']] == ['failed', 'completed']
    assert result['tasks'][0]['error'] == 'Output changed during inspection'
    assert len(calls) == 2


def test_capabilities_protocol_and_model_cache_reject_symlink_escape(tmp_path,monkeypatch,capsys):
    import sys
    from cytotoxicvision import worker
    monkeypatch.setattr(sys,'stdin',io.StringIO(json.dumps({'schema_version':1,'workdir':str(tmp_path),
        'requirements':[{'stage':'segmentation','options':{'method':'manual'}},{'stage':'interactions'}]})))
    assert main(['--capabilities'])==0
    result=json.loads(capsys.readouterr().out)
    assert len(result['checks'])==2 and result['free_bytes']>0
    cache=tmp_path/'model cache'
    assert worker.prepare_cache(cache)['writable']
    assert (cache/'cellpose').is_dir() and (cache/'keras').is_dir()
    (tmp_path/'link').symlink_to(cache,target_is_directory=True)
    with pytest.raises(ValueError,match='symbolic'):
        worker.prepare_cache(tmp_path/'link'/'escape')
    with pytest.raises(ValueError,match='stage capability'):
        worker.capabilities({'schema_version':1,'requirements':['not an object']})


def task_at(tmp_path, name="task", **kwargs):
    source = tmp_path / (name + "-source.npy")
    images = np.zeros((3, 16, 20), dtype=np.uint16)
    images[:, 4:9, 7:12] = 200
    np.save(source, images)
    directory = tmp_path / name
    spec = prepare_task(directory, "segmentation", {"images": source},
                        options={"method": "threshold", "params": {"algorithm": "otsu", "min_size": 1}}, **kwargs)
    return directory, spec, source


def test_headless_segmentation_is_immutable_and_repeatable(tmp_path):
    directory, spec, source = task_at(tmp_path)
    source_hash = sha256(source)
    result = run(directory)
    masks = np.load(directory / result["files"]["masks"]["path"])
    assert masks.shape == (3, 16, 20)
    assert np.all(masks[:, 4:9, 7:12] == 1)
    assert masks[:, :4].sum() == 0
    assert result["state"] == "completed"
    assert run(directory) == result
    assert len(list((directory / "attempts").iterdir())) == 1
    assert sha256(source) == source_hash


def test_tampered_input_and_output_refuse_reuse(tmp_path):
    directory, spec, _ = task_at(tmp_path)
    result = run(directory)
    with (directory / result["files"]["masks"]["path"]).open("ab") as handle:
        handle.write(b"corruption")
    with pytest.raises(Conflict, match="checksum"):
        completion(directory)
    directory2, spec2, _ = task_at(tmp_path, "other")
    with (directory2 / spec2["inputs"]["images"]["path"]).open("ab") as handle:
        handle.write(b"corruption")
    with pytest.raises(Conflict, match="input changed"):
        run(directory2)


def test_cancellation_preserves_attempt_without_completion(tmp_path):
    directory, spec, _ = task_at(tmp_path)
    (directory / "cancel.request").touch()
    with pytest.raises(InterruptedError):
        run(directory)
    assert not (directory / "completion.json").exists()
    assert json.loads((directory / "state.json").read_text())["state"] == "cancelled"


@pytest.mark.parametrize("path", ["../outside", "/absolute.npy", "thing/../../outside", "x\\y", "x\nfile"])
def test_workspace_escape_rejected(tmp_path, path):
    with pytest.raises(ValueError):
        safe_path(tmp_path, path)


def test_symlink_inputs_are_rejected(tmp_path):
    directory, spec, source = task_at(tmp_path)
    input_path = directory / spec["inputs"]["images"]["path"]
    input_path.unlink()
    input_path.symlink_to(source)
    with pytest.raises(ValueError, match="symbolic"):
        task_spec(directory)


def test_pickle_payload_is_not_loaded(tmp_path):
    source = tmp_path / "objects.npy"
    np.save(source, np.array([{"code": "never execute"}], dtype=object))
    directory = tmp_path / "task"
    prepare_task(directory, "segmentation", {"images": source})
    with pytest.raises(ValueError):
        run(directory)


def test_transfer_verified_and_existing_destination_protected(tmp_path):
    source = tmp_path / "source.npy"
    source.write_bytes(b"selected bytes")
    expected = sha256(source)
    destination = tmp_path / "remote space"
    result = put_file(destination, "inputs/movie.npy", expected, io.BytesIO(source.read_bytes()))
    assert not result["reused"]
    assert put_file(destination, "inputs/movie.npy", expected, io.BytesIO(b""))["reused"]
    with pytest.raises(Conflict):
        put_file(destination, "inputs/other.npy", expected, io.BytesIO(b"different"))
    assert not (destination / "inputs/other.npy").exists()
    assert not list(destination.rglob("*.partial"))


def test_cli_uses_declared_arrays_without_display(tmp_path, capsys):
    directory, spec, _ = task_at(tmp_path)
    assert main([str(directory)]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["task_id"] == spec["id"]
    assert record["state"] == "completed"
    assert main(["--array", str(tmp_path / "absent.json"), "--slot", "0"]) == 1


def test_changed_task_cannot_claim_previous_completion(tmp_path):
    directory, spec, _ = task_at(tmp_path)
    run(directory)
    spec["metadata"]["input_revision"] = "newer"
    atomic_json(directory / "task.json", spec)
    with pytest.raises(Conflict, match="another input revision"):
        completion(directory)


@pytest.mark.parametrize("method", ["manual", "import"])
def test_preprocessing_and_import_share_durable_worker(tmp_path, method):
    images = np.arange(3 * 12 * 15, dtype=np.uint16).reshape(3, 12, 15)
    labels = np.zeros_like(images, dtype=np.uint32)
    labels[:, 3:5, 4:8] = 71
    np.save(tmp_path / "images.npy", images)
    np.save(tmp_path / "masks.npy", labels)
    inputs = {"images": tmp_path / "images.npy"}
    if method == "import":
        inputs["masks"] = tmp_path / "masks.npy"
    directory = tmp_path / "task"
    prepare_task(directory, "segmentation", inputs, options={"method": method})
    result = run(directory)
    assert np.array_equal(np.load(directory / result["files"]["processed"]["path"]), images)
    output = np.load(directory / result["files"]["masks"]["path"])
    assert np.array_equal(output, labels if method == "import" else np.zeros_like(labels))


def rewrite_output(directory, done, name, value):
    """Simulate a worker writing a malformed but internally checksummed output."""
    target = directory / done['files'][name]['path']
    if target.suffix == '.npy':
        np.save(target, value, allow_pickle=False)
    else:
        atomic_json(target, value)
    done['files'][name]['sha256'] = sha256(target)
    atomic_json(directory / 'completion.json', done)


@pytest.mark.parametrize('fault', ['float_masks', 'wrong_shape', 'nonfinite_processed', 'wrong_method'])
def test_structurally_invalid_segmentation_cannot_claim_completion(tmp_path, fault):
    directory, _, _ = task_at(tmp_path)
    done = run(directory)
    masks = np.load(directory / done['files']['masks']['path'])
    if fault == 'float_masks':
        rewrite_output(directory, done, 'masks', masks.astype(float) + .5)
    elif fault == 'wrong_shape':
        rewrite_output(directory, done, 'masks', masks[:, :-1])
    elif fault == 'nonfinite_processed':
        bad = masks.astype(float)
        bad[0, 0, 0] = np.nan
        rewrite_output(directory, done, 'processed', bad)
    else:
        result = json.loads((directory / done['files']['result']['path']).read_text())
        result['method'] = 'unrequested-model'
        rewrite_output(directory, done, 'result', result)
    with pytest.raises(ValueError):
        completion(directory)


@pytest.mark.parametrize('fault', ['missing_detection', 'wrong_centroid'])
def test_tracking_completion_checks_detection_geometry(tmp_path, fault):
    masks = np.zeros((3, 10, 12), np.uint32)
    masks[:, 2:5, 3:6] = 1
    np.save(tmp_path / 'masks.npy', masks)
    directory = tmp_path / 'tracking'
    prepare_task(directory, 'tracking', {'masks': tmp_path / 'masks.npy'}, options={'method': 'nearest', 'preserve_masks': True})
    done = run(directory)
    result = json.loads((directory / done['files']['result']['path']).read_text())
    if fault == 'missing_detection':
        result['nodes'].pop()
    else:
        result['nodes'][0]['x'] = 0
    rewrite_output(directory, done, 'result', result)
    with pytest.raises(ValueError):
        completion(directory)


@pytest.mark.parametrize('fault', ['reviewed_death', 'assay_setting', 'input_hash', 'duplicate_target'])
def test_contact_completion_is_bound_to_input_and_cannot_approve(tmp_path, fault):
    from cytotoxicvision.tracking import detections
    masks = np.zeros((3, 2, 10, 12), np.uint32)
    masks[:, 0, 2:5, 3:6] = 1
    masks[:, 1, 2:5, 6:9] = 1
    nodes = [dict(n, track=1, population=p) for i, p in enumerate('AB') for n in detections(masks[:, i])]
    np.save(tmp_path / 'masks.npy', masks)
    atomic_json(tmp_path / 'nodes.json', nodes)
    directory = tmp_path / 'contacts'
    prepare_task(directory, 'interactions', {'masks': tmp_path / 'masks.npy', 'nodes': tmp_path / 'nodes.json'},
                 options={'times': [0, None, 7], 'outcomes': True})
    done = run(directory)
    assert completion(directory)
    result = json.loads((directory / done['files']['result']['path']).read_text())
    if fault == 'reviewed_death':
        result['deaths'].append({'cell_b': 'B:1', 'status': 'observed'})
    elif fault == 'assay_setting':
        result['settings']['follow_up_frames'] = 1
    elif fault == 'input_hash':
        result['input_hashes']['masks'] = '0' * 64
    else:
        result['target_measurements'].append(result['target_measurements'][0])
    rewrite_output(directory, done, 'result', result)
    with pytest.raises((ValueError, Conflict)):
        completion(directory)


def test_batch_inspection_retains_valid_siblings_of_malformed_output(tmp_path):
    from cytotoxicvision.worker import inspect_batch, batch
    bad, _, _ = task_at(tmp_path, 'bad')
    good, _, _ = task_at(tmp_path, 'good')
    done = run(bad)
    run(good)
    rewrite_output(bad, done, 'masks', np.ones((3, 16, 20), float))
    manifest = tmp_path / 'tasks.json'
    atomic_json(manifest, dict(schema_version=1, tasks=[str(bad), str(good)], concurrency=2))
    atomic_json(tmp_path / 'batch-state.json', {'state': 'completed'})
    result = inspect_batch(manifest)
    assert result['state'] == 'failed'
    assert result['tasks'][0]['state'] == 'failed'
    assert result['tasks'][0]['error']
    assert result['tasks'][1]['state'] == 'completed'
    assert batch(manifest)['state'] == 'failed'
