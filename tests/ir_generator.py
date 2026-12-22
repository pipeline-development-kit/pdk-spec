"""A seeded generator of valid pdk IR documents for property tests. Stdlib only.

Generates random DAGs of 1 to 40 jobs and every Trigger, Step, Value and
AttrValue kind, with meta, sinks and overrides. The output is valid but not
canonical: sets come out unsorted and object keys in random order.

Output references follow the IR's reference rules, which pdk-analysis checks
(the schema does not): an `output` value without `step` names an earlier job
and one of its declared job outputs; with `step`, `job` is the containing job
and `step` an earlier step in it that declares the output `name`.
"""

from __future__ import annotations

import random
import string

KINDS_TRIGGER = ["push", "pullRequest", "tag", "schedule", "manual", "call", "dialect"]
KINDS_STEP = ["run", "use", "dialect"]
KINDS_ATTR = ["string", "integer", "boolean", "list", "map", "value"]
LABELS = ["pii", "confidential", "credential", "owner-platform", "public"]
MAX_SAFE = 2**53 - 1


class Scope:
    """What a value may reference at the point it is generated."""

    def __init__(self, secrets, params, job_outputs=(), step_outputs=(), job=None):
        self.secrets = list(secrets)
        self.params = list(params)
        self.job_outputs = list(job_outputs)  # (job id, output name) of earlier jobs
        self.step_outputs = list(step_outputs)  # (step id, output name) of earlier steps
        self.job = job  # the containing job, when inside one

    def without_outputs(self):
        return Scope(self.secrets, self.params)


