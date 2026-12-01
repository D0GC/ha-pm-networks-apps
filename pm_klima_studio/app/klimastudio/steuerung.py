"""Raumsteuerung.

Betriebsart pm_networks: Die App ruft ausschließlich Dienste ``pm_heizung.*`` bzw. ``climate.*``
auf Entitäten ``climate.pm_*`` (Präfix aus den Optionen) auf, nie ein Thermostat-Backend direkt.
Betriebsart generisch: Standard-Dienste ``climate.*`` auf beliebigen Thermostaten
(``pruefe_befehl_generisch``; Ausführung im Adapter ``adapter.generisch``).
"""

from __future__ import annotations

import json
import math
import re
from typing import Any

from aiohttp import web

from . import analytics as an
from .config import Options, Room

HAUPTSCHALTER = "switch.pm_heizung_aktiv"
SPERRE_SENSOR = "sensor.pm_heizung_abwesenheitsphase"
AKTIONEN = ("overlay", "temperatur", "boost", "zurueck", "modus")
# Nur Betriebsart pm_networks (PM Klima ab 2026.12.1): Lüften und Ofenmodus
AKTIONEN_PM = (*AKTIONEN, "lueften", "lueften_beenden", "ofen")
OFEN_SCHALTER = "switch.pm_ofen"
LUEFTEN_DAUER = (5, 120)
MODI = ("auto", "heat", "off")
MODUS_TEXT = {"auto": "Automatik (Zeitplan)", "heat": "Hand", "off": "Aus"}
RAUM_RE = re.compile(r"^[a-z0-9_]{1,64}$")
OVERLAY_TEMP = (5.0, 30.0)
OVERLAY_DAUER = (0, 1440)
BOOST_DAUER = (5, 240)


def json_fehler(cls: type[web.HTTPException], fehler: str, code: str) -> web.HTTPException:
    """HTTP-Fehler mit JSON-Körper ``{"fehler", "code"}``."""
    return cls(text=json.dumps({"fehler": fehler, "code": code}, ensure_ascii=False), content_type="application/json")


def pruefe_raum_slug(slug: str) -> str:
    if not RAUM_RE.match(slug or ""):
        raise json_fehler(web.HTTPBadRequest, "Ungültige Raumbezeichnung.", "ungueltig")
    return slug


def _fmt_temp(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}".replace(".", ",")


def _temp_out(v: float) -> int | float:
    return int(v) if float(v).is_integer() else float(v)


