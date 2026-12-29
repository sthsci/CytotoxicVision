"""Saved local, SSH, PBS and Slurm jobs sharing the same immutable worker tasks."""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import sys
import uuid

from .common import Conflict, atomic_json, digest, lock, now, read_json, sha256
from .worker import SCHEMA, STAGES, completion, inspect_batch, safe_path, task_spec

ACTIVE = {"submitting", "submitted", "running", "unknown", "cancelling", "ready_to_collect"}
TERMINAL = {"completed", "failed", "cancelled", "stale"}


def _name(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", value):
        raise ValueError(f"Invalid {label}; use letters, numbers, dots, underscores or hyphens")
    return value


def _remote_path(value, label):
    if not isinstance(value, str) or not value.startswith("/") or "\\" in value or any(c in value for c in "\n\r\0$`;&|<>"):
        raise ValueError(f"{label} must be an absolute path without shell syntax")
    if ".." in PurePosixPath(value).parts or value == "/":
        raise ValueError(f"Choose a dedicated {label}")
    return str(PurePosixPath(value))


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise ValueError("Execution profile must be an object")
    allowed = {"name", "kind", "host", "workdir", "python", "runtime", "image", "cpus", "memory_gb", "gpus",
               "max_concurrent", "walltime_minutes", "account", "queue", "partition", "scratch", "transfer",
               "scheduler_dependencies", "remote_inputs", "data_root", "worker_python", "model_cache"}
    if set(profile) - allowed:
        raise ValueError("Unknown execution setting; arbitrary commands and credentials are not accepted")
    result = dict(kind="local", runtime="python", cpus=1, memory_gb=4, gpus=0, max_concurrent=1,
                  walltime_minutes=30, transfer=False) | profile
    if result["kind"] not in ("local", "ssh", "pbs", "slurm") or result["runtime"] not in ("python", "apptainer"):
        raise ValueError("Choose local, SSH, PBS or Slurm and Python or Apptainer")
    for key, maximum in (("cpus", 1024), ("memory_gb", 65536), ("max_concurrent", 128), ("walltime_minutes", 44640)):
        if type(result[key]) is not int or not 1 <= result[key] <= maximum:
            raise ValueError(f"{key} must be an integer between 1 and {maximum}")
    if type(result["gpus"]) is not int or not 0 <= result["gpus"] <= 64:
        raise ValueError("gpus must be an integer between 0 and 64")
    if type(result["transfer"]) is not bool:
        raise ValueError("transfer must explicitly be true or false")
    if result.get("host"):
        _name(result["host"], "trusted SSH host alias")
        if result["kind"] == "local":
            raise ValueError("A local profile cannot specify a remote host; choose SSH, PBS or Slurm explicitly")
    if result["kind"] == "ssh" and not result.get("host"):
        raise ValueError("SSH execution requires a trusted host alias")
    if result.get("host"):
        result["workdir"] = _remote_path(result.get("workdir"), "remote working directory")
    elif result.get("workdir"):
        result["workdir"] = _remote_path(result["workdir"], "working directory")
    for key in ("account", "queue", "partition", "name"):
        if result.get(key):
            _name(result[key], key)
    if result["kind"] == "slurm" and result.get("queue"):
        raise ValueError("Choose a Slurm partition instead of a PBS queue")
    if result["kind"] == "pbs" and result.get("partition"):
        raise ValueError("Choose a PBS queue instead of a Slurm partition")
    for key in ("scratch", "data_root"):
        if result.get(key):
            result[key] = _remote_path(result[key], key)
    python = result.get("python", "python3" if result.get("host") else sys.executable)
    if not isinstance(python, str) or not python or any(c in python for c in "\n\r\0$`;&|<>"):
        raise ValueError("Choose a Python executable, not a command string")
    absolute_python = PurePosixPath(python).is_absolute() if result.get('host') else Path(python).is_absolute()
    if not absolute_python and not re.fullmatch(r"[A-Za-z0-9_.-]+", python):
        raise ValueError("Use an absolute Python path or an executable name")
    result["python"] = python
    if result["runtime"] == "apptainer":
        if result["kind"] not in ("pbs", "slurm"):
            raise ValueError("Apptainer execution requires a PBS or Slurm profile")
        result["image"] = _remote_path(result.get("image"), "Apptainer image path")
        if not result["image"].endswith(".sif"):
            raise ValueError("Select a locally available, versioned .sif image")
        result['model_cache'] = _remote_path(result.get('model_cache'), 'writable model cache')
        if any(c in result['model_cache'] for c in ',:'):
            raise ValueError('Apptainer model cache paths cannot contain comma or colon bind separators')
        worker_python = result.get("worker_python", "python3")
        if not isinstance(worker_python, str) or not re.fullmatch(r"(?:/[A-Za-z0-9_. /-]+|[A-Za-z0-9_.-]+)", worker_python):
            raise ValueError("Choose the Python executable inside the worker image")
        result["worker_python"] = worker_python
    for identity in result.get("scheduler_dependencies", []):
        parse_job_id(identity, result["kind"])
    if result.get("remote_inputs"):
        if not result.get("host") or not result.get("data_root") or not isinstance(result["remote_inputs"], dict):
            raise ValueError("Existing remote data requires a host, data_root and an input mapping")
        for key, source in result["remote_inputs"].items():
            if not re.fullmatch(r"[a-f0-9]{32}/[a-z][a-z0-9_]*", key):
                raise ValueError("Remote input keys must be task-ID/input-name")
            path = _remote_path(source, "remote input")
            if not PurePosixPath(path).is_relative_to(result["data_root"]):
                raise ValueError("Existing remote data must be inside data_root")
    return result


def save_profile(workspace, name, profile):
    name = _name(name, "profile name")
    root = safe_path(workspace, "execution-profiles")
    root.mkdir(parents=True, exist_ok=True)
    target = safe_path(root, name + ".json")
    atomic_json(target, validate_profile(profile))
    return target


def prepare_task(directory, stage, inputs, *, options=None, metadata=None, dependencies=None, review_required=False):
    """Freeze selected inputs in a new task directory without changing the sources."""
    root = Path(directory).absolute()
    safe_path(root.parent, root.name)
    if stage not in STAGES or not isinstance(inputs, dict) or not inputs:
        raise ValueError("Choose a supported stage and named input files")
    if root.exists():
        raise FileExistsError("Task directory already exists; use a new revision")
    root.mkdir(parents=True)
    spec = dict(schema_version=SCHEMA, id=uuid.uuid4().hex, stage=stage, created_utc=now(), inputs={},
                options=deepcopy(options or {}), metadata=deepcopy(metadata or {}), dependencies=list(dependencies or []),
                review_required=bool(review_required))
    try:
        for name, source in inputs.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]*", str(name)):
                raise ValueError("Input names use lowercase letters, digits and underscores")
            source = Path(source).absolute()
            if source.suffix not in (".npy", ".json") or not source.is_file() or source.is_symlink():
                raise ValueError("Select a regular .npy or .json input file")
            target = safe_path(root, "inputs/" + name + source.suffix)
            target.parent.mkdir(exist_ok=True)
            before = sha256(source)
            shutil.copyfile(source, target)
            if sha256(target) != before or sha256(source) != before:
                raise Conflict("An input changed while preparing the task")
            spec["inputs"][name] = dict(path=target.relative_to(root).as_posix(), sha256=before, size=target.stat().st_size)
        atomic_json(root / "task.json", spec)
        task_spec(root)
        atomic_json(root / "state.json", dict(state="planned", task_id=spec["id"], created_utc=now()))
    except BaseException:
        shutil.rmtree(root)
        raise
    return spec


