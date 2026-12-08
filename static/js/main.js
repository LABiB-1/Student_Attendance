const liveSession = document.querySelector("[data-live-session]");

if (liveSession) {
  const count = liveSession.querySelector("#present-count");
  const results = liveSession.querySelector("#attendance-results");
  const parser = new DOMParser();

  async function refreshAttendance() {
    try {
      if (!document.hidden) {
        const response = await fetch(liveSession.dataset.refreshUrl, { cache: "no-store" });
        if (response.ok) {
          const page = parser.parseFromString(await response.text(), "text/html");
          const updated = page.querySelector("[data-live-session]");
          if (updated?.dataset.liveSession !== liveSession.dataset.liveSession) {
            window.location.reload();
            return;
          }

          const updatedCount = updated.querySelector("#present-count").textContent;
          if (count.textContent !== updatedCount) {
            count.textContent = updatedCount;
          }
          const updatedResults = updated.querySelector("#attendance-results");
          if (results.innerHTML !== updatedResults.innerHTML) {
            results.replaceChildren(...updatedResults.childNodes);
          }
        }
      }
    } catch {
      // Keep the visible records during a connection interruption.
    }
    window.setTimeout(refreshAttendance, 3000);
  }

  window.setTimeout(refreshAttendance, 3000);
}
