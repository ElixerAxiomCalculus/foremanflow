import { useTheme } from "@/app/theme";

/** A round switch, half ink and half paper. */
export function ThemeSwitch() {
  const { theme, toggle } = useTheme();
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={theme === "dark" ? "Use the light theme" : "Use the dark theme"}
      className="grid size-11 place-items-center rounded-full border transition-colors duration-200 hover:border-ink"
    >
      <svg viewBox="0 0 20 20" className={`size-5 transition-transform duration-250 ${theme === "light" ? "rotate-180" : ""}`} aria-hidden>
        <circle cx="10" cy="10" r="8.5" fill="none" stroke="var(--ink)" strokeWidth="1.5" />
        <path d="M10 1.5a8.5 8.5 0 0 1 0 17z" fill="var(--ink)" />
      </svg>
    </button>
  );
}