def approve_task(directory, reviewer):
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 200:
        raise ValueError("Provide the reviewer's name")
    result = completion(directory)
    if not result:
        raise ValueError("Complete and review the task before approving it")
    record = dict(task_id=result["task_id"], spec_hash=result["spec_hash"], files=result["files"],
                  reviewer=reviewer.strip(), approved_utc=now())
    atomic_json(safe_path(directory, "approval.json"), record)
    return record


def _ready(tasks):
    specs = {task_spec(p, verify=False)["id"]: (p, task_spec(p)) for p in tasks}
    if len(specs) != len(tasks):
        raise ValueError("Two task directories share the same task ID")
    visited, visiting = set(), set()

    def visit(identity):
        if identity in visiting:
            raise ValueError("Workflow dependencies contain a cycle")
        if identity in visited or identity not in specs:
            return
        visiting.add(identity)
        for dependency in specs[identity][1].get("dependencies", []):
            visit(dependency)
        visiting.remove(identity)
        visited.add(identity)

    for identity in specs:
        visit(identity)
    ready, blocked = [], []
    for path, spec in specs.values():
        if completion(path):
            continue
        reason = None
        for dependency in spec.get("dependencies", []):
            if dependency not in specs:
                reason = "Dependency is not present in this workflow"
                break
            parent, parent_spec = specs[dependency]
            result = completion(parent)
            if not result:
                reason = "Waiting for a completed dependency"
                break
            if parent_spec.get("review_required"):
                approval = safe_path(parent, "approval.json")
                if not approval.exists() or read_json(approval).get("spec_hash") != result["spec_hash"] or read_json(approval).get("files") != result["files"]:
                    reason = "Awaiting review of completed inputs"
                    break
        if reason:
            blocked.append(dict(task_id=spec["id"], state="awaiting_review" if "review" in reason else "planned", reason=reason))
        else:
            ready.append(path)
    return ready, blocked


