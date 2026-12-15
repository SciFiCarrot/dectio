#!/usr/bin/env python3
"""Ruft Vertretungspläne + Infos ab, parst sie und speichert alles in state.json."""

from __future__ import annotations

import base64
from dataclasses import asdict
from datetime import datetime, timezone
import getpass
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
from school_data import DATA
import re
import ssl
import sys
import tempfile
import urllib.request

from school_data import DATA


def clean(text: str) -> str:
  unescaped = html.unescape(text or "")
  return re.sub(r"\s+", " ", (text or "").replace("\xa0", " ")).strip()



def decode_bytes(raw: bytes) -> str:
  try:
    return raw.decode("utf-8")
  except UnicodeDecodeError:
    return raw.decode("windows-1252", errors="replace")


def classify_kind(info: str, substitute: str) -> str:
  low = info.lower()
  if any(k in low for k in DATA.keywords_cancel):
    return "cancel"
  if any(k in low for k in DATA.keywords_exam):
    return "exam"
  if any(k in low for k in DATA.keywords_room):
    return "room"
  if any(k in low for k in DATA.keywords_move):
    return "move"
  if substitute or any(k in low for k in DATA.keywords_ok):
    return "ok"
  return "other"












class PlanHTMLParser(HTMLParser):
  """Parst table.K (Abwesende) und table.k / tbody.k (Vertretungen) aus dem Plan-HTML."""

  def __init__(self) -> None:
    super().__init__()
    self.in_h2 = False
    self.h2_done = False
    self.h2_parts: list[str] = []
    self.all_text: list[str] = []

    self.table_mode: str | None = None  # "absent" (table.K) | "plan" (table.k)
    self.in_tbody_k = False
    self.in_tr = False
    self.cell_tag: str | None = None
    self.cell_parts: list[str] = []

    self.current_th: str = ""
    self.current_tds: list[str] = []
    self.current_class: str = ""

    self.absent: list[dict[str, str]] = []
    self.entries: list[dict[str, str]] = []
    self._seen_entries: set[tuple[str, ...]] = set()
    self._seen_absent: set[tuple[str, str]] = set()

  def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
    attr_dict = dict(attrs)
    classes = set((attr_dict.get("class") or "").split())

    if tag == "h2" and not self.h2_done:
      self.in_h2 = True
      self.h2_parts = []
    elif tag == "table":
      if "K" in classes:
        self.table_mode = "absent"
      elif "k" in classes:
        self.table_mode = "plan"
    elif tag == "tbody" and self.table_mode == "plan" and "k" in classes:
      self.in_tbody_k = True
      self.current_class = ""
    elif tag == "tr" and self.table_mode:
      self.in_tr = True
      self.current_th = ""
      self.current_tds = []
    elif tag in ("th", "td") and self.in_tr:
      self.cell_tag = tag
      self.cell_parts = []

  def handle_endtag(self, tag: str) -> None:
    if tag == "h2" and self.in_h2:
      self.in_h2 = False
      if clean("".join(self.h2_parts)):
        self.h2_done = True
    elif tag in ("th", "td") and self.cell_tag == tag:
      text = clean("".join(self.cell_parts))
      if tag == "th":
        self.current_th = text
      else:
        self.current_tds.append(text)
      self.cell_tag = None
    elif tag == "tr" and self.in_tr:
      self._flush_row()
      self.in_tr = False
    elif tag == "tbody" and self.in_tbody_k:
      self.in_tbody_k = False
    elif tag == "table":
      self.table_mode = None

  def handle_data(self, data: str) -> None:
    self.all_text.append(data)
    if self.in_h2:
      self.h2_parts.append(data)
    if self.cell_tag:
      self.cell_parts.append(data)

  def _flush_row(self) -> None:
    if self.table_mode == "absent":
      if self.current_th:
        periods = self.current_tds[0] if self.current_tds else ""
        key = (self.current_th, periods)
        if key not in self._seen_absent:
          self._seen_absent.add(key)
          self.absent.append({"class": self.current_th, "periods": periods})
    elif self.table_mode == "plan" and self.in_tbody_k:
      if self.current_th:
        self.current_class = self.current_th
      # Kopfzeilen mit <th> und leeren Zellen überspringen
      if self.current_class and not self.current_th and len(self.current_tds) >= 5:
        teacher, period, substitute, room, info = self.current_tds[:5]
        kind = classify_kind(info, substitute)
        key = (self.current_class, period, teacher, substitute, room, info, kind)
        if key not in self._seen_entries:
          self._seen_entries.add(key)
          self.entries.append({
              "class": self.current_class,
              "period": period,
              "teacher": teacher,
              "substitute": substitute,
              "room": room,
              "info": info,
              "kind": kind,
          })

  def result(self) -> dict:
    raw_title = clean("".join(self.h2_parts))
    title = re.sub(r"^Vertretungsplan f(ü|ue)r\s*", "", raw_title, flags=re.I)
    full_text = clean("".join(self.all_text))
    m = re.search(r"erstellt:\s*([\d.]+\s*[\d:]+)", full_text)
    return {
        "title": title,
        "created": m.group(1) if m else "",
        "absent": self.absent,
        "entries": self.entries,
    }


