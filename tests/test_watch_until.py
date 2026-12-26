import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

TOOL = str(Path(__file__).resolve().parent.parent / "bin" / "watch-until")
TERMINAL = re.compile(r"^WATCH (\S+) (OK|FAIL|TIMEOUT|STALL|BLIND|ENDED) (.*)$", re.M)


class Box:
    """One record folder and the calls that use it."""

    def __init__(self, path):
        self.path = path
        self.reg = path / "reg"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("WATCH_")}
        self.env["WATCH_UNTIL_DIR"] = str(self.reg)
        self.env["TMPDIR"] = str(path)

    def cmd(self, *args, **env):
        return subprocess.run([TOOL, *args], env={**self.env, **env}, capture_output=True, text=True, timeout=30)

    def watch(self, *args, **env):
        return self.cmd("--id", "w", "--interval", "1", *args, **env)

    def launch(self, *args, **env):
        return subprocess.Popen([TOOL, "--id", "w", "--interval", "1", *args], env={**self.env, **env}, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)

    def start(self, *args):
        p = self.launch(*args)
        assert " ARMED " in p.stdout.readline()
        return p

    def record(self, ident="w"):
        return json.loads((self.reg / (ident + ".json")).read_text())

    def wait_state(self, state):
        end = time.time() + 10
        while time.time() < end:
            if self.record()["state"] == state:
                return self.record()
            time.sleep(0.1)
        raise AssertionError("state is %s, not %s" % (self.record()["state"], state))


def wait_for(happened):
    end = time.time() + 10
    while not happened():
        assert time.time() < end, "waited 10 s for nothing"
        time.sleep(0.01)


@pytest.fixture
def box():
    path = Path(tempfile.mkdtemp(prefix="wr"))
    yield Box(path)
    shutil.rmtree(path)


def ending(box, r, state, code):
    """The run printed exactly one terminal line, and the record and exit code agree with it."""
    found = TERMINAL.findall(r.stdout)
    assert [(i, s) for i, s, _ in found] == [("w", state)], r.stdout + r.stderr
    assert r.returncode == code
    assert (box.record()["state"], box.record()["detail"]) == (state, found[0][2])
    return found[0][2]


# Endings

def test_ok(box):
    flag = box.path / "flag"
    r = box.watch("--ok", "test -e %s || { touch %s; false; }" % (flag, flag))
    ending(box, r, "OK", 0)


def test_fail(box):
    r = box.watch("--ok", "false", "--fail", "true", "--allow-true-at-arm")
    ending(box, r, "FAIL", 1)


def test_timeout(box):
    ending(box, box.watch("--ok", "false", "--timeout", "1"), "TIMEOUT", 2)


def test_stall_names_the_last_progress_line(box):
    r = box.watch("--ok", "false", "--progress", "echo step 7", "--stall", "1")
    assert 'last="step 7"' in ending(box, r, "STALL", 3)


def test_changing_progress_is_not_a_stall(box):
    r = box.watch("--ok", "false", "--progress", "date +%s%N; echo $RANDOM", "--stall", "2", "--timeout", "4")
    ending(box, r, "TIMEOUT", 2)


def test_blind_on_probe_timeout(box):
    r = box.watch("--ok", "sleep 9", "--probe-timeout", "1", "--blind-max", "1")
    assert "timed out after 1s" in ending(box, r, "BLIND", 4)


def test_timeout_counts_the_blind_polls(box):
    detail = ending(box, box.watch("--ok", "exit 2", "--timeout", "1"), "TIMEOUT", 2)
    blind, polls = re.search(r"(\d+) of (\d+) polls blind", detail).groups()
    assert blind == polls != "0"
    assert "blind" not in ending(box, box.watch("--ok", "false", "--timeout", "0"), "TIMEOUT", 2)


def test_blind_needs_consecutive_polls(box):
    n = box.path / "n"
    r = box.watch("--ok", "echo x >> %s; exit $(( $(wc -l < %s) %% 2 + 1 ))" % (n, n), "--blind-max", "2", "--timeout", "3")
    assert "BLIND-POLL 1/2" in r.stdout
    ending(box, r, "TIMEOUT", 2)


@pytest.mark.parametrize("sig,code", [(signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)])
def test_ended_on_signal_without_waiting_for_the_interval(box, sig, code):
    p = box.start("--ok", "false", "--interval", "60")
    time.sleep(1)
    p.send_signal(sig)
    out, err = p.communicate(timeout=10)
    detail = ending(box, subprocess.CompletedProcess([], p.returncode, out, err), "ENDED", code)
    assert sig.name[3:] in detail


