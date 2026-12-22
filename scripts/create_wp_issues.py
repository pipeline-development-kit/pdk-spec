#!/usr/bin/env python3
"""Create one GitHub issue per work package (WP) in the repository that owns it.

The WP rows (milestone, deliverable, dependencies, "done when") are parsed from
the "### Work packages" table in docs/spec.md, so the spec stays the source of
truth. Which repository owns which WP, and which wave it runs in, is hardcoded
below from the spec's "Repositories and toolchain" table, each repository's
AGENTS.md and docs/orchestration.md.

Usage:
    python3 scripts/create_wp_issues.py --dry-run          # print, no gh calls
    python3 scripts/create_wp_issues.py                    # create phase 1 issues
    python3 scripts/create_wp_issues.py --phase2           # create WP29 and WP30
    python3 scripts/create_wp_issues.py --repo pdk-cli     # one repository only

Without --dry-run the script is idempotent: an issue whose exact title already
exists in the target repository (open or closed) is skipped. Missing labels are
created. Requires the GitHub CLI (`gh`), authenticated. Python 3 stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

DEFAULT_ORG = "pipeline-development-kit"
SPEC_PATH = Path(__file__).resolve().parent.parent / "docs" / "spec.md"
MIN_WP_ROWS = 30

PHASE1_REPOS = [
    "pdk-spec",
    "pdk-cli",
    "pdk-synth-github",
    "pdk-constructs",
    "pdk-policy-packs",
    "pdk-action",
    "pdk-templates",
]
PHASE2_REPOS = ["pdk-synth-jenkins", "pdk-cli"]

# Repositories that consume pdk-spec releases through spec.lock and
# `just sync-spec` (every repository except pdk-spec itself).
SPEC_CONSUMERS = set(PHASE1_REPOS) - {"pdk-spec"}

# (repo, wp) -> scope, or None when the repository owns the whole WP.
# A scope is (short label for the title, sentence for the body).
Scope = Optional[Tuple[str, str]]

PHASE1_OWNERSHIP: List[Tuple[str, str, Scope]] = [
    ("pdk-spec", "01", None),
    ("pdk-spec", "03", None),
    ("pdk-spec", "05", ("CI wiring",
                        "Spec side: wire the schema-compat check into pdk-spec CI against "
                        "pdk-spec's own schemas. The checker crate itself is built in pdk-cli.")),
    ("pdk-spec", "28", None),
    ("pdk-cli", "01", None),
    ("pdk-cli", "02", None),
    ("pdk-cli", "04", None),
    ("pdk-cli", "05", ("checker",
                       "The checker crate `pdk-schema-compat` and its 15-case compatibility "
                       "table. Wiring the check into pdk-spec CI is tracked in pdk-spec.")),
    ("pdk-cli", "07", None),
    ("pdk-cli", "08", None),
    ("pdk-cli", "10", None),
    ("pdk-cli", "11", ("analysis",
                       "Analysis passes 1 to 3 in `pdk-analysis`. Tokens and implicit edges "
                       "in the construct library are tracked in pdk-constructs.")),
    ("pdk-cli", "16", None),
    ("pdk-cli", "17", None),
    ("pdk-cli", "19", None),
    ("pdk-cli", "21", None),
    ("pdk-cli", "22", ("diff",
                       "`pdk diff`. The `pdk init` templates are tracked in pdk-templates.")),
    ("pdk-cli", "23", None),
    ("pdk-cli", "27", None),
    ("pdk-synth-github", "01", None),
    ("pdk-synth-github", "09", None),
    ("pdk-synth-github", "12", None),
    ("pdk-synth-github", "13", None),
    ("pdk-synth-github", "14", None),
    ("pdk-synth-github", "15", None),
    ("pdk-constructs", "01", None),
    ("pdk-constructs", "06", None),
    ("pdk-constructs", "11", ("tokens",
                              "Tokens and implicit edges in the construct library (core). "
                              "Analysis passes 1 to 3 are tracked in pdk-cli.")),
    ("pdk-constructs", "20", None),
    ("pdk-constructs", "25", None),
    ("pdk-policy-packs", "01", None),
    ("pdk-policy-packs", "18", None),
    ("pdk-action", "01", None),
    ("pdk-action", "24", None),
    ("pdk-templates", "01", None),
    ("pdk-templates", "22", ("init",
                             "The `pdk init` templates. `pdk diff` is tracked in pdk-cli.")),
    ("pdk-templates", "26", None),
]

PHASE2_OWNERSHIP: List[Tuple[str, str, Scope]] = [
    ("pdk-synth-jenkins", "29", None),
    ("pdk-cli", "30", None),
]

# Waves from docs/orchestration.md. Phase 2 WPs carry no wave label.
WAVES: Dict[Tuple[str, str], int] = {}
for _repo in PHASE1_REPOS:
    WAVES[(_repo, "01")] = 0
WAVES.update({
    ("pdk-spec", "03"): 0, ("pdk-spec", "05"): 0,
    ("pdk-cli", "02"): 0, ("pdk-cli", "04"): 0, ("pdk-cli", "05"): 0, ("pdk-cli", "08"): 0,
    ("pdk-cli", "07"): 1, ("pdk-cli", "10"): 1,
    ("pdk-constructs", "06"): 1, ("pdk-synth-github", "09"): 1,
    ("pdk-cli", "11"): 2, ("pdk-cli", "16"): 2, ("pdk-cli", "17"): 2, ("pdk-cli", "19"): 2,
    ("pdk-constructs", "11"): 2, ("pdk-constructs", "20"): 2,
    ("pdk-synth-github", "12"): 2, ("pdk-synth-github", "13"): 2,
    ("pdk-synth-github", "14"): 2, ("pdk-synth-github", "15"): 2,
    ("pdk-policy-packs", "18"): 2,
    ("pdk-cli", "21"): 3, ("pdk-cli", "22"): 3, ("pdk-cli", "23"): 3, ("pdk-cli", "27"): 3,
    ("pdk-constructs", "25"): 3, ("pdk-action", "24"): 3,
    ("pdk-templates", "22"): 3, ("pdk-templates", "26"): 3, ("pdk-spec", "28"): 3,
})

# The spec section ("## ..." heading in docs/spec.md) each WP implements.
SPEC_SECTIONS: Dict[str, str] = {
    "01": "Repositories and toolchain",
    "02": "Testing strategy",
    "03": "Spec: IR and schema",
    "04": "Spec: IR and schema",
    "05": "Spec: IR and schema",
    "06": "Spec: construct library (jsii)",
    "07": "Spec: synthesiser plugin protocol",
    "08": "Spec: GitHub Actions dialect and synthesiser",
    "09": "Spec: GitHub Actions dialect and synthesiser",
    "10": "Spec: the pdk CLI (lint, fix, upgrade)",
    "11": "Spec: analysis and capabilities",
    "12": "Spec: GitHub Actions dialect and synthesiser",
    "13": "Spec: GitHub Actions dialect and synthesiser",
    "14": "Spec: GitHub Actions dialect and synthesiser",
    "15": "Spec: GitHub Actions dialect and synthesiser",
    "16": "Spec: analysis and capabilities",
    "17": "Spec: Cedar policy engine",
    "18": "Spec: Cedar policy engine",
    "19": "Spec: the pdk CLI (lint, fix, upgrade)",
    "20": "Spec: construct library (jsii)",
    "21": "Spec: the pdk CLI (lint, fix, upgrade)",
    "22": "Spec: the pdk CLI (lint, fix, upgrade)",
    "23": "Spec: the pdk CLI (lint, fix, upgrade)",
    "24": "Spec: pdk-action and MCP server",
    "25": "Standard pipelines",
    "26": "Standard pipelines",
    "27": "Spec: pdk-action and MCP server",
    "28": "Spec: the pdk CLI (lint, fix, upgrade)",
    "29": "Spec: synthesiser plugin protocol",
    "30": "Spec: synthesiser plugin protocol",
}
# Split WPs whose scope sits in a different section from the default.
SPEC_SECTION_OVERRIDES: Dict[Tuple[str, str], str] = {
    ("pdk-constructs", "11"): "Spec: construct library (jsii)",
}

# Branch slugs: the branch is wp-<nn>-<slug>.
SLUGS: Dict[str, str] = {
    "01": "skeleton", "02": "testkit", "03": "ir-schema", "04": "pdk-ir",
    "05": "schema-compat", "06": "constructs-minimum", "07": "plugin-protocol",
    "08": "pdk-yaml", "09": "synth-github-minimum", "10": "synth-command",
    "11": "tokens-implicit-edges", "12": "github-lowering", "13": "permissions",
    "14": "import-actions", "15": "composite-reusable", "16": "capabilities-taint",
    "17": "pdk-policy", "18": "policy-packs", "19": "lint-check-explain",
    "20": "multi-language-parity", "21": "pdk-fix", "22": "diff-init",
    "23": "upgrade", "24": "pdk-action", "25": "patterns", "26": "release-engineering",
    "27": "mcp-server", "28": "docs-site", "29": "jenkins", "30": "plugin-sdk",
}
SLUG_OVERRIDES: Dict[Tuple[str, str], str] = {
    ("pdk-spec", "05"): "schema-compat-ci",
    ("pdk-cli", "05"): "schema-compat",
    ("pdk-cli", "11"): "analysis-passes",
    ("pdk-constructs", "11"): "tokens",
    ("pdk-cli", "22"): "diff",
    ("pdk-templates", "22"): "init-templates",
}

WP01_NOTE = (
    "`spec.lock` stays empty until pdk-spec v0.1.0 is tagged; `just sync-spec` is tested "
    "against a local fixture tarball (no network)."
)
# Dependencies on another repository's part of the same (split) WP, which the
# spec's "Depends on" column cannot express as a WP number.
EXTRA_DEPENDENCIES: Dict[Tuple[str, str], List[str]] = {
    ("pdk-spec", "05"): [
        "WP-05 (pdk-cli: checker): the `pdk-schema-compat` crate must be merged first",
    ],
}

WP05_SPEC_NOTE = (
    "pdk-spec CI consumes `pdk-schema-compat` from a pinned pdk-cli git tag. This runs last "
    "in Wave 0 lane A, after pdk-spec v0.1.0 is tagged and pdk-cli WP05 is merged "
    "(orchestrator decision, 2026-12-22)."
)

WP03_NOTE = (
    "The schemas and subset lint land in pdk-spec; the generated Rust types land in pdk-cli "
    "with WP04 and the generated TypeScript types in pdk-constructs with WP06."
)

DEFINITION_OF_DONE = [
    "Acceptance tests from the package row exist and pass.",
    "New behaviour is pinned by at least one conformance case or snapshot.",
    "Property tests cover any new invariant.",
    "Coverage gates for touched crates and packages still hold.",
    "`just ci` is green locally and in CI.",
    "Docs updated: reference pages, diagnostics codes, examples.",
    "Snapshot changes are explained in commit bodies.",
    "No TODOs without a linked issue.",
]

LABEL_DEFS: Dict[str, Tuple[str, str]] = {
    "work-package": ("0e8a16", "A work package from the pdk specification"),
    "milestone:phase2": ("5319e7", "Phase 2 (Jenkins and public plugin SDK)"),
}
for _m in range(8):
    LABEL_DEFS["milestone:M%d" % _m] = ("1d76db", "Milestone M%d in the pdk specification" % _m)
for _w in range(4):
    LABEL_DEFS["wave:%d" % _w] = ("fbca04", "Wave %d in docs/orchestration.md" % _w)


@dataclass
class WorkPackage:
    wp: str
    milestone: str
    deliverable: str
    depends_on: List[str]
    done_when: str


@dataclass
class Issue:
    repo: str
    wp: str
    title: str
    labels: List[str]
    body: str = field(repr=False)


# ---------------------------------------------------------------- parsing

def _split_row(line: str) -> List[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", inner)]


def parse_work_packages(spec_text: str) -> List[WorkPackage]:
    """Parse the rows of the "### Work packages" table. Raises ValueError on failure."""
    lines = spec_text.splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.strip() == "### Work packages")
    except StopIteration:
        raise ValueError("docs/spec.md has no '### Work packages' heading")

    rows: List[List[str]] = []
    in_table = False
    for line in lines[start + 1:]:
        if line.startswith("#"):
            break
        if line.strip().startswith("|"):
            in_table = True
            rows.append(_split_row(line))
        elif in_table:
            break

    if len(rows) < 2:
        raise ValueError("no table found under '### Work packages'")
    header = [h.lower() for h in rows[0]]
    expected = ["wp", "milestone", "deliverable", "depends on", "done when"]
    if header != expected:
        raise ValueError("unexpected work-package table header: %r" % rows[0])

    packages: List[WorkPackage] = []
    for cells in rows[2:]:
        if len(cells) != 5:
            raise ValueError("malformed work-package row: %r" % cells)
        wp, milestone, deliverable, depends, done = cells
        if not re.fullmatch(r"\d{2}", wp):
            raise ValueError("bad WP number %r" % wp)
        deps = [] if depends.lower() == "none" else re.findall(r"\d{2}", depends)
        packages.append(WorkPackage(wp, milestone, deliverable, deps, done))

    if len(packages) < MIN_WP_ROWS:
        raise ValueError(
            "parsed only %d work-package rows from docs/spec.md, expected at least %d"
            % (len(packages), MIN_WP_ROWS)
        )
    return packages


def spec_headings(spec_text: str) -> List[str]:
    return [l[3:].strip() for l in spec_text.splitlines() if l.startswith("## ")]


# ---------------------------------------------------------------- planning

def _short_repo(repo: str) -> str:
    return repo[4:] if repo.startswith("pdk-") else repo


def milestone_label(milestone: str) -> str:
    m = milestone.strip()
    if m.lower().replace(" ", "") == "phase2":
        return "milestone:phase2"
    if not re.fullmatch(r"M[0-7]", m):
        raise ValueError("unknown milestone %r" % milestone)
    return "milestone:" + m


def owners_of(wp: str) -> List[Tuple[str, Scope]]:
    return [(r, s) for r, w, s in PHASE1_OWNERSHIP + PHASE2_OWNERSHIP if w == wp]


def describe_dependency(dep: str, repo: str) -> str:
    if dep == "01":
        return "WP-01 (repository skeleton; here: the %s WP-01 issue)" % repo
    owners = owners_of(dep)
    if not owners:
        return "WP-%s (owner unknown)" % dep
    parts = []
    for r, s in owners:
        parts.append("%s: %s" % (r, s[0]) if s else r)
    return "WP-%s (%s)" % (dep, "; ".join(parts))


def build_title(wp: WorkPackage, repo: str, scope: Scope) -> str:
    if wp.wp == "01":
        return "WP-01: %s (%s)" % (wp.deliverable, repo)
    if scope:
        base = re.sub(r"\s*\([^()]*\)$", "", wp.deliverable)
        return "WP-%s: %s (%s: %s)" % (wp.wp, base, _short_repo(repo), scope[0])
    return "WP-%s: %s" % (wp.wp, wp.deliverable)


def branch_name(wp: str, repo: str) -> str:
    return "wp-%s-%s" % (wp, SLUG_OVERRIDES.get((repo, wp), SLUGS[wp]))


def build_body(wp: WorkPackage, repo: str, scope: Scope) -> str:
    section = SPEC_SECTION_OVERRIDES.get((repo, wp.wp), SPEC_SECTIONS[wp.wp])
    dep_lines = [describe_dependency(d, repo) for d in wp.depends_on]
    dep_lines += EXTRA_DEPENDENCIES.get((repo, wp.wp), [])
    deps = "\n".join("- " + d for d in dep_lines) if dep_lines else "- none"
    out = [
        "Work package **WP-%s** from the pdk specification, owned by `%s`." % (wp.wp, repo),
        "",
        "**Deliverable:** %s" % wp.deliverable,
        "",
        "**Milestone:** %s" % wp.milestone,
    ]
    if scope:
        out += ["", "**Scope in this repository:** %s" % scope[1]]
    if wp.wp == "01":
        skeleton = "justfile, "
        if repo in SPEC_CONSUMERS:
            skeleton += "`spec.lock` and `just sync-spec`, "
        skeleton += "bootstrap CI workflow with a job named `ci`, `LICENSE` (Apache-2.0), "
        skeleton += "lint gates" if repo in SPEC_CONSUMERS else "a schema and Markdown lint gate"
        out += ["", "**Scope in this repository:** the `%s` skeleton only: %s." % (repo, skeleton)]
    out += [
        "",
        "**Depends on:**",
        deps,
        "",
        "**Done when:** %s" % wp.done_when,
        "",
        "**Spec section:** \"%s\" in `pdk-spec/docs/spec.md` (see also the WP row in "
        "\"Delivery plan and work packages\")." % section,
        "",
        "**Branch:** `%s`" % branch_name(wp.wp, repo),
    ]
    notes = []
    if wp.wp == "01" and repo in SPEC_CONSUMERS:
        notes.append(WP01_NOTE)
    if (repo, wp.wp) == ("pdk-spec", "05"):
        notes.append(WP05_SPEC_NOTE)
    if wp.wp == "03":
        notes.append(WP03_NOTE)
    if notes:
        out += ["", "**Notes:**"] + ["- " + n for n in notes]
    out += ["", "## Definition of done", ""] + ["- [ ] " + d for d in DEFINITION_OF_DONE]
    return "\n".join(out) + "\n"


def build_plan(packages: Sequence[WorkPackage], phase2: bool = False,
               repo_filter: Optional[str] = None) -> List[Issue]:
    by_wp = {p.wp: p for p in packages}
    ownership = PHASE2_OWNERSHIP if phase2 else PHASE1_OWNERSHIP
    issues: List[Issue] = []
    for repo, wpn, scope in ownership:
        if repo_filter and repo != repo_filter:
            continue
        if wpn not in by_wp:
            raise ValueError("WP%s is owned by %s but missing from docs/spec.md" % (wpn, repo))
        wp = by_wp[wpn]
        labels = ["work-package", milestone_label(wp.milestone)]
        if (repo, wpn) in WAVES:
            labels.append("wave:%d" % WAVES[(repo, wpn)])
        issues.append(Issue(repo, wpn, build_title(wp, repo, scope), labels,
                            build_body(wp, repo, scope)))
    return issues


def count_by_repo(issues: Iterable[Issue]) -> "OrderedDict[str, int]":
    counts: "OrderedDict[str, int]" = OrderedDict()
    for i in issues:
        counts[i.repo] = counts.get(i.repo, 0) + 1
    return counts


# ---------------------------------------------------------------- gh

Runner = Callable[[List[str]], str]


def gh_runner(args: List[str]) -> str:
    result = subprocess.run(["gh"] + args, check=True, capture_output=True, text=True)
    return result.stdout


class GitHub:
    def __init__(self, org: str, runner: Runner = gh_runner):
        self.org = org
        self.run = runner

    def _repo(self, repo: str) -> str:
        return "%s/%s" % (self.org, repo)

    def issue_titles(self, repo: str) -> set:
        out = self.run(["issue", "list", "--repo", self._repo(repo), "--state", "all",
                        "--limit", "1000", "--json", "title"])
        return {i["title"] for i in json.loads(out or "[]")}

    def label_names(self, repo: str) -> set:
        out = self.run(["label", "list", "--repo", self._repo(repo), "--limit", "1000",
                        "--json", "name"])
        return {l["name"] for l in json.loads(out or "[]")}

    def create_label(self, repo: str, name: str) -> None:
        color, description = LABEL_DEFS[name]
        self.run(["label", "create", name, "--repo", self._repo(repo), "--color", color,
                  "--description", description])

    def create_issue(self, issue: Issue) -> str:
        args = ["issue", "create", "--repo", self._repo(issue.repo), "--title", issue.title,
                "--body", issue.body]
        for label in issue.labels:
            args += ["--label", label]
        return self.run(args).strip()


def apply_plan(issues: Sequence[Issue], gh: GitHub, out=None) -> Dict[str, int]:
    """Create missing labels and issues. Returns {"created": n, "skipped": n}."""
    out = out or sys.stdout
    created = skipped = 0
    for repo in count_by_repo(issues):
        repo_issues = [i for i in issues if i.repo == repo]
        existing_titles = gh.issue_titles(repo)
        existing_labels = gh.label_names(repo)
        needed = sorted({l for i in repo_issues for l in i.labels})
        for label in needed:
            if label not in existing_labels:
                gh.create_label(repo, label)
                print("%s: created label %s" % (repo, label), file=out)
        for issue in repo_issues:
            if issue.title in existing_titles:
                skipped += 1
                print("%s: skip (exists) %s" % (repo, issue.title), file=out)
                continue
            url = gh.create_issue(issue)
            existing_titles.add(issue.title)
            created += 1
            print("%s: created %s %s" % (repo, issue.title, url), file=out)
    print("Created %d, skipped %d" % (created, skipped), file=out)
    return {"created": created, "skipped": skipped}


def print_plan(issues: Sequence[Issue], org: str, out=None) -> None:
    out = out or sys.stdout
    for issue in issues:
        print("=" * 72, file=out)
        print("Repo:   %s/%s" % (org, issue.repo), file=out)
        print("Title:  %s" % issue.title, file=out)
        print("Labels: %s" % ", ".join(issue.labels), file=out)
        print("-" * 72, file=out)
        print(issue.body, file=out)
    print("=" * 72, file=out)
    for repo, n in count_by_repo(issues).items():
        print("%s: %d" % (repo, n), file=out)
    print("Total: %d" % len(issues), file=out)


# ---------------------------------------------------------------- main

def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="print every issue and the counts; make no gh calls")
    parser.add_argument("--phase2", action="store_true",
                        help="create the phase 2 issues (WP29, WP30) instead of phase 1")
    parser.add_argument("--repo", help="only this repository (for example pdk-cli)")
    parser.add_argument("--org", default=DEFAULT_ORG, help="GitHub organisation")
    parser.add_argument("--spec", type=Path, default=SPEC_PATH, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    known = PHASE2_REPOS if args.phase2 else PHASE1_REPOS
    if args.repo and args.repo not in known:
        parser.error("--repo must be one of: %s" % ", ".join(known))

    try:
        packages = parse_work_packages(args.spec.read_text(encoding="utf-8"))
        issues = build_plan(packages, phase2=args.phase2, repo_filter=args.repo)
    except ValueError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1

    if args.dry_run:
        print_plan(issues, args.org)
        return 0
    try:
        apply_plan(issues, GitHub(args.org))
    except subprocess.CalledProcessError as exc:
        print("error: gh %s failed: %s" % (" ".join(exc.cmd[1:3]), exc.stderr), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
