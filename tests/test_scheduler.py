import json
from pathlib import Path
import shlex
import subprocess
import sys
import time

import numpy as np
import pytest

from cytotoxicvision.common import Conflict, atomic_json
from cytotoxicvision import scheduler
from cytotoxicvision.worker import run


def task_at(tmp_path, name="task", **kwargs):
    source = tmp_path / (name + "-source.npy")
    image = np.zeros((2, 12, 16), dtype=np.uint16)
    image[:, 3:7, 4:8] = 200
    np.save(source, image)
    directory = tmp_path / name
    spec = scheduler.prepare_task(directory, "segmentation", {"images": source},
                                  options={"method": "threshold", "params": {"min_size": 1}}, **kwargs)
    return directory, spec


def terminal(directory):
    until = time.monotonic() + 25
    while time.monotonic() < until:
        result = scheduler.status(directory)
        if result["state"] in scheduler.TERMINAL:
            return result
        time.sleep(.1)
    pytest.fail("Local worker did not finish: " + json.dumps(result))


def test_real_local_job_survives_client_reopen_and_collects(tmp_path):
    task, spec = task_at(tmp_path, "task with spaces", metadata={"input_revision": 3})
    job = tmp_path / "job with spaces"
    submitted = scheduler.submit(job, [task], {"kind": "local", "python": sys.executable})
    assert submitted["state"] == "submitted"
    assert terminal(job)["state"] == "completed"
    result = scheduler.collect(job, current_revisions={spec["id"]: 3})
    assert len(result["results"]) == 1
    assert result["results"][0]["task_id"] == spec["id"]
    assert (task / "worker.log").is_file()
    with pytest.raises(FileExistsError):
        scheduler.submit(job, [task], {"kind": "local"})


def test_submitted_worker_is_not_ambiguous_before_batch_state_is_written(tmp_path, monkeypatch):
    import os
    from cytotoxicvision import worker
    task, spec = task_at(tmp_path)
    job = tmp_path/'job'
    plan = scheduler.preview([task],{},job_directory=job)
    job.mkdir()
    atomic_json(job/'receipt.json',dict(plan,state='submitted'))
    atomic_json(job/'tasks.json',dict(schema_version=1,tasks=[str(task)],concurrency=1))
    atomic_json(job/'launch.json',dict(state='submitted',pid=os.getpid()))
    assert scheduler.status(job)['state']=='submitted'
    monkeypatch.setattr(worker,'_process_alive',lambda pid:False)
    assert scheduler.status(job)['state']=='failed'


def test_review_gate_releases_only_after_matching_approval(tmp_path):
    first, spec = task_at(tmp_path, "first", review_required=True)
    second, _ = task_at(tmp_path, "second", dependencies=[spec["id"]])
    before = scheduler.preview([first, second], {})
    assert before["task_count"] == 1
    run(first)
    waiting = scheduler.preview([first, second], {})
    assert waiting["task_count"] == 0
    assert waiting["blocked"][0]["state"] == "awaiting_review"
    scheduler.approve_task(first, "Test reviewer")
    ready = scheduler.preview([first, second], {})
    assert ready["tasks"] == [str(second)]


@pytest.mark.parametrize("profile", [
    {"kind": "slurm", "account": "ok\n#SBATCH --exclusive"},
    {"kind": "ssh", "host": "-oProxyCommand=bad", "workdir": "/analysis"},
    {"kind": "ssh", "host": "worker", "workdir": "/data/../outside"},
    {"kind": "local", "python": "python; cat secrets"},
    {"kind": "local", "command": "anything"},
    {"kind": "local", "gpus": -1},
    {"kind": "local", "host": "unexpected-remote", "workdir": "/analysis"},
    {"kind": "local", "max_concurrent": 0},
    {"kind": "slurm", "queue": "pbs"},
    {"kind": "pbs", "partition": "slurm"},
    {"kind": "ssh", "host": "worker", "workdir": "/"},
])
def test_unsafe_or_incoherent_profile_is_rejected(profile):
    with pytest.raises(ValueError):
        scheduler.validate_profile(profile)


