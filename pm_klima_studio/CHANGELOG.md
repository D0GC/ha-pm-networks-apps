# Changelog

Ab 2026.12.1 folgen die Versionen dem Kalenderschema `JJJJ.MM.N` wie PM Klima.

## 2026.12.3 – 2026-12-23

Klima Studio folgt dem überarbeiteten Gestaltungsleitfaden von PM Networks („Twilight Edition“ 1.1). Die Oberfläche ist
ruhiger, besser lesbar und erstmals auch hell. Funktionen, Optionen und gespeicherte Daten bleiben unverändert.

### Neu

- **Helle Ansicht.** Bisher gab es nur die dunkle Oberfläche. Klima Studio folgt nun automatisch dem hellen oder
  dunklen Design von Home Assistant, eingebettet in PM Panel Studio dem Panel und sonst der Einstellung des Geräts.
- **Auswahl „Ansicht“** unten auf jeder Seite: Automatisch, Hell oder Dunkel. Die Wahl gilt je Gerät und Browser, damit
  zum Beispiel ein Wandtablet dunkel bleibt, während der PC hell arbeitet.
- **Symbole für Zustände.** Betriebsart („Auto“, „Hand“, „Aus“, „heizt“), Messwerte (in Ordnung, erhöht, kritisch) und
  Hinweise tragen ein Symbol. Zustände sind damit auch ohne Farbsehen zu unterscheiden.
- **Laufbalken bei der KI-Analyse** statt des kleinen drehenden Rings. Er zeigt deutlicher, dass die Auswertung noch läuft.

### Geändert

- **Farben und Kontrast.** Texte, Linien und Symbole verwenden auf Dunkel den helleren Akzent „Twilight Hell“, auf Hell
  „Twilight Purple“. Hinter Tabellen, Formularen und Diagrammen liegt eine ruhige Fläche statt des Farbverlaufs, Karten
  haben eine Kontur statt Schatten und Unschärfe.
- **Größere Schrift und Bedienflächen.** Fließtext und Beschriftungen sind größer, Überschriften klarer abgestuft.
  Schaltflächen, Auswahlfelder und Reiter sind mindestens 44 Pixel hoch und auf Tablets leichter zu treffen.
- **Schaltflächen.** Der Farbverlauf kennzeichnet nur noch die wichtigste Aktion einer Ansicht. Weitere Aktionen wie
  „Anwenden“ in den Raumkarten erscheinen als Kontur, gesperrte Schaltflächen gestrichelt.
- **Heizplan.** Die Temperatur der Blöcke zeigt eine Lila-Skala statt des Verlaufs von Lila nach Orange. Die Legende
  daneben bleibt, die Temperatur steht weiterhin in jedem Block.
- **Diagramme.** Datenreihen verwenden die Diagrammfarben der Marke, das Soll ist gestrichelt. Gelb und Rot stehen nur
  noch für Grenzwerte. Die Tagesmittel der Heizperiode sind einfarbig; ihre Lage zeigen die beiden Grenzlinien. Auf
  schmalen Bildschirmen überlappen die Zeitangaben nicht mehr.
- **Symbol und Logo der App** sowie alle Bilder der Anleitung sind erneuert.

### Behoben

- Im Wochenbericht ohne auffällige Räume stand an einer Stelle Programmtext statt des Satzes „… blieben im Rahmen.“
- Die Fußzeile nannte bei Version 2026.12.2 noch 2026.12.1. Ein Test vergleicht die Angaben nun.

### Hinweise zum Update

- Es sind keine Schritte nötig. Optionen, Heizpläne und Berichte bleiben erhalten.
- Nutzen Sie Home Assistant im hellen Design, erscheint Klima Studio nach dem Update hell. Wer die dunkle Ansicht
  behalten möchte, wählt unten auf der Seite unter „Ansicht“ den Eintrag „Dunkel“.
- Zeigt der Browser noch die alte Oberfläche, genügt einmaliges Neuladen der Seite.

## 2026.12.2 – 2026-12-01

Klima Studio kommt ohne Vorbelegung aus einer bestimmten Wohnung aus. Optionen, die bisher mit festen Entitäten
vorbelegt waren, bleiben leer und werden aus der eigenen Installation erkannt.

### Neu

- **Automatische Erkennung leerer Optionen.** Für `empfehlung`, `aussentemperatur`, `aussenfeuchte`,
  `heizperiode_entitaet`, `coach_ki_entitaet` und `wetter_entitaet` sucht Klima Studio bei jedem Abruf der Zustände
  die passende Entität selbst: den Empfehlungssensor von PM Klima (Attribut `beratung_aktiv`), Außentemperatur und
  -feuchte (Geräteklasse oder Einheit und „außen“, „outdoor“ oder „Wetterstation“ im Namen), einen Helfer mit
  „Heizperiode“ im Namen, die erste KI-Aufgabe und die erste Wetter-Entität. Das Protokoll der App nennt jede erkannte
  Entität („Option … erkannt“). Wer eine Entität einträgt, behält sie, solange es sie in Home Assistant gibt.
  Warum: Neue Installationen funktionieren ohne Nacharbeit, auch wenn Sensoren anders heißen.
