"""Comptes, profils, collections et droits (app/registry.py).

Ces routes sont hors de toute collection (app/access.py, niveaux SESSION et ADMIN) : chacune vérifie elle-même le
droit sur la collection nommée dans son adresse. Collection inconnue ou fermée à cette personne : 404 dans les deux cas."""
import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, config, db, devices, erase, link, moves, registry, timeutil, vault
from .schemas import BaseModel, Field, field_validator

router = APIRouter()
Auth = [Depends(auth.require_user)]
_OWNED = """SELECT COUNT(*) FROM (SELECT volume_id FROM possessions UNION SELECT volume_id FROM local_possessions WHERE owned=1)
            WHERE volume_id NOT IN (SELECT volume_id FROM local_possessions WHERE owned=0)"""


def _mine(request, collection_id, owner=True):
    user = auth.current_user(request)
    found = next((c for c in registry.visible(user["id"]) if c["id"] == collection_id), None)
    if not found:
        raise HTTPException(status_code=404, detail="Collection introuvable.")
    if owner and found["role"] != "proprietaire":
        raise HTTPException(status_code=403, detail="Réservé au propriétaire de la collection.")
    return user, found


# ---- collections --------------------------------------------------------------------------------
@router.get("/api/collections", dependencies=Auth)
def collections_list(request: Request):
    user = auth.current_user(request)
    active = registry.current_collection(registry.user(user["id"]))
    result = []
    for item in registry.visible(user["id"]):
        try:
            with db.use(item["id"]), db.session() as connection:
                volumes = connection.execute(_OWNED).fetchone()[0]
        except registry.DAMAGED as error:
            registry.mark_damaged(item["id"], error)
            volumes = None
        owner = user["username"] if item["owner_id"] == user["id"] else auth.public_user(registry.user(item["owner_id"]))["username"]
        result.append({"id": item["id"], "name": item["name"], "role": item["role"], "owner": owner,
                       "archived_at": item["archived_at"], "active": bool(active) and item["id"] == active["id"], "volumes": volumes,
                       "unavailable": volumes is None, "shared": bool(item["shared"])})
    return result


class NameInput(BaseModel):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def _trim(cls, value):
        if not value.strip():
            raise ValueError("nom vide")
        return " ".join(value.split())


def _one(request, collection_id):
    return next(c for c in collections_list(request) if c["id"] == collection_id)


@router.post("/api/collections", dependencies=Auth, status_code=201)
def collections_create(values: NameInput, request: Request):
    """Nouvelle collection, vide et privée. Elle ne devient pas la collection affichée : c'est un geste à part."""
    user = auth.current_user(request)
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Seul l'administrateur crée des collections.")
    if sum(c["role"] == "proprietaire" for c in registry.visible(user["id"])) >= registry.MAX_COLLECTIONS:
        raise HTTPException(status_code=409, detail=f"{registry.MAX_COLLECTIONS} collections au maximum.")
    return _one(request, registry.create_collection(user["id"], values.name))


@router.patch("/api/collections/{collection_id}", dependencies=Auth)
def collections_rename(collection_id: str, values: NameInput, request: Request):
    _mine(request, collection_id)
    with registry.session() as connection:
        connection.execute("UPDATE collections SET name=? WHERE id=?", (values.name, collection_id))
    return _one(request, collection_id)


@router.post("/api/collections/{collection_id}/activer", dependencies=Auth)
def collections_activate(collection_id: str, request: Request):
    user, _ = _mine(request, collection_id, owner=False)
    registry.update_user(user["id"], active_collection=collection_id)
    return _one(request, collection_id)


@router.post("/api/collections/{collection_id}/archiver", dependencies=Auth)
def collections_archive(collection_id: str, request: Request):
    """Lecture seule et tâches périodiques arrêtées ; rien n'est supprimé."""
    user, _ = _mine(request, collection_id)
    with registry.session() as connection:
        if not any(c["role"] == "proprietaire" and not c["archived_at"] and c["id"] != collection_id for c in registry.visible(user["id"])):
            raise HTTPException(status_code=409, detail="C'est votre seule collection ouverte : créez-en ou restaurez-en une autre d'abord.")
        connection.execute("UPDATE collections SET archived_at=COALESCE(archived_at, ?) WHERE id=?", (timeutil.now_iso(), collection_id))
        connection.execute("UPDATE users SET active_collection=NULL WHERE id=? AND active_collection=?", (user["id"], collection_id))
    return _one(request, collection_id)


