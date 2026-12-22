"""Test-only checks of IR reference rules that the schema does not express.

pdk-analysis owns these checks (E-REF-UNKNOWN); this module only lets the
tests confirm that the conformance fixtures and the IR generator follow the
rule for `output` values:

- without `step`: `job` is another job and `name` one of its job outputs;
- with `step`: `job` is the containing job, `step` an earlier step in it and
  `name` one of that step's outputs.
"""

from __future__ import annotations

from typing import Iterator, List


def _output_values(node, pointer="") -> Iterator:
    if isinstance(node, dict):
        if node.get("kind") == "output" and "job" in node and "name" in node:
            yield pointer, node
        for key, value in node.items():
            yield from _output_values(value, f"{pointer}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _output_values(value, f"{pointer}/{index}")


def output_reference_problems(doc: dict) -> List[str]:
    problems = []
    for si, stack in enumerate(doc.get("stacks", [])):
        for pi, pipeline in enumerate(stack.get("pipelines", [])):
            jobs = pipeline.get("jobs", [])
            job_outputs = {j["id"]: {o["name"] for o in j.get("outputs", [])} for j in jobs}
            base = f"/stacks/{si}/pipelines/{pi}"
            for where, node in _output_values(pipeline.get("triggers", []), base + "/triggers"):
                problems.append(f"{where}: triggers cannot reference outputs")
            for ji, job in enumerate(jobs):
                job_ptr = f"{base}/jobs/{ji}"
                steps = job.get("steps", [])
                job_level = {k: v for k, v in job.items() if k != "steps"}
                for where, node in _output_values(job_level, job_ptr):
                    problems += _check(where, node, job["id"], {}, job_outputs)
                for sti, step in enumerate(steps):
                    earlier = {s["id"]: set(s.get("outputs", [])) for s in steps[:sti]}
                    for where, node in _output_values(step, f"{job_ptr}/steps/{sti}"):
                        problems += _check(where, node, job["id"], earlier, job_outputs)
    return problems


def _check(where, node, job_id, earlier_steps, job_outputs) -> List[str]:
    if "step" in node:
        if node["job"] != job_id:
            return [f"{where}: a step output must name the containing job {job_id!r}"]
        if node["step"] not in earlier_steps:
            return [f"{where}: step {node['step']!r} is not an earlier step of {job_id!r}"]
        if node["name"] not in earlier_steps[node["step"]]:
            return [f"{where}: step {node['step']!r} has no output {node['name']!r}"]
        return []
    if node["job"] == job_id:
        return [f"{where}: a job output reference must name another job"]
    if node["name"] not in job_outputs.get(node["job"], set()):
        return [f"{where}: job {node['job']!r} has no output {node['name']!r}"]
    return []
