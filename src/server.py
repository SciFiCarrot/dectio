#!/usr/bin/env python3
"""Lokaler Server für Dectio: liefert state.json und aktualisiert sie regelmäßig."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import ssl
import sys
import threading
import time
from urllib.parse import urlsplit

from school_data import DATA
from sync_state import build_headers, sync

STATE_PATH = Path(DATA.state_file)
INDEX_PATH = Path(__file__).with_name("index.html")
SYNC_INTERVAL_SECONDS = int(os.environ.get("SYNC_INTERVAL_SECONDS", "180"))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = DATA.default_port


class SyncRunner:
  """Führt sync() thread-sicher im Hintergrund ."""

  def __init__(
      self,
      base_url: str,
      headers: dict[str, str],
      ssl_ctx: ssl.SSLContext | None,
  ) -> None:
    self.base_url = base_url
    self.headers = headers
    self.ssl_ctx = ssl_ctx
    self._lock = threading.Lock()
    self._stop = threading.Event()
    self.last_run: float = 0.0
    self.last_error: str = ""

  def run_once(self) -> None:
    if not self._lock.acquire(blocking=False):
      return
    try:
      sync(
          output_file=STATE_PATH,
          base_url=self.base_url,
          headers=self.headers,
          ssl_ctx=self.ssl_ctx,
      )
      self.last_run = time.time()
      self.last_error = ""
    except Exception as exc:
      self.last_error = str(exc)
      print(f"[sync-fehler] {exc}", file=sys.stderr)
    finally:
      self._lock.release()

  def loop(self) -> None:
    self.run_once()
    while not self._stop.wait(SYNC_INTERVAL_SECONDS):
      self.run_once()

  def stop(self) -> None:
    self._stop.set()


def make_handler(runner: SyncRunner):
  class Handler(BaseHTTPRequestHandler):

    def send_bytes(
        self, code: int, content_type: str, body: bytes
    ) -> None:
      self.send_response(code)
      self.send_header("Content-Type", content_type)
      self.send_header("Content-Length", str(len(body)))
      self.send_header("Cache-Control", "no-store")
      self.end_headers()
      self.wfile.write(body)

    def do_GET(self) -> None:
      path = urlsplit(self.path).path

      if path == "/health":
        payload = (
            f'{{"ok": true, "state_file": "{STATE_PATH}", "last_error":'
            f' {runner.last_error!r}}}\n'
        )
        self.send_bytes(200, "application/json; charset=utf-8", payload.encode("utf-8"))
        return

      if path == "/api/state":
        if not STATE_PATH.is_file():
          runner.run_once()
        if not STATE_PATH.is_file():
          self.send_bytes(
              503,
              "application/json; charset=utf-8",
              b'{"error": "state.json noch nicht verfuegbar"}',
          )
          return
        data = STATE_PATH.read_bytes()
        self.send_bytes(200, "application/json; charset=utf-8", data)
        return

      if path in ("/", "/index.html"):
        if not INDEX_PATH.is_file():
            self.send_bytes(
                500, "text/plain; charset=utf-8", b"index.html fehlt"
            )
            return
        self.send_bytes(
            200, "text/html; charset=utf-8", INDEX_PATH.read_bytes()
        )
        return

      self.send_bytes(
          404, "application/json; charset=utf-8", b'{"error": "not found"}'
      )

    def log_message(self, fmt: str, *args) -> None:
      sys.stdout.write(f"[http] {self.address_string()} - {fmt % args}\n")

  return Handler


def main() -> None:
  base_url = (
      os.environ.get("INFOSCREEN_URL")
      or input("Basis-URL (Ordner, der 'daten/' enthält): ").strip()
  )
  if not base_url.endswith("/"):
    base_url += "/"

  ssl_ctx = None
  if "--ignore-cert" in sys.argv or os.environ.get("INFOSCREEN_INSECURE") == "1":
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

  headers = build_headers()
  runner = SyncRunner(base_url=base_url, headers=headers, ssl_ctx=ssl_ctx)

  worker = threading.Thread(target=runner.loop, name="sync-worker", daemon=True)
  worker.start()

  server = ThreadingHTTPServer((HOST, PORT), make_handler(runner))
  print(f"Server läuft auf http://{HOST}:{PORT} (State: {STATE_PATH})")
  try:
    server.serve_forever()
  except KeyboardInterrupt:
    print("\nBeende Server...")
  finally:
    runner.stop()
    server.server_close()


if __name__ == "__main__":
  main()