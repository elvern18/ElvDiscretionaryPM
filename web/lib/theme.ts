// Shared theme constants for the Ink & Brass dark/light toggle.
// Dark is the product default; the toggle persists an explicit choice and the
// first-load script (components/layout/ThemeScript) honors prefers-color-scheme
// only when no choice has been stored yet.

export type Theme = "dark" | "light";

export const THEME_STORAGE_KEY = "elvpm-theme";

/** The inline, render-blocking script that sets the html class before paint. */
export const THEME_INIT_SCRIPT = `(function(){try{var k='${THEME_STORAGE_KEY}';var t=localStorage.getItem(k);if(t!=='dark'&&t!=='light'){t=window.matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';}var e=document.documentElement;e.classList.remove('dark','light');e.classList.add(t);}catch(e){}})();`;
