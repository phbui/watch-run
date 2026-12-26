# Changelog

All notable changes to `watch-until`. The version in `pyproject.toml` and in `CITATION.cff` matches the newest entry.

## 0.1.1, 2026-12-26

The documentation is extended. The tool does not change.

- The README has sections for the reason, the features, the security notes and the citation.
- The repository has a changelog, a contributing guide, a security policy, a code of conduct, a citation file and templates for issues and pull requests.

## 0.1.0, 2026-12-26

The first version on PyPI.

- `watch-until` waits for something in the background and ends with one line that says how the wait ended. `OK`, `FAIL`, `TIMEOUT`, `STALL`, `BLIND` and `ENDED` each have their own exit code.
- A probe that cannot run ends the watch as `BLIND`.
- `--detach` runs the watcher in its own session. `status`, `list` and `ack` read the records it leaves.
- `--notify` runs a command of your choice after every ending but `OK`.
