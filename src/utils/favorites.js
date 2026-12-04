export const FAVORITES_KEY = "ln_favorite_series";

// Normalize series title into a consistent key (e.g., "Tearmoon Empire" -> "tearmoon-empire")
export function getSeriesKey(title) {
  return String(title || "")
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}