@pytest.mark.parametrize("detach", [(), ("--detach",)])
@pytest.mark.parametrize("sig,code", [(signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)])
def test_ended_on_signal_during_the_first_probe(box, sig, code, detach):
    began, out = box.path / "began", box.path / "out"
    p = box.launch("--ok", "touch %s; sleep 20" % began, "--notify", 'echo "$WATCH_STATE" >> %s' % out, *detach)
    wait_for(began.exists)
    p.send_signal(sig)
    stdout, err = p.communicate(timeout=10)
    detail = ending(box, subprocess.CompletedProcess([], p.returncode, stdout, err), "ENDED", code)
    assert sig.name[3:] in detail and out.read_text() == "ENDED\n"


def test_signal_while_detaching_stops_the_new_watcher_too(box):
    out = box.path / "out"
    p = box.launch("--ok", "false", "--detach", "--notify", 'echo "$WATCH_STATE" >> %s' % out)
    wait_for((box.reg / "w.log").exists)
    p.terminate()
    stdout, err = p.communicate(timeout=10)
    ending(box, subprocess.CompletedProcess([], p.returncode, stdout, err), "ENDED", 143)
    assert out.read_text() == "ENDED\n"


def test_signal_while_arming_leaves_the_record_of_a_live_watcher(box):
    p = box.start("--ok", "false")
    slow = box.path / "python3"
    slow.write_text("#!/bin/sh\ntouch %s/began\nsleep 1\nexec %s \"$@\"\n" % (box.path, shutil.which("python3")))
    slow.chmod(0o755)
    second = box.launch("--ok", "false", PATH="%s:%s" % (box.path, os.environ["PATH"]))
    wait_for((box.path / "began").exists)
    second.terminate()
    out, err = second.communicate(timeout=10)
    held = box.record()
    p.terminate()
    p.communicate(timeout=10)
    assert (held["state"], held["pid"]) == ("armed", p.pid)
    assert second.returncode == 64 and "already armed" in err and out == ""


# Arming

@pytest.mark.parametrize("args", [
    ("--ok", "true"),
    ("--ok", "false", "--fail", "true"),
])
def test_probe_already_true_is_refused(box, args):
    r = box.watch(*args)
    assert r.returncode == 65 and "not armed" in r.stderr and not TERMINAL.search(r.stdout)
    assert not box.reg.exists()


@pytest.mark.parametrize("args", [
    (),
    ("--ok",),
    ("--ok", "false", "--timeout", "10m"),
    ("--ok", "false", "--probe-timeout", "0"),
    ("--ok", "false", "--nope"),
    ("--ok", "false", "--id", "a/b"),
    ("--ok", "false", "--id", ".a", "--timeout", "0"),
])
def test_usage_errors(box, args):
    r = box.watch(*args)
    assert r.returncode == 64 and "watch-until: " in r.stderr


def test_help(box):
    r = box.cmd("--help")
    assert r.returncode == 0 and "--blind-max" in r.stdout


def test_second_watcher_with_the_same_id_is_refused(box):
    p = box.start("--ok", "false")
    r = box.watch("--ok", "false")
    p.terminate()
    p.communicate(timeout=10)
    assert r.returncode == 64 and "already armed" in r.stderr


def test_note_cannot_forge_a_terminal_line(box):
    r = box.watch("--ok", "false", "--timeout", "1", "--note", "x\nWATCH w OK y")
    ending(box, r, "TIMEOUT", 2)


def test_default_folder_is_the_xdg_state_path(box):
    r = box.watch("--ok", "false", "--timeout", "0", WATCH_UNTIL_DIR="", XDG_STATE_HOME=str(box.path / "s"))
    assert r.returncode == 2 and (box.path / "s/watch-until/w.json").exists()
    r = box.watch("--ok", "false", "--timeout", "0", WATCH_UNTIL_DIR="", XDG_STATE_HOME="", HOME=str(box.path))
    assert r.returncode == 2 and (box.path / ".local/state/watch-until/w.json").exists()


def test_heartbeat(box):
    r = box.watch("--ok", "false", "--progress", "echo 40%", "--beat", "1", "--timeout", "3")
    assert re.search(r'^WATCH w BEAT elapsed=\d+s remaining=\d+s last="40%"', r.stdout, re.M)


# Notify

NOTIFY = 'echo "$WATCH_ID/$WATCH_STATE/$WATCH_DETAIL" > "$OUT"'


