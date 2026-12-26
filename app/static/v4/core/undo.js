/* « Annuler » après « Marquer possédé » / « Retirer de la collection » : le serveur renvoie l'état
   d'avant dans `undo`, renvoyé tel quel à POST /api/owned/undo (dates d'acquisition comprises). */
import * as store from "./store.js";
import { send } from "./api.js";
import { toast } from "./ui.js";

/** Rend l'état d'avant. `results` : réponses des actions (celles sans `undo`, mises en file hors ligne, sont ignorées). */
export async function undoOwned(results) {
  for (const undo of results.map((r) => r?.undo).filter((u) => u?.items?.length)) {
    await send("/api/owned/undo", "POST", undo, { noQueue: true });
  }
}

/** Message de réussite avec « Annuler » ; `after` : rafraîchissement de la page (défaut : recharger les données). */
export function undoToast(message, results, after = () => store.load({ force: true })) {
  const undoable = results.some((r) => r?.undo?.items?.length);
  toast(message, { tone: "success", action: undoable ? { label: "Annuler", onClick: async () => {
    try {
      await undoOwned(results);
      await after();
      toast("Action annulée.", { tone: "success" });
    } catch (error) { toast(error.message, { tone: "error" }); }
  } } : undefined });
}
