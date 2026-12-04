"""Client for the Nuke-side bridge (newline-delimited JSON over TCP)."""

import itertools
import json
import os
import socket
import threading

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 49512


class NukeError(Exception):
    """A command ran in Nuke and failed."""

    def __init__(self, message, tb=""):
        super().__init__(message)
        self.traceback = tb


class NukeConnectionError(Exception):
    """Nuke is not reachable."""


class NukeClient:
    def __init__(self, host=None, port=None, timeout=None):
        self.host = host or os.environ.get("NUKE_MCP_HOST", DEFAULT_HOST)
        self.port = int(port or os.environ.get("NUKE_MCP_PORT", DEFAULT_PORT))
        # Long by default: a command may be a render that blocks Nuke for minutes.
        self.timeout = float(timeout or os.environ.get("NUKE_MCP_TIMEOUT", 600))
        self._sock = None
        self._file = None
        self._lock = threading.Lock()
        self._ids = itertools.count(1)

    def _connect(self):
        try:
            s = socket.create_connection((self.host, self.port), timeout=5)
        except OSError as e:
            raise NukeConnectionError(
                f"Nuke is not reachable on {self.host}:{self.port} ({e}). Is Nuke open with "
                "the bridge running (Nuke menu bar > MCP > Start Server)?"
            ) from None
        s.settimeout(self.timeout)
        self._sock, self._file = s, s.makefile("rwb")

    def close(self):
        for x in (self._file, self._sock):
            try:
                if x:
                    x.close()
            except OSError:
                pass
        self._sock = self._file = None

    def _roundtrip(self, payload):
        if self._file is None:
            self._connect()
        self._file.write(payload)
        self._file.flush()
        line = self._file.readline()
        if not line:
            raise ConnectionResetError("bridge closed the connection")
        return line

    def call(self, cmd, **params):
        """Run a bridge command and return its result (raises NukeError on failure)."""
        rid = next(self._ids)
        payload = json.dumps({"id": rid, "cmd": cmd, "params": params}).encode() + b"\n"
        with self._lock:
            try:
                line = self._roundtrip(payload)
            except socket.timeout:
                self.close()
                raise NukeConnectionError(
                    f"timed out after {self.timeout:.0f}s waiting for Nuke (busy or a modal "
                    "dialog open?)"
                ) from None
            except (OSError, ConnectionError):
                # Stale connection (Nuke restarted / bridge reloaded): retry once.
                self.close()
                try:
                    line = self._roundtrip(payload)
                except NukeConnectionError:
                    raise
                except OSError as e:
                    self.close()
                    raise NukeConnectionError(f"lost connection to Nuke: {e}") from None
        resp = json.loads(line)
        if resp.get("ok"):
            return resp.get("result")
        raise NukeError(resp.get("error", "unknown error"), resp.get("traceback", ""))