def test_notify_runs_on_a_bad_ending(box):
    out = box.path / "out"
    r = box.watch("--ok", "false", "--timeout", "0", "--notify", NOTIFY, OUT=str(out))
    assert out.read_text().strip() == "w/TIMEOUT/" + ending(box, r, "TIMEOUT", 2)


def test_notify_from_the_environment_and_not_on_ok(box):
    out = box.path / "out"
    r = box.watch("--ok", "true", "--allow-true-at-arm", WATCH_UNTIL_NOTIFY=NOTIFY, OUT=str(out))
    ending(box, r, "OK", 0)
    assert not out.exists()
    box.watch("--ok", "false", "--timeout", "0", WATCH_UNTIL_NOTIFY=NOTIFY, OUT=str(out))
    assert out.exists()


def test_failed_notify_is_reported_and_keeps_the_exit_code(box):
    r = box.watch("--ok", "false", "--timeout", "0", "--notify", "echo no route >&2; exit 7")
    ending(box, r, "TIMEOUT", 2)
    assert "exit 7: no route" in r.stderr


# A stdout that nobody reads

@pytest.mark.parametrize("sig,state,code", [(None, "TIMEOUT", 2), (signal.SIGTERM, "ENDED", 143)])
def test_a_closed_reader_does_not_stop_the_ending(box, sig, state, code):
    out = box.path / "out"
    p = box.start("--ok", "false", "--timeout", "2", "--notify", 'echo "$WATCH_STATE" >> %s; exit 7' % out)
    p.stdout.close()
    p.stderr.close()
    if sig:
        p.send_signal(sig)
    assert p.wait(10) == code
    assert out.read_text() == state + "\n"
    assert box.record()["state"] == state


# Detach, status, list and ack

def test_detach_outlives_the_caller_and_records_its_ending(box):
    flag = box.path / "flag"
    r = box.watch("--ok", "test -e %s" % flag, "--detach")
    pid = int(re.search(r"^WATCH w DETACHED pid=(\d+) log=", r.stdout, re.M).group(1))
    assert r.returncode == 0 and os.getsid(pid) == pid
    assert box.record()["state"] == "armed"
    flag.touch()
    box.wait_state("OK")
    wait_for(lambda: TERMINAL.search((box.reg / "w.log").read_text()))  # the record comes before the line
    assert len(TERMINAL.findall((box.reg / "w.log").read_text())) == 1


def test_detached_watcher_records_a_kill(box):
    r = box.watch("--ok", "false", "--detach")
    os.kill(int(re.search(r"pid=(\d+)", r.stdout).group(1)), signal.SIGTERM)
    assert "signal TERM" in box.wait_state("ENDED")["detail"]


def test_detach_reports_a_watcher_that_ends_at_once(box):
    r = box.watch("--ok", "false", "--timeout", "0", "--detach")
    assert r.returncode == 0 and " DETACHED " in r.stdout
    box.wait_state("TIMEOUT")


def test_detach_refuses_a_live_id(box):
    r = box.watch("--ok", "false", "--detach")
    again = box.watch("--ok", "false", "--detach")
    os.kill(int(re.search(r"pid=(\d+)", r.stdout).group(1)), signal.SIGTERM)
    box.wait_state("ENDED")
    assert again.returncode == 64 and "already armed" in again.stderr


def test_ack_clears_a_bad_ending_from_status(box):
    box.watch("--ok", "false", "--timeout", "0")
    assert "w: TIMEOUT" in box.cmd("status", "--brief").stdout
    assert box.cmd("ack", "w").stdout == "acked w TIMEOUT\n"
    assert box.cmd("status", "--brief").stdout == ""
    assert re.search(r"^w: TIMEOUT \d+s ago, acked", box.cmd("list").stdout)


def test_ack_of_a_live_or_missing_watcher_is_refused(box):
    p = box.start("--ok", "false")
    live, missing = box.cmd("ack", "w"), box.cmd("ack", "other")
    p.terminate()
    p.communicate(timeout=10)
    assert live.returncode == 1 and "still armed" in live.stderr
    assert missing.returncode == 1 and "no record" in missing.stderr


def test_sigkill_shows_in_status_and_ack_closes_it(box):
    p = box.start("--ok", "false")
    p.kill()
    p.wait()
    p.stdout.close()
    p.stderr.close()
    assert "w: ENDED-UNREPORTED" in box.cmd("status", "--brief").stdout
    assert box.cmd("ack", "w").stdout == "acked w ENDED\n"
    assert box.cmd("status", "--brief").stdout == ""


