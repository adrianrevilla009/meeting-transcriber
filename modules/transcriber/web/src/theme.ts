/** El tema: el del sistema o uno fijo, recordado en este navegador. Los colores están en styles/tokens.css. */
export type Theme = "auto" | "light" | "dark";
const KEY = "mt_theme";

export const theme = {
  get: (): Theme => {
    let saved: string | null = null;
    try {
      saved = localStorage.getItem(KEY);
    } catch {
      /* almacenamiento no disponible: manda el sistema */
    }
    return saved === "light" || saved === "dark" ? saved : "auto";
  },
  set: (value: Theme) => {
    if (value === "auto") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, value);
    theme.apply();
  },
  apply: () => {
    const value = theme.get();
    if (value === "auto") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = value;
  },
};