- **Option `anrede`.** Optionale Anrede im Wochenbericht, z. B. `Sir`. Leer bleibt der Bericht ohne Anrede.
  Bisher enthielt eine der Einleitungen fest „Sir“.

### Geändert

- Die Vorbelegungen `input_boolean.pm_heizperiode`, `ai_task.claude_ai_task` und `weather.dwd_zuhause` entfallen in
  den Optionen. Ohne erkannten Heizperiode-Helfer legt „Einrichten“ weiterhin `input_boolean.pm_heizperiode` an.
- Ist keine KI-Aufgabe vorhanden, meldet der Klima-Coach „Es ist keine KI-Aufgabe vorhanden.“ statt einer leeren
  Entität.
- Anwesenheit im Lagebericht: Die Helfer `input_boolean.*_ist_zuhause` sind ausdrücklich optional; ohne sie zählen
  allein die Personen von Home Assistant.
- Raumnamen ohne Anzeigenamen: Die Umlaut-Korrektur deckt übliche Raumnamen ab (Küche, Büro, Gästezimmer …) und
  enthält keine wohnungsbezogenen Einträge mehr. Der Anzeigename des Bereichs hat wie bisher Vorrang.
- Dokumentation und Übersetzungen: Optionstabelle und Beispiele ohne Entitäten einer bestimmten Wohnung,
  Beschreibungen „Leer = automatisch erkannt“.

- **Lizenz.** PM Klima Studio ist ab dieser Version proprietäre Software von PM Networks (alle Rechte vorbehalten,
  siehe `LICENSE`), wie PM Panel Studio. Die Installation über den App-Store von Home Assistant zur eigenen, privaten
  Nutzung bleibt vorgesehen. Versionen bis 2026.12.1 erschienen unter der MIT-Lizenz; für sie gilt diese weiter.
  Dazu `AGENTS.md` mit den Regeln für KI-Assistenten.

### Hinweise zum Update

- Gespeicherte Optionen bleiben erhalten; eingetragene Entitäten gelten unverändert weiter. Wo bisher nur die
  Vorbelegung galt, übernimmt die Erkennung. Nach dem Update empfiehlt sich ein Blick in das Protokoll der App
  („Option … erkannt“); passt eine Entität nicht, tragen Sie die gewünschte in den Optionen ein.
- Die Anrede „Sir“ im Wochenbericht erscheint nur noch mit gesetzter Option `anrede`.

## 2026.12.1 – 2026-12-01

- Steuerung: Neuer Block „Lüften“ je Raum (benötigt PM Klima ab 2026.12.1). „Lüften (15 min)“ pausiert die Heizung von Hand; während des Lüftens „Lüften beenden“ und bei automatisch erkanntem Lüften zusätzlich „Kein Lüften (Fehlalarm)“. Die Statuszeile zeigt „Lüften erkannt · Heizung pausiert bis …“.
- Steuerung: Im Ofenraum neuer Block „Holzofen“ mit „Ofen brennt“ und „Ofen ist aus“ (schaltet `switch.pm_ofen`). Ein vermuteter Ofen wird hervorgehoben. Nachbarräume zeigen „Ofen an · Heizung abgesenkt“.
- API `/api/steuerung/{raum}`: neue Aktionen `lueften` (optional `dauer` 5 bis 120 Minuten), `lueften_beenden` (optional `fehlalarm`) und `ofen` (`an`). Mit älteren PM-Klima-Versionen vor 2026.12.1 antwortet die API mit 409 `version`. Im Modus `generisch` gibt es diese Aktionen nicht.
- Raumzustand enthält zusätzlich `lueften_bis`, `lueften_quelle`, `lueftungserkennung`, `ofen_rolle` und `ofen`.

## 1.2.2 – 2026-10-07

- Neue Option `panel_schluessel`: Mit demselben Schlüssel in PM Panel Studio (`klima_studio_schluessel`) zeigt das Wandpanel Klima Studio als eigene Seite. Zugelassen sind dann zusätzlich Anfragen aus dem internen App-Netz (172.30.32.0/23) mit diesem Schlüssel in der Kopfzeile `X-PM-Panel-Schluessel`; ohne Option bleibt Klima Studio wie bisher nur über Ingress erreichbar.

## 1.2.1 – 2026-09-28

