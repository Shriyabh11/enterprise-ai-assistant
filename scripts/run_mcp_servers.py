"""Start both MCP servers over Streamable HTTP for independent-process deployment."""

from __future__ import annotations

import subprocess
import sys
import time


def main() -> None:
    procs = [
        subprocess.Popen([sys.executable, "-m", "servers.documents.server", "--transport", "streamable-http", "--port", "8101"]),
        subprocess.Popen([sys.executable, "-m", "servers.operations.server", "--transport", "streamable-http", "--port", "8102"]),
    ]
    print("Started documents (8101) and operations (8102) MCP servers. Press Ctrl+C to stop.")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
