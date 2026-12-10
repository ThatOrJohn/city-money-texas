// The guide page: static text; only the masthead's city links come from the data.
import { cityNav } from "./dom.js";

fetch("./data/cities.json")
  .then((res) => (res.ok ? res.json() : Promise.reject(new Error(String(res.status)))))
  .then((cities) => cityNav(document.getElementById("city-nav"), cities, "guide"))
  .catch(console.error);
