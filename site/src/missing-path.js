/** The address as the reader typed it, shortened for the check. Exported for tests. */
export function missingPath(pathname, base = "/", max = 34) {
  let path = pathname;
  try { path = decodeURIComponent(pathname); } catch { /* Keep it as it came. */ }
  if (base !== "/" && path.startsWith(base)) path = "/" + path.slice(base.length);
  return path.length > max ? `${path.slice(0, max - 1)}…` : path;
}

/** Prefer an explicit city, then a broken city report path, then the saved choice. */
export function recoveryCity(path, choice, cities) {
  const slug = /^\/city\/([^/]+)/i.exec(path)?.[1].toLowerCase().replace(/[- ]/g, "_");
  const selected = cities.find(c => c.jurisdiction === choice.city);
  if (choice.from === "url") return selected;
  return cities.find(c => c.jurisdiction === slug) ?? selected;
}