@pytest.mark.parametrize("kind", ["pbs", "slurm"])
def test_scheduler_scripts_keep_paths_and_resources_separate(tmp_path, kind):
    task, _ = task_at(tmp_path)
    task2, _ = task_at(tmp_path, "task2")
    profile = {"kind": kind, "host": "trusted-worker", "workdir": "/analysis/with spaces", "python": "/env with spaces/bin/python",
               "cpus": 4, "memory_gb": 8, "gpus": 1, "max_concurrent": 2, "walltime_minutes": 90, "account": "project"}
    plan = scheduler.preview([task, task2], profile, job_directory=tmp_path / "job space")
    assert plan["task_count"] == 2
    assert "'" in plan["script"]
    assert "90:00" not in plan["script"]
    assert plan["argv"][0] == ("qsub" if kind == "pbs" else "sbatch")
    assert plan["argv"][-1].endswith("/job.sh")
    assert "with spaces" in plan["argv"][-1]
    assert "1-2%2" in " ".join(plan["argv"])
    assert "01:30:00" in " ".join(plan["argv"])
    assert "PBS_ARRAY_INDEX" in plan["script"] if kind == "pbs" else "SLURM_ARRAY_TASK_ID" in plan["script"]
    assert sum(f.get("bytes", 0) for f in plan["files"]) > 0


def test_gpu_workstation_concurrency_is_bounded(tmp_path):
    task, _ = task_at(tmp_path)
    assert scheduler.preview([task], {"gpus": 1, "max_concurrent": 8})["concurrency"] == 1