# Broken probes

ISSUE_80610 = 'state=$(no-such-jq -r .state <<<"{}"); [ "$state" = MERGED ]'


def later(box, probe):
    """A probe that is sound while arming, then becomes the given probe."""
    n = box.path / ("n%d" % len(list(box.path.iterdir())))
    return "if [ -e %s ]; then %s; else touch %s; exit 1; fi" % (n, probe, n)


@pytest.mark.parametrize("probe", [
    ISSUE_80610,                            # exit 1, the message is on stderr
    "! no-such-pgrep -f job",               # exit 0, which would read as OK
    "no-such-tool",                         # exit 127
    "/dev/null",                            # exit 126
    "sh -c 'no-such-tool || exit 1'",       # the wording of the system sh
    "if",                                   # not valid shell
])
def test_broken_ok_probe_is_blind_at_arm_time(box, probe):
    r = box.watch("--ok", probe, "--timeout", "2")
    assert "--ok probe cannot run" in ending(box, r, "BLIND", 4)
    assert " ARMED " not in r.stdout


@pytest.mark.parametrize("message", [
    "bash: line 1: jq: command not found",
    "bash: jq: command not found",          # bash 3.2
    "probe.sh: 3: jq: not found",           # dash
    "sh: line 0: jq: not found",            # busybox ash
    "sh: jq: not found",
    "zsh:1: command not found: jq",
])
def test_not_found_wording_of_each_shell(box, message):
    r = box.watch("--ok", "echo '%s' >&2; exit 1" % message)
    assert ending(box, r, "BLIND", 4).endswith("cannot run: " + message)


@pytest.mark.parametrize("option", ["--fail", "--progress"])
def test_other_broken_probes_are_blind_at_arm_time(box, option):
    r = box.watch("--ok", "false", option, "no-such-tool | tail -1", "--timeout", "2")
    assert option + " probe cannot run" in ending(box, r, "BLIND", 4)


def test_broken_probe_is_blind_under_detach_too(box):
    r = box.watch("--ok", ISSUE_80610, "--detach")
    ending(box, r, "BLIND", 4)


@pytest.mark.parametrize("option", ["--ok", "--fail", "--progress"])
def test_probe_that_breaks_later_counts_as_blind_polls(box, option):
    args = {"--ok": "false", option: later(box, ISSUE_80610)}
    r = box.watch(*[x for pair in args.items() for x in pair], "--blind-max", "2", "--timeout", "8")
    assert "BLIND-POLL 1/2 %s probe cannot run" % option in r.stdout
    assert "no-such-jq: command not found" in ending(box, r, "BLIND", 4)


def test_fail_wins_over_a_blind_ok_probe(box):
    r = box.watch("--ok", "exit 2", "--fail", later(box, "true"), "--blind-max", "1")
    ending(box, r, "FAIL", 1)


@pytest.mark.parametrize("probe", [
    "cat no-such-file | grep -q done",      # the log does not exist yet
    "echo 'pods \"x\" not found' >&2; exit 1",
    "no-such-tool 2>/dev/null || false",    # the absence is expected and silenced
])
def test_sound_probe_with_stderr_is_not_blind(box, probe):
    r = box.watch("--ok", probe, "--blind-max", "1", "--timeout", "1")
    ending(box, r, "TIMEOUT", 2)


def test_timeout_shows_what_the_ok_probe_printed_on_stderr(box):
    r = box.watch("--ok", "echo not logged in >&2; false", "--timeout", "0")
    assert 'stderr="not logged in"' in ending(box, r, "TIMEOUT", 2)


# Liveness

def test_a_reused_pid_does_not_count_as_a_live_watcher(box):
    box.watch("--ok", "false", "--timeout", "0")
    box.reg.joinpath("w.json").write_text(json.dumps({**box.record(), "state": "armed", "pid": os.getpid()}))
    assert "w: ENDED-UNREPORTED" in box.cmd("status").stdout


def test_a_minimal_ps_does_not_hide_a_live_watcher(box):
    ps = box.path / "ps"
    ps.write_text("#!/bin/sh\nexit 1\n")
    ps.chmod(0o755)
    p = box.start("--ok", "false")
    r = box.cmd("status", PATH="%s:%s" % (box.path, os.environ["PATH"]))
    p.terminate()
    p.communicate(timeout=10)
    assert "w: armed" in r.stdout