def _command(profile, *arguments, bind=None):
    control = arguments and arguments[0] in ("--put", "--get", "--copy", "--inspect", "--cancel", "--launch-batch", "--prepare-cache", "--check-directory")
    container = profile["runtime"] == "apptainer" and not control
    executable = profile.get("worker_python", "python3") if container else profile["python"]
    command = [executable, "-m", "cytotoxicvision.worker", *map(str, arguments)]
    if container:
        prefix = ["apptainer", "exec", "--cleanenv"]
        if profile["gpus"] and '--defer-device-check' not in arguments and arguments[0] != '--capabilities':
            prefix.append("--nv")
        prefix += ['--bind', profile['model_cache'] + ':/models',
                   '--env', 'CELLPOSE_LOCAL_MODELS_PATH=/models/cellpose', '--env', 'KERAS_HOME=/models/keras']
        roots = list(bind) if isinstance(bind, (list, tuple)) else [bind] if bind else []
        if profile.get('scratch'):
            roots.append(profile['scratch'])
        for path in dict.fromkeys(map(str, roots)):
            if any(c in path for c in ',:\n\r\0'):
                raise ValueError('Apptainer task directories cannot contain bind separators')
            prefix += ["--bind", path]
        command = prefix + [profile["image"]] + command
    return command


def _ssh(profile, command):
    argv = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10"]
    if os.environ.get("CV_SSH_CONFIG"):
        argv += ["-F", os.environ["CV_SSH_CONFIG"]]
    if os.environ.get("CV_SSH_KNOWN_HOSTS"):
        argv += ["-o", "UserKnownHostsFile=" + os.environ["CV_SSH_KNOWN_HOSTS"]]
    return argv + ["--", profile["host"], shlex.join(list(map(str, command)))]


def _run(profile, command, **kwargs):
    return subprocess.run(_ssh(profile, command) if profile.get("host") else command,
                          capture_output=True, text=True, timeout=60, **kwargs)


def _success(result):
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"Worker command returned {result.returncode}")
    return result.stdout


def _worker_response(result):
    from . import __version__
    report = json.loads(_success(result))
    if not isinstance(report, dict) or report.get('schema_version') != SCHEMA or report.get('application_version') != __version__:
        raise ValueError('The selected worker has an incompatible CytotoxicVision version or task schema; install the same release')
    return report


def check_profile(profile, requirements, *, workdir=None):
    """Probe the selected runtime without sending image data or submitting allocations."""
    profile = validate_profile(profile)
    directory = profile.get('workdir') if profile.get('host') else str(Path(workdir or Path.cwd()).absolute())
    filesystem = None
    if profile['runtime'] == 'apptainer':
        _success(_run(profile, _command(profile, '--prepare-cache', profile['model_cache'])))
        filesystem = json.loads(_success(_run(profile, _command(profile, '--check-directory', directory))))
    request = dict(schema_version=SCHEMA, requirements=requirements,
                   workdir=None if filesystem else directory,
                   defer_device_check=profile['kind'] in ('pbs', 'slurm'))
    result = _worker_response(_run(profile, _command(profile, '--capabilities'), input=json.dumps(request, allow_nan=False)))
    if filesystem:
        result['free_bytes'] = filesystem['free_bytes']
        result['model_cache'] = profile['model_cache']
    return result


