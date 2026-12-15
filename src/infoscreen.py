#!/usr/bin/env python3
"""Lokaler Server für den Infoscreen.

- liefert die eingebaute Infoscreen-Seite (siehe PAGE unten) unter http://localhost:8080 aus
- leitet Anfragen an /daten/... an die echte Website weiter, inkl. Anmeldung

Start:  python3 infoscreen_server.py
Nur Python-Standardbibliothek, keine Installation nötig.

Einstellungen (alles optional, sonst wird beim Start gefragt):
  INFOSCREEN_URL     Adresse des Ordners, in dem "daten/" liegt, z. B. https://beispiel.de/infoscreen/
  INFOSCREEN_USER    Benutzername (HTTP-Basic-Anmeldung)
  INFOSCREEN_PASS    Passwort
  INFOSCREEN_COOKIE  Falls die Seite per Login-Formular arbeitet: Cookie-Wert aus dem Browser
  INFOSCREEN_INSECURE=1 oder Option --ignore-cert: Zertifikatsfehler der Schulseite ignorieren
  PORT               Standard 8080
"""
import base64
import getpass
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PORT = int(os.environ.get("PORT", "8080"))
CACHE_SECONDS = 30

base_url = os.environ.get("INFOSCREEN_URL") or input("Basis-URL (Ordner, der 'daten/' enthält): ").strip()
if not base_url.endswith("/"):
    base_url += "/"

user = os.environ.get("INFOSCREEN_USER")
if user is None:
    user = input("Benutzername (leer lassen, wenn keine Basic-Anmeldung): ").strip()
password = os.environ.get("INFOSCREEN_PASS")
if user and password is None:
    password = getpass.getpass("Passwort: ")

cookie = os.environ.get("INFOSCREEN_COOKIE", "").strip()

upstream_headers = {"User-Agent": "Mozilla/5.0 (Infoscreen)"}
if user:
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    upstream_headers["Authorization"] = "Basic " + token
if cookie:
    upstream_headers["Cookie"] = cookie

