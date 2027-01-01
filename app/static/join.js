/* Invitation (/rejoindre#CODE) : ouvre l'application Android avec l'adresse de ce serveur et le code. Le code reste dans
   le fragment : il n'est ni envoyé au serveur, ni écrit dans ses journaux. */
(() => {
  const code = location.hash.slice(1).toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (code.length !== 16) {
    document.getElementById("join-error").textContent = "Cette invitation est incomplète : demandez qu'on vous renvoie le lien entier.";
    return;
  }
  document.getElementById("join").hidden = false;
  document.getElementById("join-open").href = `manakura://synchro?url=${encodeURIComponent(location.origin)}&code=${code}`;
  document.getElementById("join-copy").addEventListener("click", async () => {
    const said = document.getElementById("join-copied");
    try { await navigator.clipboard.writeText(location.href); said.textContent = "Lien copié."; } catch { said.textContent = "Copie refusée : copiez l'adresse de cette page."; }
  });
})();