def parse_job_id(value, kind):
    value = str(value).strip()
    if kind == "slurm" and re.fullmatch(r"[1-9]\d*(?:;[A-Za-z0-9_.-]+)?", value):
        return value.split(";")[0]
    if kind == "pbs" and re.fullmatch(r"[1-9]\d*(?:\[\])?(?:\.[A-Za-z0-9_.-]+)?", value):
        return value
    raise ValueError("Scheduler reply has no unambiguous job ID")


def _submission(profile, count, script, token):
    hours, minutes = divmod(profile["walltime_minutes"], 60)
    walltime = f"{hours:02}:{minutes:02}:00"
    concurrency = min(count, profile["max_concurrent"])
    if profile["kind"] == "slurm":
        argv = ["sbatch", "--parsable", "--job-name=" + token, "--nodes=1", "--ntasks=1",
                f"--cpus-per-task={profile['cpus']}", f"--mem={profile['memory_gb']}G", "--time=" + walltime,
                f"--array=1-{count}%{concurrency}", "--no-requeue", "--output=" + str(PurePosixPath(script).parent / "%A_%a.log")]
        for key in ("account", "partition"):
            if profile.get(key):
                argv.append(f"--{key}={profile[key]}")
        if profile["gpus"]:
            argv.append(f"--gpus={profile['gpus']}")
        if profile.get("scheduler_dependencies"):
            argv.append("--dependency=afterok:" + ":".join(profile["scheduler_dependencies"]))
    elif profile["kind"] == "pbs":
        resources = f"select=1:ncpus={profile['cpus']}:mem={profile['memory_gb']}gb"
        if profile["gpus"]:
            resources += f":ngpus={profile['gpus']}"
        argv = ["qsub", "-N", token, "-l", resources, "-l", "walltime=" + walltime, "-j", "oe",
                "-o", str(PurePosixPath(script).parent)]
        if count > 1:
            argv += ["-J", f"1-{count}%{concurrency}"]
        for key, flag in (("account", "-A"), ("queue", "-q")):
            if profile.get(key):
                argv += [flag, profile[key]]
        if profile.get("scheduler_dependencies"):
            argv += ["-W", "depend=afterok:" + ":".join(profile["scheduler_dependencies"])]
    else:
        return _command(profile, "--launch-batch", str(PurePosixPath(script).parent / "tasks.json"), bind=PurePosixPath(script).parent)
    return argv + [str(script)]


