import { create } from "zustand";

export type Theme = "dark" | "light";
const root = () => document.documentElement;

export const useTheme = create<{ theme: Theme; toggle: () => void }>((set, get) => ({
  theme: root().dataset.theme === "light" ? "light" : "dark",
  toggle: () => {
    const theme = get().theme === "dark" ? "light" : "dark";
    root().dataset.theme = theme;
    try {
      localStorage.setItem("theme", theme);
    } catch {
      // Storage can be blocked; the theme then lasts for this visit.
    }
    set({ theme });
  },
}));