class IrGenerator:
    def __init__(self, rng: random.Random):
        self.rng = rng

    # --- primitives -----------------------------------------------------

    def ident(self, prefix: str) -> str:
        return prefix + "-" + "".join(self.rng.choice(string.ascii_lowercase + string.digits) for _ in range(4))

    def text(self) -> str:
        alphabet = string.ascii_letters + string.digits + " _-$/\"\\\n\t" + "".join(map(chr, [0xE9, 0x20AC, 0x1F600, 0x07]))
        return "".join(self.rng.choice(alphabet) for _ in range(self.rng.randint(0, 12)))

    def unique(self, make, count):
        out, seen = [], set()
        while len(out) < count:
            value = make()
            if value not in seen:
                seen.add(value)
                out.append(value)
        return out

    def maybe(self, probability=0.5) -> bool:
        return self.rng.random() < probability

    # --- values ---------------------------------------------------------

    def leaf_value(self, scope: Scope) -> dict:
        kinds = ["literal", "secret", "param", "env", "matrix"]
        if scope.job_outputs or scope.step_outputs:
            kinds.append("output")
        kind = self.rng.choice(kinds)
        if kind == "literal":
            return {"kind": "literal", "value": self.text()}
        if kind == "output":
            refs = [("job", r) for r in scope.job_outputs] + [("step", r) for r in scope.step_outputs]
            which, (target, name) = self.rng.choice(refs)
            if which == "job":
                return {"kind": "output", "job": target, "name": name}
            return {"kind": "output", "job": scope.job, "step": target, "name": name}
        if kind == "secret":
            return {"kind": "secret", "name": self.rng.choice(scope.secrets)}
        if kind == "param":
            return {"kind": "param", "name": self.rng.choice(scope.params)}
        if kind == "env":
            return {"kind": "env", "name": "HOME"}
        return {"kind": "matrix", "key": "axis"}

    def value(self, scope: Scope) -> dict:
        if self.maybe(0.3):
            return {"kind": "concat", "parts": [self.leaf_value(scope) for _ in range(self.rng.randint(2, 4))]}
        return self.leaf_value(scope)

    def attr_value(self, scope: Scope, depth=0) -> dict:
        kinds = KINDS_ATTR if depth < 3 else ["string", "integer", "boolean", "value"]
        kind = self.rng.choice(kinds)
        if kind == "string":
            return {"kind": "string", "value": self.text()}
        if kind == "integer":
            return {"kind": "integer", "value": self.rng.randint(-MAX_SAFE, MAX_SAFE)}
        if kind == "boolean":
            return {"kind": "boolean", "value": self.maybe()}
        if kind == "list":
            return {"kind": "list", "items": [self.attr_value(scope, depth + 1) for _ in range(self.rng.randint(0, 3))]}
        if kind == "map":
            return {"kind": "map", "entries": self.attrs(scope, depth + 1, minimum=0)}
        return {"kind": "value", "value": self.value(scope)}

    def attrs(self, scope: Scope, depth=0, minimum=1) -> list:
        names = self.unique(self.attr_name, self.rng.randint(minimum, 4))
        return [{"name": n, "value": self.attr_value(scope, depth)} for n in names]

    def attr_name(self) -> str:
        return self.rng.choice(["a", "b", "id-token", "contents", "Z", chr(0xE9), "x.y"]) + str(self.rng.randint(0, 9))

    def env(self, scope: Scope) -> list:
        names = self.unique(lambda: self.rng.choice(["A", "B", "CI", "MODE", "_X", "z"]) + str(self.rng.randint(0, 3)),
                            self.rng.randint(1, 4))
        return [{"name": n, "value": self.value(scope)} for n in names]

    # --- nodes ----------------------------------------------------------

    def pointer(self) -> str:
        tokens = ["a", "0", "x~1y", "a~0b", "", "env"]
        return "".join("/" + self.rng.choice(tokens) for _ in range(self.rng.randint(1, 3)))

    def meta(self, path: str, scope: Scope) -> dict:
        meta = {"path": path}
        if self.maybe(0.3):
            meta["source"] = {"file": "src/app.ts", "line": self.rng.randint(1, 500), "column": self.rng.randint(1, 80)}
        if self.maybe(0.3):
            meta["labels"] = self.rng.sample(LABELS, self.rng.randint(1, 3))
        if self.maybe(0.2):
            sinks = [{"kind": "externalNetwork"}, {"kind": "log"}, {"kind": "artifactRegistry", "name": "npm"}]
            meta["sinks"] = self.rng.sample(sinks, self.rng.randint(1, 3))
        if self.maybe(0.2):
            meta["overrides"] = [{"path": self.pointer(), "value": self.attr_value(scope.without_outputs())}
                                 for _ in range(self.rng.randint(1, 3))]
        return meta

    def trigger(self, kind: str, scope: Scope, index: int) -> dict:
        trig = {"kind": kind}
        if kind in ("push", "pullRequest"):
            if self.maybe():
                trig["branches"] = self.rng.sample(["main", "release/*", "dev", "feature/**"], self.rng.randint(1, 3))
            if self.maybe():
                trig["paths"] = self.rng.sample(["src/**", "Makefile", "docs/*"], self.rng.randint(1, 2))
        elif kind == "tag":
            trig["patterns"] = self.rng.sample(["v*", "release-*"], self.rng.randint(1, 2))
        elif kind == "schedule":
            trig["cron"] = "0 3 * * *"
        elif kind == "manual":
            if self.maybe():
                trig["params"] = list(scope.params)
        elif kind == "call":
            if self.maybe():
                trig["params"] = list(scope.params)
            if self.maybe():
                trig["secrets"] = list(scope.secrets)
        else:
            trig.update(dialect="github", op="workflowRun")
            if self.maybe():
                trig["attrs"] = self.attrs(scope)
        if self.maybe(0.3):
            trig["meta"] = self.meta(f"repo/ci/trigger-{index}", scope)
        return trig

    def step(self, step_id: str, path: str, scope: Scope) -> dict:
        kind = self.rng.choice(KINDS_STEP)
        step = {"id": step_id, "kind": kind}
        if kind == "run":
            step["command"] = self.value(scope)
            if self.maybe(0.3):
                step["network"] = self.maybe()
        elif kind == "use":
            step["ref"] = "actions/checkout@v4"
            if self.maybe():
                names = self.unique(lambda: self.rng.choice(["ref", "fetch-depth", "token", "path"]), self.rng.randint(1, 3))
                step["inputs"] = [{"name": n, "value": self.value(scope)} for n in names]
        else:
            step.update(dialect="github", op="permissions")
            if self.maybe():
                step["attrs"] = self.attrs(scope)
        if self.maybe(0.3):
            step["env"] = self.env(scope)
        if self.maybe(0.5):
            step["outputs"] = self.rng.sample(["out", "digest", "version", "_x"], self.rng.randint(1, 3))
        if self.maybe(0.2):
            step["condition"] = self.value(scope)
        if self.maybe(0.3):
            step["meta"] = self.meta(path, scope)
        return step

    def job(self, index: int, job_ids: list, scope: Scope) -> dict:
        """One job; `scope.job_outputs` holds the outputs of earlier jobs."""
        job_id = job_ids[index]
        job = {"id": job_id, "runner": self.rng.choice(["linux", "macos", "windows-large", "linux.x64_2"])}
        earlier = job_ids[:index]
        if earlier and self.maybe(0.6):
            job["needs"] = self.rng.sample(earlier, self.rng.randint(1, min(3, len(earlier))))
        job_scope = Scope(scope.secrets, scope.params, scope.job_outputs)
        step_ids = self.unique(lambda: self.ident("s"), self.rng.randint(1, 4))
        steps, step_outputs = [], []
        for step_id in step_ids:
            step_scope = Scope(scope.secrets, scope.params, scope.job_outputs, step_outputs, job_id)
            step = self.step(step_id, f"repo/ci/{job_id}/{step_id}", step_scope)
            steps.append(step)
            step_outputs = step_outputs + [(step_id, name) for name in step.get("outputs", [])]
        job["steps"] = steps
        if self.maybe(0.3):
            job["env"] = self.env(job_scope)
        if step_outputs and self.maybe(0.5):
            chosen = self.unique(lambda: self.rng.choice(step_outputs), min(len(step_outputs), self.rng.randint(1, 2)))
            names = self.unique(lambda: self.rng.choice(["out", "digest", "version", "result"]), len(chosen))
            job["outputs"] = [{"name": n, "from": {"step": s, "output": o}} for n, (s, o) in zip(names, chosen)]
        if self.maybe(0.3):
            job["timeoutMinutes"] = self.rng.randint(1, 360)
        if self.maybe(0.2):
            job["retry"] = {"maxAttempts": self.rng.randint(1, 5)}
        if self.maybe(0.2):
            keys = self.unique(lambda: self.rng.choice(["os", "node", "axis", "arch"]), self.rng.randint(1, 3))
            job["matrix"] = [{"key": k, "values": [self.text() for _ in range(self.rng.randint(1, 3))]} for k in keys]
        if self.maybe(0.2):
            job["approval"] = {"group": "release"}
        if self.maybe(0.2):
            job["environment"] = {"name": self.value(job_scope)}
        if self.maybe(0.2):
            job["condition"] = self.value(job_scope)
        if self.maybe(0.3):
            job["meta"] = self.meta(f"repo/ci/{job_id}", job_scope)
        return job

    def assembly(self) -> dict:
        job_ids = self.unique(lambda: self.ident("j"), self.rng.randint(1, 40))
        secrets = self.unique(lambda: self.rng.choice(["NPM_TOKEN", "DEPLOY_KEY", "GH_TOKEN", "_S"]) + str(self.rng.randint(0, 9)),
                              self.rng.randint(1, 3))
        params = self.unique(lambda: self.rng.choice(["target", "version", "mode"]) + str(self.rng.randint(0, 9)),
                             self.rng.randint(1, 3))
        base = Scope(secrets, params)
        kinds = self.rng.sample(KINDS_TRIGGER, self.rng.randint(1, len(KINDS_TRIGGER)))
        triggers = [self.trigger(k, base, i) for i, k in enumerate(kinds)]
        jobs, job_outputs = [], []
        for index in range(len(job_ids)):
            job = self.job(index, job_ids, Scope(secrets, params, job_outputs))
            jobs.append(job)
            job_outputs = job_outputs + [(job["id"], o["name"]) for o in job.get("outputs", [])]
        pipeline = {"id": "ci", "triggers": triggers, "jobs": jobs}
        if self.maybe(0.3):
            pipeline["name"] = self.text() or "CI"
        if self.maybe(0.2):
            pipeline["concurrency"] = {"group": self.value(base)}
            if self.maybe():
                pipeline["concurrency"]["cancelInProgress"] = self.maybe()
        if self.maybe(0.3):
            pipeline["meta"] = self.meta("repo/ci", base)
        stack = {
            "id": "repo",
            "pipelines": [pipeline],
            "secrets": [{"name": s} for s in secrets],
            "params": [{"name": p} for p in params],
        }
        doc = {"schemaVersion": f"1.{self.rng.randint(0, 3)}.{self.rng.randint(0, 9)}", "stacks": [stack]}
        if self.maybe(0.7):
            doc["dialects"] = self.rng.sample(["github/v1", "jenkins/v1", "github/v2"], self.rng.randint(1, 2))
        if self.maybe(0.3):
            doc["pdkVersion"] = "1.0.0"
        return shuffle_keys(doc, self.rng)


def shuffle_keys(value, rng: random.Random):
    """A deep copy with every object's keys in random insertion order."""
    if isinstance(value, dict):
        keys = list(value)
        rng.shuffle(keys)
        return {k: shuffle_keys(value[k], rng) for k in keys}
    if isinstance(value, list):
        return [shuffle_keys(v, rng) for v in value]
    return value
