"""Erzeugt die Bilder der Anleitung (docs/images) aus der laufenden Oberfläche mit Testdaten.

    python tools/doku_bilder.py [--out docs/images]

Startet beide Betriebsarten gegen das simulierte Home Assistant und fotografiert sie mit Playwright (Chromium).
"""

from __future__ import annotations

import argparse
import asyncio
import io
import ipaddress
import logging
import sys
import tempfile
from pathlib import Path

import aiohttp
from aiohttp import web
from PIL import Image, ImageDraw
from playwright.async_api import Browser, Page, async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pm_klima_studio" / "app"), str(ROOT / "tests"), str(ROOT / "tools")]

from twilight_bg import twilight_bg  # noqa: E402

from fake_ha import TOKEN, FakeHA  # noqa: E402
from klimastudio.config import Options  # noqa: E402
from klimastudio.ha_client import HAClient  # noqa: E402
from klimastudio.server import KlimaStudio, create_app  # noqa: E402

RAND = 28
FAKTOR = 2
FERTIG = {
    "uebersicht": ".grid-tiles .card",
    "steuerung": ".ctl-card",
    "heizplan": ".daycol .block",
    "auswertung": "#c-temp svg",
    "coach": ".tip-list",
    "berichte": ".rep-view .intro",
}


async def starte(session: aiohttp.ClientSession, daten: Path, ha_port: int, port: int, generisch: bool) -> None:
    fake = FakeHA(pm_klima=not generisch)
    jetzt = fake.sim.now.timestamp()
    # Fallende Tagesmittel, damit das Diagramm der Heizperiode beide Grenzen zeigt
    fake.statistik["sensor.aussentemperatur"] = lambda h: max(4.0, 9.0 + 0.95 * (jetzt - h) / 86400)
    if not generisch:
        fake.extra["input_boolean.pm_heizperiode"] = ("on", {"friendly_name": "PM Heizperiode"})
    ha = web.AppRunner(fake.app)
    await ha.setup()
    await web.TCPSite(ha, "127.0.0.1", ha_port).start()
    client = HAClient(session, f"http://127.0.0.1:{ha_port}/core/api", f"ws://127.0.0.1:{ha_port}/core/websocket", TOKEN)
    ks = KlimaStudio(Options.from_dict({"betriebsart": "generisch" if generisch else "pm_networks"}), client, data_dir=daten)
    await ks.start()
    await ks.create_report(push=False, anlass="zeitplan")
    runner = web.AppRunner(create_app(ks, networks=[ipaddress.ip_network("127.0.0.0/8")]))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()


def rahmen(png: bytes, radius: int = 14, rand: int = RAND) -> Image.Image:
    """Aufnahme mit runden Ecken auf den Twilight-Verlauf setzen."""
    bild = Image.open(io.BytesIO(png)).convert("RGB")
    r = rand * FAKTOR
    grund = twilight_bg(bild.width + 2 * r, bild.height + 2 * r)
    maske = Image.new("L", bild.size, 0)
    ImageDraw.Draw(maske).rounded_rectangle([0, 0, bild.width - 1, bild.height - 1], radius=radius * FAKTOR, fill=255)
    grund.paste(bild, (r, r), maske)
    return grund


async def seite(browser: Browser, port: int, reiter: str, ansicht: str, mobil: bool = False) -> Page:
    groesse = {"width": 360, "height": 740} if mobil else {"width": 1280, "height": 800}
    ctx = await browser.new_context(
        viewport=groesse, device_scale_factor=FAKTOR, color_scheme=ansicht, locale="de-DE", timezone_id="Europe/Berlin"
    )
    page = await ctx.new_page()
    await page.goto(f"http://127.0.0.1:{port}/#/{reiter}")
    await page.wait_for_selector(FERTIG[reiter])
    await page.wait_for_timeout(300)
    return page


