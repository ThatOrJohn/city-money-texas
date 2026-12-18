import { cityChoice, cityDirectory } from "./shell.js";
import { missingPath, recoveryCity } from "./missing-path.js";

// The production <base> points to the project root. In development resolve from 404.html.
const base = new URL("./", document.baseURI).pathname;
const path = missingPath(location.pathname, base, 80);
document.querySelector("[data-path]").textContent = path;
document.querySelector("[data-payee]").textContent = missingPath(location.pathname, base, 18);
document.querySelector("[data-today]").textContent = new Date().toLocaleDateString("en-US",
  { month: "short", day: "numeric", year: "numeric" });
// A fragment alone would send the skip link to the project homepage.
document.querySelector(".skip-link").href = location.href.split("#")[0] + "#main";

Promise.all([cityDirectory, cityChoice]).then(([cities, choice]) => {
  const city = recoveryCity(path, choice, cities);
  if (!city) return;
  const label = document.querySelector("[data-destination]");
  label.textContent = `Open ${city.name} report`;
  label.parentElement.href = `./?city=${city.jurisdiction}`;
  document.querySelector("[data-payments]").href = `./payment-search.html?city=${city.jurisdiction}`;
  document.querySelector("[data-all]").hidden = false;
}, () => { /* Keep the static links if the directory is offline. */ });

const scene = document.querySelector(".notfound-scene");
const replay = document.querySelector("[data-replay]");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const sync = () => { replay.hidden = still.matches; };
sync();
still.addEventListener("change", sync);
replay.addEventListener("click", () => {
  for (const animation of scene.getAnimations({ subtree: true })) animation.currentTime = 0;
});
