/* PM Klima Studio – helle oder dunkle Ansicht. Läuft im <head>, damit die Seite nicht in der falschen Farbe aufblitzt.
   Auswahl „auto“ folgt der Umgebung: Home Assistant, sonst der einbettenden Seite (PM Panel Studio), sonst dem System. */
(function () {
  "use strict";
  const KEY = "pm-klima-studio-ansicht";
  const WAHL = ["auto", "light", "dark"];
  const system = window.matchMedia("(prefers-color-scheme: light)");
  let wahl = "auto";
  try { const w = localStorage.getItem(KEY); if (WAHL.includes(w)) wahl = w; } catch (_) { /* Speicher gesperrt: automatisch */ }

  function umgebung() {
    try {
      if (window.parent !== window) {
        const doc = window.parent.document;
        const ha = doc.querySelector("home-assistant");
        const dunkel = ha && ha.hass && ha.hass.themes && ha.hass.themes.darkMode;
        if (typeof dunkel === "boolean") return dunkel ? "dark" : "light";
        const schema = window.parent.getComputedStyle(doc.documentElement).colorScheme;
        if (schema === "dark" || schema === "light") return schema;
      }
    } catch (_) { /* fremde Herkunft: Systemeinstellung */ }
    return system.matches ? "light" : "dark";
  }
  function anwenden() {
    const ziel = wahl === "auto" ? umgebung() : wahl;
    if (document.documentElement.dataset.theme !== ziel) document.documentElement.dataset.theme = ziel;
  }

  anwenden();
  if (system.addEventListener) system.addEventListener("change", anwenden);
  window.addEventListener("focus", anwenden);
  window.addEventListener("hashchange", anwenden);
  document.addEventListener("visibilitychange", anwenden);
  document.addEventListener("DOMContentLoaded", () => {
    const feld = document.getElementById("ansicht");
    if (!feld) return;
    feld.value = wahl;
    feld.addEventListener("change", () => {
      wahl = WAHL.includes(feld.value) ? feld.value : "auto";
      try { localStorage.setItem(KEY, wahl); } catch (_) { /* gilt dann nur bis zum Neuladen */ }
      anwenden();
    });
  });
})();
