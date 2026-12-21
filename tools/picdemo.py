"""Talk to the PICdemo02 controller from Python (commands: docs/user_guide.md).

    python tools/picdemo.py <port> status                        # any command, reply printed
    python tools/picdemo.py <port> li GAIN 0 120 5 [settle_s]    # sweep a current, log every reading -> li_GAIN.csv
    python tools/picdemo.py <port> hold                          # one session: type commands; kept alive between them; Ctrl-C stops
    python tools/picdemo.py --selftest                           # checks the reply parser, no board needed

<port> is a serial port (COM5, /dev/ttyACM0) or the network port as host:5025. Over the network the board only
reads and stops until its NET jumper is fitted. With it, a client that starts or sets anything must send a
command at least every 10 s or the board goes to Fault(HostSilent): sweeps and `hold` do that for you; a single
`start` from the command line does not, and another connection that only reads does not either.

As a library:
    from picdemo import Board
    with Board("COM5") as b:
        b.cmd("set GAIN 80"); b.start(); print(b.read()["MON"])

Needs pyserial. Every sweep ends with `stop`, also on an error or Ctrl-C.
"""
import csv
import sys
import threading
import time


def parse_read(line):
    """'MON 1.000 mA, ..., ITEC 0.050 A' -> {'MON': 1.0, ..., 'ITEC': 0.05} (mA, V or A as the board sends)."""
    out = {}
    for item in line.split(","):
        name, value, _unit = item.split()
        out[name] = float(value)
    return out


class Board:
    def __init__(self, port, timeout=2.0, stop_on_exit=True, link=None):
        if link is None:
            import serial                            # only needed with a board
            link = serial.serial_for_url("socket://" + port if ":" in port and "://" not in port else port, baudrate=115200, timeout=timeout)
            link.reset_input_buffer()
        self.s, self.stop_on_exit = link, stop_on_exit

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            if self.stop_on_exit:
                self.cmd("stop")                     # never leave a laser running
        finally:
            self.s.close()

    def cmd(self, line):
        self.s.write((line + "\n").encode())
        reply = self.s.readline().decode(errors="replace").strip()
        if not reply:
            raise TimeoutError("no reply to %r" % line)
        if reply == "?" or reply.startswith("refused"):
            raise ValueError("%r: %s" % (line, reply))
        return reply

    def status(self):
        return self.cmd("status")

    def read(self):
        return parse_read(self.cmd("read"))

    def start(self, timeout=120.0):
        """Start and wait until the cooler has settled and the currents run."""
        self.cmd("start")
        end = time.time() + timeout
        while (st := self.status()) != "Running":
            if st.startswith("Fault") or st == "Off" or time.time() > end:
                raise RuntimeError("not running: " + st)
            time.sleep(0.5)


KEEP_ALIVE = 3.0     # s between commands at most; the board's network watchdog is 10 s