@router.post("/api/collections/{collection_id}/restaurer", dependencies=Auth)
def collections_restore(collection_id: str, request: Request):
    _mine(request, collection_id)
    with registry.session() as connection:
        connection.execute("UPDATE collections SET archived_at=NULL WHERE id=?", (collection_id,))
    return _one(request, collection_id)


class MoveInput(BaseModel):
    to: str = Field(min_length=1, max_length=80)
    series: list[str] = Field(min_length=1, max_length=moves.MAX_SERIES)
    check: Optional[str] = Field(default=None, max_length=40)  # celui de l'aperçu ; absent : l'aperçu seulement


@router.post("/api/collections/{collection_id}/deplacer", dependencies=Auth)
def collections_move(collection_id: str, values: MoveInput, request: Request):
    """Séries déplacées vers une autre collection, avec tout ce qui leur est attaché (app/moves.py)."""
    if values.to == collection_id:
        raise HTTPException(status_code=422, detail="Choisissez une autre collection.")
    for found in (_mine(request, i, owner=False)[1] for i in (collection_id, values.to)):
        if found["role"] == "lecteur":
            raise HTTPException(status_code=403, detail=f"« {found['name']} » est en consultation : rien ne peut y être déplacé.")
        if found["archived_at"]:
            raise HTTPException(status_code=423, detail=f"« {found['name']} » est archivée : restaurez-la d'abord.")
    try:
        return moves.move(collection_id, values.to, values.series, values.check)
    except moves.Refused as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/api/collections/{collection_id}/suppression", dependencies=Auth)
def collections_loss(collection_id: str, request: Request):
    """Ce que la suppression effacerait."""
    return _erasing(erase.preview, _mine(request, collection_id)[1])


class EraseInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.delete("/api/collections/{collection_id}", dependencies=Auth)
def collections_erase(collection_id: str, values: EraseInput, request: Request):
    """Définitif : collection archivée, nom retapé."""
    _erasing(erase.erase, _mine(request, collection_id)[1], values.name)
    return {"status": "ok"}


