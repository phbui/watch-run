# watch-run

`watch-run` waits for something in the background and ends with one line that says how the wait ended. It still ends that way when HUP, INT or TERM stops it. When the reader of its output has gone, it still writes its record and runs its notify command. [Limits](#limits) names the cases that leave no line.

## The problem

A script or an agent often starts a job and then polls for its result. A simple loop knows only success. If the job fails, hangs, or the check itself is broken, the loop prints nothing, and nothing is also what it prints while the job is healthy.

`watch-run` has a separate ending and exit code for a job that failed, a job that stopped making progress, a check that cannot answer, and a wait that ran out of time. It also writes a record, so an ending is not lost when nobody was reading the output.

## Install

It needs bash, `ps`, and Python 3.10 or later. It uses only the Python standard library. It is written for Linux and macOS, and for bash 3.2 or later. So far it has been tested on Linux with bash 5.2 only, not on macOS and not with bash 3.2.

The package is named `watch-until`, because `watch-run` on PyPI is an unrelated project. The command is `watch-run`. The package is not on PyPI, so install it from a checkout with one of these commands:

```sh
uv tool install .
pipx install .
```

The tool is one file, so a copy on your `PATH` works too:

```sh
mkdir -p ~/.local/bin && install -m 755 bin/watch-run ~/.local/bin/watch-run
```

## Example

The first command stands in for a backup that fails after three seconds.

```sh
(sleep 3; echo "error: disk full" > job.log) &
watch-run --id backup --note "nightly backup" --interval 1 --timeout 60 \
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

`WATCH <id> BEAT` lines come every `--beat` seconds, so a quiet watcher can be told from a dead one. `watch-run --help` lists every option.

## Broken probes

A probe that cannot run must not look like a probe that says "not yet". Exit codes alone do not separate the two. In the command below the missing program makes the variable empty, and the test then exits 1.

```sh
watch-run --id merge --ok '[ "$(jqq -r .state pr.json)" = MERGED ]'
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
watch-run --id backup --ok 'test -f backup.done' --detach
watch-run status
watch-run ack merge
watch-run list
```

`status` shows watchers that are armed, more than two minutes past their deadline, dead without a terminal line, or badly ended and not acknowledged. `status --brief` leaves out the healthy ones. `ack` marks an ending as read.

Records are JSON files in `$WATCH_RUN_DIR`. The default is `$XDG_STATE_HOME/watch-run`, or `~/.local/state/watch-run` when `XDG_STATE_HOME` is not set.

## Notifications

`--notify CMD`, or the variable `WATCH_RUN_NOTIFY`, names a command to run after every ending line but `OK`. It runs even when nobody reads the output any more. The command gets `WATCH_ID`, `WATCH_STATE` and `WATCH_DETAIL` in its environment.

```sh
watch-run --id n --ok 'test -f backup.done' --timeout 1 --interval 1 \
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

## Tests

```sh
python3 -m pytest -q
```

## License

Apache-2.0