def preview(task_directories, profile, *, job_directory=None):
    """Build a reviewable script and transfer manifest without contacting a destination."""
    profile = validate_profile(profile)
    tasks = [Path(p).absolute() for p in task_directories]
    if len(tasks) != len(set(tasks)) or not tasks:
        raise ValueError("Choose distinct task directories")
    ready, blocked = _ready(tasks)
    job = Path(job_directory).absolute() if job_directory else Path.cwd() / ("job-" + uuid.uuid4().hex)
    safe_path(job.parent, job.name)
    token = "cv" + digest(str(job))[:12]
    destination = str(PurePosixPath(profile["workdir"]) / token) if profile.get("host") else str(job)
    manifest = str(PurePosixPath(destination) / "tasks.json")
    bind_roots = [destination] if profile.get('host') else [destination, *map(str, ready)]
    script = "#!/bin/sh\nset -eu\n" + "\n".join(f"export {key}={profile['cpus']}" for key in (
        "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")) + "\n"
    if profile.get("scratch"):
        script += "export TMPDIR=" + shlex.quote(profile["scratch"]) + "\n"
    script += "cd -- " + shlex.quote(destination) + "\n"
    if profile["kind"] in ("pbs", "slurm"):
        slot = '${SLURM_ARRAY_TASK_ID:?}' if profile["kind"] == "slurm" else '${PBS_ARRAY_INDEX:-1}'
        script += "exec " + shlex.join(_command(profile, "--array", manifest, bind=bind_roots)) + ' --slot "' + slot + '"\n'
    else:
        script += "exec " + shlex.join(_command(profile, "--batch", manifest, bind=bind_roots)) + "\n"
    files = []
    accelerator = bool(profile["gpus"])
    for path in ready:
        spec = task_spec(path)
        if spec["stage"] == "segmentation":
            options = spec.get("options", {})
            accelerator |= options.get("method") == "stardist" or (options.get("method") == "cellpose" and options.get("params", {}).get("device", "auto") != "cpu")
        files.append(dict(source=str(path / "task.json"), destination=f"tasks/{spec['id']}/task.json", sha256=sha256(path / "task.json")))
        for key, value in spec["inputs"].items():
            remote_source = profile.get("remote_inputs", {}).get(spec["id"] + "/" + key)
            files.append(dict(source=str(path / value["path"]), destination=f"tasks/{spec['id']}/{value['path']}",
                              sha256=value["sha256"], bytes=value["size"], remote_source=remote_source))
    return dict(profile=profile, tasks=[str(p) for p in ready], workflow_tasks=[str(p) for p in tasks], blocked=blocked, task_count=len(ready), token=token,
                job_directory=str(job), destination=destination, script=script, files=files,
                argv=_submission(profile, len(ready), str(PurePosixPath(destination) / "job.sh"), token) if ready else [],
                concurrency=1 if accelerator and profile["kind"] in ("local", "ssh") else profile["max_concurrent"])


def _send(profile, root, relative, source):
    source = Path(source)
    command = _command(profile, "--put", root, relative, sha256(source), bind=root)
    with source.open("rb") as handle:
        result = subprocess.run(_ssh(profile, command), stdin=handle, capture_output=True, timeout=300)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace").strip() or "File transfer failed")
    return json.loads(result.stdout)


def submit(job_directory, task_directories, profile):
    """Submit only ready tasks; persist a receipt before any potentially ambiguous command."""
    plan = preview(task_directories, profile, job_directory=job_directory)
    root, profile = Path(plan["job_directory"]), plan["profile"]
    if root.exists():
        raise FileExistsError("Job directory exists; inspect its receipt before retrying")
    if not plan["tasks"]:
        return dict(state="awaiting_review" if any(b["state"] == "awaiting_review" for b in plan["blocked"]) else "planned", **plan)
    root.mkdir(parents=True)
    receipt = dict(schema_version=SCHEMA, state="planned", created_utc=now(), **plan)
    atomic_json(root / "receipt.json", receipt)
    try:
        with ExitStack() as stack:
            for directory in sorted(plan["tasks"]):
                stack.enter_context(lock(safe_path(directory, ".submission.lock")))
                claim = safe_path(directory, "submission.json")
                if claim.exists() and read_json(claim).get("state") in ACTIVE:
                    raise Conflict("A selected task already has an active or uncertain submission")
            (root / "job.sh").write_text(plan["script"], encoding="utf-8")
            remote = bool(profile.get("host"))
            if profile['runtime'] == 'apptainer':
                _success(_run(profile, _command(profile, '--prepare-cache', profile['model_cache'])))
            extra = ['--defer-device-check'] if profile['kind'] in ('pbs','slurm') else []
            receipt['preflight'] = []
            task_paths = [f"tasks/{task_spec(p, verify=False)['id']}" for p in plan["tasks"]] if remote else plan["tasks"]
            atomic_json(root / "tasks.json", dict(schema_version=SCHEMA, tasks=task_paths, concurrency=plan["concurrency"]))
            if remote:
                to_transfer = [f for f in plan["files"] if not f.get("remote_source") and f.get("bytes", 0)]
                if to_transfer and not profile["transfer"]:
                    raise ValueError("Preview and explicitly enable the selected input transfer before remote execution")
                for file in plan["files"]:
                    if file.get("remote_source"):
                        command = _command(profile, "--copy", plan["destination"], file["destination"], profile["data_root"], file["remote_source"], file["sha256"], bind=plan["destination"])
                        _success(_run(profile, command))
                    else:
                        _send(profile, plan["destination"], file["destination"], file["source"])
                _send(profile, plan["destination"], "tasks.json", root / "tasks.json")
                _send(profile, plan["destination"], "job.sh", root / "job.sh")
                for task in task_paths:
                    receipt['preflight'].append(_worker_response(_run(profile, _command(profile, "--preflight", str(PurePosixPath(plan["destination"]) / task), *extra, bind=plan["destination"]))))
            else:
                for task in plan["tasks"]:
                    receipt['preflight'].append(_worker_response(_run(profile, _command(profile, "--preflight", task, *extra, bind=[root,task]))))
                needed = sum(item.get("bytes", 0) for item in plan["files"])
                if shutil.disk_usage(root).free < max(1024 * 1024, needed):
                    raise OSError("Insufficient output storage for this job")
            receipt.update(state="submitting", submitted_utc=now())
            atomic_json(root / "receipt.json", receipt)
            for directory in plan["tasks"]:
                atomic_json(safe_path(directory, "submission.json"), dict(job_directory=str(root), state="submitting", token=plan["token"]))
            try:
                reply = _success(_run(profile, plan["argv"]))
                if profile["kind"] in ("pbs", "slurm"):
                    receipt.update(job_id=parse_job_id(reply, profile["kind"]), state="submitted")
                else:
                    launch = json.loads(reply)
                    if launch.get("state") not in ("submitted", "running", "completed"):
                        raise RuntimeError("Worker launch is uncertain; reconcile its status before retrying")
                    receipt.update(state="submitted", launch=launch)
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                receipt.update(state="unknown", error=str(exc))
                raise
            finally:
                atomic_json(root / "receipt.json", receipt)
                for directory in plan["tasks"]:
                    atomic_json(safe_path(directory, "submission.json"), dict(job_directory=str(root), state=receipt["state"], token=plan["token"]))
    except BaseException as exc:
        if receipt["state"] == "planned":
            receipt.update(state="failed", error=f"{type(exc).__name__}: {exc}")
            atomic_json(root / "receipt.json", receipt)
        raise
    return receipt