PAGE = r"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Infoscreen</title>
<style>
:root{--bg:#0e1a2b;--panel:#15243a;--tile:#1c3150;--ink:#f1f5fa;--mute:#8fa3bb;--line:#263a55;
  --cancel:#ff6b5e;--room:#ffbf47;--exam:#b894ff;--move:#55b7ff;--ok:#49d49b;--none:#6f819a}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%;overflow:hidden}
body{background:var(--bg);color:var(--ink);font-family:system-ui,"Segoe UI",Roboto,Arial,sans-serif;
  display:grid;grid-template-columns:1fr;grid-template-rows:auto minmax(0,1fr) auto;gap:12px;padding:12px}
.tabs{grid-column:1/-1;display:flex;gap:6px}
.tabs button{font:inherit;font-size:clamp(13px,1.1vw,19px);font-weight:600;color:var(--mute);background:var(--panel);border:0;border-radius:999px;padding:.3em 1.1em;cursor:pointer}
.tabs button[aria-pressed=true]{background:var(--move);color:#06203a}
.tabs button:focus-visible{outline:2px solid var(--ink)}
body[data-view="1"],body[data-view="2"]{grid-template-columns:1fr}
body[data-view="1"] #c2,body[data-view="2"] #c1{display:none}
.col{display:flex;flex-direction:column;min-height:0;background:var(--panel);border-radius:12px;overflow:hidden}
.head{padding:12px 16px 10px;border-bottom:1px solid var(--line)}
.top{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.top h1{font-size:clamp(20px,2vw,38px);line-height:1.1}
.badge{font-size:clamp(12px,1vw,18px);font-weight:700;padding:2px 12px;border-radius:999px;background:var(--move);color:#06203a}
.badge.morgen{background:var(--exam)}
.stand{margin-left:auto;color:var(--mute);font-size:clamp(11px,.9vw,16px)}
.sum{display:flex;gap:6px 18px;flex-wrap:wrap;margin-top:8px;font-size:clamp(14px,1.2vw,21px);font-weight:600}
.sum span::before{content:"";display:inline-block;width:.62em;height:.62em;border-radius:50%;margin-right:.4em;background:var(--c)}
.abs{display:flex;flex-wrap:wrap;gap:4px 8px;margin-top:8px;font-size:clamp(12px,1vw,17px);color:var(--mute);align-items:center}
.abs b{color:var(--ink);margin-left:4px}
.fit{flex:1;min-height:0;overflow:hidden;padding:.6em .7em;font-size:16px}
.list{display:flex;flex-direction:column;gap:.45em}
.band{display:grid;gap:.3em}
.cls{display:flex;flex-direction:column;gap:.1em;background:var(--tile);border-radius:.45em;padding:.2em .4em .3em;min-width:0}
.band.wide .cls{flex-direction:row;align-items:center;gap:.6em}
.cls.none{flex-direction:row;align-items:center;gap:.5em;background:rgba(255,255,255,.035)}
.cls.none .name,.cls.none .dash{opacity:.4}
.cls.mine{box-shadow:inset 0 0 0 2px var(--ok)}
.name{font-weight:800;font-size:1.2em;line-height:1.2}
.band.wide .name{min-width:2.3em}
.dash{color:var(--mute)}
.pills{display:flex;flex-wrap:wrap;gap:.3em .4em;flex:1;min-width:0}
.p{display:inline-flex;align-items:baseline;gap:.4em;border-left:.3em solid var(--none);background:rgba(255,255,255,.07);border-radius:.25em;padding:.1em .5em .1em .4em;line-height:1.35}
.p b{font-size:1.1em}
.p s{color:var(--mute)}
.p u{text-decoration:none;font-weight:700;background:rgba(255,255,255,.14);border-radius:.3em;padding:0 .3em}
.p i{color:var(--mute);font-size:.82em}
.p em{font-style:normal;font-weight:700}
.cancel{border-left-color:var(--cancel)}.cancel em{color:var(--cancel)}
.room{border-left-color:var(--room)}
.exam{border-left-color:var(--exam)}.exam i{color:var(--exam)}
.move{border-left-color:var(--move)}
.ok{border-left-color:var(--ok)}
.empty{padding:2em;text-align:center;color:var(--mute);font-size:1.4em}
.bar{grid-column:1/-1;display:flex;align-items:stretch;background:var(--panel);border-radius:12px;overflow:hidden;height:clamp(48px,6.5vh,84px)}
.time{display:flex;align-items:center;gap:.8em;padding:0 1.2em;border-right:1px solid var(--line);white-space:nowrap}
#clock{font-size:clamp(24px,3vw,52px);font-weight:700;font-variant-numeric:tabular-nums;line-height:1}
#date{color:var(--mute);font-size:clamp(12px,1.1vw,19px)}
#ticker{flex:1;overflow:hidden;display:flex;align-items:center;font-size:clamp(16px,1.6vw,28px)}
#track{display:flex;width:max-content;white-space:nowrap;will-change:transform;animation:run linear infinite}
.unit{display:flex;flex:none}
.grp{display:flex;align-items:center;flex:none;padding:0 .4em}
.tag{padding:.05em .6em;margin-right:.6em;border-radius:.4em;font-weight:700;color:#fff;background:var(--room)}
.dot{color:var(--mute);padding:0 .45em}
.sep{color:var(--room)}
@keyframes run{to{transform:translateX(-50%)}}
.head{padding:8px 14px}
.top{gap:6px 16px}
.top h1{font-size:clamp(18px,1.6vw,30px)}
.sum{margin-top:0}
.blocks{display:grid;gap:1.2em;align-items:start}
.blk{display:flex;flex-direction:column;gap:.18em}
.row{display:grid;grid-template-columns:2.6em repeat(var(--h),minmax(0,1fr));gap:.18em;align-items:stretch;border-radius:.3em}
.row.first{margin-top:.5em}
.row.hdr{color:var(--mute);font-size:.8em}
.row.mine{box-shadow:inset 0 0 0 2px var(--ok)}
.hh{text-align:center}
.lab{font-weight:800;font-size:1.05em;display:flex;align-items:center}
.lab.none{opacity:.4}
.cell{background:rgba(255,255,255,.045);border-radius:.3em;padding:.05em .3em;line-height:1.2;min-height:1.5em;overflow:hidden;font-size:.95em}
.e{margin:.04em 0}
.e b{font-weight:700}
.e u{text-decoration:none;font-weight:700;margin-left:.35em;background:rgba(255,255,255,.16);border-radius:.25em;padding:0 .25em}
.e i{font-style:normal;color:var(--mute);font-size:.8em;margin-left:.35em}
.x{color:var(--cancel);font-weight:800}
.c-cancel{background:rgba(255,107,94,.3)}
.c-exam{background:rgba(184,148,255,.3)}
.c-room{background:rgba(255,191,71,.28)}
.c-move{background:rgba(85,183,255,.28)}
.c-ok{background:rgba(73,212,155,.26)}
.c-none{background:rgba(255,255,255,.1)}
.c-abs{color:var(--mute);font-size:.75em;display:flex;align-items:center;background:repeating-linear-gradient(45deg,rgba(255,255,255,.05) 0 6px,transparent 6px 12px)}
.extras{display:flex;flex-wrap:wrap;gap:.3em 1em;margin-top:.7em}
.xg{display:flex;flex-wrap:wrap;gap:.25em;align-items:center}
.xl{font-weight:800}
[hidden]{display:none!important}
.mx{display:grid;grid-template-columns:repeat(3,auto);gap:.4em 1.1em;justify-content:start;padding-bottom:.6em}
.gp{display:flex;gap:.2em}
.kt{min-width:2.4em;padding:.1em .35em;border-radius:.3em;font-weight:800;text-align:center;line-height:1.3}
.s-cancel{background:repeating-linear-gradient(45deg,#c8392f 0 .45em,#7d241d .45em .9em);color:#fff}
.s-change{background-color:#e0a920;background-image:radial-gradient(rgba(0,0,0,.4) .11em,transparent .16em);background-size:.5em .5em;color:#1b1300}
.s-none{background:#27394e;color:#7f93a8}
.det{display:grid;grid-template-columns:1fr 1fr;gap:.5em .8em;align-items:start}
.it{display:flex;gap:.5em;align-items:flex-start;background:rgba(255,255,255,.05);border-radius:.4em;padding:.3em .4em}
.ls{flex:1;min-width:0}
.ln{display:flex;flex-wrap:wrap;align-items:baseline;gap:.1em .5em;padding:.1em .3em;border-radius:.25em}
.ln.past{opacity:.35}
.ln.now{background:rgba(255,255,255,.14);box-shadow:inset 0 0 0 2px #fff}
.tm{color:var(--mute);font-size:.8em}
.sw{display:inline-block;min-width:1.4em;text-align:center;border-radius:.25em;font-weight:800}
.ln b{font-weight:700}
.ln i{font-style:normal;color:var(--mute);font-size:.85em}
.rest{margin-top:.7em;color:var(--mute);font-size:.9em}
.calm{margin:1em 0;font-size:1.6em;color:var(--ok);font-weight:700}
.pg{color:var(--mute);font-size:clamp(11px,.9vw,16px)}
.col[data-done]{opacity:.55}
body[data-view="both"][data-focus="2"] #days{grid-template-columns:.6fr 1.4fr}
#warn{margin-left:auto;font-weight:700;color:#fff;padding:.2em .8em;border-radius:.4em;background:repeating-linear-gradient(45deg,#c8392f 0 8px,#7d241d 8px 16px)}
#warn:empty{display:none}
#main{display:flex;flex-direction:column;gap:.7em}
#main>*{flex:none}
#days{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start}
body[data-view="1"] #days,body[data-view="2"] #days{grid-template-columns:1fr}
#mx{display:flex;flex-wrap:wrap;gap:.45em 1.5em;align-items:center;background:var(--panel);border-radius:12px;padding:.5em .7em}
.gp{display:flex;gap:.9em}
.cl{display:flex;align-items:center;gap:.2em}
.nm{font-weight:800;min-width:2.1em;text-align:right;padding-right:.15em}
.sq{font-size:.55em;width:1.7em;height:1.9em;border-radius:.3em}
.lg{margin-left:auto;display:flex;gap:1em;align-items:center;font-size:.7em;color:var(--mute)}
.lg span{display:inline-flex;align-items:center;gap:.4em}
.dl{font-weight:800;min-width:2.3em}
.sy{font-weight:800;opacity:.8}
.det{grid-template-columns:repeat(var(--c,2),minmax(0,1fr))}
.calm{color:var(--mute)}
#dbg{position:fixed;left:12px;bottom:84px;z-index:9;background:rgba(0,0,0,.88);color:#fff;font:12px/1.4 monospace;padding:8px 10px;border-radius:8px;max-width:560px}
#dbgi{white-space:pre-wrap;margin-bottom:6px}
#dbg button,#dbg input{font:inherit;margin-right:4px}
#err{position:fixed;bottom:4px;right:10px;font-size:12px;color:var(--cancel)}
</style>
</head>
<body>
<div class="tabs" id="tabs">
  <button data-v="both">Beide Tage</button><button data-v="1" id="t1">Heute</button><button data-v="2" id="t2">Morgen</button><span id="warn"></span>
</div>
<main id="main" class="fit"><div id="mx"></div><div id="days"><section class="col" id="c1"></section><section class="col" id="c2"></section></div></main>
<div class="bar"><div class="time"><div id="clock">--:--</div><div id="date"></div></div><div id="ticker"><div id="track"></div></div></div>
<div id="err"></div>

<script>
const PLANS = [
  { id: 'c1', url: 'daten/ausgabe_links_AULA.html' },
  { id: 'c2', url: 'daten/ausgabe_rechts_AULA.html' }
];
const INFO_URL = 'daten/infos_AULA.html';
const REFRESH_MS = 180000;

const el = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x !== undefined) e.textContent = x; return e; };
const clean = s => (s || '').replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim();

async function load(url){
  const r = await fetch(url + '?t=' + Date.now(), { cache: 'no-store' });
  if (!r.ok) throw new Error(url + ' (' + r.status + ')');
  const b = await r.arrayBuffer();
  try { return new TextDecoder('utf-8', { fatal: true }).decode(b); }
  catch (e) { return new TextDecoder('windows-1252').decode(b); }
}

let lastErr = '';
let lastOk = Date.now();   // letzter erfolgreicher Abruf
const store = {};   // zuletzt geladene Pläne, damit beim Umschalten der Ansicht neu gezeichnet werden kann
// ---- Klassen-Layout: feste Zeilen, immer an derselben Stelle ----
// Stufe: Buchstaben der Klassen ('' = Stufe hat keine Buchstaben, z. B. Oberstufe).
// Neue Klassen, die hier fehlen, werden automatisch einsortiert bzw. unten angehängt.
const KLASSEN = { 5: 'ABCD', 6: 'ABCD', 7: 'ABCD', 8: 'ABCD', 9: 'ABCD', 10: 'ABCD', 11: '', 12: '', 13: '' };
// Eigene Klasse(n) hervorheben: http://localhost:8765/?klasse=7B  (mehrere mit Komma)
const MINE = new Set((new URLSearchParams(location.search).get('klasse') || '').toUpperCase().split(/[,\s]+/).filter(Boolean));

function classRows(groups){
  const key = s => s.replace(/\s+/g, '').toUpperCase();
  const map = new Map(groups.map(g => [key(g.klasse), g]));
  const rows = [], seen = new Set();
  const add = (k, label, grade, letter) => { if (seen.has(k)) return; seen.add(k); rows.push({ key: k, label, grade, letter, g: map.get(k) }); };
  Object.entries(KLASSEN).forEach(([gr, letters]) => {
    if (!letters) add(gr, gr, +gr, '');
    else [...letters].forEach(l => add(gr + l, gr + l, +gr, l));
  });
  const extras = [];
  map.forEach((g, k) => {
    if (seen.has(k)) return;
    const m = k.match(/^(\d+)([A-Z]*)$/);
    if (m) add(k, g.klasse, +m[1], m[2]);                 // unbekannte Klasse, z. B. 7F oder 11A
    else { seen.add(k); extras.push({ key: k, label: g.klasse, grade: 'x', letter: '', g }); }   // z. B. "Wku"
  });
  rows.sort((a, b) => a.grade - b.grade || a.letter.localeCompare(b.letter));
  return rows.concat(extras);
}

function parsePlan(html){
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const title = clean(doc.querySelector('h2')?.textContent).replace(/^Vertretungsplan f(ü|ue)r\s*/i, '');
  const created = (doc.body.textContent.match(/erstellt:\s*([\d.]+\s*[\d:]+)/) || [])[1] || '';
  const absent = [];
  doc.querySelector('table.K')?.querySelectorAll('tr').forEach(tr => {
    const k = clean(tr.querySelector('th')?.textContent), t = clean(tr.querySelector('td')?.textContent);
    if (k) absent.push({ k, t });
  });
  const groups = [];
  doc.querySelector('table.k')?.querySelectorAll('tbody.k').forEach(tb => {
    const klasse = clean(tb.querySelector('th')?.textContent), rows = [];
    tb.querySelectorAll('tr').forEach(tr => {
      const td = [...tr.querySelectorAll('td')].map(x => clean(x.textContent));
      if (td.length >= 5) rows.push({ lehrer: td[0], std: td[1], vertreter: td[2], raum: td[3], info: td[4] });
    });
    if (klasse) groups.push({ klasse, rows });
  });
  return { title, created, absent, groups };
}

function kind(r){
  const i = r.info.toLowerCase();
  if (i.includes('entfällt')) return 'cancel';
  if (i.includes('schulaufgabe')) return 'exam';
  if (i.includes('raumänderung')) return 'room';
  if (i.includes('verlegt')) return 'move';
  if (r.vertreter || i.includes('findet statt')) return 'ok';
  return '';
}
// "Schatz Katja" -> "Schatz", "Dr. Grünauer Sabrina" -> "Grünauer", "von der Lage Foelke" -> "von der Lage"
function short(n){ const t = n.replace(/^Dr\.\s*/, '').split(' '); if (t.length > 1) t.pop(); return t.join(' '); }

function model(d){
  const cnt = { cancel: 0, vert: 0, room: 0, exam: 0 };
  const groups = d.groups.map(g => {
    const pills = [], canc = {};
    g.rows.forEach(r => {
      const k = kind(r), i = r.info.toLowerCase();
      if (k === 'cancel'){                       // Entfälle pro Stunde zusammenfassen
        cnt.cancel++;
        const c = canc[r.std] ||= { t: [], note: '' };
        c.t.push(r.lehrer);
        c.note = clean(shortNote(r.info.replace(/^entfällt,?\s*/i, ''))) || c.note;
      } else {
        if (r.vertreter) cnt.vert++;
        if (i.includes('raumänderung')) cnt.room++;
        if (i.includes('schulaufgabe')) cnt.exam++;
        pills.push({ std: r.std, k, r });
      }
    });
    Object.entries(canc).forEach(([std, c]) => pills.push({ std, k: 'cancel', t: c.t, note: c.note }));
    pills.sort((a, b) => parseInt(a.std) - parseInt(b.std));
    return { klasse: g.klasse, pills };
  });
  return { cnt, groups };
}

// Lange Hinweistexte des Planers verkürzen (spart Platz)
function shortNote(s){
  return s
    .replace(/findet statt\.?/i, '')
    .replace(/raumänderung/i, '')
    .replace(/anstelle Klasse\s+(\S+)\s*\(\d+\.\s*Std\.\)/gi, 'für $1')
    .replace(/(statt|verlegt auf)\s*(?:(Mo|Di|Mi|Do|Fr)\([\d.]+\))?\s*(\d+)\.\s*St\./gi,
             (m, w, d, s) => (/^statt/i.test(w) ? 'statt ' : '\u2192 ') + (d ? d + ' ' : '') + s + '.')
    .replace(/^[\s,.;]+|[\s,;]+$/g, '').trim();
}

function pill(p){
  const e = el('span', 'p ' + p.k);
  e.append(el('b', '', p.std));
  if (p.k === 'cancel'){
    e.append(el('span', '', p.t.join(', ')), el('em', '', 'entfällt'));
    if (p.note) e.append(el('i', '', p.note));
    return e;
  }
  const r = p.r;
  if (r.vertreter) e.append(el('s', '', r.lehrer), el('span', '', '→ ' + short(r.vertreter)));
  else e.append(el('span', '', r.lehrer));
  if (r.raum) e.append(el('u', '', r.raum));
  const n = shortNote(r.info);
  if (n) e.append(el('i', '', n));
  return e;
}

function dayBadge(title){
  const m = title.match(/(\d{1,2})\.(\d{1,2})\.(\d{4})/);
  if (!m) return null;
  const d = new Date(+m[3], +m[2] - 1, +m[1]), t = new Date(); t.setHours(0, 0, 0, 0);
  const diff = Math.round((d - t) / 864e5);
  return diff === 0 ? 'Heute' : diff === 1 ? 'Morgen' : null;
}

// Klingelzeiten: Beginn der Stunden (je 45 Min). Hier anpassen, falls sich etwas ändert.
const BELLS = ['7:50', '8:35', '9:35', '10:20', '11:20', '12:05', '13:35', '14:20', '15:05', '15:50'];
const toMin = s => { const [a, b] = s.split(':'); return +a * 60 + +b; };
const spanOf = x => { const b = BELLS[x - 1]; return b ? [toMin(b), toMin(b) + 45] : null; };
const $ = id => document.getElementById(id);

// ---- Debug-Modus: ?debug in der Adresse oder Taste D; Uhrzeit simulieren mit ?zeit=10:15 ----
let fakeMin = null, lastFit = null, dbgStats = [];
const zp = new URLSearchParams(location.search).get('zeit');
if (zp && /^\d{1,2}:\d{2}$/.test(zp)) fakeMin = toMin(zp);
const nowMin = () => fakeMin != null ? fakeMin : (n => n.getHours() * 60 + n.getMinutes())(new Date());
const dbg = el('div'); dbg.id = 'dbg'; dbg.hidden = !new URLSearchParams(location.search).has('debug');
dbg.innerHTML = '<div id="dbgi"></div><label>Uhrzeit <input type="time" id="dbgt"></label><button id="dbgn">Echtzeit</button><button id="dbgs">Abruf-Fehler simulieren</button><button id="dbgr">Neu laden</button>';
document.body.append(dbg);
function dbgUpdate(){
  if (dbg.hidden) return;
  const t = fakeMin != null ? 'simuliert ' + String(Math.floor(fakeMin / 60)).padStart(2, '0') + ':' + String(fakeMin % 60).padStart(2, '0') : 'echt';
  $('dbgi').textContent = [innerWidth + '\u00d7' + innerHeight + ' px, Ansicht ' + document.body.dataset.view,
    'Schrift ' + (lastFit ? lastFit.f.toFixed(1) : '?') + ' px, Detailspalten ' + (lastFit ? lastFit.c : '?'),
    'Zeit: ' + t, 'Letzter Abruf: ' + new Date(lastOk).toLocaleTimeString('de-DE'), 'Fehler: ' + (lastErr || '\u2013'), ...dbgStats].join('\n');
}
$('dbgt').onchange = e => { fakeMin = e.target.value ? toMin(e.target.value) : null; renderAll(); fitAll(); tick(); };
$('dbgn').onclick = () => { fakeMin = null; $('dbgt').value = ''; renderAll(); fitAll(); tick(); };
$('dbgs').onclick = () => { lastOk = Date.now() - 20 * 60e3; tick(); dbgUpdate(); };
$('dbgr').onclick = () => refresh();

// Eine Zeile pro Änderung: erst die Wirkung (entfällt / Vertretung / Raum), dann Details
function describe(p){
  if (p.k === 'cancel') return { sev: 'cancel', sym: '\u2715', strong: 'entfällt', rest: [p.t.join(' '), p.note].filter(Boolean).join(' \u00b7 ') };
  const r = p.r, n = shortNote(r.info), who = r.vertreter ? short(r.vertreter) : '';
  if (/schulaufgabe/i.test(r.info)) return { sev: 'change', sym: '\u2194', strong: n || 'Schulaufgabe', rest: [who, r.raum && 'Raum ' + r.raum].filter(Boolean).join(' \u00b7 ') };
  if (/raumänderung/i.test(r.info)) return { sev: 'change', sym: '\u2194', strong: 'Raumänderung \u2192 ' + r.raum, rest: [who && 'bei ' + who, n].filter(Boolean).join(' \u00b7 ') };
  if (who) return { sev: 'change', sym: '\u2194', strong: 'Vertretung ' + who, rest: [r.raum && 'Raum ' + r.raum, n].filter(Boolean).join(' \u00b7 ') };
  return { sev: 'change', sym: '\u2192', strong: n ? (n.startsWith('\u2192') ? 'verlegt ' + n : n) : 'geändert', rest: r.lehrer };
}

const normKey = s => s.replace(/\s+/g, '').toUpperCase();
const sevOf = c => c.lines.some(l => l.sev === 'cancel') ? 'cancel' : c.lines.length ? 'change' : 'none';
const dayName = d => dayBadge(d.title) || d.title.replace(/,.*$/, '');

// Pläne -> Zeilen je Klasse (Map: Schlüssel -> { label, lines })
function analyze(d){
  const m = model(d), cls = new Map();
  const get = (k, label) => { if (!cls.has(k)) cls.set(k, { label, lines: [] }); return cls.get(k); };
  m.groups.forEach(g => { const c = get(normKey(g.klasse), g.klasse);
    g.pills.forEach(p => { const x = parseInt(p.std) || 0; c.lines.push({ h: x, std: p.std, sp: x ? spanOf(x) : null, ...describe(p) }); }); });
  d.absent.forEach(a => {
    const n = (a.t.match(/\d+/g) || []).map(Number); if (!n.length) return;
    const s1 = spanOf(n[0]), s2 = spanOf(n[n.length - 1]);
    get(normKey(a.k), a.k).lines.push({ h: n[0], hEnd: n[n.length - 1], std: n[0] + '.\u2013' + n[n.length - 1] + '.', sp: s1 && s2 ? [s1[0], s2[1]] : null, sev: 'change', sym: '\u2194', strong: 'Klasse abwesend', rest: '' });
  });
  cls.forEach(c => c.lines.sort((u, v) => u.h - v.h));
  return { d, cls, isToday: dayBadge(d.title) === 'Heute' };
}

function renderAll(){
  const view = document.body.dataset.view;
  const want = view === '1' ? ['c1'] : view === '2' ? ['c2'] : ['c1', 'c2'];
  const A = {}; want.forEach(id => { if (store[id]) A[id] = analyze(store[id]); });
  const ids = want.filter(id => A[id]), nowM = nowMin();

  // Eine gemeinsame Matrix: pro Klasse ein Kästchen je Tag (links heute, rechts morgen)
  const labels = new Map(); ids.forEach(id => A[id].cls.forEach((c, k) => labels.set(k, c.label)));
  const rows = classRows([...labels.values()].map(l => ({ klasse: l, pills: [] })));
  const mx = $('mx'), gr = new Map(); mx.replaceChildren();
  rows.forEach(r => { if (!gr.has(r.grade)) gr.set(r.grade, []); gr.get(r.grade).push(r); });
  gr.forEach(rs => {
    const gp = el('div', 'gp');
    rs.forEach(r => { const cl = el('div', 'cl'); cl.append(el('span', 'nm', r.label));
      ids.forEach(id => { const c = A[id].cls.get(r.key); cl.append(el('span', 'sq s-' + (c ? sevOf(c) : 'none'))); });
      gp.append(cl); });
    mx.append(gp);
  });
  const lg = el('div', 'lg');
  [['cancel', 'entfällt'], ['change', 'Änderung'], ['none', 'nichts']].forEach(([k, t]) => { const s = el('span'); s.append(el('span', 'sq s-' + k), t); lg.append(s); });
  if (ids.length > 1) lg.append(el('span', '', 'Kästchen: ' + ids.map(id => dayName(A[id].d)).join(' | ')));
  mx.append(lg);

  // Je Tag nur die betroffenen Klassen, nach Stunden sortiert, ohne Farben
  dbgStats = [];
  ['c1', 'c2'].forEach(id => {
    const root = $(id); root.replaceChildren(); delete root.dataset.done;
    const a = A[id]; if (!a) return;
    const d = a.d, b = dayBadge(d.title);
    const tab = $(id === 'c1' ? 't1' : 't2');
    if (tab) tab.textContent = (b ? b + ' \u2013 ' : '') + (d.title.replace(/\d{4}$/, '').trim() || (id === 'c1' ? 'Heute' : 'Morgen'));
    const aff = rows.map(r => ({ r, c: a.cls.get(r.key) })).filter(x => x.c && x.c.lines.length);
    let nc = 0, nch = 0; aff.forEach(x => x.c.lines.forEach(l => l.sev === 'cancel' ? nc++ : nch++));
    dbgStats.push(id + ': ' + aff.length + ' Klassen, ' + nc + ' Entfälle, ' + nch + ' Änderungen, abwesend ' + d.absent.length);

    const head = el('div', 'head'), top = el('div', 'top');
    top.append(el('h1', '', d.title || 'Vertretungsplan'));
    if (b) top.append(el('span', 'badge ' + b.toLowerCase(), b));
    const parts = []; if (nc) parts.push(nc + ' entfallen'); if (nch) parts.push(nch + ' Änderungen');
    if (parts.length) top.append(el('span', 'sum', parts.join(' \u00b7 ')));
    if (d.created) top.append(el('span', 'stand', 'Stand ' + d.created));
    head.append(top);
    const box = el('div');
    if (!aff.length) box.append(el('div', 'calm', 'Keine Änderungen'));
    else {
      const det = el('div', 'det');
      aff.forEach(({ r, c }) => {
        const it = el('div', 'it'), ls = el('div', 'ls');
        it.append(el('div', 'dl', r.label), ls);
        c.lines.forEach(l => {
          const row = el('div', 'ln');
          if (a.isToday && l.sp){ if (l.sp[1] <= nowM) row.classList.add('past'); else if (l.sp[0] <= nowM) row.classList.add('now'); }
          const tm = l.hEnd ? l.std + ' Std' : (l.h ? l.h + '. Std' + (BELLS[l.h - 1] ? ' \u00b7 ' + BELLS[l.h - 1] : '') : l.std);
          row.append(el('span', 'tm', tm), el('span', 'sy', l.sym), el('b', '', l.strong));
          if (l.rest) row.append(el('i', '', l.rest));
          ls.append(row);
        });
        det.append(it);
      });
      box.append(det);
      if (a.isToday && !aff.some(x => x.c.lines.some(l => !l.sp || l.sp[1] > nowM))) root.dataset.done = '1';   // heute nichts mehr offen
    }
    root.append(head, box);
  });
  focusDay();
}
// Wenn heute nichts mehr ansteht, bekommt der zweite Tag mehr Platz
function focusDay(){ const c1 = $('c1'); document.body.dataset.focus = c1 && c1.dataset.done ? '2' : ''; }
function rerender(){ renderAll(); }

// Größte Schriftgröße finden, bei der alles ohne Scrollen sichtbar bleibt
function fit(box, min, max){
  let lo = min, hi = max;
  while (hi - lo > 0.4){
    const mid = (lo + hi) / 2;
    box.style.fontSize = mid + 'px';
    if (box.scrollHeight <= box.clientHeight + 1) lo = mid; else hi = mid;
  }
  box.style.fontSize = lo + 'px';
  return lo;
}
// Alles muss ohne Scrollen sichtbar sein: Detailspalten und Schriftgröße so wählen, dass die Schrift möglichst groß bleibt
function fitAll(){
  const main = $('main');
  let best = { f: 0, c: 2 };
  for (let c = 1; c <= 4; c++){ main.style.setProperty('--c', c); const f = fit(main, 11, 34); if (f > best.f + .3) best = { f, c }; }
  main.style.setProperty('--c', best.c);
  best.f = fit(main, 11, 34);
  lastFit = best;
  dbgUpdate();
}

const SPEED = 80;   // Lauftext-Geschwindigkeit in Pixel pro Sekunde
let groups = [], tickerKey = '';
function buildTicker(){
  const view = document.getElementById('ticker'), track = document.getElementById('track');
  const key = JSON.stringify(groups) + '@' + view.clientWidth;
  if (key === tickerKey) return;           // nur neu aufbauen, wenn sich etwas geändert hat (sonst springt der Text)
  tickerKey = key;
  const list = groups.length ? groups : [{ head: '', lines: ['Keine Infos'], color: '' }];
  const mk = n => {
    const u = el('div', 'unit');
    for (let i = 0; i < n; i++) list.forEach(g => {
      const e = el('span', 'grp');
      if (g.head){ const t = el('span', 'tag', g.head); if (g.color) t.style.background = g.color; e.append(t); }
      g.lines.forEach((l, j) => { if (j) e.append(el('span', 'dot', '\u00b7')); e.append(el('span', 'ln', l)); });
      e.append(el('span', 'sep', '\u25C6'));
      u.append(e);
    });
    return u;
  };
  track.replaceChildren();
  let u = mk(1); track.append(u);
  const w = u.offsetWidth || 1;
  if (w < view.clientWidth){ u = mk(Math.ceil(view.clientWidth / w)); track.replaceChildren(u); }
  track.append(u.cloneNode(true));
  track.style.animationDuration = (u.offsetWidth / SPEED) + 's';
}
// Word-Export: Überschriften sind Absätze im umrandeten Kasten (para-border-div), ihre Textfarbe wird übernommen
function renderInfo(html){
  const doc = new DOMParser().parseFromString(html, 'text/html');
  doc.querySelectorAll('script,style,link,iframe').forEach(n => n.remove());
  const norm = s => s.replace(/\u00a0/g, ' ').replace(/\s+/g, ' ');   // Zeilenumbrüche aus dem Quelltext entfernen
  const out = []; let cur = null;
  const ps = [...doc.body.querySelectorAll('p')];
  if (!ps.length){
    const lines = doc.body.textContent.split('\n').map(x => clean(norm(x))).filter(Boolean);
    if (lines.length) out.push({ head: '', lines, color: '' });
  }
  ps.forEach(p => {
    const isHead = !!p.closest('div[style*="para-border-div"]');
    const col0 = (p.querySelector('[style*="color"]')?.getAttribute('style') || '').match(/(?:^|;)\s*color:\s*([^;]+)/);
    p.querySelectorAll('br').forEach(b => b.replaceWith('\u0001'));
    const lines = norm(p.textContent).split('\u0001').map(clean).filter(Boolean);
    if (!lines.length) return;
    if (isHead){
      let col = col0 ? col0[1].trim() : '';
      if (!col || /windowtext|black/i.test(col) || !CSS.supports('color', col)) col = '';
      cur = { head: lines.join(' '), lines: [], color: col }; out.push(cur);
    } else {
      if (!cur){ cur = { head: '', lines: [], color: '' }; out.push(cur); }
      cur.lines.push(...lines);
    }
  });
  groups = out;
  buildTicker();
}

async function refresh(){
  const errs = [];
  await Promise.all([
    ...PLANS.map(async p => { try { store[p.id] = parsePlan(await load(p.url)); } catch (e) { errs.push(e.message); } }),
    (async () => { try { renderInfo(await load(INFO_URL)); } catch (e) { errs.push(e.message); } })()
  ]);
  lastErr = errs.join(', ');
  renderAll();
  if (!errs.length) lastOk = Date.now();
  document.getElementById('err').textContent = errs.length ? 'Daten evtl. veraltet – Fehler: ' + errs.join(', ') : '';
  fitAll();
}

// Ansicht: beide Tage / nur erster Tag / nur zweiter Tag (Tasten 1, 2, 3)
function setView(v){
  document.body.dataset.view = v;
  document.querySelectorAll('#tabs button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.v === v)));
  try { localStorage.setItem('view', v); } catch (e) {}
  rerender();
  fitAll();
}
document.getElementById('tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) setView(b.dataset.v); });
addEventListener('keydown', e => { if (e.target.tagName === 'INPUT') return; if (e.key === 'd'){ dbg.hidden = !dbg.hidden; dbgUpdate(); return; } const v = { '1': 'both', '2': '1', '3': '2' }[e.key]; if (v) setView(v); });
let startView = 'both';
try { startView = localStorage.getItem('view') || 'both'; } catch (e) {}
setView(['both', '1', '2'].includes(startView) ? startView : 'both');

function tick(){
  const n = new Date();
  if (fakeMin != null) n.setHours(Math.floor(fakeMin / 60), fakeMin % 60);
  const w = document.getElementById('warn'), stale = Date.now() - lastOk > 15 * 60e3;
  w.textContent = stale ? '\u26A0 Daten nicht aktuell \u2013 letzter Abruf ' + new Date(lastOk).toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' }) : '';
  document.getElementById('clock').textContent = n.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit' });
  document.getElementById('date').textContent = n.toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' });
}
tick(); setInterval(tick, 1000);
window.addEventListener('resize', () => { fitAll(); buildTicker(); });
setInterval(() => { rerender(); fitAll(); }, 30000);   // Uhrzeit-abhängige Anzeige (vorbei / jetzt)
buildTicker(); refresh(); setInterval(refresh, REFRESH_MS);
</script>
</body>
</html>
"""

ssl_context = None
if "--ignore-cert" in sys.argv or os.environ.get("INFOSCREEN_INSECURE") == "1":
    ssl_context = ssl.create_default_context()
    ssl_context.check_hostname = False
    ssl_context.verify_mode = ssl.CERT_NONE
    print("Hinweis: Zertifikatsprüfung ist AUS (nur für diese Verbindung zur Schulseite).")

cache = {}  # path -> (zeitpunkt, content_type, bytes)


def fetch(path):
    hit = cache.get(path)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1], hit[2]
    req = urllib.request.Request(base_url + path.lstrip("/"), headers=upstream_headers)
    with urllib.request.urlopen(req, timeout=15, context=ssl_context) as r:
        data = r.read()
        ctype = r.headers.get("Content-Type", "text/html")
    cache[path] = (time.time(), ctype, data)
    return ctype, data


class Handler(BaseHTTPRequestHandler):
    def send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        if ".." in path:
            return self.send(400, "text/plain; charset=utf-8", b"Ungueltiger Pfad")
        if path in ("/", "/index.html", "/infoscreen.html"):
            return self.send(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
        if path.startswith("/daten/"):
            try:
                ctype, data = fetch(path)
                return self.send(200, ctype, data)
            except urllib.error.HTTPError as e:
                hint = " (Anmeldung falsch oder abgelaufen?)" if e.code in (401, 403) else ""
                print(f"[Fehler] {path}: HTTP {e.code}{hint}", file=sys.stderr)
                return self.send(e.code, "text/plain; charset=utf-8", f"Upstream-Fehler {e.code}".encode())
            except Exception as e:  # Netzwerk, Zertifikat, Timeout ...
                print(f"[Fehler] {path}: {e}", file=sys.stderr)
                return self.send(502, "text/plain; charset=utf-8", f"Upstream nicht erreichbar: {e}".encode())
        self.send(404, "text/plain; charset=utf-8", b"Nicht gefunden")

    def log_message(self, fmt, *args):
        pass  # ruhig bleiben; Fehler werden oben ausgegeben


if __name__ == "__main__":
    print(f"Infoscreen läuft auf http://localhost:{PORT}  (beenden mit Strg+C)")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")
