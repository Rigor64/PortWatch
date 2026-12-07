"use strict";

/* Caricato nell'<head>, prima del foglio di stile: applica il tema prima del primo disegno,
   così la pagina non lampeggia col tema sbagliato. */
const theme = (() => {
  const CHOICES = ["light", "dark", "auto"];
  const systemDark = window.matchMedia("(prefers-color-scheme: dark)");

  const get = () => {
    const saved = localStorage.getItem("theme");
    return CHOICES.includes(saved) ? saved : "light";
  };

  const apply = () => {
    const choice = get();
    document.documentElement.dataset.theme = choice === "auto" ? (systemDark.matches ? "dark" : "light") : choice;
  };

  const set = (choice) => {
    localStorage.setItem("theme", choice);
    apply();
  };

  apply();
  systemDark.addEventListener("change", apply);  // conta solo con la scelta "auto"
  return { get, set };
})();
