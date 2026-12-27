/* « Synchroniser avec MangaTrack » : service en ligne prévu, qui n'existe pas encore.
   Ce module est la seule place où il se branchera ; d'ici là il ne contient ni adresse ni appel réseau, et rien ne
   permet de l'activer (tests/test_cloud.py). Sans lien avec l'association à un serveur personnel (app/link.py). */

export const cloud = Object.freeze({
  available: false,
  /** Point d'entrée futur : refuse toujours tant que le service n'existe pas. */
  async connect() { throw new Error("Synchroniser avec MangaTrack : bientôt disponible."); },
});
