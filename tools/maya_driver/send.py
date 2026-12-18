"""Send Python to the Maya that start.py opened, and get back what happened.

Usage:
  send.py file.py        run a file
  send.py -c "code"      run a string
  send.py                run code from stdin
Prints Maya's printed output and the last expression's value. On an error, prints the traceback
to stderr and exits with 1. Exits with 2 when no Maya is listening.
"""

import base64
import json
import socket
import sys
from pathlib import Path

PORT = 7001


class MayaUnreachable(ConnectionError):
    pass


def send(code, port=PORT, timeout=300):
    encoded = base64.b64encode(code.encode("utf-8")).decode("ascii")
    try:
        with socket.create_connection(("localhost", port), timeout=timeout) as conn:
            conn.sendall(f'__import__("maya_side").run("{encoded}")'.encode("ascii"))
            raw = b""
            while not raw.endswith(b"\x00"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                raw += chunk
    except OSError as error:
        raise MayaUnreachable(f"no Maya listening on port {port}: {error}") from error
    text = raw.rstrip(b"\x00").decode("utf-8").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise MayaUnreachable(f"unexpected reply from Maya: {text!r}") from error


def main(argv):
    if argv[:1] == ["-c"]:
        code = argv[1]
    elif argv:
        code = Path(argv[0]).read_text(encoding="utf-8")
    else:
        code = sys.stdin.read()
    try:
        reply = send(code)
    except MayaUnreachable as error:
        print(error, file=sys.stderr)
        return 2
    if reply["stdout"]:
        print(reply["stdout"], end="")
    if reply["result"] is not None:
        print(reply["result"])
    if not reply["ok"]:
        print(reply["traceback"], end="", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
