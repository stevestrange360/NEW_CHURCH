// Tiny niceties only (no fragile animations)
(() => {
  const alerts = document.querySelectorAll(".alert");
  alerts.forEach((a) => {
    a.addEventListener("click", () => a.remove());
  });

  // Fullscreen toggle for dashboard charts
  document.querySelectorAll(".chart-fullscreen-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const card = btn.closest(".chart-card");
      if (!card) return;

      if (!document.fullscreenElement) {
        if (card.requestFullscreen) {
          card.requestFullscreen();
        }
      } else {
        if (document.exitFullscreen) {
          document.exitFullscreen();
        }
      }
    });
  });
})();