def _scheduler_state(receipt):
    profile, identity = receipt["profile"], receipt.get("job_id")
    kind = profile["kind"]
    if not identity:
        query = ["squeue", "--noheader", "--name", receipt["token"], "--format=%A"] if kind == "slurm" else ["qselect", "-N", receipt["token"]]
        reply = _success(_run(profile, query))
        identities = {parse_job_id(row, kind) for row in reply.splitlines() if row.strip()}
        if len(identities) != 1:
            return "unknown", "Submission outcome is unresolved; queue absence does not prove rejection"
        identity = receipt["job_id"] = identities.pop()
    parse_job_id(identity, kind)
    if kind == "slurm":
        queue = _success(_run(profile, ["squeue", "--noheader", "--array", "--jobs", identity, "--format=%i|%T"]))
        terminal = {"COMPLETED", "FAILED", "CANCELLED", "TIMEOUT", "OUT_OF_MEMORY", "NODE_FAIL", "PREEMPTED", "BOOT_FAIL", "DEADLINE", "REVOKED"}
        for line in queue.splitlines():
            if "|" not in line:
                raise ValueError("Malformed Slurm queue response")
            job, state = line.strip().split("|", 1)
            if re.fullmatch(re.escape(identity) + r"(?:_\d+)?", job) and state not in terminal:
                return "running", queue.strip()
        history = _success(_run(profile, ["sacct", "--array", "--allocations", "--noheader", "--parsable2", "--jobs", identity, "--format=JobID%80,State%40,ExitCode"]))
        rows = {}
        for line in history.splitlines():
            fields = line.strip().split("|")
            if len(fields) != 3:
                raise ValueError("Malformed Slurm accounting response")
            job, state, exit_code = fields
            if re.fullmatch(re.escape(identity) + r"_\d+", job):
                rows[job] = (state.split()[0].rstrip("+"), exit_code)
        expected = {f"{identity}_{i}" for i in range(1, receipt["task_count"] + 1)}
        if not expected.issubset(rows) or any(s not in terminal for s, _ in rows.values()):
            return "unknown", "Slurm accounting is incomplete; retry is blocked"
        state = "completed" if all(s == "COMPLETED" and code == "0:0" for s, code in rows.values()) else "failed"
        if any(s == "CANCELLED" for s, _ in rows.values()) and all(s in ("COMPLETED", "CANCELLED") for s, _ in rows.values()):
            state = "cancelled"
        return state, history.strip()
    query = _success(_run(profile, ["qstat", "-x", "-t", "-f", "-F", "json", identity]))
    jobs = json.loads(query).get("Jobs", {})
    base = identity.split(".")[0].split("[")[0]
    jobs = {k: v for k, v in jobs.items() if k.split(".")[0].split("[")[0] == base}
    if not jobs:
        return "unknown", "PBS history is absent; retry is blocked"
    if any(j.get("job_state") not in ("F", "C", "X") for j in jobs.values()):
        return "running", jobs
    if receipt["task_count"] > 1:
        indices = {int(match.group(1)) for job in jobs if (match := re.search(r"\[(\d+)\]", job))}
        if not set(range(1, receipt["task_count"] + 1)).issubset(indices):
            return "unknown", "PBS array history is incomplete; retry is blocked"
    state = "completed" if all(j.get("Exit_status") == 0 for j in jobs.values()) else "failed"
    if any(j.get("job_state") == "X" for j in jobs.values()):
        state = "cancelled"
    return state, jobs