def _ganzzahl(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and math.isfinite(v) and v.is_integer():
        return int(v)
    return None


def _temperatur(body: dict[str, Any], lo: float, hi: float) -> float:
    v = body.get("temperatur")
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        raise json_fehler(web.HTTPBadRequest, "temperatur muss eine Zahl sein.", "ungueltig")
    if not lo <= v <= hi:
        raise json_fehler(
            web.HTTPBadRequest, f"temperatur muss zwischen {_fmt_temp(lo)} und {_fmt_temp(hi)} °C liegen.", "ungueltig"
        )
    if abs(v * 2 - round(v * 2)) > 1e-9:
        raise json_fehler(web.HTTPBadRequest, "temperatur muss ein Vielfaches von 0,5 °C sein.", "ungueltig")
    return round(float(v) * 2) / 2


def _pruefe_lueften_ofen(aktion: str, body: dict[str, Any], attrs: dict[str, Any]) -> dict[str, Any]:
    """Lüften und Ofen (PM Klima ab 2026.12.1). Ofen: ``ziel`` ist der Ofenschalter statt des Raums."""
    if "lueftungserkennung" not in attrs:
        raise json_fehler(web.HTTPConflict, "Lüften und Ofenmodus benötigen PM Klima ab Version 2026.12.1.", "version")
    if aktion == "lueften":
        dauer = body.get("dauer")
        if dauer is None:
            return {"aktion": aktion, "domain": "pm_heizung", "service": "lueften", "daten": {}, "text": "Lüften"}
        d = _ganzzahl(dauer)
        if d is None or not LUEFTEN_DAUER[0] <= d <= LUEFTEN_DAUER[1] or d % 5:
            raise json_fehler(
                web.HTTPBadRequest, "dauer muss zwischen 5 und 120 Minuten liegen (in 5er-Schritten) oder leer sein.", "ungueltig"
            )
        return {
            "aktion": aktion,
            "domain": "pm_heizung",
            "service": "lueften",
            "daten": {"dauer": d},
            "text": f"Lüften für {d} Minuten",
        }
    if aktion == "lueften_beenden":
        fehlalarm = body.get("fehlalarm", False)
        if not isinstance(fehlalarm, bool):
            raise json_fehler(web.HTTPBadRequest, "fehlalarm muss true oder false sein.", "ungueltig")
        return {
            "aktion": aktion,
            "domain": "pm_heizung",
            "service": "lueften_beenden",
            "daten": {"fehlalarm": fehlalarm},
            "text": "Kein Lüften (Fehlalarm)" if fehlalarm else "Lüften beendet",
        }
    an_ = body.get("an")
    if not isinstance(an_, bool):
        raise json_fehler(web.HTTPBadRequest, "an muss true oder false sein.", "ungueltig")
    if attrs.get("ofen_rolle") != "ofenraum":
        raise json_fehler(web.HTTPConflict, "In diesem Raum ist kein Ofen eingerichtet.", "kein_ofen")
    return {
        "aktion": aktion,
        "domain": "switch",
        "service": "turn_on" if an_ else "turn_off",
        "daten": {},
        "ziel": OFEN_SCHALTER,
        "text": "Ofen an" if an_ else "Ofen aus",
    }


def pruefe_befehl(body: dict[str, Any], attrs: dict[str, Any] | None = None) -> dict[str, Any]:
    """Body validieren. Rückgabe: ``{"aktion", "domain", "service", "daten", "text", "ziel"?}`` (ohne entity_id).

    ``ziel`` ist gesetzt, wenn der Dienst nicht den Raum (``climate.pm_*``) betrifft (Ofenschalter).
    """
    attrs = attrs or {}
    aktion = body.get("aktion")
    if aktion not in AKTIONEN_PM:
        raise json_fehler(
            web.HTTPBadRequest,
            "aktion muss overlay, temperatur, boost, zurueck, modus, lueften, lueften_beenden oder ofen sein.",
            "ungueltig",
        )
    erlaubt = {
        "overlay": {"aktion", "temperatur", "dauer"},
        "temperatur": {"aktion", "temperatur"},
        "boost": {"aktion", "dauer"},
        "zurueck": {"aktion"},
        "modus": {"aktion", "modus"},
        "lueften": {"aktion", "dauer"},
        "lueften_beenden": {"aktion", "fehlalarm"},
        "ofen": {"aktion", "an"},
    }[aktion]
    extra = set(body) - erlaubt
    if extra:
        raise json_fehler(web.HTTPBadRequest, f"Unbekannte Felder: {', '.join(sorted(extra))}.", "ungueltig")
    if aktion in ("lueften", "lueften_beenden", "ofen"):
        return _pruefe_lueften_ofen(aktion, body, attrs)
    if aktion == "overlay":
        temp = _temperatur(body, *OVERLAY_TEMP)
        daten: dict[str, Any] = {"temperatur": _temp_out(temp)}
        dauer = body.get("dauer")
        if dauer is None:
            text = f"Temperatur {_fmt_temp(temp)} °C bis zum nächsten Planwechsel"
        else:
            d = _ganzzahl(dauer)
            if d is None or not OVERLAY_DAUER[0] <= d <= OVERLAY_DAUER[1]:
                raise json_fehler(
                    web.HTTPBadRequest, "dauer muss eine ganze Zahl von 0 bis 1440 Minuten oder leer sein.", "ungueltig"
                )
            daten["dauer"] = d
            text = f"Temperatur {_fmt_temp(temp)} °C " + ("dauerhaft" if d == 0 else f"für {d} Minuten")
        return {"aktion": aktion, "domain": "pm_heizung", "service": "set_overlay", "daten": daten, "text": text}
    if aktion == "temperatur":
        lo = an.to_float(attrs.get("min_temp")) or OVERLAY_TEMP[0]
        hi = an.to_float(attrs.get("max_temp")) or OVERLAY_TEMP[1]
        temp = _temperatur(body, max(lo, OVERLAY_TEMP[0]), min(hi, OVERLAY_TEMP[1]))
        return {
            "aktion": aktion,
            "domain": "climate",
            "service": "set_temperature",
            "daten": {"temperature": _temp_out(temp)},
            "text": f"Handwert {_fmt_temp(temp)} °C",
        }
    if aktion == "boost":
        d = _ganzzahl(body.get("dauer"))
        if d is None or not BOOST_DAUER[0] <= d <= BOOST_DAUER[1] or d % 5:
            raise json_fehler(web.HTTPBadRequest, "dauer muss zwischen 5 und 240 Minuten liegen (in 5er-Schritten).", "ungueltig")
        return {
            "aktion": aktion,
            "domain": "pm_heizung",
            "service": "boost",
            "daten": {"dauer": d},
            "text": f"Boost für {d} Minuten",
        }
    if aktion == "zurueck":
        return {"aktion": aktion, "domain": "pm_heizung", "service": "clear_overlay", "daten": {}, "text": "Zurück zum Plan"}
    modus = body.get("modus")
    if modus not in MODI:
        raise json_fehler(web.HTTPBadRequest, "modus muss auto, heat oder off sein.", "ungueltig")
    return {
        "aktion": aktion,
        "domain": "climate",
        "service": "set_hvac_mode",
        "daten": {"hvac_mode": modus},
        "text": f"Modus {MODUS_TEXT[modus]}",
    }


# ------------------------------------------------------------------ Betriebsart generisch

MODI_GENERISCH = ("plan", "hand", "aus")
MODUS_TEXT_GENERISCH = {"plan": "Plan (Heizplan)", "hand": "Hand", "aus": "Aus"}


def grenzen_generisch(attrs: dict[str, Any]) -> tuple[float, float, float]:
    """(min, max, Schrittweite) des Thermostats; Standard 5 bis 30 °C, Schritt 0,5 °C."""
    lo = an.to_float(attrs.get("min_temp"))
    hi = an.to_float(attrs.get("max_temp"))
    schritt = an.to_float(attrs.get("target_temp_step"))
    return (
        lo if lo is not None else OVERLAY_TEMP[0],
        hi if hi is not None else OVERLAY_TEMP[1],
        schritt if schritt is not None and schritt > 0 else 0.5,
    )


def _temperatur_generisch(body: dict[str, Any], lo: float, hi: float, schritt: float) -> float:
    v = body.get("temperatur")
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        raise json_fehler(web.HTTPBadRequest, "temperatur muss eine Zahl sein.", "ungueltig")
    if not lo <= v <= hi:
        raise json_fehler(
            web.HTTPBadRequest, f"temperatur muss zwischen {_fmt_temp(lo)} und {_fmt_temp(hi)} °C liegen.", "ungueltig"
        )
    if abs(v / schritt - round(v / schritt)) > 1e-6:
        raise json_fehler(web.HTTPBadRequest, f"temperatur muss ein Vielfaches von {_fmt_temp(schritt)} °C sein.", "ungueltig")
    return round(round(v / schritt) * schritt, 2)


def pruefe_befehl_generisch(body: dict[str, Any], attrs: dict[str, Any]) -> dict[str, Any]:
    """Body im Modus generisch validieren (Grenzen und Schrittweite des Thermostats).

    Rückgabe ``{"aktion", "temperatur"?, "dauer"?, "modus"?}``; die Dienstaufrufe wählt der Adapter.
    """
    aktion = body.get("aktion")
    if aktion not in AKTIONEN:
        raise json_fehler(web.HTTPBadRequest, "aktion muss overlay, temperatur, boost, zurueck oder modus sein.", "ungueltig")
    erlaubt = {
        "overlay": {"aktion", "temperatur", "dauer"},
        "temperatur": {"aktion", "temperatur"},
        "boost": {"aktion", "dauer"},
        "zurueck": {"aktion"},
        "modus": {"aktion", "modus"},
    }[aktion]
    extra = set(body) - erlaubt
    if extra:
        raise json_fehler(web.HTTPBadRequest, f"Unbekannte Felder: {', '.join(sorted(extra))}.", "ungueltig")
    out: dict[str, Any] = {"aktion": aktion}
    if aktion in ("overlay", "temperatur"):
        out["temperatur"] = _temperatur_generisch(body, *grenzen_generisch(attrs))
    if aktion == "overlay":
        dauer = body.get("dauer")
        if dauer is not None:
            d = _ganzzahl(dauer)
            if d is None or not OVERLAY_DAUER[0] <= d <= OVERLAY_DAUER[1]:
                raise json_fehler(
                    web.HTTPBadRequest, "dauer muss eine ganze Zahl von 0 bis 1440 Minuten oder leer sein.", "ungueltig"
                )
            dauer = d
        out["dauer"] = dauer
    elif aktion == "boost":
        d = _ganzzahl(body.get("dauer"))
        if d is None or not BOOST_DAUER[0] <= d <= BOOST_DAUER[1] or d % 5:
            raise json_fehler(web.HTTPBadRequest, "dauer muss zwischen 5 und 240 Minuten liegen (in 5er-Schritten).", "ungueltig")
        out["dauer"] = d
    elif aktion == "modus":
        if body.get("modus") not in MODI_GENERISCH:
            raise json_fehler(web.HTTPBadRequest, "modus muss plan, hand oder aus sein.", "ungueltig")
        out["modus"] = body["modus"]
    return out


def pruefe_modus(befehl: dict[str, Any], modus: Any) -> None:
    """Overlay nur in ``auto``, Handwert nur in ``heat`` (sonst 409 code=modus)."""
    if befehl["aktion"] == "overlay" and modus != "auto":
        raise json_fehler(
            web.HTTPConflict,
            "Eine zeitweise Temperatur ist nur im Modus Automatik möglich. Stellen Sie den Raum zuerst auf Automatik.",
            "modus",
        )
    if befehl["aktion"] == "temperatur" and modus != "heat":
        raise json_fehler(
            web.HTTPConflict, "Ein Handwert ist nur im Modus Hand möglich. Stellen Sie den Raum zuerst auf Hand.", "modus"
        )


def steuerbar(room: Room, opts: Options) -> bool:
    return bool(room.climate) and room.climate.startswith("climate.") and room.climate.startswith(opts.praefix_klima)


def _bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if v in ("on", "true", "True"):
        return True
    if v in ("off", "false", "False"):
        return False
    return None


def ofen_zustand(by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Zustand von ``switch.pm_ofen`` (PM Klima ab 2026.12.1) oder None."""
    sw = by_id.get(OFEN_SCHALTER)
    if not sw:
        return None
    attrs = sw.get("attributes") or {}
    return {
        "aktiv": _bool(sw.get("state")),
        "quelle": attrs.get("quelle"),
        "seit": attrs.get("seit"),
        "bis_spaetestens": attrs.get("bis_spaetestens"),
        "fuehler": bool(attrs.get("fuehler")),
        "fuehler_temperatur": an.to_float(attrs.get("fuehler_temperatur")),
        "verdacht": attrs.get("verdacht") is True,
    }


def _lueften_ofen_zustand(attrs: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Felder für Lüften und Ofen, nur wenn PM Klima sie liefert (ab 2026.12.1; ältere Antworten bleiben gleich)."""
    if "lueftungserkennung" not in attrs:
        return {}
    rolle = attrs.get("ofen_rolle")
    return {
        "lueften_bis": attrs.get("lueften_bis"),
        "lueften_quelle": attrs.get("lueften_quelle"),
        "lueftungserkennung": attrs.get("lueftungserkennung"),
        "ofen_rolle": rolle,
        "ofen": ofen_zustand(by_id) if rolle in ("ofenraum", "nachbarraum") else None,
    }


def raum_zustand(room: Room, by_id: dict[str, dict[str, Any]], opts: Options) -> dict[str, Any]:
    cl = by_id.get(room.climate or "") or {}
    attrs = cl.get("attributes") or {}
    feuchte = an.to_float(attrs.get("current_humidity"))
    if feuchte is None and room.feuchte:
        feuchte = an.to_float((by_id.get(room.feuchte) or {}).get("state"))
    fenster = _bool(attrs.get("fenster_offen"))
    if fenster is None and room.fenster and room.fenster in by_id:
        fenster = _bool(by_id[room.fenster].get("state"))
    return {
        "name": room.name,
        "climate": room.climate,
        "modus": cl.get("state"),
        "preset": attrs.get("preset_mode"),
        "grund": attrs.get("grund"),
        "anzeige": attrs.get("anzeige"),
        "hvac_action": attrs.get("hvac_action"),
        "ist": an.to_float(attrs.get("current_temperature")),
        "soll": an.to_float(attrs.get("temperature")),
        "feuchte": feuchte,
        "zeitplan_temperatur": an.to_float(attrs.get("zeitplan_temperatur")),
        "naechster_wechsel": attrs.get("naechster_wechsel"),
        "naechster_wechsel_grund": attrs.get("naechster_wechsel_grund"),
        "overlay_bis": attrs.get("overlay_bis"),
        "boost_bis": attrs.get("boost_bis"),
        "fenster_offen": fenster,
        "min_temp": an.to_float(attrs.get("min_temp")),
        "max_temp": an.to_float(attrs.get("max_temp")),
        "schritt": an.to_float(attrs.get("target_temp_step")) or 0.5,
        "steuerbar": steuerbar(room, opts) and bool(cl) and cl.get("state") not in (None, "unavailable", "unknown"),
        **_lueften_ofen_zustand(attrs, by_id),
    }


def integration_status(by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    haupt = by_id.get(HAUPTSCHALTER)
    sperre = by_id.get(SPERRE_SENSOR)
    attrs = (sperre or {}).get("attributes") or {}
    gesperrt = attrs.get("gesperrt")
    return {
        "aktiv": _bool(haupt.get("state")) if haupt else None,
        "gesperrt": gesperrt if isinstance(gesperrt, bool) else None,
        "sperre_grund": attrs.get("sperre_grund"),
        "sperre_wirkung": attrs.get("sperre_wirkung"),
        "beschreibung": attrs.get("beschreibung"),
    }
