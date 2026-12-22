"use strict";

for (const player of document.querySelectorAll("#cv-movies details")) {
  const video = player.querySelector("video");
  player.addEventListener("toggle", () => {
    if (!player.open) video.pause();
    else if (!video.src) video.src = player.querySelector("a").href;
  });
}

const guide = document.querySelector("#cv-guide");
const steps = [...document.querySelectorAll('span[id^="demo-"]')]
  .filter(anchor => anchor.id !== "demo-local")
  .map(anchor => anchor.closest("section"));
const meter = guide.querySelector("progress");
if (steps.length === meter.max && steps.every(Boolean)) {
  const checks = steps.map(section => {
    const label = document.createElement("label");
    const check = document.createElement("input");
    label.className = "cv-done";
    check.type = "checkbox";
    check.addEventListener("change", showProgress);
    label.append(check, "Step complete");
    section.append(label);
    return check;
  });
  function showProgress() {
    meter.value = checks.filter(check => check.checked).length;
    guide.querySelector("output").textContent = meter.value + " of " + meter.max + " steps";
  }
  showProgress();
  meter.parentElement.hidden = false;
}

const range = document.querySelector("#cv-stop");
const frames = document.querySelector("#cv-frames");
for (let i = 0; i < Number(range.max); i++) {
  const frame = document.createElement("span");
  frame.textContent = i;
  frames.append(frame);
}
function showRange() {
  const stop = Number(range.value);
  document.querySelector("#cv-selection").textContent = "0:" + stop;
  for (const [i, frame] of [...frames.children].entries()) {
    frame.classList.toggle("included", i < stop);
  }
  document.querySelector("#cv-elapsed").textContent =
    stop + (stop === 1 ? " frame" : " frames") + " · Last frame " + (stop - 1);
}
range.addEventListener("input", showRange);
showRange();
document.querySelector("#cv-range").hidden = false;