def li(board, channel, lo, hi, step, settle=0.5, path=None):
    """Steps one current, records all readings at each step; returns the rows and writes a CSV.
    A fault or Ctrl-C part-way still writes the rows read so far, then raises."""
    rows, n = [], int(round((hi - lo) / step))
    board.cmd("set %s %g" % (channel, lo))
    board.start()
    try:
        for k in range(n + 1):
            value = lo + k * step
            board.cmd("set %s %g" % (channel, value))
            wait = settle + abs(step) / 150              # the board ramps at about full scale per second
            while wait > KEEP_ALIVE:                     # a long settle must not look like a client that went away
                time.sleep(KEEP_ALIVE); board.status(); wait -= KEEP_ALIVE
            time.sleep(wait)
            st = board.status()
            if st != "Running":
                raise RuntimeError("stopped at %s = %g: %s" % (channel, value, st))
            rows.append(dict({channel: value}, **board.read()))
            print("%s %7.2f  MON %.3f mA  ITEC %.3f A" % (channel, value, rows[-1]["MON"], rows[-1]["ITEC"]))
        board.cmd("set %s 0" % channel)
    finally:
        if rows:
            with open(path or "li_%s.csv" % channel, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader(); w.writerows(rows)
    return rows


class FakeLink:
    """Stands in for the serial port in the self-test: answers like the firmware, MON = 0.01 mA per mA above 10 mA.
    Goes to a fault when GAIN is set to `trip` or more."""
    def __init__(self, trip=float("inf")):
        self.state, self.gain, self.sent, self.reply, self.trip = "Off", 0.0, [], b"", trip

    def write(self, data):
        line = data.decode().strip(); self.sent.append(line)
        w = line.split()
        if w[0] == "start": self.state, r = "Running", "ok"
        elif w[0] == "stop": self.state, r = "Off", "ok"
        elif w[0] == "status": r = self.state
        elif w[0] == "set" and w[1] == "GAIN":
            self.gain, r = float(w[2]), "ok"
            if self.gain >= self.trip: self.state = "Fault(TooHot)"
        elif w[0] == "read":
            mon = 0.01 * max(self.gain - 10, 0) if self.state == "Running" else 0
            r = "MON %.3f mA, MONb 0.000 mA, PD2 0.000 mA, PD3 0.000 mA, PD4 0.000 mA, NTC 1.250 V, MZT2 0.000 V, MZT2b 0.000 V, ITEC 0.100 A" % mon
        else: r = "?"
        self.reply = (r + "\r\n").encode()

    def readline(self):
        return self.reply

    def close(self):
        pass


def selftest():
    r = parse_read("MON 1.000 mA, MONb 0.000 mA, PD2 0.000 mA, PD3 0.000 mA, PD4 0.000 mA, NTC 1.250 V, "
                   "MZT2 -4.000 V, MZT2b -4.000 V, ITEC 0.050 A")
    assert r == {"MON": 1.0, "MONb": 0.0, "PD2": 0.0, "PD3": 0.0, "PD4": 0.0, "NTC": 1.25, "MZT2": -4.0, "MZT2b": -4.0, "ITEC": 0.05}, r
    import os, tempfile
    link = FakeLink()
    with Board(None, link=link) as b:
        rows = li(b, "GAIN", 0, 40, 10, settle=0, path=os.path.join(tempfile.mkdtemp(), "li.csv"))
    assert [r["GAIN"] for r in rows] == [0, 10, 20, 30, 40] and abs(rows[-1]["MON"] - 0.3) < 1e-9, rows
    assert link.sent[-2:] == ["set GAIN 0", "stop"] and link.state == "Off", link.sent      # ends at zero, stopped
    link, path = FakeLink(trip=30), os.path.join(tempfile.mkdtemp(), "li.csv")
    try:
        with Board(None, link=link) as b:
            li(b, "GAIN", 0, 40, 10, settle=0, path=path)
    except RuntimeError:
        pass
    else:
        raise AssertionError("a fault during a sweep must raise")
    with open(path, newline="") as f:
        assert [r["GAIN"] for r in csv.DictReader(f)] == ["0", "10", "20"], "the rows before a fault must be kept"
    assert link.sent[-1] == "stop", link.sent
    try:
        Board(None, link=link).cmd("reboot")
    except ValueError:
        pass
    else:
        raise AssertionError("'?' must raise")
    try:
        import serial  # noqa: F401
    except ImportError:
        print("OK: reply parser, sweep against a fake board, stop at the end (pyserial missing: network link not checked)")
        return
    import socket, threading
    server, far = socket.create_server(("127.0.0.1", 0)), FakeLink()
    def board_side():                                # the fake board behind a TCP port, one line at a time
        conn = server.accept()[0]
        for line in conn.makefile("rb"):
            far.write(line); conn.sendall(far.readline())
    threading.Thread(target=board_side, daemon=True).start()
    with Board("127.0.0.1:%d" % server.getsockname()[1]) as b:
        assert b.status() == "Off" and b.cmd("start") == "ok" and b.read()["NTC"] == 1.25
    assert far.sent == ["status", "start", "read", "stop"], far.sent
    print("OK: reply parser, sweep against a fake board, stop at the end, the same over a network link")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--selftest"]:
        selftest()
    elif a[1:] == ["hold"]:
        with Board(a[0]) as b:                         # stops on the way out
            # One connection for the whole session: the board takes one network client, and only the connection
            # that set something keeps its watchdog quiet.
            lock = threading.Lock()

            def keep():
                while True:
                    time.sleep(KEEP_ALIVE)
                    with lock:
                        b.status()
            threading.Thread(target=keep, daemon=True).start()
            print("commands, one per line (start, set GAIN 50, read, status); an empty line or Ctrl-C stops and ends", flush=True)
            try:
                for line in iter(input, ""):
                    with lock:
                        try:
                            print(b.cmd(line), flush=True)
                        except ValueError as e:        # a typo or a refused command must not end the session and stop the board
                            print(e, flush=True)
            except (KeyboardInterrupt, EOFError):
                pass
    elif len(a) >= 5 and a[1] == "li":
        with Board(a[0]) as b:
            li(b, a[2], float(a[3]), float(a[4]), float(a[5]) if len(a) > 5 else 5.0, float(a[6]) if len(a) > 6 else 0.5)
    elif len(a) >= 2:
        with Board(a[0], stop_on_exit=False) as b:     # a single command, e.g. start, must stay in effect
            print(b.cmd(" ".join(a[1:])))
    else:
        sys.exit(__doc__)
