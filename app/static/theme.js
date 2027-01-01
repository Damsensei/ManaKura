/* Thème clair / sombre / automatique. Chargé dans <head> (avant la feuille de style) pour
   éviter un flash de la mauvaise couleur. Choix mémorisé sur cet appareil. */
"use strict";
(() => {
  const KEY = "manga-theme";
  const get = () => { try { return localStorage.getItem(KEY) || "auto"; } catch { return "auto"; } };
  const system = matchMedia("(prefers-color-scheme: dark)");
  const isDark = (mode = get()) => mode === "dark" || (mode !== "light" && system.matches);
  const apply = (mode) => {
    if (mode === "light" || mode === "dark") document.documentElement.dataset.theme = mode;
    else delete document.documentElement.dataset.theme;
    const dark = isDark(mode);
    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) themeColor.content = dark ? "#1f0f1c" : "#faf5f8";
    const button = document.getElementById("theme-btn");
    if (button) { // le bouton montre ce que le clic donnera
      const label = `Passer au thème ${dark ? "clair" : "sombre"}`;
      button.title = label;
      button.setAttribute("aria-label", label);
      button.querySelector("use")?.setAttribute("href", dark ? "#i-sun" : "#i-moon");
    }
  };
  const set = (mode) => {
    try { if (mode === "auto") localStorage.removeItem(KEY); else localStorage.setItem(KEY, mode); } catch { /* indisponible */ }
    apply(mode);
    window.dispatchEvent(new CustomEvent("mt4:theme", { detail: mode })); // le réglage de Paramètres › Apparence suit
  };
  window.Theme = { get, set };
  // Une erreur de script ne doit jamais passer inaperçue : bandeau visible avec le détail
  // (fichier, ligne) à transmettre, au lieu d'un écran incomplet sans explication.
  window.addEventListener("error", (event) => {
    if (!event.message) return;
    const show = () => {
      let bar = document.getElementById("script-error");
      if (!bar) {
        bar = document.createElement("div");
        bar.id = "script-error";
        bar.className = "script-error";
        bar.setAttribute("role", "alert");
        document.body.prepend(bar);
      }
      const where = (event.filename || "").split("/").pop().split("?")[0];
      bar.textContent = `Erreur d'affichage : ${event.message}${where ? ` (${where}:${event.lineno})` : ""} — version ${document.querySelector('meta[name="app-version"]')?.content || "?"}`;
    };
    if (document.body) show(); else document.addEventListener("DOMContentLoaded", show);
  });
  apply(get());
  system.addEventListener("change", () => { if (get() === "auto") apply("auto"); });
  document.addEventListener("DOMContentLoaded", () => {
    apply(get());
    const button = document.getElementById("theme-btn");
    if (button) button.addEventListener("click", () => set(isDark() ? "light" : "dark"));
  });
})();
