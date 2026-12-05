/** Colour themes: Curodav's, which include Redpine, the look Pineart came with. The page hands over the list and the
 * theme set in Curodav. */
export interface Theme { key: string; name: string; accent: string; ink: string }

/** The red Pineart ships with; it also stands for "no accent chosen". */
export const PINEART_ACCENT = "#e63946";
const REDPINE: Theme = { key: "redpine", name: "Redpine", accent: PINEART_ACCENT, ink: "#fff" };

function server(): { own: string; themes: Theme[] } {
  try {
    return JSON.parse(document.getElementById("curodavThemes")?.textContent ?? "");
  } catch {
    return { own: "redpine", themes: [REDPINE] };
  }
}
const { own, themes } = server();
export const THEMES: Theme[] = themes;
/** A stored choice as a theme key: Redpine was called "pineart" before. */
export const themeKey = (picked: string): string => (picked === "pineart" ? "redpine" : picked);
/** The theme in force for a stored choice: "" is whatever Curodav is set to. */
export const themeFor = (picked: string): Theme => THEMES.find((t) => t.key === (themeKey(picked) || own)) ?? REDPINE;