- Behoben: Nach dem Zurückschalten von einem festen Modus (Sommer oder Heizperiode) auf Automatik hielt die Automatik im Übergangsbereich den Zustand des festen Modus fest; die Freigabe blieb z. B. nach „Sommer → Automatik“ trotz kühler Tage aus. Die letzte Entscheidung der Automatik wird jetzt getrennt gespeichert und von festen Modi nicht verändert. Im Übergangsbereich gilt sie, wenn sie höchstens 14 Tage alt ist; sonst entscheidet das jüngste abgeschlossene Tagesmittel (unter Heizgrenze plus halbe Hysterese = Heizperiode, sonst Sommer), ohne Daten gilt Heizperiode. Der aktuelle Zustand der Freigabe und feste Modi zählen im Übergangsbereich nicht mehr. Beim Wechsel auf Automatik wird das Ergebnis sofort angewendet. Gilt für beide Betriebsarten.
- Statustexte im Übergangsbereich nennen die Grundlage, z. B. „Übergangsbereich: letzte Entscheidung der Automatik (Heizperiode) bleibt.“
- Geprüft: Das laufende, unvollständige Tagesmittel des heutigen Tages zählte bereits bisher nicht mit (nur abgeschlossene Kalendertage in lokaler Zeit); dazu ein Test.
- Hinweis zum Update: Aus 1.2.0 gibt es noch keine gespeicherte Entscheidung der Automatik. Liegen die Tagesmittel im Übergangsbereich, gilt bei der ersten Prüfung deshalb einmalig die Regel mit dem jüngsten Tagesmittel.

## 1.2.0 – 2026-09-27

- Neue Option `betriebsart`: `pm_networks` (Standard) mit der Integration PM Klima, `generisch` für beliebige Thermostate ohne PM Klima. Im Modus `pm_networks` bleibt das Verhalten von 1.1.1 unverändert. Klima Studio erkennt, ob PM Klima geladen ist, und zeigt einen Hinweis, wenn die Betriebsart nicht passt; umgeschaltet wird nie automatisch.
- Generisch, Räume: aus den Bereichen von Home Assistant (Bereich der Entität vor dem des Geräts), Thermostate ohne Bereich als eigener Raum. Sensoren des Bereichs nach Geräteklasse. Mehrere Thermostate im Bereich: gesteuert wird eines, die übrigen werden genannt. Better Thermostat hat Vorrang vor seinen Quellgeräten. Entitäten von PM Klima werden nie als Thermostat verwendet.
- Generisch, Steuerung: Modi Plan, Hand und Aus über die Standard-Dienste `climate.*`. Zeitweise Temperatur (nur Plan), Handwert (nur Hand), Boost über das Preset `boost` oder höchstens 25 °C mit Rück-Timer, „Zurück zum Plan“. Timer und Modi liegen in `/data/coach.db` und überstehen einen Neustart. Thermostate mit Temperaturbereich werden nur angezeigt.
- Generisch, Plananwendung: Neue Option `plan_anwenden` (Standard an). Klima Studio stellt Räume im Modus Plan minütlich nach dem Heizplan ein, außerhalb der Blöcke auf die Absenktemperatur (neue Option `absenktemperatur`, Standard 17 °C, je Raum Override `absenk`).
- Generisch, Heizperiode: gleiche Automatik wie bisher, Zustand intern. Neue Option `sommer_aktion`: `plan_pausieren_und_aus` (Standard) pausiert die Heizpläne und schaltet Räume im Modus Plan aus, `plan_pausieren` pausiert nur. Zu Beginn der Heizperiode werden die Räume wieder eingeschaltet. `heizperiode_entitaet` wird generisch nur als optionaler Spiegel geschaltet.
- Sicherheitsmechanismen im generischen Modus: neue Räume starten im Modus Hand; geschrieben wird nur auf Thermostate im Zustand `heat` und nur bei geändertem Soll; Toleranz von halber Schrittweite, mindestens 0,25 °C; Handänderungen am Gerät gelten bis zum nächsten Planwechsel; kein Erhöhen bei offenem Fenster; Pause bei nicht verfügbarem Thermostat und Backoff nach Fehlern (bis 60 Minuten); Hinweis bei nicht übernommenem Sollwert.
- Klima-Coach nach Betriebsart: Regeln gekennzeichnet (70 mit PM Networks, 61 generisch), generische Gegenstücke für Plan, Hand und Aus, z. B. „Heizplan noch nicht aktiv“. Eigene Anweisungen an die KI je Betriebsart.
- Oberfläche: blendet Freigabe, Integrationsstatus, Hinweise der Integration und Schimmelrisiko nach Betriebsart ein. Übersicht generisch mit Karte „Betrieb“ und Status je Raum. Raumkarten generisch mit Plan-Soll, nächstem Wechsel und Hinweisen.
- Fußzeile mit „© 2026 PM Networks“.

## 1.1.1 – 2026-09-27

