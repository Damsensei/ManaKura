/* Déconnexion, demandée depuis le menu du profil ou Paramètres › Profil et comptes. */
import { plural } from "./format.js";
import * as offline from "./offline.js";
import { Modal, h, toast } from "./ui.js";

/** Écritures faites hors ligne et pas encore envoyées : la personne choisit ce qu'elles deviennent. */
export async function logOut() {
  const { waiting, refused } = await offline.pending();
  if (!waiting && !refused) return offline.logout();
  const modal = Modal({ title: "Modifications non enregistrées",
    content: h("div", { class: "stack-s" },
      h("p", { text: `Faites hors ligne sur cet appareil : ${[waiting && `${waiting} en attente d'envoi`, refused && plural(refused, "refusée par le serveur", "refusées par le serveur")].filter(Boolean).join(", ")}.` }),
      h("p", { class: "small muted", text: "« Garder » : elles restent dans ce navigateur, invisibles pour les autres comptes, et partent à votre prochaine connexion ici. Sur un appareil qui n'est pas à vous, envoyez-les ou effacez-les." })),
    actions: [{ label: "Effacer", variant: "danger", value: "drop" }, { label: "Garder", variant: waiting ? "ghost" : "primary", value: "keep" }, ...(waiting ? [{ label: "Envoyer", variant: "primary", value: "send" }] : [])] });
  const choice = await modal.closed;
  if (choice === "send") {
    await offline.replay();
    const left = await offline.pending();
    if (left.waiting) return toast("Envoi impossible pour le moment : vous restez connecté.", { tone: "error" });
    if (left.refused) return toast("Certaines modifications ont été refusées : voyez le détail dans le bandeau avant de vous déconnecter.", { tone: "error" });
  }
  return ["send", "keep", "drop"].includes(choice) ? offline.logout({ keep: choice === "keep" }) : null;
}
