const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
const toggle = document.querySelector("[data-snow-toggle]");
const stage = document.querySelector(".sleigh-stage");
const preferenceKey = "school.explorer.snowfall";
const flakeCount = 52;
const releaseIntervalMs = 720;
const pageSnow = document.createElement("div");
pageSnow.className = "snowfall snowfall-page";
pageSnow.setAttribute("aria-hidden", "true");
pageSnow.inert = true;
pageSnow.dataset.running = "false";
// Fill the entire loop with staggered launches, including across its seam.
pageSnow.style.setProperty("--snow-time", flakeCount * releaseIntervalMs + "ms");

for (let index = 0; index < flakeCount; index++) {
  const flake = document.createElement("span");
  const sway = 5 + index % 6;
  const crystal = index % 3 !== 2;
  const size = crystal ? 8 + index * 5 % 9 : 3 + index * 3 % 4;
  flake.classList.add("snowflake", crystal ? "snowflake-crystal" : "snowflake-dot");
  flake.classList.toggle("snowflake-gray", index % 2 === 1);
  if (crystal) flake.textContent = "❄︎";
  flake.style.setProperty("--snow-size", size * 1.5 + "px");
  flake.style.setProperty("--snow-x", ((index * 37 + 3) % 100) + "%");
  flake.style.setProperty("--snow-delay", index * releaseIntervalMs + "ms");
  flake.style.setProperty("--sway-time", sway + "s");
  flake.style.setProperty("--sway-delay", -(index * 13 % (2 * sway)) + "s");
  flake.style.setProperty("--snow-drift", 12 + index % 5 * 5 + "px");
  flake.style.setProperty("--snow-opacity", String(0.32 + index % 5 * 0.055));
  pageSnow.append(flake);
}
document.body.prepend(pageSnow);

let paused = false;
try {
  paused = localStorage.getItem(preferenceKey) === "off";
} catch {
  // The current page can still pause effects when storage is unavailable.
}

function applySnowPreference() {
  const enabled = !motion.matches && !paused;
  pageSnow.dataset.running = String(enabled);
  if (stage) stage.dataset.running = String(enabled);
  toggle.hidden = motion.matches;
  toggle.setAttribute("aria-pressed", String(enabled));
  toggle.title = enabled ? "Pause winter effects" : "Enable winter effects";
}

toggle.addEventListener("click", () => {
  paused = !paused;
  try {
    localStorage.setItem(preferenceKey, paused ? "off" : "on");
  } catch {
    // The preference still applies for the current page.
  }
  applySnowPreference();
});
motion.addEventListener("change", applySnowPreference);
window.addEventListener("storage", event => {
  if (event.key === preferenceKey || event.key === null) {
    paused = event.newValue === "off";
    applySnowPreference();
  }
});
applySnowPreference();
