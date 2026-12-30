## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).

## Project

City Layout Generation (repo folder `city-tool`): a Maya tool that procedurally generates a city from a closed NURBS
curve (the city's outline) and center points, and places the user's own buildings as OpenUSD
assets. It's a portfolio project for a pipeline / Technical Director role at a USD-based studio.

What to build is in `docs/`: the intent comes first, written by the user in their own words,
then a spec derived from it, then a plan with a task list. Nothing gets built before the doc
above it is approved, and each doc is drafted in plan mode. Don't one-shot: work follows the
plan's task list, one task per commit, and stops for the user after each task.

## Branches

Nothing is ever committed on `main`. Each phase gets its own branch, named after its `docs/`
folder: `maya-tool` (M tasks), `usd-export` (U), `cpp-node` (C), `road-meshes` (R), and so on for later phases.
Doc work that isn't part of a phase's tasks (a new spec or plan) gets a `docs-<topic>` branch.
Phases run in parallel, so each branch lives in its own git worktree, and no two sessions
ever share one checkout or switch its branch. Every task commits to its phase's branch and
pushes it, so CI runs there. When the phase's last task is approved and CI is green, the branch
is merged into `main` with `git merge --no-ff`, then `main` is pushed and the branch deleted.
Before that merge, the branch first merges `main` in and passes every check again.

## Feedback loop

Every task is test-first: write the tests, run them and show they fail for the right reason,
then write the code until they pass. After every change, run all four commands below. A task
isn't done while any of them fails, or while CI on GitHub is red. Once a task touches Maya code,
the `mayapy` tests below must pass too, once it touches `cityusd`, the USD tests, and once it
touches `cpp/`, the C++ tests. The current task lists are `docs/maya-tool/plan.md` §4,
`docs/usd-export/plan.md` §4, `docs/cpp-node/plan.md` §4 and `docs/road-meshes/plan.md` §4.

```bash
# once: dev tools in a venv (pinned in requirements-dev.txt)
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt

# after every change
.venv/Scripts/python -m coverage run -m pytest
.venv/Scripts/python -m coverage report        # fails below 100% lines + branches
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .

# once: the same test tools for Maya's Python, into out/mayadeps (Maya's install is never changed)
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" -m pip install --target out/mayadeps -r requirements-dev.txt

# Maya code: tests_maya/ in mayapy, run twice, on the Python node (CITYLAYOUT_NODE=python) and on
# the C++ node, failing below 100% of the Maya-only files across both (by hand; GitHub has no
# Maya). Those files are listed once, as the coverage `omit` in pyproject.toml. Needs the build.
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tools/maya_tests.py

# USD code: tests_usd/ on the USD mayaUSD ships, failing below 100% of cityusd. CI runs the same
# tests on usd-core 25.11 (requirements-usd.txt) in a Python 3.13 job.
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tools/usd_tests.py

# C++ code: build tools pinned in requirements-cpp.txt, compiler Build Tools for Visual Studio 2022.
# The build makes the CLI and, with Maya 2027's devkit here, build/plug-ins/cityLayout.mll, which
# cityLayoutPlugin.py loads in place of the Python node: build before the mayapy tests. CI builds on GCC (with gcovr,
# failing below 100% of cpp/core lines) and MSVC, without the node.
.venv/Scripts/python -m pip install -r requirements-cpp.txt
.venv/Scripts/cmake -S . -B build
.venv/Scripts/cmake --build build --config Release
.venv/Scripts/python -m pytest tests_cpp                  # fails if build/bin/citylayout_cli is missing

# speed: a 500-lot city under 50 ms, in Maya's Python (by hand; GitHub has no Maya)
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_generate.py
# and one live update of it in Maya (generate plus redraw) under 100 ms, for each kind of change
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_maya.py
# and in Maya's own window while the outline grows by half over 5 s (starts and quits Maya)
.venv/Scripts/python bench/bench_window.py

# speed: the C++ core lays out that city (500 lots) under 2 ms and a 5,000-lot one under 20 ms,
# timed inside the Release-built citylayout_cli (by hand)
.venv/Scripts/python bench/bench_cpp.py

# speed: exporting that city with 20 placements to USD under 2 s, on Maya's USD (by hand)
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_usd.py

# Maya driver: check things in the real Maya yourself (see .claude/skills/maya/SKILL.md)
.venv/Scripts/python tools/maya_driver/start.py          # opens Maya with the port
.venv/Scripts/python tools/maya_driver/send.py file.py   # or -c "code", or stdin
.venv/Scripts/python tools/maya_driver/smoke.py          # the driver's own test
```

Never ask the user to test in Maya and paste errors back: use the Maya driver.

The generation logic stays plain Python with no Maya imports, so it's tested outside Maya.
Code that calls `maya.cmds` is tested headless in Maya 2027's Python 3.13:
`"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe"`, which starts Maya with
`maya.standalone.initialize()`. mayaUSD loads there with `cmds.loadPlugin("mayaUsdPlugin")`.

graphify's output, `graphify-out/`, is personal and never committed. Paths that only fit one
machine (such as where graphify is installed) go in `CLAUDE.local.md`, which isn't committed either.
