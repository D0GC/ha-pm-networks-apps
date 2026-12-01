"""Heizperiode / Sommerautomatik.

Betriebsart pm_networks: Die App schaltet ausschließlich eine Freigabe-Entität (Standard
``input_boolean.pm_heizperiode``), die in der Integration PM Klima als
``freigabe_entitaet`` eingetragen ist. on = Heizperiode, off = Sommer.
Thermostate werden nie direkt angesprochen. Die Wirkung (Schalten, Verknüpfung) liegt im
Adapter der Betriebsart (``adapter.heizperiode_anwenden``, ``adapter.freigabe_verknuepft``).

Betriebsart generisch (``adapter.heizperiode_intern``): gleiche Automatik und Einstellungen, der
Zustand ist aber intern (Sommer-Pause der Plananwendung im Adapter). ``heizperiode_entitaet`` wird
nur als Spiegel geschaltet, wenn sie vorhanden und ein input_boolean ist.

Schutz vor versehentlicher Sperre im Winter:

* Feste Modi (heizperiode/sommer) werden bei jeder Prüfung durchgesetzt.
* Automatik: Eine manuelle Umschaltung in HA wird respektiert und als
  ``abweichung`` gemeldet. Steht die Freigabe länger als ``WINTERSCHUTZ_STUNDEN``
  auf aus, obwohl die Automatik Heizperiode ermittelt, wird sie wieder
  eingeschaltet (Winterschutz).
* Ein Schreibbefehl gilt erst als erledigt, wenn der Zustand danach stimmt.
* Die gespeicherte Entscheidung gilt nur für die Entität, zu der sie gehört.
* Die letzte Entscheidung der Automatik (``automatik_entscheidung``, ``automatik_zeit``) wird
  getrennt gespeichert und von festen Modi nicht verändert. Nur sie trägt den Übergangsbereich
  (höchstens ``AUTOMATIK_GUELTIG_TAGE``), nie ein fester Modus oder der Istzustand der Freigabe.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from aiohttp import web

from . import analytics as an
from .adapter import Adapter, adapter_fuer
from .coach.store import CoachStore, jetzt_iso
from .config import Options
from .ha_client import HAClient, HAError
from .steuerung import json_fehler

# Freigabe-Schalter, den „Einrichten“ anlegt, wenn keiner eingetragen oder erkannt ist
STANDARD_FREIGABE = "input_boolean.pm_heizperiode"

_LOGGER = logging.getLogger(__name__)

EINSTELLUNG = "heizperiode"
ZUSTAND = "heizperiode_zustand"
ZUSTAND_INTERN = "heizperiode_intern"
MODI = ("automatik", "heizperiode", "sommer")
STANDARD: dict[str, Any] = {"modus": "automatik", "heizgrenze": 13.0, "hysterese": 2.0, "tage_start": 2, "tage_ende": 3}
GRENZEN: dict[str, tuple[float, float]] = {"heizgrenze": (5, 20), "hysterese": (0, 5), "tage_start": (1, 7), "tage_ende": (1, 7)}
TAGE = 7
MIN_STUNDEN = 12  # Mindestanzahl Stundenwerte für ein gültiges Tagesmittel
INTERVALL = 3600
MITTEL_TTL = 900
BEREIT_WARTEN = 300
WINTERSCHUTZ_STUNDEN = 6
AUTOMATIK_GUELTIG_TAGE = 14  # so lange gilt die letzte Entscheidung der Automatik im Übergangsbereich
HINWEIS_EINRICHTEN = (
    "Die Entität {entitaet} wurde angelegt. Tragen Sie sie einmalig in der Integration PM Klima als Freigabe ein: "
    "Einstellungen → Geräte & Dienste → PM Klima → Konfigurieren → Schritt „Sperre“ → freigabe_entitaet. "
    "Steht die Freigabe beim Verknüpfen auf aus, schaltet die Integration Räume im Modus Auto sofort ab."
)
HINWEIS_SPIEGEL = (
    "Die Entität {entitaet} wurde angelegt. Klima Studio schaltet sie als Spiegel der Heizperiode "
    "(an = Heizperiode, aus = Sommer), zum Beispiel für eigene Automationen. Für die Heizperiode selbst ist sie nicht nötig."
)


# ------------------------------------------------------------------ Einstellungen


def pruefe_einstellungen(body: dict[str, Any], alt: dict[str, Any]) -> dict[str, Any]:
    """Teilmenge validieren und mit den bisherigen Einstellungen zusammenführen."""
    neu = dict(alt)
    fehler: list[str] = []
    unbekannt = set(body) - set(STANDARD)
    if unbekannt:
        fehler.append(f"Unbekannte Felder: {', '.join(sorted(unbekannt))}.")
    if "modus" in body:
        if body["modus"] not in MODI:
            fehler.append("modus muss automatik, heizperiode oder sommer sein.")
        else:
            neu["modus"] = body["modus"]
    for key, (lo, hi) in GRENZEN.items():
        if key not in body:
            continue
        v = body[key]
        ganzzahl = key.startswith("tage_")
        if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
            fehler.append(f"{key} muss eine Zahl sein.")
            continue
        if ganzzahl and not float(v).is_integer():
            fehler.append(f"{key} muss eine ganze Zahl sein.")
            continue
        if not lo <= v <= hi:
            fehler.append(f"{key} muss zwischen {lo:g} und {hi:g} liegen.")
            continue
        neu[key] = int(v) if ganzzahl else round(float(v), 1)
    if fehler:
        raise json_fehler(web.HTTPBadRequest, " ".join(fehler), "ungueltig")
    return neu


def _normalisiere(raw: Any) -> dict[str, Any]:
    out = dict(STANDARD)
    if isinstance(raw, dict):
        try:
            out = pruefe_einstellungen({k: v for k, v in raw.items() if k in STANDARD}, out)
        except web.HTTPException:
            _LOGGER.warning("Gespeicherte Heizperioden-Einstellungen ungültig, verwende Standard")
            out = dict(STANDARD)
    return out


# ------------------------------------------------------------------ Entscheidung


def _fmt(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def _fenster(tagesmittel: list[float | None], n: int) -> list[float] | None:
    werte = tagesmittel[-n:] if len(tagesmittel) >= n else []
    if len(werte) < n or any(v is None for v in werte):
        return None
    return [float(v) for v in werte if v is not None]


def eindeutig(tagesmittel: list[float | None], einst: dict[str, Any]) -> bool | None:
    """True = eindeutiger Beginn, False = eindeutiges Ende, None = weder noch (oder zu wenige Daten)."""
    grenze = float(einst["heizgrenze"])
    ende = grenze + float(einst["hysterese"])
    start_w = _fenster(tagesmittel, int(einst["tage_start"]))
    ende_w = _fenster(tagesmittel, int(einst["tage_ende"]))
    if start_w is not None and all(v < grenze for v in start_w):
        return True
    if ende_w is not None and all(v >= ende for v in ende_w):
        return False
    return None


def _name(aktiv: bool) -> str:
    return "Heizperiode" if aktiv else "Sommer"


def _mitte_regel(tagesmittel: list[float | None], einst: dict[str, Any], vorspann: str) -> tuple[bool, str]:
    """Jüngstes abgeschlossenes Tagesmittel gegen die Mitte des Übergangsbereichs; ohne Daten Heizperiode."""
    mitte = float(einst["heizgrenze"]) + float(einst["hysterese"]) / 2
    juengstes = next((v for v in reversed(tagesmittel) if v is not None), None)
    if juengstes is None:
        return True, f"{vorspann}: keine Tagesmittel der Außentemperatur, im Zweifel Heizperiode."
    if juengstes < mitte:
        return True, f"{vorspann}: Tagesmittel {_fmt(juengstes)} °C unter {_fmt(mitte)} °C, daher Heizperiode."
    return False, f"{vorspann}: Tagesmittel {_fmt(juengstes)} °C nicht unter {_fmt(mitte)} °C, daher Sommer."


def entscheide(
    tagesmittel: list[float | None],
    einst: dict[str, Any],
    automatik: bool | None,
    wechsel: bool = False,
    automatik_veraltet: bool = False,
) -> tuple[bool | None, str]:
    """Automatik-Entscheidung nach Heizgrenztemperatur (Tagesmittel abgeschlossener Tage, älteste zuerst).

    ``automatik`` ist die letzte, noch gültige Entscheidung der Automatik (nie die eines festen Modus
    und nie der Istzustand der Freigabe). Im Übergangsbereich bleibt sie; fehlt sie, gilt die
    Mitte-Regel (jüngstes Tagesmittel unter Heizgrenze + Hysterese/2 = Heizperiode, ohne Daten
    Heizperiode). ``automatik_veraltet`` nur für den Text (vorhanden, aber älter als 14 Tage).

    Rückgabe ``(aktiv, grund)``; ``aktiv`` None = zu wenige Daten, nichts ändern. Beim Wechsel in die
    Automatik (``wechsel``) gibt es immer eine Entscheidung, damit ein fester Modus nicht nachwirkt.
    """
    grenze = float(einst["heizgrenze"])
    ende = grenze + float(einst["hysterese"])
    n_start, n_ende = int(einst["tage_start"]), int(einst["tage_ende"])
    ohne = "letzte Entscheidung der Automatik älter als 14 Tage" if automatik_veraltet else "keine frühere Automatik-Entscheidung"
    if _fenster(tagesmittel, n_start) is None and _fenster(tagesmittel, n_ende) is None:
        if not wechsel:
            return None, "Zu wenige Daten: Für die letzten Tage fehlen Tagesmittel der Außentemperatur."
        if automatik is not None:
            return automatik, f"Zu wenige Daten: letzte Entscheidung der Automatik ({_name(automatik)}) bleibt."
        return _mitte_regel(tagesmittel, einst, f"Zu wenige Daten, {ohne}")
    klar = eindeutig(tagesmittel, einst)
    if klar is True:
        return True, f"Tagesmittel der letzten {n_start} Tage unter der Heizgrenze von {_fmt(grenze)} °C."
    if klar is False:
        return False, f"Tagesmittel der letzten {n_ende} Tage mindestens {_fmt(ende)} °C (Heizgrenze plus Hysterese)."
    if automatik is not None:
        return automatik, f"Übergangsbereich: letzte Entscheidung der Automatik ({_name(automatik)}) bleibt."
    return _mitte_regel(tagesmittel, einst, f"Übergangsbereich, {ohne}")


def tagesmittel_aus_stunden(rows: list[dict[str, Any]], tage: list[date], tz: ZoneInfo) -> list[float | None]:
    """Stündliche Langzeitstatistik (``mean``) je lokalem Kalendertag mitteln."""
    werte: dict[date, list[float]] = {}
    for ts, v in an.stats_to_series(rows, "mean"):
        if v is None:
            continue
        werte.setdefault(datetime.fromtimestamp(ts, tz).date(), []).append(v)
    out: list[float | None] = []
    for tag in tage:
        vals = werte.get(tag) or []
        out.append(round(sum(vals) / len(vals), 1) if len(vals) >= MIN_STUNDEN else None)
    return out


def tagesmittel_aus_historie(series: an.Series, tage: list[date], tz: ZoneInfo) -> list[float | None]:
    """Zeitgewichtetes Tagesmittel aus der Historie (Treppenfunktion)."""
    out: list[float | None] = []
    for tag in tage:
        s = datetime(tag.year, tag.month, tag.day, tzinfo=tz).timestamp()
        e = datetime.combine(tag + timedelta(days=1), datetime.min.time(), tzinfo=tz).timestamp()
        pts = [(s, an.value_at(series, s))] + [(ts, v) for ts, v in series if s < ts < e]
        summe = dauer = 0.0
        for i, (ts, v) in enumerate(pts):
            t_end = pts[i + 1][0] if i + 1 < len(pts) else e
            if v is not None:
                summe += float(v) * (t_end - ts)
                dauer += t_end - ts
        out.append(round(summe / dauer, 1) if dauer >= MIN_STUNDEN * 3600 else None)
    return out


# ------------------------------------------------------------------ Dienst


def _an_aus(state: Any) -> bool | None:
    if state == "on":
        return True
    if state == "off":
        return False
    return None


class Heizperiode:
    """Bewertet die Heizperiode und schaltet die Freigabe-Entität."""

    def __init__(
        self,
        client: HAClient,
        opts: Options,
        store: CoachStore,
        tz: Callable[[], ZoneInfo],
        bereit: Callable[[], bool] | None = None,
        adapter: Adapter | None = None,
    ) -> None:
        self.client = client
        self.opts = opts
        self.adapter = adapter or adapter_fuer(opts, client, store)
        self.store = store
        self._tz = tz
        self._bereit = bereit or (lambda: True)
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._mittel: tuple[float, date, list[date], list[float | None]] | None = None
        self.naechste: datetime | None = None

    @property
    def entitaet(self) -> str:
        # Nichts eingetragen und nichts erkannt: der Schalter, den „Einrichten“ anlegt (Name aus der Integration PM Klima)
        return self.opts.heizperiode_entitaet or STANDARD_FREIGABE

    @property
    def schreibbar(self) -> bool:
        return self.entitaet.startswith("input_boolean.")

    # ------------------------------------------------------------- Hintergrund

    def start(self) -> None:
        if not self.adapter.heizperiode_wirksam:
            _LOGGER.info(
                "Heizperiode in der Betriebsart %s noch ohne Wirkung, keine Hintergrundprüfung", self.adapter.betriebsart
            )
            return
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        gewartet = 0.0
        while not self._bereit() and gewartet < BEREIT_WARTEN:
            await asyncio.sleep(5)
            gewartet += 5
        while True:
            try:
                await self.pruefen()
            except asyncio.CancelledError:
                raise
            except Exception:
                _LOGGER.exception("Prüfung der Heizperiode fehlgeschlagen")
            self.naechste = datetime.now(UTC) + timedelta(seconds=INTERVALL)
            await asyncio.sleep(INTERVALL)

    # ------------------------------------------------------------- Daten

    async def einstellungen(self) -> dict[str, Any]:
        return _normalisiere(await self.store.einstellung(EINSTELLUNG))

    async def _zustand_gespeichert(self) -> dict[str, Any]:
        raw = await self.store.einstellung(ZUSTAND)
        return raw if isinstance(raw, dict) else {}

    def _tage(self) -> list[date]:
        heute = datetime.now(self._tz()).date()
        return [heute - timedelta(days=i) for i in range(TAGE, 0, -1)]

    async def tagesmittel(self) -> tuple[list[date], list[float | None]]:
        """Tagesmittel der letzten 7 abgeschlossenen Tage (älteste zuerst)."""
        tz = self._tz()
        tage = self._tage()
        if self._mittel and self._mittel[1] == tage[-1] and time.monotonic() - self._mittel[0] < MITTEL_TTL:
            return self._mittel[2], self._mittel[3]
        start = datetime(tage[0].year, tage[0].month, tage[0].day, tzinfo=tz)
        ende = datetime.combine(tage[-1] + timedelta(days=1), datetime.min.time(), tzinfo=tz)
        await self.client.erkennung_sicherstellen()
        eid = self.opts.aussentemperatur
        werte: list[float | None] = [None] * len(tage)
        try:
            raw = await self.client.statistics_during_period([eid], start, ende, "hour", ["mean"])
            werte = tagesmittel_aus_stunden(raw.get(eid) or [], tage, tz)
        except HAError as err:
            _LOGGER.info("Langzeitstatistik für %s nicht verfügbar: %s", eid, err)
        if all(v is None for v in werte):
            try:
                raw = await self.client.history_during_period(
                    [eid], start, ende, minimal_response=True, no_attributes=True, significant_changes_only=False
                )
                series = an.numeric_series(an.parse_history_rows(raw.get(eid) or []))
                werte = tagesmittel_aus_historie(series, tage, tz)
            except HAError as err:
                _LOGGER.info("Historie für %s nicht verfügbar: %s", eid, err)
        self._mittel = (time.monotonic(), tage[-1], tage, werte)
        return tage, werte

    # ------------------------------------------------------------- Schalten

    def _bisher(self, gespeichert: dict[str, Any]) -> bool | None:
        """Gespeicherte Entscheidung, nur wenn sie zur aktuellen Freigabe-Entität gehört."""
        if gespeichert.get("entitaet") != self.entitaet:
            return None
        bisher = gespeichert.get("entscheidung")
        return bisher if isinstance(bisher, bool) else None

    def _automatik(self, gespeichert: dict[str, Any], entitaet: bool = True) -> tuple[bool | None, bool]:
        """Letzte Entscheidung der Automatik, falls vorhanden und höchstens 14 Tage alt.

        Rückgabe ``(entscheidung, veraltet)``; ``veraltet`` = vorhanden, aber zu alt (nur für den Text).
        ``entitaet``: nur verwenden, wenn der Zustand zur aktuellen Freigabe-Entität gehört.
        """
        if entitaet and gespeichert.get("entitaet") != self.entitaet:
            return None, False
        wert = gespeichert.get("automatik_entscheidung")
        if not isinstance(wert, bool):
            return None, False
        zeit = _zeit(gespeichert.get("automatik_zeit"))
        if zeit is None or datetime.now(UTC) - zeit > timedelta(days=AUTOMATIK_GUELTIG_TAGE):
            return None, True
        return wert, False

    @staticmethod
    def _automatik_merken(neu: dict[str, Any], einst: dict[str, Any], aktiv: bool | None) -> None:
        """Entscheidung der Automatik getrennt merken (feste Modi lassen sie unverändert)."""
        if einst["modus"] == "automatik" and aktiv is not None:
            neu["automatik_entscheidung"] = aktiv
            neu["automatik_zeit"] = datetime.now(UTC).isoformat(timespec="seconds")

    async def _zustand_lesen(self, eid: str) -> Any:
        states = await self.client.get_states()
        return next((s.get("state") for s in states if s.get("entity_id") == eid), None)

    async def _schalten(self, an_: bool, grund: str, modus: str, entitaet: str | None = None) -> bool:
        """Freigabe schalten. True nur, wenn der Zustand danach tatsächlich stimmt."""
        eid = entitaet or self.entitaet
        await self.adapter.heizperiode_anwenden(an_, eid)
        nachher = await self._zustand_lesen(eid)
        if _an_aus(nachher) is not an_:
            _LOGGER.warning(
                "Freigabe %s wurde nicht auf %s geschaltet (Zustand %s), neuer Versuch bei der nächsten Prüfung",
                eid,
                "on" if an_ else "off",
                nachher,
            )
            return False
        text = f"Heizperiode {'eingeschaltet' if an_ else 'ausgeschaltet (Sommer)'}: {grund}"
        _LOGGER.info("%s (%s)", text, eid)
        await self.store.ereignis("heizperiode", None, text, {"aktiv": an_, "modus": modus, "entitaet": eid, "grund": grund})
        return True

    async def pruefen(
        self, erzwingen: bool = False, states: list[dict[str, Any]] | None = None, wechsel: bool = False
    ) -> dict[str, Any]:
        """Auswerten und die Freigabe bei Bedarf schalten.

        Feste Modi werden immer durchgesetzt. In der Automatik wird geschrieben, wenn sich die
        Entscheidung ändert, ein früherer Schreibbefehl noch aussteht (``angewendet`` falsch),
        ``erzwingen`` gesetzt ist oder der Winterschutz greift. Eine manuelle Umschaltung in HA
        wird sonst respektiert und als Abweichung vermerkt. ``wechsel``: gerade in die Automatik
        gewechselt, es wird in jedem Fall entschieden (auch ohne Daten, dann im Zweifel Heizperiode).
        """
        if self.adapter.heizperiode_intern:
            return await self._pruefen_intern(erzwingen, states, wechsel)
        async with self._lock:
            einst = await self.einstellungen()
            by_id = {s["entity_id"]: s for s in states or await self.client.get_states()}
            st = by_id.get(self.entitaet)
            ist = _an_aus(st.get("state")) if st else None
            gespeichert = await self._zustand_gespeichert()
            bisher = self._bisher(gespeichert)
            aktiv, grund = await self._entscheidung(einst, *self._automatik(gespeichert), wechsel)
            if aktiv is None or st is None:
                if st is None:
                    grund = f"{grund} Die Freigabe-Entität {self.entitaet} fehlt."
                return {"aktiv": aktiv, "grund": grund}
            if gespeichert.get("entitaet") == self.entitaet:
                neu = dict(gespeichert)
            else:
                neu = {k: v for k, v in gespeichert.items() if k == "letzte_aenderung"}
            neu["entitaet"] = self.entitaet
            if aktiv != bisher or erzwingen:
                neu["angewendet"] = False
            neu["entscheidung"] = aktiv
            self._automatik_merken(neu, einst, aktiv)
            try:
                grund = await self._abgleichen(neu, einst, aktiv, ist, grund)
            finally:
                if neu != gespeichert:
                    await self.store.einstellung_setzen(ZUSTAND, neu)
            return {"aktiv": aktiv, "grund": grund}

    async def _abgleichen(self, neu: dict[str, Any], einst: dict[str, Any], aktiv: bool, ist: bool | None, grund: str) -> str:
        """Istzustand mit der Entscheidung abgleichen; ``neu`` (gespeicherter Zustand) wird angepasst."""
        if ist is aktiv:
            neu["angewendet"] = True
            neu.pop("abweichung_seit", None)
            return grund
        jetzt = datetime.now(UTC)
        seit = _zeit(neu.get("abweichung_seit"))
        if seit is None:
            neu["abweichung_seit"] = jetzt.isoformat(timespec="seconds")
        if not self.schreibbar:
            _LOGGER.info("%s ist kein input_boolean, Heizperiode wird nur gelesen", self.entitaet)
            return grund
        fest = einst["modus"] != "automatik"
        winterschutz = not fest and aktiv and seit is not None and jetzt - seit >= timedelta(hours=WINTERSCHUTZ_STUNDEN)
        if not (fest or not neu.get("angewendet") or winterschutz):
            return grund  # manuelle Umschaltung in HA respektieren
        if winterschutz:
            grund = (
                f"Winterschutz: Die Freigabe stand seit mehr als {WINTERSCHUTZ_STUNDEN} Stunden auf aus, "
                f"obwohl die Automatik Heizperiode ermittelt. {grund}"
            )
            _LOGGER.warning("%s", grund)
        neu["angewendet"] = False
        if await self._schalten(aktiv, grund, einst["modus"]):
            neu["angewendet"] = True
            neu.pop("abweichung_seit", None)
            neu["letzte_aenderung"] = jetzt_iso()
        return grund

    async def _entscheidung(
        self, einst: dict[str, Any], automatik: bool | None, veraltet: bool = False, wechsel: bool = False
    ) -> tuple[bool | None, str]:
        """Fester Modus oder Automatik; ``automatik`` = letzte gültige Entscheidung der Automatik."""
        if einst["modus"] == "heizperiode":
            return True, "Manuell auf Heizperiode gestellt."
        if einst["modus"] == "sommer":
            return False, "Manuell auf Sommer gestellt."
        _, werte = await self.tagesmittel()
        return entscheide(werte, einst, automatik, wechsel=wechsel, automatik_veraltet=veraltet)

    # ------------------------------------------------------------- API

    async def status(self, states: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        if self.adapter.heizperiode_intern:
            return await self._status_intern(states)
        einst = await self.einstellungen()
        by_id = {s["entity_id"]: s for s in states or await self.client.get_states()}
        st = by_id.get(self.entitaet)
        roh = st.get("state") if st else None
        zustand = roh if roh in ("on", "off") else None
        aktiv = _an_aus(zustand)
        gespeichert = await self._zustand_gespeichert()
        tage, werte = await self.tagesmittel()
        e_aktiv, grund = await self._entscheidung(einst, *self._automatik(gespeichert))
        if st is None:
            grund = f"{grund} Die Freigabe-Entität {self.entitaet} fehlt."
        verknuepft = self.adapter.freigabe_verknuepft(by_id, zustand)
        abweichung: dict[str, Any] | None = None
        if st is not None and e_aktiv is not None and aktiv is not e_aktiv:
            eigen = gespeichert.get("entitaet") == self.entitaet
            seit = gespeichert.get("abweichung_seit") if eigen else None
            seit_dt = _zeit(seit)
            ausstehend = einst["modus"] != "automatik" or not (eigen and gespeichert.get("angewendet"))
            winterschutz_ab = None
            if e_aktiv and not ausstehend and seit_dt is not None:
                winterschutz_ab = (seit_dt + timedelta(hours=WINTERSCHUTZ_STUNDEN)).isoformat(timespec="seconds")
            abweichung = {
                "ist": str(roh)[:32],
                "soll": "on" if e_aktiv else "off",
                "seit": seit,
                "ausstehend": ausstehend and self.schreibbar,
                "winterschutz_ab": winterschutz_ab if self.schreibbar else None,
            }
        return {
            **einst,
            "entitaet": self.entitaet,
            "vorhanden": st is not None,
            "zustand": zustand,
            "aktiv": aktiv,
            "verknuepft": verknuepft,
            "tagesmittel": [{"datum": t.isoformat(), "mittel": v} for t, v in zip(tage, werte, strict=True)],
            "entscheidung": {"aktiv": e_aktiv, "grund": grund},
            "abweichung": abweichung,
            "letzte_aenderung": gespeichert.get("letzte_aenderung"),
            "naechste_pruefung": self.naechste.isoformat(timespec="seconds") if self.naechste else None,
            "aussen_aktuell": an.to_float((by_id.get(self.opts.aussentemperatur) or {}).get("state")),
        }

    async def einstellen(self, body: dict[str, Any]) -> dict[str, Any]:
        self.adapter.heizperiode_pruefen_schreiben()
        alt = await self.einstellungen()
        neu = pruefe_einstellungen(body, alt)
        if neu["modus"] in ("heizperiode", "sommer") and not self.schreibbar and not self.adapter.heizperiode_intern:
            raise json_fehler(
                web.HTTPConflict,
                f"{self.entitaet} ist kein input_boolean und kann von Klima Studio nicht geschaltet werden.",
                "nur_lesen",
            )
        modus_neu = neu["modus"] != alt["modus"]
        if modus_neu:
            # Ausstehendes Anwenden dauerhaft vermerken: Scheitert das Schalten jetzt,
            # holt die nächste Prüfung es nach (feste Modi werden ohnehin immer durchgesetzt).
            async with self._lock:
                zustand = await self._zustand_gespeichert()
                if self.adapter.heizperiode_intern:
                    intern = await self._intern_gespeichert()
                    if intern:
                        intern["angewendet"] = False
                        await self.store.einstellung_setzen(ZUSTAND_INTERN, intern)
                elif zustand.get("entitaet") == self.entitaet:
                    zustand["angewendet"] = False
                    await self.store.einstellung_setzen(ZUSTAND, zustand)
        await self.store.einstellung_setzen(EINSTELLUNG, neu)
        if neu != alt:
            await self.store.ereignis("heizperiode", None, "Einstellungen der Heizperiode geändert", neu)
        try:
            await self.pruefen(erzwingen=modus_neu, wechsel=modus_neu and neu["modus"] == "automatik")
        except HAError as err:
            raise HAError(
                f"Einstellungen gespeichert, die Freigabe konnte aber nicht geschaltet werden ({err}). "
                "Klima Studio versucht es bei der nächsten Prüfung erneut.",
                err.code,
            ) from err
        return await self.status()

    async def _entscheidung_einrichten(self, einst: dict[str, Any]) -> tuple[bool, str]:
        """Startzustand einer neu angelegten Freigabe: aus nur bei eindeutigem Ende der Heizperiode."""
        if einst["modus"] != "automatik":
            aktiv, grund = await self._entscheidung(einst, None)
            return bool(aktiv), grund
        _, werte = await self.tagesmittel()
        klar = eindeutig(werte, einst)
        aktiv, grund = entscheide(werte, einst, None)
        if klar is False:
            return False, grund
        if klar is True:
            return True, grund
        return True, "Neu angelegt ohne eindeutiges Ende der Heizperiode: Heizperiode als sicherer Startzustand."

    async def einrichten(self) -> dict[str, Any]:
        self.adapter.heizperiode_pruefen_schreiben()
        if self.adapter.heizperiode_intern:
            return await self._einrichten_spiegel()
        states = await self.client.get_states()
        if any(s.get("entity_id") == self.entitaet for s in states):
            raise json_fehler(web.HTTPConflict, f"{self.entitaet} ist bereits vorhanden.", "vorhanden")
        if not self.schreibbar:
            raise json_fehler(
                web.HTTPConflict, f"{self.entitaet} ist kein input_boolean und kann nicht angelegt werden.", "nur_lesen"
            )
        object_id = self.entitaet.split(".", 1)[1]
        name = "PM Heizperiode" if self.entitaet == STANDARD_FREIGABE else object_id.replace("_", " ").title()
        result = await self.client.input_boolean_create(name, "mdi:radiator")
        neu = f"input_boolean.{result.get('id')}" if isinstance(result, dict) and result.get("id") else self.entitaet
        if neu != self.entitaet:
            _LOGGER.warning("Angelegt wurde %s statt %s", neu, self.entitaet)
        einst = await self.einstellungen()
        aktiv, grund = await self._entscheidung_einrichten(einst)
        async with self._lock:
            gespeichert = await self._zustand_gespeichert()
            zustand: dict[str, Any] = {"entitaet": neu, "entscheidung": aktiv, "angewendet": False}
            self._automatik_merken(zustand, einst, aktiv)
            if gespeichert.get("letzte_aenderung"):
                zustand["letzte_aenderung"] = gespeichert["letzte_aenderung"]
            try:
                if await self._schalten(aktiv, grund, einst["modus"], entitaet=neu):
                    zustand["angewendet"] = True
                    zustand["letzte_aenderung"] = jetzt_iso()
            finally:
                await self.store.einstellung_setzen(ZUSTAND, zustand)
        out = await self.status()
        out["hinweis"] = HINWEIS_EINRICHTEN.format(entitaet=neu)
        return out

    # ------------------------------------------------------------- Interner Zustand (generisch)

    async def _intern_gespeichert(self) -> dict[str, Any]:
        raw = await self.store.einstellung(ZUSTAND_INTERN)
        return raw if isinstance(raw, dict) else {}

    async def _pruefen_intern(
        self, erzwingen: bool, states: list[dict[str, Any]] | None, wechsel: bool = False
    ) -> dict[str, Any]:
        """Automatik wie mit Freigabe-Entität; geschaltet wird der interne Zustand über den Adapter.

        Geschrieben wird bei geänderter Entscheidung, bei ausstehendem Anwenden oder mit ``erzwingen``.
        Eine manuelle Abweichung gibt es nicht (die Spiegel-Entität wird nur nachgeführt).
        """
        async with self._lock:
            einst = await self.einstellungen()
            by_id = {s["entity_id"]: s for s in states or await self.client.get_states()}
            gespeichert = await self._intern_gespeichert()
            ist = self.adapter.heizperiode_ist()
            bisher = gespeichert.get("entscheidung") if isinstance(gespeichert.get("entscheidung"), bool) else None
            aktiv, grund = await self._entscheidung(einst, *self._automatik(gespeichert, entitaet=False), wechsel)
            if aktiv is None:
                return {"aktiv": aktiv, "grund": grund}
            neu = dict(gespeichert)
            if aktiv != bisher or erzwingen:
                neu["angewendet"] = False
            # Allererste Entscheidung der Automatik: nur den Zustand merken, keine Thermostate umstellen
            erstentscheid = not gespeichert and einst["modus"] == "automatik"
            neu["entscheidung"] = aktiv
            self._automatik_merken(neu, einst, aktiv)
            try:
                if ist is not aktiv or not neu.get("angewendet"):
                    neu["angewendet"] = False
                    await self.adapter.heizperiode_anwenden(aktiv, self.entitaet, erstentscheid=erstentscheid)
                    if self.adapter.heizperiode_ist() is aktiv:
                        neu["angewendet"] = True
                        if ist is not aktiv:
                            neu["letzte_aenderung"] = jetzt_iso()
                            text = f"Heizperiode {'begonnen' if aktiv else 'beendet (Sommer)'}: {grund}"
                            _LOGGER.info("%s", text)
                            await self.store.ereignis(
                                "heizperiode",
                                None,
                                text,
                                {"aktiv": aktiv, "modus": einst["modus"], "intern": True, "grund": grund},
                            )
                else:
                    await self.adapter.heizperiode_spiegeln(aktiv, self.entitaet, by_id)
            finally:
                if neu != gespeichert:
                    await self.store.einstellung_setzen(ZUSTAND_INTERN, neu)
            return {"aktiv": aktiv, "grund": grund}

    async def _status_intern(self, states: list[dict[str, Any]] | None) -> dict[str, Any]:
        einst = await self.einstellungen()
        by_id = {s["entity_id"]: s for s in states or await self.client.get_states()}
        st = by_id.get(self.entitaet)
        spiegel = st.get("state") if st else None
        aktiv = self.adapter.heizperiode_ist()
        gespeichert = await self._intern_gespeichert()
        tage, werte = await self.tagesmittel()
        e_aktiv, grund = await self._entscheidung(einst, *self._automatik(gespeichert, entitaet=False))
        abweichung: dict[str, Any] | None = None
        if e_aktiv is not None and aktiv is not e_aktiv:
            abweichung = {
                "ist": "on" if aktiv else "off",
                "soll": "on" if e_aktiv else "off",
                "seit": None,
                "ausstehend": True,
                "winterschutz_ab": None,
            }
        return {
            **einst,
            "entitaet": self.entitaet,
            "vorhanden": st is not None,
            "zustand": None if aktiv is None else ("on" if aktiv else "off"),
            "aktiv": aktiv,
            "verknuepft": None,
            "intern": True,
            "spiegel": spiegel if spiegel in ("on", "off") else None,
            "sommer_aktion": self.opts.sommer_aktion,
            "tagesmittel": [{"datum": t.isoformat(), "mittel": v} for t, v in zip(tage, werte, strict=True)],
            "entscheidung": {"aktiv": e_aktiv, "grund": grund},
            "abweichung": abweichung,
            "letzte_aenderung": gespeichert.get("letzte_aenderung"),
            "naechste_pruefung": self.naechste.isoformat(timespec="seconds") if self.naechste else None,
            "aussen_aktuell": an.to_float((by_id.get(self.opts.aussentemperatur) or {}).get("state")),
        }

    async def _einrichten_spiegel(self) -> dict[str, Any]:
        """Generisch (optional): input_boolean als Spiegel der Heizperiode anlegen und nachführen."""
        states = await self.client.get_states()
        if any(s.get("entity_id") == self.entitaet for s in states):
            raise json_fehler(web.HTTPConflict, f"{self.entitaet} ist bereits vorhanden.", "vorhanden")
        if not self.schreibbar:
            raise json_fehler(
                web.HTTPConflict, f"{self.entitaet} ist kein input_boolean und kann nicht angelegt werden.", "nur_lesen"
            )
        object_id = self.entitaet.split(".", 1)[1]
        name = "PM Heizperiode" if self.entitaet == STANDARD_FREIGABE else object_id.replace("_", " ").title()
        result = await self.client.input_boolean_create(name, "mdi:radiator")
        neu = f"input_boolean.{result.get('id')}" if isinstance(result, dict) and result.get("id") else self.entitaet
        if neu != self.entitaet:
            _LOGGER.warning("Angelegt wurde %s statt %s", neu, self.entitaet)
        aktiv = self.adapter.heizperiode_ist()
        by_id = {s["entity_id"]: s for s in await self.client.get_states() if "entity_id" in s}
        await self.adapter.heizperiode_spiegeln(aktiv is not False, neu, by_id)
        out = await self.status()
        out["hinweis"] = HINWEIS_SPIEGEL.format(entitaet=neu)
        return out


def _zeit(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