- Behoben: Die Reiter „Steuerung“, „Coach“ und die übrigen Reiter wurden nach einer langsam ladenden Übersicht von dieser überschrieben, man landete immer wieder auf der Übersicht. Ein veralteter Ladevorgang schreibt nicht mehr in die sichtbare Ansicht.
- Oberfläche wird über versionierte Pfade (`static/<version>/…`) und mit `Cache-Control: no-cache` ausgeliefert, damit nach einem Update keine zwischengespeicherte ältere Oberfläche läuft.

## 1.1.0 – 2026-09-26

- Neuer Reiter „Steuerung“: je Raum Betriebsart Auto, Hand oder Aus, zeitweise Temperatur (bis Planwechsel, 1 h, 3 h, dauerhaft; nur in Auto), Handwert, Boost (30, 60, 120 min) und „Zurück zum Plan“. Alle Befehle laufen über die Integration PM Klima; Klima Studio schaltet keine Thermostate selbst.
- Heizperiode und Sommerbetrieb: Klima Studio schaltet eine Freigabe-Entität (Standard `input_boolean.pm_heizperiode`), die in der Integration als Freigabe eingetragen wird. Modi Automatik, Heizperiode, Sommer. Automatik nach Tagesmittel der Außentemperatur (Heizgrenze 13 °C, Hysterese 2 K, 2 Tage bis Beginn, 3 Tage bis Ende, einstellbar). Der Helfer lässt sich per „Einrichten“ anlegen; er steht danach auf an, außer die Tagesmittel zeigen eindeutig das Ende der Heizperiode. Feste Modi werden bei jeder Prüfung durchgesetzt, das Umschalten auf Sommer erfordert eine Bestätigung. Winterschutz: Steht die Freigabe in der Automatik länger als 6 Stunden auf aus, obwohl Heizperiode ermittelt ist, wird sie wieder eingeschaltet.
- Neuer Reiter „Coach“: lokale Hinweise aus einer Wissensdatenbank mit 70 Regeln, Rückmeldung „Erledigt“ und „7 Tage ausblenden“, dazu die Empfehlungen der Integration.
- KI-Analyse auf Knopfdruck über eine `ai_task`-Entität (Standard `ai_task.claude_ai_task`), mit Vorschau des übermittelten Lageberichts und Verlauf. Vorgeschlagene Maßnahmen werden nie automatisch ausgeführt.
- Neue Optionen `heizperiode_entitaet`, `coach_ki_entitaet`, `coach_anwesenheit`, `wetter_entitaet`.
- Neue SQLite-Datenbank `/data/coach.db` für Einstellungen, Rückmeldungen, KI-Analysen (höchstens 50) und ein Ereignisprotokoll (höchstens 2000 Einträge).

## 1.0.1 – 2026-09-25

- Heizplan: Beim Speichern müssen alle sieben Tage übermittelt werden. Ein vollständig leerer Plan wird nur nach ausdrücklicher Bestätigung (Rückfrage in der Oberfläche) geschrieben.
- Heizplan: Sekunden in Zeitangaben (z. B. 06:00:30) bleiben erhalten.
- Heizplan: Speicher-ID wird ausschließlich aus der Entitätsregistrierung gelesen. Ist sie nicht lesbar, wird der Vorgang abgebrochen statt eine ID anzunehmen. Zuordnungs-Cache begrenzt und bei Raumaktualisierung geleert.
- Raum-Overrides: je Feld nur passende Domänen (Heizplan nur `schedule.*`).
- WebSocket: offene Anfragen je Verbindung verwaltet; ein Neuaufbau bricht keine neuen Anfragen mehr ab.
- Zeitzone wird beim Start im Hintergrund erneut geladen, falls Home Assistant noch nicht bereit ist; der Berichtstermin wird danach neu berechnet.
- Historien-Cache auf 800 Einträge erweitert.
- Oberfläche: alle dynamischen Texte konsequent maskiert, auch in Diagramm-Tooltips und Legenden.
- `build.yaml` entfernt, das Base-Image steht als Multi-Arch-Tag im Dockerfile. Watchdog auf `/api/health`.

## 1.0.0 – 2026-09-25

- Erste Version.
- Heizplan-Editor für die `schedule`-Helfer der Integration PM Klima: Wochenansicht, Blöcke ziehen, verschieben, verlängern, Temperatur in 0,5-°C-Schritten, Tag kopieren (Werktage, Wochenende), Änderungsübersicht vor dem Speichern, Warnung bei Fremdänderung.
- Auswertungen für 24 Stunden, 7 und 30 Tage: Heizstunden, Soll und Ist, Luftfeuchte und Schimmelrisiko (70/80 %), CO2 (1000/1400 ppm), Fensterzeiten, Lüftungserfolg.
- Wochenbericht mit Archiv (12 Berichte) und optionalem Push.
