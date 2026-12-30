# Copyright (c) 2026, Unidroid
# All rights reserved.
#
# SPDX-License-Identifier: BSD-3-Clause

"""The default runner: your policy and the simulator in two Docker containers that talk over a Unix socket.

The sequence and the failure rules follow the Unidroid validator (unidroid-subnet ``engine/runtime.py``):

1. prepare: policy folder, bundle, pinned repositories, images, matching brain-comm protocol labels;
2. ``brain-comm check`` in the brain image (no network);
3. start the brain; wait until it serves ``brain-<i>.sock``;
4. run the sandbox, which runs isaac-eval against the brain;
5. classify: a result file is a score. Otherwise the sandbox's own status (gpu, install, config) is a setup
   problem, a brain that died is the policy's, and anything else is the evaluation's;
6. always: keep the logs, remove the containers, give the run folder back to the user, and keep the simulator's
   caches for the next run (:mod:`ftbench.runner.sim_cache`) unless this one broke off.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import secrets
import shutil
import stat
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from ftbench import __version__
from ftbench.catalog.base import BundleSource
from ftbench.core import paths, proc
from ftbench.core.errors import EvaluationError, FTBenchError, PolicyError, SetupError
from ftbench.core.models import Metrics, Provenance, Result, ResultPolicy, ResultSuite
from ftbench.policy.submission import read_policy
from ftbench.pull import bundle_source
from ftbench.results.load import load_output, wilson
from ftbench.runner import commands, sim_cache
from ftbench.runner.base import EventSink, Prepared, RunEvent, RunOutcome, RunSpec
from ftbench.runner.docker_cli import Docker
from ftbench.runner.pins import Images, RepoCache

PROTOCOL_LABEL = "ai.unidroid.brain-comm.protocol"
SANDBOX_GRACE_S = 300
CHECK_TIMEOUT_S = 900
RESULT_FILE = "evaluation_result.json"
STATUS_FILE = "sandbox_status.json"
SETUP_STAGES = {
    "gpu": "the sandbox sees no GPU",
    "install": "the sandbox could not install the pinned task or find its inputs",
    "config": "isaac-eval rejected the eval config or the bundle before any episode ran",
}
_DOCKER_FAILED = (125, 126, 127)
_CACHE_STAGES: dict[sim_cache.State, str] = {
    "cold": "Simulator cache: empty, so the first scene takes minutes longer; later runs reuse it",
    "warm": "Simulator cache: reused from an earlier run",
    "busy": "Simulator cache: another run is using it, so this run goes without",
    "unavailable": "Simulator cache: its folder cannot be used or its disk is nearly full, so this run goes without",
}
_SAFE_NAME = re.compile(r"[^a-z0-9._-]+")


def _slug(text: str) -> str:
    return _SAFE_NAME.sub("-", text.lower()).strip("-")[:40] or "policy"


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tail(text: str, lines: int = 20) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


def open_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o777)  # the containers write here as root with every capability dropped
    return path


# isaac-eval's lockstep._check_chunk, raised when act() returns the wrong shape or NaN/Inf.
_BAD_CHUNK = re.compile(r"ValueError: (action chunk (?:has shape .*|contains NaN or Inf))")
# The brain-comm client in the sandbox, re-raising an error the policy's server sent back (an exception in act(),
# actions that do not match agent.yaml) or a dropped connection.
_BRAIN_ERROR = re.compile(r"brain_comm\.client\.BrainError: (.+)")
# The sandbox entrypoint runs isaac-eval under `timeout $UNIDROID_EVAL_TIMEOUT`, which exits 124 when it fires.
SANDBOX_TIMEOUT_EXIT = 124
_PLAN = re.compile(r"(\d+) scene builds in \d+ units for (\d+) episodes")


class SandboxProgress:
    """Turns sandbox output into short status messages and a scene-build counter.

    isaac-eval announces ``<n> scene builds in <u> units for <e> episodes`` before it starts, then prints
    ``[INFO] scene …`` as each build starts. Until the announcement the task count stands in for the total.
    """

    def __init__(self, total_tasks: int) -> None:
        self.total = total_tasks
        self.episodes: int | None = None
        self.scenes = 0

    def feed(self, line: str) -> RunEvent | None:
        if line.startswith("[sandbox] "):
            return RunEvent("stage", line.removeprefix("[sandbox] "))
        plan = _PLAN.search(line)
        if plan:
            self.total, self.episodes = int(plan.group(1)), int(plan.group(2))
            return RunEvent("stage", f"Evaluating {self.episodes} episodes in {self.total} scene builds")
        if line.startswith("[INFO] scene "):
            self.scenes += 1
            return RunEvent("progress", line.removeprefix("[INFO] "), min(self.scenes, self.total), self.total)
        if line.startswith(("[CONFIG ERROR]", "[ERROR]", "Traceback")):
            return RunEvent("stage", line)
        return None


class DockerRunner:
    name = "docker"

    def __init__(
        self,
        docker: Docker | None = None,
        *,
        images: Images | None = None,
        repos: RepoCache | None = None,
        source_factory: Callable[[Path | None], BundleSource] = bundle_source,
        stream_lines: proc.LineStream = proc.stream_lines,
        run: proc.Exec = proc.run,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        grace_s: float = SANDBOX_GRACE_S,
    ) -> None:
        self.docker = docker or Docker(run)
        self.images = images or Images(run)
        self.repos = repos or RepoCache(run=run)
        self._source_factory = source_factory
        self._stream_lines = stream_lines
        self._run = run
        self._sleep = sleep
        self._clock = clock
        self._grace_s = grace_s

    # ------------------------------------------------------------ prepare

    def prepare(self, spec: RunSpec, *, on_event: EventSink = lambda e: None) -> Prepared:
        """Everything that can fail before a container starts. Raises :class:`FTBenchError`."""
        suite = spec.suite
        on_event(RunEvent("stage", "Checking the policy folder"))
        policy = read_policy(spec.policy, name=spec.policy_name)
        chunk = suite.eval_config.brain.open_loop_horizon
        if policy.horizon < chunk:
            raise PolicyError(
                f"the policy's horizon is {policy.horizon}, but {suite.id} runs actions in open-loop chunks of {chunk}",
                hint=f"return at least {chunk} actions per call and set horizon: {chunk} or more in agent.yaml",
            )
        if spec.replicas < 1:
            raise SetupError("--replicas must be at least 1")

        on_event(RunEvent("stage", f"Bundle {suite.bundle.benchmark_id}"))
        bundle = self._source_factory(spec.bundle).resolve(
            suite.bundle, progress=lambda done, total: on_event(RunEvent("download", "bundle", done, total))
        )
        on_event(RunEvent("stage", "Pinned evaluator and task"))
        evaluator = self.repos.fetch(suite.evaluator)
        task = self.repos.fetch(suite.task)

        on_event(RunEvent("stage", "Images"))
        self.images.pull(suite.sandbox.image)
        if self.docker.image_id(spec.brain_image) is None:
            if "@sha256:" in spec.brain_image:
                self.images.pull(spec.brain_image)
            else:
                self.pull_tag(spec.brain_image)
        sandbox_id = self.docker.image_id(suite.sandbox.image)
        brain_id = self.docker.image_id(spec.brain_image)
        if sandbox_id is None or brain_id is None:
            raise SetupError("an image is missing after pulling", hint="run `ftbench doctor`")

        notes: list[str] = []
        sandbox_protocol = self.docker.labels(suite.sandbox.image).get(PROTOCOL_LABEL, "")
        brain_protocol = self.docker.labels(spec.brain_image).get(PROTOCOL_LABEL, "")
        if not sandbox_protocol:
            raise SetupError(f"the sandbox image has no {PROTOCOL_LABEL} label")
        if not brain_protocol:
            notes.append(f"the brain image has no {PROTOCOL_LABEL} label; its brain-comm version is unchecked")
        elif brain_protocol != sandbox_protocol:
            raise PolicyError(
                f"the brain image speaks brain-comm protocol {brain_protocol}, the sandbox {sandbox_protocol}",
                hint=f"rebuild the brain image with a brain-comm release of protocol {sandbox_protocol}",
            )

        run_id = secrets.token_hex(4)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        run_dir = spec.out_root / f"{stamp}_{suite.id}-{spec.tier_name}_{_slug(policy.name)}"
        run_dir.mkdir(parents=True, exist_ok=False)
        prepared = Prepared(
            spec, run_id, run_dir, policy, bundle, evaluator, task, sandbox_id, brain_id, sandbox_protocol, tuple(notes)
        )
        self._write_run_yaml(prepared)
        return prepared

    def pull_tag(self, ref: str) -> None:
        if self._run(["docker", "pull", ref], timeout=7200).ok is False:
            raise SetupError(
                f"brain image {ref} is not present and cannot be pulled",
                hint="build it locally, or pass an image you can pull",
            )

    @staticmethod
    def _write_run_yaml(p: Prepared, cache: sim_cache.SimCache | None = None) -> None:
        spec = p.spec
        data = {
            "ftbench": __version__,
            "run_id": p.run_id,
            "suite": spec.suite.id,
            "suite_sha256": spec.suite.sha256(),
            "tier": spec.tier_name,
            "num_episodes": spec.tier.num_episodes,
            "policy": {"name": p.policy.name, "path": str(p.policy.path), "digest": p.policy.digest},
            "brain_image": spec.brain_image,
            "brain_image_id": p.brain_image_id,
            "bundle": {"path": str(p.bundle.path), "source": p.bundle.source, "verified": p.bundle.verified},
            "runner": "docker",
            "isolation": spec.isolation,
            "gpus": spec.gpus,
            "replicas": spec.replicas,
            "limits": vars(spec.limits),
            "sandbox_env": dict(spec.sandbox_env),
        }
        if cache is not None:
            data["sim_cache"] = {"state": cache.state, "path": str(cache.path) if cache.path else None}
        (p.run_dir / "run.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    # ------------------------------------------------------------ run

    def run(self, p: Prepared, *, on_event: EventSink = lambda e: None) -> RunOutcome:
        started_at, started = _now(), self._clock()
        spec, suite = p.spec, p.spec.suite
        logs = p.run_dir / "logs"
        logs.mkdir(exist_ok=True)
        sockets = open_dir(p.run_dir / "sockets")
        out = open_dir(p.run_dir / "out")
        config_dir = p.run_dir / "config"
        config_dir.mkdir(exist_ok=True)
        brain_cache = open_dir(paths.home() / "cache" / "brain" / p.policy.digest[:16])
        eval_config = suite.eval_config.render(
            benchmark_id=suite.bundle.benchmark_id,
            num_episodes=spec.tier.num_episodes,
            max_episode_steps=spec.tier.max_episode_steps,
        )
        (config_dir / "eval.yaml").write_text(yaml.safe_dump(eval_config, sort_keys=False), encoding="utf-8")
        (config_dir / "eval.yaml").chmod(0o644)
        mounts = commands.Mounts(
            policy=str(p.policy.path),
            brain_cache=str(brain_cache),
            sockets=str(sockets),
            config=str(config_dir),
            out=str(out),
            bundle=str(p.bundle.path),
            evaluator=str(p.evaluator),
            task=str(p.task),
        )
        brain_name, sandbox_name = f"ftbench-brain-{p.run_id}", f"ftbench-sandbox-{p.run_id}"
        cache = self._acquire_sim_cache(p)
        self._write_run_yaml(p, cache)
        if cache.state in _CACHE_STAGES:
            on_event(RunEvent("stage", _CACHE_STAGES[cache.state]))
        keep_cache = False  # stays so when the user interrupts the run
        try:
            outcome = self._evaluate(p, mounts, brain_name, sandbox_name, sockets, out, logs, on_event, cache)
            keep_cache = _cache_is_good(outcome, cache, out)
        except FTBenchError as exc:
            outcome = RunOutcome(_status_of(exc), p.run_dir, reason=exc.message, hint=exc.hint)
            keep_cache = _cache_is_good(outcome, cache, out)
        finally:
            self._finish(p, brain_name, sandbox_name, logs, [str(out), str(sockets), str(brain_cache)])
            cache.release(self._open_tree(p), keep=keep_cache)
            shutil.rmtree(sockets, ignore_errors=True)
        if outcome.status == "scored":
            outcome = self._score(p, out, started_at, self._clock() - started)
        self._write_outcome(outcome)
        return outcome

    def _open_tree(self, p: Prepared) -> sim_cache.OpenTree:
        image = p.spec.suite.sandbox.image
        return lambda path: self.docker.run(commands.open_cmd(image, str(path)), timeout=600).ok

    def _acquire_sim_cache(self, p: Prepared) -> sim_cache.SimCache:
        if not p.spec.sim_cache:
            return sim_cache.SimCache("off")
        key = sim_cache.cache_key(p.sandbox_image_id, p.bundle)
        return sim_cache.acquire(paths.sim_cache(), key, self._open_tree(p), p.spec.suite.sandbox.caches)

    def _evaluate(
        self,
        p: Prepared,
        mounts: commands.Mounts,
        brain_name: str,
        sandbox_name: str,
        sockets: Path,
        out: Path,
        logs: Path,
        on_event: EventSink,
        cache: sim_cache.SimCache,
    ) -> RunOutcome:
        spec, suite = p.spec, p.spec.suite
        brain_cfg = suite.eval_config.brain

        on_event(RunEvent("stage", "brain-comm check"))
        check = self.docker.run(commands.check_cmd(spec.brain_image, mounts, spec.limits), timeout=CHECK_TIMEOUT_S)
        (logs / "check.log").write_text(check.stdout + check.stderr, encoding="utf-8")
        if check.returncode == 124:
            raise PolicyError(f"brain-comm check did not finish within {CHECK_TIMEOUT_S} s")
        if check.returncode in _DOCKER_FAILED:
            raise SetupError(f"docker could not run brain-comm check: {_tail(check.stderr, 3)}")
        if not check.ok:
            raise PolicyError(f"brain-comm check failed: {_check_errors(check)}", hint=f"see {logs / 'check.log'}")

        on_event(RunEvent("stage", "Starting the policy"))
        self.docker.remove(brain_name)
        started = self.docker.run(
            commands.brain_cmd(
                brain_name,
                spec.brain_image,
                mounts,
                socket_dir=brain_cfg.socket_dir,
                gpus=spec.gpus,
                replicas=spec.replicas,
                limits=spec.limits,
                isolation=spec.isolation,
            )
        )
        if not started.ok:
            raise SetupError(f"the policy container could not start: {_tail(started.stderr, 3)}")
        self.wait_for_sockets(brain_name, sockets, spec.replicas, brain_cfg.connect_wait_s, on_event)

        on_event(RunEvent("stage", "Running the evaluation"))
        progress = SandboxProgress(p.bundle.info.task_count)
        timeout = spec.tier.timeout_s + self._grace_s
        mounts = dataclasses.replace(mounts, sim_cache=str(cache.path) if cache.path else None)
        cache.start()
        with (logs / "sandbox.log").open("w", encoding="utf-8") as log:

            def on_line(line: str) -> None:
                log.write(line + "\n")
                log.flush()
                on_event(RunEvent("line", line))
                event = progress.feed(line)
                if event is not None:
                    on_event(event)

            streamed = self._stream_lines(
                commands.sandbox_cmd(
                    sandbox_name,
                    suite.sandbox.image,
                    mounts,
                    benchmark_id=suite.bundle.benchmark_id,
                    socket_dir=brain_cfg.socket_dir,
                    gpus=spec.gpus,
                    eval_timeout_s=spec.tier.timeout_s,
                    limits=spec.limits,
                    caches=suite.sandbox.caches,
                    env=spec.sandbox_env,
                ),
                on_line,
                timeout=timeout,
                on_timeout=lambda: self.docker.remove(sandbox_name),
            )
        if (out / RESULT_FILE).is_file():
            return RunOutcome("scored", p.run_dir)
        if streamed.returncode in _DOCKER_FAILED and not (out / STATUS_FILE).is_file():
            raise SetupError(
                f"docker could not run the sandbox (exit {streamed.returncode})", hint="run `ftbench doctor`"
            )
        return self._no_result(p, brain_name, out, logs, streamed.timed_out, timeout)

    def wait_for_sockets(self, name: str, sockets: Path, replicas: int, wait_s: float, on_event: EventSink) -> None:
        wanted = {f"brain-{i}.sock" for i in range(replicas)}
        deadline = self._clock() + wait_s
        while True:
            state = self.docker.state(name)
            if state is None or not state.alive:
                raise self.brain_failure(name, state.exit_code if state else None, bool(state and state.oom_killed))
            if all(_is_socket(sockets / n) for n in wanted):
                break
            if self._clock() >= deadline:
                raise PolicyError(
                    f"the policy did not open its socket within {int(wait_s)} s",
                    hint="loading takes too long; check logs/brain.log",
                )
            on_event(RunEvent("stage", "Waiting for the policy to load"))
            self._sleep(1.0)
        extra = sorted(p.name for p in sockets.iterdir() if p.name not in wanted)
        if extra:
            raise PolicyError(f"the policy wrote other files to the socket folder: {', '.join(extra[:5])}")

    def brain_failure(self, name: str, exit_code: int | None, oom: bool) -> PolicyError:
        tail = _tail(self.docker.logs(name, 20), 8)
        if oom:
            return PolicyError("the policy ran out of memory", hint="raise --brain-memory, or use a smaller policy")
        return PolicyError(
            f"the policy exited with code {exit_code}" + (f":\n{tail}" if tail else ""), hint="see logs/brain.log"
        )

    def _no_result(
        self, p: Prepared, brain_name: str, out: Path, logs: Path, timed_out: bool, timeout: float
    ) -> RunOutcome:
        status = _sandbox_status(out)
        stage = str(status.get("stage", ""))
        if stage in SETUP_STAGES:
            return RunOutcome(
                "setup_failed", p.run_dir, reason=f"{SETUP_STAGES[stage]} (exit {status.get('code')})",
                hint=f"see {logs / 'sandbox.log'}",
            )  # fmt: skip
        state = self.docker.state(brain_name)
        if state is not None and not state.alive:
            exc = self.brain_failure(brain_name, state.exit_code, state.oom_killed)
            return RunOutcome("policy_failed", p.run_dir, reason=exc.message, hint=exc.hint)
        sandbox_log = (logs / "sandbox.log").read_text(encoding="utf-8", errors="replace")
        if "BrainTimeout" in sandbox_log:
            step = p.spec.suite.eval_config.brain.step_timeout_s
            return RunOutcome(
                "policy_failed", p.run_dir,
                reason=f"the policy took longer than {step:g} s to answer one step",
                hint="make act() faster (smaller model, fewer denoising steps, a larger GPU)",
            )  # fmt: skip
        brain_error = _BRAIN_ERROR.search(sandbox_log)
        if brain_error:
            return RunOutcome(
                "policy_failed", p.run_dir,
                reason=f"the policy failed during the evaluation: {brain_error.group(1).strip()}",
                hint=f"see {logs / 'brain.log'}",
            )  # fmt: skip
        bad_chunk = _BAD_CHUNK.search(sandbox_log)
        if bad_chunk:
            return RunOutcome(
                "policy_failed", p.run_dir,
                reason=f"the policy returned an unusable action chunk: {bad_chunk.group(1)}",
                hint="act() must return finite float actions shaped (envs, horizon, action_dim)",
            )  # fmt: skip
        code = status.get("exit_code")
        if timed_out or code == SANDBOX_TIMEOUT_EXIT:
            limit = int(timeout) if timed_out else p.spec.tier.timeout_s
            return RunOutcome(
                "evaluation_failed", p.run_dir, reason=f"the evaluation did not finish within {limit} s",
                hint=f"see {logs / 'sandbox.log'}",
            )  # fmt: skip
        return RunOutcome(
            "evaluation_failed", p.run_dir,
            reason="the evaluation ended without a result" + (f" (exit {code})" if isinstance(code, int) else ""),
            hint=f"see {logs / 'sandbox.log'}",
        )  # fmt: skip

    def _finish(self, p: Prepared, brain_name: str, sandbox_name: str, logs: Path, owned: list[str]) -> None:
        """Always: brain log and state, containers removed (unless kept), files given back to the user."""
        state = self.docker.state(brain_name)
        brain_log = self.docker.logs(brain_name)
        if brain_log or state is not None:
            ending = f"\n[ftbench] container at the end: {state}\n" if state else ""
            (logs / "brain.log").write_text(brain_log + ending, encoding="utf-8")
        if not p.spec.keep_containers:
            self.docker.remove(sandbox_name)
            self.docker.remove(brain_name)
        self.docker.run(commands.chown_cmd(p.spec.suite.sandbox.image, owned, os.getuid(), os.getgid()), timeout=600)

    # ------------------------------------------------------------ result

    def _score(self, p: Prepared, out: Path, started_at: str, elapsed: float) -> RunOutcome:
        try:
            output = load_output(out)
        except EvaluationError as exc:
            return RunOutcome("evaluation_failed", p.run_dir, reason=exc.message, hint=exc.hint)
        spec, suite = p.spec, p.spec.suite
        notes = list(p.notes)  # every note is a reason the result cannot go on the leaderboard
        if not spec.tier.leaderboard:
            notes.append(f"tier {spec.tier_name} is not a leaderboard tier")
        if spec.isolation != "isolated":
            notes.append("the policy ran with --isolation trusted (network access)")
        if not p.bundle.verified:
            notes.append("the bundle was not verified against the suite's pin")
        if "@sha256:" not in spec.brain_image:
            notes.append("the brain image is not pinned by digest, so others cannot pull the same image")
        if spec.sandbox_env:
            notes.append("the sandbox ran with --sandbox-env " + ", ".join(sorted(spec.sandbox_env)))
        gpu, driver = _gpu_info(self._run)
        result = Result(
            suite=ResultSuite(
                id=suite.id,
                tier=spec.tier_name,
                suite_sha256=suite.sha256(),
                bundle_id=p.bundle.info.id,
                bundle_sha256=p.bundle.sha256,
                bundle_verified=p.bundle.verified,
                episodes_version=p.bundle.info.version,
                num_episodes=spec.tier.num_episodes,
                max_episode_steps=spec.tier.max_episode_steps or suite.eval_config.max_episode_steps,
            ),
            policy=ResultPolicy(
                name=p.policy.name,
                digest=p.policy.digest,
                agent_yaml_sha256=p.policy.agent_yaml_sha256,
                image=spec.brain_image,
                image_id=p.brain_image_id,
            ),
            score=output.score,
            metrics=Metrics(
                episodes=output.episodes,
                successes=output.successes,
                success_rate=output.successes / output.episodes if output.episodes else 0.0,
                success_ci95=wilson(output.successes, output.episodes),
            ),
            axes=output.axes,
            leaderboard_eligible=not notes,
            notes=notes,
            provenance=Provenance(
                ftbench=__version__,
                runner=self.name,
                isolation=spec.isolation,
                sandbox_image=suite.sandbox.image,
                sandbox_image_id=p.sandbox_image_id,
                eval_commit=suite.evaluator.commit,
                task_commit=suite.task.commit,
                brain_comm_protocol=p.protocol,
                gpu=gpu,
                driver=driver,
                started_at=started_at,
                finished_at=_now(),
                elapsed_s=round(elapsed, 1),
            ),
        )
        (p.run_dir / "ftbench-result.json").write_text(
            result.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8"
        )
        return RunOutcome("scored", p.run_dir, result=result)

    @staticmethod
    def _write_outcome(outcome: RunOutcome) -> None:
        data = {"status": outcome.status, "reason": outcome.reason, "hint": outcome.hint, "finished_at": _now()}
        (outcome.run_dir / "outcome.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _status_of(exc: FTBenchError) -> Any:
    if isinstance(exc, SetupError):
        return "setup_failed"
    if isinstance(exc, PolicyError):
        return "policy_failed"
    return "evaluation_failed"


def _sandbox_status(out: Path) -> dict[str, Any]:
    """What the sandbox entrypoint wrote as it ended; empty when it was killed first."""
    try:
        loaded = json.loads((out / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _cache_is_good(outcome: RunOutcome, cache: sim_cache.SimCache, out: Path) -> bool:
    """Whether the simulator ended on its own, so that nothing it wrote to its caches is cut off."""
    if (
        outcome.status == "setup_failed"
    ):  # the simulator never ran: a filled cache is still good, an empty one still empty
        return cache.state == "warm"
    ended = _sandbox_status(out)
    return outcome.status != "evaluation_failed" and bool(ended) and ended.get("exit_code") != SANDBOX_TIMEOUT_EXIT


def _is_socket(path: Path) -> bool:
    try:
        return stat.S_ISSOCK(os.lstat(path).st_mode)
    except OSError:
        return False


def _check_errors(done: proc.Completed) -> str:
    """brain-comm check prints a JSON line with ``errors`` on failure."""
    for line in reversed(done.stdout.strip().splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("errors"), list):
            return "; ".join(str(e) for e in data["errors"][:8])
    return _tail(done.stderr or done.stdout, 3) or f"exit {done.returncode}"


def _gpu_info(run: proc.Exec) -> tuple[str, str]:
    done = run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"])
    first = done.stdout.strip().splitlines()[0] if done.ok and done.stdout.strip() else ""
    name, _, driver = first.partition(",")
    return name.strip() or "unknown", driver.strip() or "unknown"
