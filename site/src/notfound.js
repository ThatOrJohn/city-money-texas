// 404 page: put the missing address on the check and in the register, date the check, and
// let the reader bounce it again. Text goes in with textContent, never as HTML.

/** The address as the reader typed it, shortened for the check. Exported for tests. */
export function missingPath(pathname, base = "/", max = 34) {
  let path = pathname;
  try { path = decodeURIComponent(pathname); } catch { /* Keep it as it came. */ }
  if (base !== "/" && path.startsWith(base)) path = "/" + path.slice(base.length);
  return path.length > max ? `${path.slice(0, max - 1)}…` : path;
}

if (typeof document !== "undefined") {
  const base = new URL(document.baseURI).pathname;
  const full = missingPath(location.pathname, base, 200);
  for (const el of document.querySelectorAll("[data-path]")) el.textContent = full;
  const payee = document.querySelector("[data-payee]");
  if (payee) payee.textContent = missingPath(location.pathname, base, 24);
  const today = document.querySelector("[data-today]");
  if (today) today.textContent = new Date().toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });

  const scene = document.querySelector(".notfound-scene");
  const replay = document.querySelector("[data-replay]");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const sync = () => { replay.hidden = still.matches; };
  sync();
  still.addEventListener("change", sync);
  replay.addEventListener("click", () => {
    scene.classList.add("replaying");
    void scene.getBoundingClientRect(); // Restart the drop from the top.
    scene.classList.remove("replaying");
  });
}
