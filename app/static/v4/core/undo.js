/* « Annuler » après « Marquer possédé » / « Retirer de la collection » : le serveur renvoie l'état
   d'avant dans `undo`, renvoyé tel quel à POST /api/owned/undo (dates d'acquisition comprises). */
import * as store from "./store.js";
import { COLLECTION_HEADER, collectionId, send } from "./api.js";
import { cancelWrite } from "./offline.js";
import { toast } from "./ui.js";

/** Rend l'état d'avant. `results` : réponses des actions (`local` : enregistrée sur l'appareil, peut-être pas encore envoyée) ;
    `collection` : celle où elles ont été faites, nommée même si une autre s'ouvre entre-temps. */
export async function undoOwned(results, collection) {
  const headers = { [COLLECTION_HEADER]: collection || "" };
  const late = await Promise.all(results.filter((r) => r?.local).map((r) => cancelWrite(r.local)));
  for (const undo of [...results, ...late].map((r) => r?.undo).filter((u) => u?.items?.length)) {
    await send("/api/owned/undo", "POST", undo, { noQueue: true, headers });
  }
}

/** Message de réussite avec « Annuler » ; `after` : rafraîchissement de la page (défaut : recharger les données). */
export function undoToast(message, results, after = store.refresh) {
  const from = collectionId();
  const undoable = results.some((r) => r?.undo?.items?.length || r?.local);
  toast(message, { tone: "success", action: undoable ? { label: "Annuler", onClick: async () => {
    try {
      await undoOwned(results, from);
      await after();
      toast("Action annulée.", { tone: "success" });
    } catch (error) { toast(error.message, { tone: "error" }); }
  } } : undefined });
}