async def main(out: Path) -> None:

    def ablegen(name: str, bild: Image.Image) -> None:
        bild.save(out / f"{name}.webp", quality=84, method=4)

    with tempfile.TemporaryDirectory() as tmp:
        async with aiohttp.ClientSession() as session, async_playwright() as p:
            ports = {"pm": 18101, "gen": 18102}
            for i, (art, port) in enumerate(ports.items()):
                daten = Path(tmp) / art
                daten.mkdir()
                await starte(session, daten, 18201 + i, port, art == "gen")
            browser = await p.chromium.launch()

            # Etwas Betrieb: ein Boost in der Küche, eine KI-Auswertung
            for art, port in ports.items():
                page = await seite(browser, port, "steuerung", "dark")
                for raum in ("kuche", "wohnzimmer") if art == "gen" else ():
                    knopf = f'.ctl-card[data-raum="{raum}"] [data-v="plan"]'
                    await page.click(knopf)
                    await page.wait_for_selector(f"{knopf}.active")
                await page.click('.ctl-card[data-raum="kuche"] [data-a="boost"][data-d="60"]')
                await page.wait_for_selector('.ctl-card[data-raum="kuche"] .pill')
                await page.context.close()

            for art, port in ports.items():
                for reiter in FERTIG:
                    page = await seite(browser, port, reiter, "dark")
                    if reiter == "coach":
                        await page.click("#ki-start")
                        await page.wait_for_selector("#ki-tipps .tip")
                        await page.evaluate("document.getElementById('toast').hidden = true")
                    ablegen(f"{art}-{reiter}", rahmen(await page.screenshot(full_page=True)))
                    if reiter == "steuerung":
                        await page.click("#hp-set summary")
                        ablegen(f"{art}-heizperiode", rahmen(await page.locator("#hp-card").screenshot(), 12))
                    if art == "pm" and reiter == "coach":
                        await page.add_style_tag(content=".top{position:static!important}")
                        ablegen("pm-ki", rahmen(await page.locator(".co-sec").last.screenshot(), 0))
                        await page.click("#ki-was")
                        await page.wait_for_selector("#modal pre.json")
                        ablegen("pm-lagebericht", rahmen(await page.screenshot()))
                    await page.context.close()

            for art, reiter in (("pm", "uebersicht"), ("gen", "steuerung"), ("pm", "heizplan"), ("pm", "coach")):
                page = await seite(browser, ports[art], reiter, "dark", mobil=True)
                ablegen(f"mobil-{art}-{reiter}", rahmen(await page.screenshot(), 24, 16))
                await page.context.close()

            # Titelbild: Desktop hell, Smartphone dunkel
            desktop = await seite(browser, ports["pm"], "uebersicht", "light")
            handy = await seite(browser, ports["gen"], "steuerung", "dark", mobil=True)
            titel = twilight_bg(1600 * FAKTOR, 940 * FAKTOR)
            for page, x, y, radius in ((desktop, 60, 70, 16), (handy, 1180, 140, 32)):
                bild = Image.open(io.BytesIO(await page.screenshot())).convert("RGB")
                maske = Image.new("L", bild.size, 0)
                ImageDraw.Draw(maske).rounded_rectangle([0, 0, bild.width - 1, bild.height - 1], radius=radius * FAKTOR, fill=255)
                if page is handy:
                    k = 10 * FAKTOR
                    ImageDraw.Draw(titel).rounded_rectangle(
                        [x * FAKTOR - k, y * FAKTOR - k, x * FAKTOR + bild.width + k, y * FAKTOR + bild.height + k],
                        radius=radius * FAKTOR + k,
                        fill="#191537",
                        outline="#7C7698",
                        width=FAKTOR,
                    )
                titel.paste(bild, (x * FAKTOR, y * FAKTOR), maske)
            ablegen("titelbild", titel)
            await browser.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "images")
    ziel = ap.parse_args().out
    ziel.mkdir(parents=True, exist_ok=True)
    asyncio.run(main(ziel))