def status(job_directory):
    root = Path(job_directory).absolute()
    receipt = read_json(safe_path(root, "receipt.json", must_exist=True))
    profile = validate_profile(receipt["profile"])
    with lock(safe_path(root, ".status.lock")):
        try:
            if profile.get("host"):
                details = json.loads(_success(_run(profile, _command(profile, "--inspect", str(PurePosixPath(receipt["destination"]) / "tasks.json"), bind=receipt["destination"]))))
            else:
                details = inspect_batch(root / "tasks.json")
            receipt["task_status"] = details["tasks"]
            if all(row["state"] == "completed" for row in details["tasks"]):
                receipt["state"] = "ready_to_collect" if profile.get("host") else "completed"
            elif profile["kind"] in ("pbs", "slurm") and receipt["state"] in ACTIVE:
                state, evidence = _scheduler_state(receipt)
                receipt.update(state="failed" if state == "completed" else state, scheduler_evidence=evidence)
            elif details["state"] in ("submitted", "running", "failed", "cancelled"):
                receipt["state"] = details["state"]
            elif receipt["state"] in ACTIVE:
                receipt["state"] = "unknown"
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            receipt.update(state="unknown", error=str(exc))
        receipt["checked_utc"] = now()
        atomic_json(root / "receipt.json", receipt)
        for task in receipt["tasks"]:
            claim = safe_path(task, "submission.json")
            if claim.exists() and read_json(claim).get("job_directory") == str(root):
                task_id = task_spec(task, verify=False)["id"]
                item = next((r for r in receipt.get("task_status", []) if r.get("task_id") == task_id), {})
                local_done = None
                if profile.get('host') and item.get('state') == 'completed':
                    try:
                        local_done = completion(task)
                    except (OSError, ValueError):
                        pass
                claim_state = "ready_to_collect" if profile.get("host") and item.get("state") == "completed" and not local_done else receipt["state"]
                atomic_json(claim, dict(job_directory=str(root), state=claim_state, token=receipt["token"]))
        return receipt


def cancel(job_directory):
    receipt = status(job_directory)
    if receipt["state"] in TERMINAL or receipt["state"] == "ready_to_collect":
        return receipt
    profile = receipt["profile"]
    if profile["kind"] in ("pbs", "slurm"):
        if not receipt.get("job_id"):
            raise Conflict("Reconcile the scheduler job ID before cancellation")
        _success(_run(profile, ["scancel" if profile["kind"] == "slurm" else "qdel", parse_job_id(receipt["job_id"], profile["kind"])]))
    else:
        manifest = str(PurePosixPath(receipt["destination"]) / "tasks.json")
        _success(_run(profile, _command(profile, "--cancel", manifest, bind=receipt["destination"])))
    receipt.update(state="cancelling", cancelled_utc=now())
    atomic_json(Path(job_directory) / "receipt.json", receipt)
    return receipt


