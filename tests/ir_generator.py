"""A seeded generator of valid pdk IR documents for property tests. Stdlib only.

Generates random DAGs of 1 to 40 jobs and every Trigger, Step, Value and
AttrValue kind, with meta, sinks and overrides. The output is valid but not
canonical: sets come out unsorted and object keys in random order.
"""

from __future__ import annotations

import random
import string

KINDS_TRIGGER = ["push", "pullRequest", "tag", "schedule", "manual", "call", "dialect"]
KINDS_STEP = ["run", "use", "dialect"]
KINDS_VALUE = ["literal", "output", "secret", "param", "env", "matrix", "concat"]
KINDS_ATTR = ["string", "integer", "boolean", "list", "map", "value"]
LABELS = ["pii", "confidential", "credential", "owner-platform", "public"]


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

    def leaf_value(self, ctx) -> dict:
        kind = self.rng.choice(KINDS_VALUE[:-1])
        if kind == "literal":
            return {"kind": "literal", "value": self.text()}
        if kind == "output":
            value = {"kind": "output", "job": self.rng.choice(ctx["jobs"]), "name": "out"}
            if self.maybe(0.3):
                value["step"] = self.ident("s")
            return value
        if kind == "secret":
            return {"kind": "secret", "name": self.rng.choice(ctx["secrets"])}
        if kind == "param":
            return {"kind": "param", "name": self.rng.choice(ctx["params"])}
        if kind == "env":
            return {"kind": "env", "name": "HOME"}
        return {"kind": "matrix", "key": "axis"}

    def value(self, ctx) -> dict:
        if self.maybe(0.3):
            return {"kind": "concat", "parts": [self.leaf_value(ctx) for _ in range(self.rng.randint(2, 4))]}
        return self.leaf_value(ctx)

    def attr_value(self, ctx, depth=0) -> dict:
        kinds = KINDS_ATTR if depth < 3 else ["string", "integer", "boolean", "value"]
        kind = self.rng.choice(kinds)
        if kind == "string":
            return {"kind": "string", "value": self.text()}
        if kind == "integer":
            return {"kind": "integer", "value": self.rng.randint(-(2**53) + 1, 2**53 - 1)}
        if kind == "boolean":
            return {"kind": "boolean", "value": self.maybe()}
        if kind == "list":
            return {"kind": "list", "items": [self.attr_value(ctx, depth + 1) for _ in range(self.rng.randint(0, 3))]}
        if kind == "map":
            return {"kind": "map", "entries": self.attrs(ctx, depth + 1, minimum=0)}
        return {"kind": "value", "value": self.value(ctx)}

    def attrs(self, ctx, depth=0, minimum=1) -> list:
        names = self.unique(self.text_name, self.rng.randint(minimum, 4))
        return [{"name": n, "value": self.attr_value(ctx, depth)} for n in names]

    def text_name(self) -> str:
        return self.rng.choice(["a", "b", "id-token", "contents", "Z", chr(0xE9), "x.y"]) + str(self.rng.randint(0, 9))

    def env(self, ctx) -> list:
        names = self.unique(lambda: self.rng.choice(["A", "B", "CI", "MODE", "_X", "z"]) + str(self.rng.randint(0, 3)),
                            self.rng.randint(1, 4))
        return [{"name": n, "value": self.value(ctx)} for n in names]

    # --- nodes ----------------------------------------------------------

    def meta(self, path: str) -> dict:
        meta = {"path": path}
        if self.maybe(0.3):
            meta["source"] = {"file": "src/app.ts", "line": self.rng.randint(1, 500), "column": self.rng.randint(1, 80)}
        if self.maybe(0.3):
            meta["labels"] = self.rng.sample(LABELS, self.rng.randint(1, 3))
        if self.maybe(0.2):
            sinks = [{"kind": "externalNetwork"}, {"kind": "log"}, {"kind": "artifactRegistry", "name": "npm"}]
            meta["sinks"] = self.rng.sample(sinks, self.rng.randint(1, 3))
        if self.maybe(0.2):
            meta["overrides"] = [{"path": self.rng.choice(["", "/a", "/a/0", "/x~1y"]), "value": self.attr_value({"jobs": ["j"], "secrets": ["S"], "params": ["p"]})}
                                 for _ in range(self.rng.randint(1, 3))]
        return meta

    def trigger(self, kind: str, ctx) -> dict:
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
                trig["params"] = list(ctx["params"])
        elif kind == "call":
            if self.maybe():
                trig["params"] = list(ctx["params"])
            if self.maybe():
                trig["secrets"] = list(ctx["secrets"])
        else:
            trig.update(dialect="github", op="workflowRun")
            if self.maybe():
                trig["attrs"] = self.attrs(ctx)
        return trig

    def step(self, step_id: str, path: str, ctx) -> dict:
        kind = self.rng.choice(KINDS_STEP)
        step = {"id": step_id, "kind": kind}
        if kind == "run":
            step["command"] = self.value(ctx)
            if self.maybe(0.3):
                step["network"] = self.maybe()
        elif kind == "use":
            step["ref"] = "actions/checkout@v4"
            if self.maybe():
                names = self.unique(lambda: self.rng.choice(["ref", "fetch-depth", "token", "path"]), self.rng.randint(1, 3))
                step["inputs"] = [{"name": n, "value": self.value(ctx)} for n in names]
        else:
            step.update(dialect="github", op="permissions")
            if self.maybe():
                step["attrs"] = self.attrs(ctx)
        if self.maybe(0.3):
            step["env"] = self.env(ctx)
        if self.maybe(0.3):
            step["outputs"] = self.rng.sample(["out", "digest", "version", "_x"], self.rng.randint(1, 3))
        if self.maybe(0.2):
            step["condition"] = self.value(ctx)
        if self.maybe(0.3):
            step["meta"] = self.meta(path)
        return step

    def job(self, index: int, job_ids: list, ctx) -> dict:
        job_id = job_ids[index]
        job = {"id": job_id, "runner": self.rng.choice(["linux", "macos", "windows-large"])}
        earlier = job_ids[:index]
        if earlier and self.maybe(0.6):
            job["needs"] = self.rng.sample(earlier, self.rng.randint(1, min(3, len(earlier))))
        step_ids = self.unique(lambda: self.ident("s"), self.rng.randint(1, 4))
        job["steps"] = [self.step(s, f"repo/ci/{job_id}/{s}", ctx) for s in step_ids]
        if self.maybe(0.3):
            job["env"] = self.env(ctx)
        if self.maybe(0.3):
            names = self.unique(lambda: self.rng.choice(["out", "digest", "version"]), self.rng.randint(1, 2))
            job["outputs"] = [{"name": n, "from": {"step": step_ids[0], "output": "out"}} for n in names]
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
            job["environment"] = {"name": "production"}
        if self.maybe(0.2):
            job["condition"] = self.value(ctx)
        if self.maybe(0.3):
            job["meta"] = self.meta(f"repo/ci/{job_id}")
        return job

    def assembly(self) -> dict:
        job_ids = self.unique(lambda: self.ident("j"), self.rng.randint(1, 40))
        secrets = self.unique(lambda: self.rng.choice(["NPM_TOKEN", "DEPLOY_KEY", "GH_TOKEN", "_S"]) + str(self.rng.randint(0, 9)),
                              self.rng.randint(1, 3))
        params = self.unique(lambda: self.rng.choice(["target", "version", "mode"]) + str(self.rng.randint(0, 9)),
                             self.rng.randint(1, 3))
        ctx = {"jobs": job_ids, "secrets": secrets, "params": params}
        triggers = [self.trigger(k, ctx) for k in self.rng.sample(KINDS_TRIGGER, self.rng.randint(1, len(KINDS_TRIGGER)))]
        pipeline = {"id": "ci", "triggers": triggers, "jobs": [self.job(i, job_ids, ctx) for i in range(len(job_ids))]}
        if self.maybe(0.3):
            pipeline["name"] = self.text() or "CI"
        if self.maybe(0.2):
            pipeline["concurrency"] = {"group": "ci", "cancelInProgress": self.maybe()}
        if self.maybe(0.3):
            pipeline["meta"] = self.meta("repo/ci")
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
