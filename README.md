# watch-until

[![PyPI](https://img.shields.io/pypi/v/watch-until.svg)](https://pypi.org/project/watch-until/)
[![CI](https://github.com/phbui/watch-until/actions/workflows/ci.yaml/badge.svg?branch=main)](https://github.com/phbui/watch-until/actions/workflows/ci.yaml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](https://github.com/phbui/watch-until/blob/main/LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](#install)
[![Platform: Linux and macOS](https://img.shields.io/badge/platform-linux%20%7C%20macOS-blue.svg)](#install)

**Wait for something in the background and end with one line that says how it ended.** You give it a probe for success, and optionally one for failure and one for progress. It polls them, prints one ending line, returns one exit code for each kind of ending, and leaves a record.

## Why

A script or an agent often starts a job and then polls for its result. A simple loop knows only success. If the job fails, hangs, or the check itself is broken, the loop prints nothing, and nothing is also what it prints while the job is healthy. `watch-until` gives each of those cases its own ending.

## Features

- **Six endings, each with its own exit code.** A job that failed, a job that stopped making progress, a check that cannot answer and a wait that ran out of time all look different. See [Endings](#endings).
- **Broken checks are caught.** A probe that names a missing program ends the watch as `BLIND` when it is armed. See [Broken probes](#broken-probes).
- **It still ends with its line when HUP, INT or TERM stops it.** When the reader of its output has gone, it still writes its record and runs its notify command. [Limits](#limits) names the cases that leave no line.
- **Background use.** `--detach` runs the watcher in its own session, and `status` shows what is armed, overdue, dead or badly ended.
- **Notifications of your choice.** `--notify` runs your command after every ending but `OK`.
- **One file.** It needs bash and the Python standard library.

## Install

It needs bash, `ps`, and Python 3.10 or later. It uses only the Python standard library. It runs on Linux and macOS with bash 3.2 or later. The tests run on Ubuntu with bash 5.3 and on macOS with its own bash 3.2, both with Python 3.12.

Install the command from PyPI with one of these:

```sh
uv tool install watch-until
pipx install watch-until
```

The tool is one file, so a copy on your `PATH` works too:

```sh
mkdir -p ~/.local/bin && install -m 755 bin/watch-until ~/.local/bin/watch-until
```

## Quick start

The first command stands in for a backup that fails after three seconds.

```sh
(sleep 3; echo "error: disk full" > job.log) &
watch-until --id backup --note "nightly backup" --interval 1 --timeout 60 \
  --ok 'test -f backup.done' \
  --fail 'test -f job.log && grep -q error job.log'
echo "exit code $?"
```

```
WATCH backup ARMED timeout=60s interval=1s stall=0s note="nightly backup"
WATCH backup FAIL the --fail probe exited 0 after 3s
exit code 1
```

The number of seconds varies from run to run. In this example it is 3 or 4, because it depends on when the polls fall.

## Endings

| State | Exit code | Meaning |
|---|---|---|
| `OK` | 0 | The `--ok` probe exited 0. |
| `FAIL` | 1 | The `--fail` probe exited 0. |
| `TIMEOUT` | 2 | `--timeout` seconds passed with no other ending. If any polls were blind, the line says how many. |
| `STALL` | 3 | The last line of the `--progress` probe did not change for `--stall` seconds. |
| `BLIND` | 4 | A probe could not answer, so the state of the job is unknown. |
| `ENDED` | 129, 130 or 143 | The watcher was stopped by HUP, INT or TERM, while it was arming or later. [Limits](#limits) names one exception at startup. |

After the watch is armed, most other signals that end the watcher, such as USR1, also give an `ENDED` line, and the exit code is 128 plus the number of the signal. PROF, IO, PWR, STKFLT and KILL end it without a line. An internal error in an armed watch gives an `ENDED` line and exit code 5.

Exit codes 64 and 65 mean that the watch was refused. The reason is on stderr, and there is no ending line. Exit code 64 is a usage error, an id that is already armed, or a record that cannot be written. Exit code 65 means that a probe was already true when the watch was armed. In that case the effect is already there or the probe is wrong, so nothing is armed. `--allow-true-at-arm` turns this check off.

An id may hold only the letters A to Z in either case, digits, dot, underscore and dash, and it may not start with a dot. Any other id is refused with exit code 64.

`WATCH <id> BEAT` lines come every `--beat` seconds, so a quiet watcher can be told from a dead one. `watch-until --help` lists every option.

## Broken probes

A probe that cannot run must not look like a probe that says "not yet". Exit codes alone do not separate the two. In the command below the missing program makes the variable empty, and the test then exits 1.

```sh
watch-until --id merge --ok '[ "$(jqq -r .state pr.json)" = MERGED ]'
```

```
WATCH merge BLIND --ok probe cannot run: bash: line 1: jqq: command not found
```

Each run of a probe is read by this table:

| Result of the probe | `--ok` | `--fail` | `--progress` |
|---|---|---|---|
| A line on stderr reads like the "command not found" message of a shell, with any exit code | cannot run | cannot run | cannot run |
| Exit 126 or 127 | cannot run | cannot run | cannot run |
| No exit within `--probe-timeout` seconds | blind | blind | blind |
| Exit 0 | `OK` | `FAIL` | line is read |
| Exit 1 | not yet | not failed | line is read |
| Any other exit code | blind | not failed | line is read |

Every probe runs once when the watch is armed. A probe that cannot run, or is not valid shell, ends the watch as `BLIND` at once. Later, a poll with a "cannot run" or "blind" result counts as a blind poll, and `--blind-max` blind polls in a row (default 3) end the watch as `BLIND`.

The check reads only the text, so a program that prints such a line itself also counts as a probe that cannot run. Other text on stderr does not make a probe blind, because sound probes print warnings too. The last stderr line of an `--ok` probe that exits 1 is shown in the `BEAT` and `TIMEOUT` lines.

If a probe expects that a command may be missing, silence it with `2>/dev/null` or test for it with `command -v`. `grep` exits 2 when its file does not exist, so write `test -f job.log && grep -q done job.log`.

## Background use and records

`--detach` runs the watcher in its own session and returns once it is armed. The output goes to a log beside the record.

```sh
watch-until --id backup --ok 'test -f backup.done' --detach
watch-until status
watch-until ack merge
watch-until list
```

`status` shows watchers that are armed, more than two minutes past their deadline, dead without a terminal line, or badly ended and not acknowledged. `status --brief` leaves out the healthy ones. `ack` marks an ending as read.

Records are JSON files in `$WATCH_UNTIL_DIR`. The default is `$XDG_STATE_HOME/watch-until`, or `~/.local/state/watch-until` when `XDG_STATE_HOME` is not set.

## Notifications

`--notify CMD`, or the variable `WATCH_UNTIL_NOTIFY`, names a command to run after every ending line but `OK`. It runs even when nobody reads the output any more. The command gets `WATCH_ID`, `WATCH_STATE` and `WATCH_DETAIL` in its environment.

```sh
watch-until --id n --ok 'test -f backup.done' --timeout 1 --interval 1 \
  --notify 'echo "$WATCH_ID $WATCH_STATE: $WATCH_DETAIL" >> endings.txt'
```

A notify command that fails, or runs for more than 60 seconds, is reported on stderr. It does not change the exit code.

## What it does not do

- It does not start, stop or restart the job it watches.
- It does not notify on `OK`.
- It does not restart a watcher after a reboot.
- It does not delete old records.

## Limits

- SIGKILL and a power loss leave no time to print a line. The record of an armed watch stays armed, and `status` shows it as `ENDED-UNREPORTED`.
- A signal in the first moment, while the command starts, can end it without a line or a record. In rare cases the exit code is then 1, or the signal is ignored and the watch goes on. A signal other than HUP, INT and TERM ends the command without a line at any time before the watch is armed. So does an internal error, with exit code 1.
- INT does not stop a detached watcher. HUP and TERM do.
- The "command not found" check reads the English messages of bash, dash, ash and zsh. In another language, or when the probe hides its stderr, only exit codes 126 and 127 are seen.
- A probe that runs but asks the wrong question is not detected.
- Probes run one after another, so an ending can come late by the time the probes take.
- Probes have no terminal and no standard input.
- Two watchers can both start with the same id when the second is armed while the first still runs its first probes. The later one then takes over the record.

## Security

Probes and the notify command run in a shell with your permissions. [SECURITY.md](https://github.com/phbui/watch-until/blob/main/SECURITY.md) lists what the tool runs and stores on your machine, and how to report a vulnerability privately.

## Contributing

Issues and pull requests are welcome. [CONTRIBUTING.md](https://github.com/phbui/watch-until/blob/main/CONTRIBUTING.md) says how to run the tests and what a good change looks like.

```sh
python3 -m pytest -q
```

## Licence and citation

Apache-2.0, in [LICENSE](https://github.com/phbui/watch-until/blob/main/LICENSE). [CITATION.cff](https://github.com/phbui/watch-until/blob/main/CITATION.cff) gives the citation for this software, and [CHANGELOG.md](https://github.com/phbui/watch-until/blob/main/CHANGELOG.md) tracks releases.

**AI assistance.** Written with Claude Code under my direction.
