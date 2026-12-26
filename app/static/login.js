document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const error = document.getElementById("login-error");
  error.textContent = "";
  const response = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
    body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
  });
  if (response.ok) {
    location.href = "/";
  } else {
    const body = await response.json().catch(() => ({}));
    error.textContent = typeof body.detail === "string" ? body.detail : "Connexion refusée.";
  }
});

// Navigateur Android (hors application) : proposer l'APK fourni par ce serveur.
if (/android/i.test(navigator.userAgent) && !window.MangaTrackApp) {
  fetch("/api/mobile").then((r) => r.json()).then(({ apk }) => {
    document.getElementById("android-app").hidden = !apk;
  }).catch(() => {});
}
