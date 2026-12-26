# Security policy

## Reporting a vulnerability

Report privately through GitHub's private vulnerability reporting, which is enabled for this repository: open https://github.com/phbui/watch-until/security/advisories/new and describe what you found. Do not open a public issue for a vulnerability. You will get a first reply within 14 days. A fix or a documented workaround follows in the next release, and the advisory is published when the fix lands.

## Supported versions

The `main` branch and the most recent tagged release receive fixes. Older tags do not.

## What this software does on your machine

1. **Probes and the notify command are shell commands.** Each one runs with `bash -c` and your permissions, every `--interval` seconds for a probe. Never build one from text you do not trust, such as a file name or a web page.
2. **Records and logs are plain files.** A record holds the id, the note, the state and the last detail line, which can quote the output of a probe. A detached watcher also writes a log. They are in `$WATCH_UNTIL_DIR`, by default `~/.local/state/watch-until`, with the permissions your umask gives. Keep secrets out of notes and probe output.
3. **The options are visible to other users.** A command line, probes included, can be read in the process list of the machine. Put a secret in a file that the probe reads, not in the probe.
4. **It opens no network connection.** A probe or a notify command that you write may do so.

## Scope

In scope: `bin/watch-until` and the package on PyPI. Out of scope: the commands that you give it, bash, Python and the operating system.
