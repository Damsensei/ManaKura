"""Liste d'achats et suggestions (extrait de main.py, audit 2026-12)."""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException

from . import auth, db, ledger, pricing, timeutil
from .schemas import BaseModel, Field

router = APIRouter()
Auth = [Depends(auth.require_user)]


TODO_BULK_MAX = 5000  # sélection « tout » d'une grande collection (audit 4.0 : 521 tomes refusés à 500)


# ---- à faire --------------------------------------------------------------------
class TodoInput(BaseModel):
    kind: Literal["volume", "suggestion", "libre"] = "libre"
    ref_id: Optional[str] = Field(default=None, max_length=64)
    label: str = Field(min_length=1, max_length=300)
    # Un article naît « à acheter » ; les autres statuts passent par /order, /receive, /cancel
    # ou POST /api/volumes/{id}/buy (registre des dépenses tenu à jour).
    status: Literal["a_acheter"] = "a_acheter"
    priority: int = Field(default=2, ge=1, le=3)
    price: Optional[float] = Field(default=None, ge=0, le=10000)
    shop: Optional[str] = Field(default=None, max_length=100)
    note: Optional[str] = Field(default=None, max_length=2000)


class TodoPatch(BaseModel):
    label: Optional[str] = Field(default=None, min_length=1, max_length=300)
    status: Optional[str] = Field(default=None, max_length=40)  # refusé (422) : voir update_todo
    priority: Optional[int] = Field(default=None, ge=1, le=3)
    price: Optional[float] = Field(default=None, ge=0, le=10000)
    shop: Optional[str] = Field(default=None, max_length=100)
    note: Optional[str] = Field(default=None, max_length=2000)
    purchased_at: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    gift: Optional[bool] = None  # visible dans la liste cadeaux partagée


class TodoBulk(BaseModel):
    items: list[TodoInput] = Field(min_length=1, max_length=TODO_BULK_MAX)


def _insert_todo(connection, item):
    now = timeutil.now_iso()
    cursor = connection.execute(
        """INSERT OR IGNORE INTO todos(kind, ref_id, label, status, priority, price, shop, note, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (item.kind, item.ref_id if item.kind != "libre" else None, item.label, item.status, item.priority,
         item.price, item.shop, item.note, now, now))
    return cursor.rowcount


@router.get("/api/todos", dependencies=Auth)
def list_todos():
    """`best` : prix les plus bas relevés (neuf, occasion) ; `target_hit` : occasion sous le seuil d'alerte (null sinon)."""
    with db.session() as connection:
        hits = pricing.target_hits(connection)
        best = pricing.best_offers(connection)
        rows = [dict(r) for r in connection.execute("SELECT * FROM todos ORDER BY status='achete', priority, created_at")]
    wanted = {r["id"] for r in rows if r["kind"] == "volume" and r["status"] == "a_acheter"}
    return [{**r, "best": best.get(r["ref_id"], {}) if r["id"] in wanted else {},
             "target_hit": hits.get(r["ref_id"]) if r["id"] in wanted else None} for r in rows]


@router.post("/api/todos", dependencies=Auth, status_code=201)
def add_todo(item: TodoInput):
    with db.session() as connection:
        return {"added": _insert_todo(connection, item)}


@router.post("/api/todos/bulk", dependencies=Auth, status_code=201)
def add_todos(values: TodoBulk):
    with db.session() as connection:
        return {"added": sum(_insert_todo(connection, item) for item in values.items)}


@router.patch("/api/todos/{todo_id}", dependencies=Auth)
def update_todo(todo_id: int, values: TodoPatch):
    """Champs descriptifs seulement. Le statut suit la machine à états (commande, précommande,
    réception, annulation, remboursement) via les routes dédiées : un seul chemin par transition."""
    changes = values.model_dump(exclude_unset=True)
    if "status" in changes:
        raise HTTPException(status_code=422, detail=(
            "Le statut ne se modifie plus ici : utiliser POST /api/todos/{id}/order (commande ou précommande), "
            "/receive (réception), /cancel (annulation) ou /refund (remboursement)."))
    if not changes:
        return {"status": "inchangé"}
    with db.session() as connection:
        columns = ", ".join(f"{key}=?" for key in changes)
        cursor = connection.execute(f"UPDATE todos SET {columns}, updated_at=? WHERE id=?",  # noqa: S608 - champs du modèle
                                    [*changes.values(), timeutil.now_iso(), todo_id])
        if not cursor.rowcount:
            raise HTTPException(status_code=404)
        # Prix, boutique ou date de débit d'un article reçu : le registre suit.
        ledger.sync_todo(connection, todo_id)
    return {"status": "ok"}


@router.delete("/api/todos/{todo_id}", dependencies=Auth)
def delete_todo(todo_id: int):
    """Retire l'article de la liste. Article reçu : la dépense reste dans le registre."""
    with db.session() as connection:
        connection.execute("DELETE FROM todos WHERE id=?", (todo_id,))
    return {"status": "ok"}


# ---- suggestions ------------------------------------------------------------------
@router.post("/api/suggestions/{ref_id}/dismiss", dependencies=Auth)
def dismiss(ref_id: str):
    with db.session() as connection:
        connection.execute("INSERT OR IGNORE INTO dismissed VALUES('suggestion', ?)", (ref_id,))
    return {"status": "ok"}


@router.post("/api/suggestions/restore", dependencies=Auth)
def restore_suggestions():
    with db.session() as connection:
        count = connection.execute("DELETE FROM dismissed WHERE kind='suggestion'").rowcount
    return {"restored": count}