def _collect_task(receipt, task):
    spec, profile = task_spec(task), receipt['profile']
    if profile.get("host"):
        row = next((r for r in receipt["task_status"] if r["task_id"] == spec["id"]), {})
        if row.get("state") != "completed":
            return None
        local = Path(task)
        remote_root = str(PurePosixPath(receipt["destination"]) / "tasks" / spec["id"])
        for item in row["files"].values():
            target = safe_path(local, item["path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and sha256(target) == item["sha256"]:
                continue
            if target.exists():
                raise Conflict("Collected result changed; refusing to overwrite it")
            temporary = target.with_name(target.name + ".partial")
            try:
                command = _ssh(profile, _command(profile, "--get", remote_root, item["path"], bind=receipt["destination"]))
                with temporary.open("xb") as output:
                    result = subprocess.run(command, stdout=output, stderr=subprocess.PIPE, timeout=300)
                if result.returncode or sha256(temporary) != item["sha256"]:
                    raise Conflict("Retrieved result failed checksum validation")
                temporary.rename(target)
            finally:
                temporary.unlink(missing_ok=True)
        frozen = {key: value for key, value in row.items() if key != "log_tail"}
        atomic_json(local / "completion.json", frozen)
    if done := completion(task):
        return dict(task_id=spec["id"], directory=str(task), completion=done)
    return None


def collect(job_directory, *, current_revisions=None, partial=False):
    receipt = status(job_directory)
    if type(partial) is not bool:
        raise ValueError("Partial collection must be explicitly enabled or disabled")
    if not partial and receipt["state"] not in ("completed", "ready_to_collect", "failed", "cancelled"):
        raise Conflict("Wait for a verified terminal state before collecting results")
    root, results, errors = Path(job_directory).absolute(), [], []
    for task in receipt["tasks"]:
        state = 'failed'
        try:
            spec = task_spec(task)
            if current_revisions is not None and current_revisions.get(spec["id"]) != spec.get("metadata", {}).get("input_revision"):
                state = 'stale'
                raise Conflict("Input revision changed; completed output was preserved for comparison")
            if result := _collect_task(receipt, task):
                results.append(result)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            errors.append(dict(directory=str(task), state=state, error=str(exc)))
            if not partial:
                receipt.update(state=state, error=str(exc), collection_errors=errors)
                atomic_json(root / "receipt.json", receipt)
                raise
    if len(results) == receipt['task_count']:
        receipt['state'] = 'completed'
    elif errors and receipt['state'] in ('completed', 'ready_to_collect'):
        receipt['state'] = 'failed'
    receipt.update(collected_utc=now(), results=results, collection_errors=errors)
    atomic_json(root / "receipt.json", receipt)
    return receipt


def retry(job_directory):
    receipt = status(job_directory)
    if receipt["state"] not in ("failed", "cancelled"):
        raise Conflict("Retry requires a confirmed failed or cancelled job; ambiguous submissions must be reconciled")
    if receipt["profile"].get("host"):
        receipt = collect(job_directory, partial=True)
    pending = []
    for directory in receipt["tasks"]:
        task_spec(directory)
        try:
            done = completion(directory)
        except (OSError, ValueError) as exc:
            record = safe_path(directory, 'completion.json', must_exist=True)
            rejected = safe_path(directory, 'rejected-completions')
            rejected.mkdir(exist_ok=True)
            target = rejected / (uuid.uuid4().hex + '.json')
            record.rename(target)
            atomic_json(target.with_suffix('.reason.json'), dict(error=str(exc), rejected_utc=now()))
            done = None
        if not done:
            safe_path(directory, "cancel.request").unlink(missing_ok=True)
            pending.append(directory)
    if not pending:
        return receipt
    target = Path(job_directory).absolute() / "retries" / uuid.uuid4().hex
    pending_ids = {task_spec(p, verify=False)["id"] for p in pending}
    dependencies = [p for p in receipt.get("workflow_tasks", []) if task_spec(p, verify=False)["id"] not in pending_ids and completion(p)]
    return submit(target, pending + dependencies, receipt["profile"])