def _erasing(function, *args):
    try:
        return function(*args)
    except (erase.Refused, vault.VaultError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


# ---- partage --------------------------------------------------------------------------------------
@router.get("/api/collections/{collection_id}/membres", dependencies=Auth)
def members_list(collection_id: str, request: Request):
    _mine(request, collection_id)
    with registry.session() as connection:
        return [dict(r) for r in connection.execute(
            """SELECT u.id, u.username, m.role, m.added_at FROM members m JOIN users u ON u.id=m.user_id
               WHERE m.collection_id=? ORDER BY u.username""", (collection_id,))]


class MemberInput(BaseModel):
    role: Literal["contributeur", "lecteur"]


def _target(request, text):
    """Compte désigné par son identifiant ou par son nom exact : la liste des comptes reste à l'administrateur."""
    found = registry.user(text) or registry.user_named(text)
    historic = auth.public_user(registry.user(registry.OWNER))
    if not found and text.casefold() == historic["username"].casefold():
        found = registry.user(registry.OWNER)
    if not found or found["disabled_at"]:
        raise HTTPException(status_code=404, detail="Compte inconnu.")
    return found


@router.put("/api/collections/{collection_id}/membres/{user_id}", dependencies=Auth)
def members_put(collection_id: str, user_id: str, values: MemberInput, request: Request):
    user, _ = _mine(request, collection_id)
    target = _target(request, user_id)
    if target["id"] == user["id"]:
        raise HTTPException(status_code=409, detail="Vous êtes déjà propriétaire de cette collection.")
    if target["role"] == "viewer" and values.role != "lecteur":
        raise HTTPException(status_code=409, detail="Ce compte est un Viewer : il consulte seulement.")
    with registry.session() as connection:
        connection.execute("""INSERT INTO members(collection_id, user_id, role, added_at) VALUES(?,?,?,?)
                              ON CONFLICT(collection_id, user_id) DO UPDATE SET role=excluded.role""",
                           (collection_id, target["id"], values.role, timeutil.now_iso()))
    return members_list(collection_id, request)


@router.delete("/api/collections/{collection_id}/membres/{user_id}", dependencies=Auth)
def members_delete(collection_id: str, user_id: str, request: Request):
    """Retrait par le propriétaire, ou départ d'un membre. Sur un téléphone : ne plus consulter cette collection ici."""
    user, found = _mine(request, collection_id, owner=user_id != auth.current_user(request)["id"])
    if config.PHONE and found["role"] == "lecteur":
        _erasing(link.quit_viewed, collection_id, user["id"])
        return {"status": "ok"}
    with registry.session() as connection:
        if not connection.execute("DELETE FROM members WHERE collection_id=? AND user_id=?", (collection_id, user_id)).rowcount:
            raise HTTPException(status_code=404, detail="Cette personne n'a pas accès à la collection.")
    devices.detach(user_id, collection_id)
    return {"status": "ok"}


# ---- comptes (serveur) ou profils (téléphone) ---------------------------------------------------------
def _account(row, me):
    """`collections` : seulement celles de la personne qui demande ; `others` : combien d'autres, sans les nommer."""
    seen = registry.visible(row["id"])
    linked = [{"id": c["id"], "name": c["name"]} for c in seen if c["owner_id"] == me and c["role"] != "proprietaire"]
    return {**auth.public_user(row), "color": row["color"], "created_at": row["created_at"], "disabled_at": row["disabled_at"],
            "me": row["id"] == me, "collections": linked, "others": 0 if row["id"] == me else len(seen) - len(linked)}


@router.get("/api/comptes", dependencies=Auth)
def accounts_list(request: Request):
    me = auth.current_user(request)["id"]
    with registry.session() as connection:
        rows = [dict(r) for r in connection.execute("SELECT * FROM users ORDER BY created_at, id")]
    return [_account(r, me) for r in rows]


_COLOR = r"^#[0-9a-fA-F]{6}$"
Role = Literal["admin", "membre", "viewer"]  # à l'écran : Admin, Utilisateur, Viewer
NO_LINK = "Choisissez au moins une collection pour ce compte."


class AccountInput(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: Optional[str] = Field(default=None, min_length=10, max_length=200)
    role: Role = "membre"
    color: Optional[str] = Field(default=None, pattern=_COLOR)
    collections: list[str] = Field(default=[], max_length=200)  # Utilisateur ou Viewer : celles de l'administrateur qu'il ouvre


class AccountPatch(BaseModel):
    username: Optional[str] = Field(default=None, min_length=1, max_length=60)
    password: Optional[str] = Field(default=None, min_length=10, max_length=200)
    role: Optional[Role] = None
    collections: Optional[list[str]] = Field(default=None, max_length=200)
    disabled: Optional[bool] = None
    revoke_accesses: bool = False  # avec un nouveau mot de passe : ferme aussi auth.revoke_accesses
    color: Optional[str] = Field(default=None, pattern=_COLOR)


def _name(text):
    """Nom libre pour un profil ; pour un compte, celui qui sert à se connecter. Jamais un nom réservé."""
    name = " ".join(text.split())
    if not name or (not config.PHONE and not all(c.isalnum() or c in "_.@-" for c in name)):
        raise HTTPException(status_code=422, detail="Nom : lettres, chiffres, point, tiret, souligné ou @, sans espace.")
    reserved = {registry.OWNER, auth.PHONE_USER, auth.public_user(registry.user(registry.OWNER))["username"].casefold()}
    if name.casefold() in reserved:
        raise HTTPException(status_code=409, detail="Ce nom est déjà pris.")
    return name


@router.post("/api/comptes", dependencies=Auth, status_code=201)
def accounts_create(values: AccountInput, request: Request):
    """Compte de serveur (mot de passe exigé) ou profil de téléphone (sans mot de passe : un choix d'affichage)."""
    if config.PHONE:
        kind, role, hash_ = "local", "admin", None
    elif not values.password:
        raise HTTPException(status_code=422, detail="Mot de passe : 10 caractères au minimum.")
    else:
        kind, role, hash_ = "compte", values.role, auth.hash_password(values.password)
    me, name = auth.current_user(request)["id"], _name(values.username)
    if role in registry.LINKED:
        if registry.user_named(name):
            raise HTTPException(status_code=409, detail="Ce nom est déjà pris.")
        _check_links(me, values.collections)
    try:
        user_id = registry.create_user(name, hash_, kind, role, values.color)
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Ce nom est déjà pris.") from error
    if role in registry.LINKED:
        registry.link(user_id, me, role, values.collections)
    return _account(registry.user(user_id), me)


def _check_links(me, wanted):
    """Avant toute écriture : au moins une collection, toutes à l'administrateur qui fait la demande."""
    if not wanted:
        raise HTTPException(status_code=422, detail=NO_LINK)
    if not set(wanted) <= {c["id"] for c in registry.visible(me) if c["owner_id"] == me}:
        raise HTTPException(status_code=404, detail="Collection introuvable.")


@router.patch("/api/comptes/{user_id}", dependencies=Auth)
def accounts_update(user_id: str, values: AccountPatch, request: Request):
    me, row = auth.current_user(request)["id"], registry.user(user_id)
    if not row:
        raise HTTPException(status_code=404, detail="Compte inconnu.")
    sent = values.model_dump(exclude_unset=True)
    if user_id == registry.OWNER and (set(sent) - {"color"} - ({"username"} if config.PHONE else set())):
        raise HTTPException(status_code=409, detail="Compte principal : son nom et son mot de passe se changent dans Profil › Mon compte.")
    if user_id == me and (sent.get("disabled") or sent.get("role") in registry.LINKED):
        raise HTTPException(status_code=409, detail="Vous ne pouvez pas retirer vos propres droits.")
    role = sent.get("role") or row["role"]
    if role == "viewer" and row["role"] != "viewer" and any(c["role"] == "proprietaire" for c in registry.visible(user_id)):
        raise HTTPException(status_code=409, detail="Ce compte possède ses propres collections : il ne peut pas devenir Viewer.")
    if sent.get("collections") is not None:
        if role not in registry.LINKED or row["kind"] != "compte":
            raise HTTPException(status_code=409, detail="Seuls un Utilisateur et un Viewer sont associés à des collections.")
        if sent["collections"] or not any(c["owner_id"] != me for c in registry.visible(user_id)):
            _check_links(me, sent["collections"])
    changes = {}
    if sent.get("username") and " ".join(sent["username"].split()) != row["username"]:
        changes["username"] = _name(sent["username"])
    if "color" in sent:
        changes["color"] = sent["color"]
    if row["kind"] == "compte":
        if sent.get("password"):
            changes["hash"] = auth.hash_password(sent["password"])
    if sent.get("disabled") is not None:
        changes["disabled_at"] = timeutil.now_iso() if sent["disabled"] else None
    try:
        if changes:
            registry.update_user(user_id, **changes)
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="Ce nom est déjà pris.") from error
    if sent.get("role") and row["kind"] == "compte":
        registry.set_role(user_id, role, me)
    if sent.get("collections") is not None:
        for collection_id in registry.link(user_id, me, role, sent["collections"]):
            devices.detach(user_id, collection_id)
    if {"hash", "disabled_at"} & set(changes) and row["kind"] == "compte":
        auth.revoke_sessions(user_id)  # mot de passe remplacé ou accès retiré : appareils connectés compris
        devices.forget_codes(user_id)
    result = _account(registry.user(user_id), me)
    if "hash" in changes and values.revoke_accesses:
        result["revoked"] = auth.revoke_accesses(user_id)
    return result


@router.get("/api/comptes/{user_id}/suppression", dependencies=Auth)
def accounts_loss(user_id: str, request: Request):
    """Ce que la suppression du compte (ou du profil) effacerait : des quantités, jamais le contenu."""
    return _erasing(erase.preview_account, user_id, auth.current_user(request)["id"])


@router.delete("/api/comptes/{user_id}", dependencies=Auth)
def accounts_erase(user_id: str, values: EraseInput, request: Request):
    """Définitif, avec ses collections : compte désactivé (serveur) ou profil fermé (téléphone), nom retapé."""
    _erasing(erase.erase_account, user_id, values.name, auth.current_user(request)["id"])
    return {"status": "ok"}


@router.post("/api/profils/{user_id}/ouvrir", dependencies=Auth)
def profile_open(user_id: str):
    """Téléphone seulement : change le profil affiché. Aucune protection entre profils : qui tient le téléphone
    déverrouillé peut tous les ouvrir."""
    if not config.PHONE:
        raise HTTPException(status_code=404)
    row = registry.user(user_id)
    if not row or row["disabled_at"]:
        raise HTTPException(status_code=404, detail="Profil inconnu.")
    registry.set_meta("profile", user_id)
    return auth.public_user(row)
