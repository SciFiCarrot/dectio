#!/usr/bin/env python3
"""Zentrale Datenbasis (Single Source of Truth) für den Vertretungsplan / Infoscreen."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path


def load_dotenv(env_path: Path = Path(".env")) -> None:
  """Lädt Schlüssel-Wert-Paare aus .env in os.environ, falls noch nicht gesetzt."""
  if not env_path.is_file():
    return
  for raw_line in env_path.read_text(encoding="utf-8").splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#") or "=" not in line:
      continue
    key, value = line.split("=", 1)
    key = key.strip()
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
      value = value[1:-1]
    os.environ.setdefault(key, value)


# .env vor dem Lesen von Umgebungsvariablen laden
load_dotenv()


@dataclass(frozen=True)
class ScheduleConfig:
  # Endpunkte relativ zur Basis-URL bzw. unter /daten/...
  plan_left_path: str = "daten/ausgabe_links_AULA.html"
  plan_right_path: str = "daten/ausgabe_rechts_AULA.html"
  info_path: str = "daten/infos_AULA.html"

  # Zeit- und Cache-Werte
  lesson_duration_min: int = 45
  bells: tuple[str, ...] = (
      "7:50",
      "8:35",
      "9:35",
      "10:20",
      "11:20",
      "12:05",
      "13:35",
      "14:20",
      "15:05",
      "15:50",
  )
  proxy_cache_seconds: int = 30
  client_refresh_ms: int = 180_000
  stale_after_seconds: int = 15 * 60
  ticker_speed_px_per_sec: int = 80

  # Klassenstruktur: Stufe -> Buchstaben ("" = keine Buchstaben, z. B. Oberstufe)
  klassen_layout: dict[str, str] = None

  # Erkennungsmuster für Änderungstypen (Kleinschreibung)
  keywords_cancel: tuple[str, ...] = ("entfällt",)
  keywords_exam: tuple[str, ...] = ("schulaufgabe",)
  keywords_room: tuple[str, ...] = ("raumänderung",)
  keywords_move: tuple[str, ...] = ("verlegt",)
  keywords_ok: tuple[str, ...] = ("findet statt",)

  # Anzeige- und Kürzungsregeln
  info_heading_container_selector: str = 'div[style*="para-border-div"]'
  ignored_info_colors: tuple[str, ...] = ("windowtext", "black")
  default_port: int = int(os.environ.get("PORT", "8080"))
  state_file: str = os.environ.get("STATE_FILE", "data/state.json")

  def __post_init__(self) -> None:
    if self.klassen_layout is None:
      object.__setattr__(
          self,
          "klassen_layout",
          {
              "5": "ABCD",
              "6": "ABCD",
              "7": "ABCD",
              "8": "ABCD",
              "9": "ABCD",
              "10": "ABCD",
              "11": "",
              "12": "",
              "13": "",
          },
      )

  def to_json(self) -> str:
    return json.dumps(asdict(self), ensure_ascii=False)


DATA = ScheduleConfig()