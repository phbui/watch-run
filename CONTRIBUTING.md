# Contributing

Issues and pull requests are welcome.

## Before you open a pull request

Run the tests: `python3 -m pytest -q`. They need bash, `ps`, Python 3.10 or later and `pytest`. GitHub runs the same suite on every pull request.

## What a good pull request looks like

It holds one change, with a test for every change in behaviour. The commit message says what changed and why, in plain sentences. The README and `CHANGELOG.md` change with the behaviour they describe.

## What will not be merged

A change that adds a dependency, a network call or data collection will not be merged. The tool stays one file.

## Reporting a bug

Use the bug report template, and paste the command and its output. For a security problem, read `SECURITY.md` and report privately.