def parse_info_html(html_text: str) -> list[dict]:
  """Extrahiert Ticker-Zeilen aus infos_AULA.html."""
  body_match = re.search(r"<body[^>]*>(.*)</body>", html_text, flags=re.I | re.S)
  body = body_match.group(1) if body_match else html_text
  body = re.sub(r"<(script|style|iframe)[^>]*>.*?</\1>", "", body, flags=re.I | re.S)

  groups: list[dict] = []
  cur: dict | None = None

  for block in re.findall(
      r"<div[^>]*para-border-div[^>]*>.*?</div>|<p[^>]*>.*?</p>",
      body,
      flags=re.I | re.S,
  ):
    is_head = "para-border-div" in block.lower()
    text_with_breaks = re.sub(r"<br\s*/?>", "\n", block, flags=re.I)
    plain = re.sub(r"<[^>]+>", "", text_with_breaks)
    lines = [clean(line) for line in plain.splitlines() if clean(line)]
    if not lines:
      continue

    if is_head:
      col_match = re.search(r"color:\s*([^;\"']+)", block, flags=re.I)
      col = clean(col_match.group(1)) if col_match else ""
      if col.lower() in DATA.ignored_info_colors:
        col = ""
      cur = {"heading": " ".join(lines), "color": col, "lines": []}
      groups.append(cur)
    else:
      if cur is None:
        cur = {"heading": "", "color": "", "lines": []}
        groups.append(cur)
      cur["lines"].extend(lines)

  return groups






















def build_headers() -> dict[str, str]:
  headers = {"User-Agent": "Mozilla/5.0 (DectioSync/1.0)"}
  user = os.environ.get("INFOSCREEN_USER")
  if user is None:
    user = input("Benutzername (leer lassen, falls nicht nötig): ").strip()
  password = os.environ.get("INFOSCREEN_PASS")
  if user and password is None:
    password = getpass.getpass("Passwort: ")
  cookie = os.environ.get("INFOSCREEN_COOKIE", "").strip()

  if user:
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    headers["Authorization"] = f"Basic {token}"
  if cookie:
    headers["Cookie"] = cookie
  return headers


def fetch_text(url: str, headers: dict[str, str], ctx: ssl.SSLContext | None) -> str:
  req = urllib.request.Request(url, headers=headers)
  with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
    return decode_bytes(resp.read())


def atomic_write_json(target: Path, payload: dict) -> None:
  target.parent.mkdir(parents=True, exist_ok=True)
  fd, tmp_path = tempfile.mkstemp(dir=target.parent, prefix=".tmp_", suffix=".json")
  try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
      json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, target)
  except Exception:
    if os.path.exists(tmp_path):
      os.unlink(tmp_path)
    raise








def sync(
    output_file: Path = Path(DATA.state_file),
    base_url: str | None = None,
    headers: dict[str, str] | None = None,
    ssl_ctx: ssl.SSLContext | None = None,
) -> None:
  resolved_base_url = (
      base_url
      or os.environ.get("INFOSCREEN_URL")
      or input("Basis-URL (Ordner, der 'daten/' enthält): ").strip()
  )
  if not resolved_base_url.endswith("/"):
    resolved_base_url += "/"
  resolved_headers = headers if headers is not None else build_headers()


  ctx = None
  if "--ignore-cert" in sys.argv or os.environ.get("INFOSCREEN_INSECURE") == "1":
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

  headers = build_headers()
  errors: list[str] = []

  def load_plan(rel_path: str) -> dict:
    try:
      html = fetch_text(base_url + rel_path.lstrip("/"), headers, ctx)
      parser = PlanHTMLParser()
      parser.feed(html)
      return parser.result()
    except Exception as exc:
      errors.append(f"{rel_path}: {exc}")
      return {"title": "", "created": "", "absent": [], "entries": []}

  today_plan = load_plan(DATA.plan_left_path)
  tomorrow_plan = load_plan(DATA.plan_right_path)

  try:
    info_html = fetch_text(base_url + DATA.info_path.lstrip("/"), headers, ctx)
    ticker = parse_info_html(info_html)
  except Exception as exc:
    errors.append(f"{DATA.info_path}: {exc}")
    ticker = []

  state = {
      "meta": {
          "fetched_at": datetime.now(timezone.utc).astimezone().isoformat(),
          "errors": errors,
      },
      "config": asdict(DATA),
      "plans": {
          "today": today_plan,
          "tomorrow": tomorrow_plan,
      },
      "ticker": ticker,
  }

  atomic_write_json(output_file, state)
  print(f"Gespeichert in {output_file} (Fehler: {len(errors)})")


if __name__ == "__main__":
  sync()