def test_submission_timeout_blocks_duplicate_attempt(tmp_path, monkeypatch):
    task, spec = task_at(tmp_path)
    job = tmp_path / "job"
    original_run = scheduler._run
    def timeout(profile, command, **kwargs):
        if command[0] == "sbatch" or command[0] in ("squeue", "sacct"):
            raise subprocess.TimeoutExpired(command[0], 60)
        return original_run(profile, command, **kwargs)
    monkeypatch.setattr(scheduler, "_run", timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        scheduler.submit(job, [task], {"kind": "slurm"})
    assert json.loads((job / "receipt.json").read_text())["state"] == "unknown"
    with pytest.raises(Conflict, match="active or uncertain"):
        scheduler.submit(tmp_path / "duplicate", [task], {"kind": "slurm"})
    with pytest.raises(Conflict, match="confirmed"):
        scheduler.retry(job)


def test_slurm_accounting_requires_every_array_slot(tmp_path, monkeypatch):
    replies = iter(["", "512_1|COMPLETED|0:0\n"])
    monkeypatch.setattr(scheduler, "_run", lambda *a, **k: subprocess.CompletedProcess([], 0, next(replies), ""))
    receipt = dict(profile=scheduler.validate_profile({"kind": "slurm"}), job_id="512", task_count=2)
    assert scheduler._scheduler_state(receipt)[0] == "unknown"


def test_pbs_array_history_must_be_complete(monkeypatch):
    reply = json.dumps({"Jobs": {"42[1].server": {"job_state": "F", "Exit_status": 0}}})
    monkeypatch.setattr(scheduler, "_run", lambda *a, **k: subprocess.CompletedProcess([], 0, reply, ""))
    receipt = dict(profile=scheduler.validate_profile({"kind": "pbs"}), job_id="42[].server", task_count=2)
    assert scheduler._scheduler_state(receipt)[0] == "unknown"


def test_stale_collection_preserves_original_result(tmp_path):
    task, spec = task_at(tmp_path, metadata={"input_revision": 1})
    job = tmp_path / "job"
    scheduler.submit(job, [task], {})
    assert terminal(job)["state"] == "completed"
    with pytest.raises(Conflict, match="revision changed"):
        scheduler.collect(job, current_revisions={spec["id"]: 2})
    assert (task / "completion.json").exists()
    assert json.loads((job / "receipt.json").read_text())["state"] == "stale"


def test_remote_transfer_needs_explicit_selection(tmp_path, monkeypatch):
    task, _ = task_at(tmp_path)
    def forbidden(*a, **k):
        pytest.fail("Remote command ran before transfer was authorised")
    monkeypatch.setattr(scheduler, "_run", forbidden)
    monkeypatch.setattr(scheduler, "_send", forbidden)
    with pytest.raises(ValueError, match="explicitly enable"):
        scheduler.submit(tmp_path / "job", [task], {"kind": "ssh", "host": "trusted", "workdir": "/analysis"})


def test_saved_profile_rejects_secrets_and_is_reloadable(tmp_path):
    path = scheduler.save_profile(tmp_path, "local-cpu", {"cpus": 2})
    assert scheduler.validate_profile(json.loads(path.read_text()))["cpus"] == 2
    with pytest.raises(ValueError, match="credentials"):
        scheduler.save_profile(tmp_path, "private", {"password": "never store"})


@pytest.mark.skipif(sys.platform=='win32', reason='Controlled SSH transport uses a native POSIX worker filesystem')
def test_ssh_transfer_and_collection_with_controlled_transport(tmp_path, monkeypatch):
    # Execute the remote protocol locally; this does not verify a live SSH server.
    monkeypatch.setattr(scheduler, "_ssh", lambda profile, command: command)
    task, spec = task_at(tmp_path)
    job = tmp_path / "client job"
    profile = {"kind": "ssh", "host": "controlled-fixture", "workdir": str(tmp_path / "remote jobs"),
               "python": sys.executable, "transfer": True}
    scheduler.submit(job, [task], profile)
    until = time.monotonic() + 25
    while time.monotonic() < until:
        status = scheduler.status(job)
        if status["state"] == "ready_to_collect":
            break
        time.sleep(.1)
    assert status["state"] == "ready_to_collect", status
    assert not (task / "completion.json").exists()
    result = scheduler.collect(job)
    assert result["state"] == "completed"
    assert len(result["results"]) == 1
    assert (task / "completion.json").exists()
    assert scheduler.collect(job)["results"] == result["results"]


@pytest.mark.skipif(sys.platform=='win32', reason='Controlled SSH transport uses a native POSIX worker filesystem')
def test_remote_existing_inputs_need_no_image_upload(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler, "_ssh", lambda profile, command: command)
    task, spec = task_at(tmp_path)
    source = task / spec["inputs"]["images"]["path"]
    profile = {"kind": "ssh", "host": "controlled-fixture", "workdir": str(tmp_path / "remote"),
               "python": sys.executable, "data_root": str(tmp_path),
               "remote_inputs": {spec["id"] + "/images": str(source)}}
    result = scheduler.submit(tmp_path / "job", [task], profile)
    assert result["state"] == "submitted"
    until = time.monotonic() + 25
    while time.monotonic() < until:
        status = scheduler.status(tmp_path / "job")
        if status["state"] == "ready_to_collect":
            break
        time.sleep(.1)
    assert status["state"] == "ready_to_collect", status
    assert scheduler.collect(tmp_path / "job")["state"] == "completed"


@pytest.mark.skipif(sys.platform=='win32', reason='Controlled SSH transport uses a native POSIX worker filesystem')
def test_partial_remote_collection_verifies_finished_task_without_waiting_for_sibling(tmp_path, monkeypatch):
    import shutil
    from cytotoxicvision.worker import completion
    first, first_spec = task_at(tmp_path, "first")
    second, second_spec = task_at(tmp_path, "second")
    profile = {"kind":"ssh", "host":"controlled-fixture", "workdir":str(tmp_path / "remote"),
               "python":sys.executable, "transfer":True}
    job = tmp_path / "client"
    plan = scheduler.preview([first,second],profile,job_directory=job)
    remote = Path(plan['destination']) / 'tasks' / first_spec['id']
    shutil.copytree(first,remote)
    run(remote)
    done = completion(remote)
    job.mkdir()
    atomic_json(job/'receipt.json',dict(plan,state='running'))
    replies=dict(state='running',tasks=[done,dict(task_id=second_spec['id'],state='running')])
    monkeypatch.setattr(scheduler,'_run',lambda *a,**k:subprocess.CompletedProcess([],0,json.dumps(replies),''))
    monkeypatch.setattr(scheduler,'_ssh',lambda profile,command:command)
    with pytest.raises(Conflict,match='terminal'):
        scheduler.collect(job)
    result=scheduler.collect(job,partial=True)
    assert result['state']=='running' and len(result['results'])==1
    assert completion(first)['task_id']==first_spec['id']
    assert not (second/'completion.json').exists()


def test_cancelled_task_retry_preserves_completed_sibling(tmp_path):
    first, first_spec = task_at(tmp_path, "first")
    second, second_spec = task_at(tmp_path, "second")
    (first / "cancel.request").touch()
    job = tmp_path / "job"
    scheduler.submit(job, [first, second], {})
    result = terminal(job)
    assert result["state"] == "cancelled", json.dumps(result, indent=2)
    assert (second / "completion.json").exists()
    completed_before = (second / "completion.json").read_bytes()
    retried = scheduler.retry(job)
    assert retried["tasks"] == [str(first)]
    assert terminal(retried["job_directory"])["state"] == "completed"
    assert (second / "completion.json").read_bytes() == completed_before


def test_partial_collection_and_retry_preserve_valid_sibling_and_invalid_evidence(tmp_path):
    first, first_spec = task_at(tmp_path,'bad')
    second, second_spec = task_at(tmp_path,'good')
    job=tmp_path/'job'
    scheduler.submit(job,[first,second],{})
    assert terminal(job)['state']=='completed'
    done=json.loads((first/'completion.json').read_text())
    source=first/done['files']['masks']['path']
    source.write_bytes(b'invalid scientific output')
    before=(second/'completion.json').read_bytes()
    assert terminal(job)['state']=='failed'
    result=scheduler.collect(job,partial=True)
    assert result['state']=='failed'
    assert [r['task_id'] for r in result['results']]==[second_spec['id']]
    assert len(result['collection_errors'])==1
    with pytest.raises(Conflict,match='checksum'):
        scheduler.collect(job)
    retried=scheduler.retry(job)
    assert retried['tasks']==[str(first)]
    assert terminal(retried['job_directory'])['state']=='completed'
    assert source.read_bytes()==b'invalid scientific output'
    assert list((first/'rejected-completions').glob('*.reason.json'))
    assert (second/'completion.json').read_bytes()==before


def test_slurm_timed_out_submission_reconciles_by_unique_name(monkeypatch):
    replies = iter(["512\n", "512_1|RUNNING\n"])
    monkeypatch.setattr(scheduler, "_run", lambda *a, **k: subprocess.CompletedProcess([], 0, next(replies), ""))
    receipt = dict(profile=scheduler.validate_profile({"kind": "slurm"}), token="cvtest", task_count=1)
    assert scheduler._scheduler_state(receipt)[0] == "running"
    assert receipt["job_id"] == "512"


def test_apptainer_keeps_control_commands_on_login_host(tmp_path):
    profile = scheduler.validate_profile({"kind": "slurm", "runtime": "apptainer", "image": "/images/cv3.sif", "gpus": 1, 'model_cache':'/analysis/model cache'})
    compute = scheduler._command(profile, "--preflight", "/analysis/task", bind="/analysis")
    assert compute[:4] == ["apptainer", "exec", "--cleanenv", "--nv"]
    assert "--bind" in compute
    control = scheduler._command(profile, "--inspect", "/analysis/tasks.json", bind="/analysis")
    assert control[0] == sys.executable
    assert "apptainer" not in control
    assert '/analysis/model cache:/models' in compute
    assert 'CELLPOSE_LOCAL_MODELS_PATH=/models/cellpose' in compute
    assert 'KERAS_HOME=/models/keras' in compute
    assert '--nv' not in scheduler._command(profile,'--capabilities')
    assert '--nv' not in scheduler._command(profile,'--preflight','/analysis/task','--defer-device-check')
    with pytest.raises(ValueError,match='bind separators'):
        scheduler._command(profile,'--array','/analysis/tasks.json',bind='/analysis,/etc:/data')


@pytest.mark.skipif(sys.platform=='win32', reason='Local Apptainer task mounts require a native POSIX submission host')
def test_apptainer_local_array_and_preflight_bind_external_tasks(tmp_path,monkeypatch):
    from cytotoxicvision import __version__
    task,_=task_at(tmp_path,'candidate outside receipt')
    job=tmp_path/'separate receipt'
    profile={'kind':'slurm','runtime':'apptainer','image':'/images/cv3.sif','model_cache':str(tmp_path/'model cache')}
    plan=scheduler.preview([task],profile,job_directory=job)
    assert '--bind '+shlex.quote(str(task)) in plan['script']
    assert '--bind '+shlex.quote(str(job)) in plan['script']
    calls=[]
    def fake(profile,command,**kwargs):
        calls.append(command)
        answer='123' if command[0]=='sbatch' else json.dumps({'schema_version':1,'application_version':__version__})
        return subprocess.CompletedProcess(command,0,answer,'')
    monkeypatch.setattr(scheduler,'_run',fake)
    scheduler.submit(job,[task],profile)
    preflight=next(c for c in calls if '--preflight' in c)
    assert str(task) in [preflight[i+1] for i,v in enumerate(preflight) if v=='--bind']


@pytest.mark.parametrize('cache',[None,'/analysis/../escape','/models,/private', '/models:/outside'])
def test_apptainer_cache_is_explicit_and_cannot_inject_binds(cache):
    with pytest.raises(ValueError):
        scheduler.validate_profile({'kind':'slurm','runtime':'apptainer','image':'/images/cv3.sif','model_cache':cache})


def test_capability_check_uses_selected_python_and_rejects_old_protocol(tmp_path,monkeypatch):
    result=scheduler.check_profile({'python':sys.executable},[{'stage':'tracking','options':{'method':'nearest'}}],workdir=tmp_path)
    assert result['checks'][0]['method']=='nearest' and not result['checks'][0]['inference_checked']
    assert result['free_bytes']>0
    monkeypatch.setattr(scheduler,'_run',lambda *a,**k:subprocess.CompletedProcess([],0,json.dumps({'schema_version':1,'application_version':'2.1.1'}),''))
    with pytest.raises(ValueError,match='incompatible'):
        scheduler.check_profile({},[{'stage':'interactions'}],workdir=tmp_path)


def test_apptainer_capability_prepares_cache_on_host_before_container(monkeypatch,tmp_path):
    from cytotoxicvision import __version__
    calls=[]
    def reply(profile,command,**kwargs):
        calls.append((command,kwargs))
        value={'schema_version':1,'application_version':__version__,'checks':[]} if '--capabilities' in command else {'free_bytes':1000000000}
        return subprocess.CompletedProcess(command,0,json.dumps(value),'')
    monkeypatch.setattr(scheduler,'_run',reply)
    report=scheduler.check_profile({'kind':'slurm','runtime':'apptainer','image':'/images/cv3.sif','model_cache':'/analysis/cache'},
        [{'stage':'segmentation','options':{'method':'cellpose','params':{'device':'cuda'}}}],workdir=tmp_path)
    assert '--prepare-cache' in calls[0][0] and calls[0][0][0]==sys.executable
    assert '--check-directory' in calls[1][0] and calls[1][0][0]==sys.executable
    assert calls[2][0][0]=='apptainer'
    assert json.loads(calls[2][1]['input'])['defer_device_check'] is True
    assert report['model_cache']=='/analysis/cache'


def test_cyclic_dependencies_fail_before_submission(tmp_path):
    first, first_spec = task_at(tmp_path, "first")
    second, second_spec = task_at(tmp_path, "second", dependencies=[first_spec["id"]])
    first_spec["dependencies"] = [second_spec["id"]]
    atomic_json(first / "task.json", first_spec)
    with pytest.raises(ValueError, match="cycle"):
        scheduler.preview([first, second], {})


def test_local_preflight_uses_selected_interpreter(tmp_path):
    if sys.platform=='win32':
        pytest.skip('POSIX executable wrapper; Windows uses the native local interpreter test')
    task, _ = task_at(tmp_path)
    wrapper = tmp_path / "selected python"
    marker = tmp_path / "interpreter-calls.txt"
    wrapper.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + shlex.quote(str(marker)) +
                       "\nexec " + shlex.quote(sys.executable) + " \"$@\"\n")
    wrapper.chmod(0o755)
    job = tmp_path / "job"
    scheduler.submit(job, [task], {"python": str(wrapper)})
    assert terminal(job)["state"] == "completed"
    calls = marker.read_text()
    assert "--preflight" in calls
    assert "--launch-batch" in calls


def test_native_absolute_python_and_posix_wire_paths(tmp_path):
    assert scheduler.validate_profile({'kind':'local','python':sys.executable})['python']==sys.executable
    with pytest.raises(ValueError,match='Python'):
        scheduler.validate_profile({'kind':'ssh','host':'trusted','workdir':'/analysis','python':r'C:\Python311\python.exe'})
    task,spec=task_at(tmp_path)
    assert spec['inputs']['images']['path']=='inputs/images.npy'
    done=run(task)
    assert '\\' not in done['attempt']
    assert all('\\' not in f['path'] for f in done['files'].values())
