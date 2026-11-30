import argparse
from pathlib import Path

from app.guide.delivery import workbench_server


def with_readiness(handler):
    class ReadyHandler(handler):
        def do_GET(self):
            if self.path == "/health":
                self._send_json(200, {"status": "ready"})
                return
            super().do_GET()

    return ReadyHandler


def main():
    parser = argparse.ArgumentParser(description="Start the spoken-guide workbench")
    parser.add_argument("--host", choices=["127.0.0.1"], required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--database", type=Path, default=Path("workbench.sqlite3"))
    options = parser.parse_args()
    with workbench_server(options.database, options.port) as server:
        server.RequestHandlerClass = with_readiness(server.RequestHandlerClass)
        print(f"Workbench listening at http://{options.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
