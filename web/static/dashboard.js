/* The dashboard is server-rendered; HTMX swaps in the fragments. This file only
   reports requests that never produced a usable answer. */

"use strict";

function report(message) {
  const box = document.getElementById("dash-error");
  // Clear first so a repeated message is announced again.
  box.textContent = "";
  requestAnimationFrame(() => { box.textContent = message; });
}

document.addEventListener("htmx:sendError", () => {
  report("Could not reach the review server. Nothing was confirmed as saved. Check that it is running, then try again.");
});

document.addEventListener("htmx:responseError", (event) => {
  report(`The review server returned an error (${event.detail.xhr.status}). Reload the page to see what was recorded.`);
});

document.addEventListener("htmx:beforeRequest", () => {
  document.getElementById("dash-error").textContent = "";
});
