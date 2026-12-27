"""Fichiers chiffrés par une phrase secrète, avant tout envoi vers un cloud (app/vault.py).

Aucune cryptographie maison : libsodium par PyNaCl, seule bibliothèque maintenue dont le même code tourne sur le
serveur et dans l'application Android (Chaquopy). Argon2id dérive la clé de la phrase ; « secretstream »
(XChaCha20-Poly1305) chiffre et authentifie bloc par bloc, sans tout garder en mémoire, et sa marque de fin
trahit un fichier tronqué. La phrase suffit partout : rien ne dépend du téléphone d'origine.

Fichier = signature (8) · opérations, mémoire (2 × 4) · sel (16) · en-tête secretstream (24) · blocs.

Sauvegarde de nuit du serveur (MTCOFFR2) : personne n'est là pour donner la phrase, et elle ne doit pas être gardée.
Le serveur ne garde qu'une « serrure » : sel et clé publique X25519. Chaque archive a sa clé, tirée au hasard et
glissée dans une boîte scellée (crypto_box_seal) que seule la phrase ouvre : 80 octets entre le sel et l'en-tête secretstream."""
import getpass
import hashlib
import struct
import sys
import unicodedata
from pathlib import Path

import nacl.bindings as sodium
from nacl.exceptions import CryptoError
from nacl.exceptions import RuntimeError as SodiumRefusal
from nacl.public import PrivateKey, PublicKey, SealedBox
from nacl.pwhash import argon2id
from nacl.utils import random as random_bytes

MAGIC, LOCK_MAGIC = b"MTCOFFR1", b"MTCOFFR2"
OPERATIONS, MEMORY = 4, 128 * 1024 * 1024
MAX_OPERATIONS, MAX_MEMORY = 10, 256 * 1024 * 1024   # un fichier piégé ne doit pas épuiser l'appareil
CHUNK = 64 * 1024
MIN_PHRASE = 12
_HEAD = struct.Struct(">8sII16s24s")
_LOCK_HEAD = struct.Struct(">8sII16s80s24s")
_FINAL = sodium.crypto_secretstream_xchacha20poly1305_TAG_FINAL
_SEALED_CHUNK = CHUNK + sodium.crypto_secretstream_xchacha20poly1305_ABYTES


class WrongPhrase(ValueError):
    pass


class Damaged(ValueError):
    pass


class NoMemory(ValueError):
    pass


class BadLock(ValueError):
    pass


def _typed(phrase):
    """Même phrase quel que soit le clavier : « é » peut être un ou deux caractères Unicode. Ne plus changer cette
    règle : les sauvegardes déjà chiffrées ne s'ouvriraient plus."""
    return unicodedata.normalize("NFKC", phrase or "").strip()


def _key(phrase, salt, operations, memory):
    try:
        return argon2id.kdf(sodium.crypto_secretstream_xchacha20poly1305_KEYBYTES, _typed(phrase).encode("utf-8"), salt, opslimit=operations, memlimit=memory)
    except (SodiumRefusal, MemoryError) as error:
        raise NoMemory("Mémoire insuffisante pour chiffrer ou déchiffrer : fermez d'autres applications, puis réessayez.") from error


def is_sealed(path):
    with open(path, "rb") as file:
        return file.read(len(MAGIC)) in (MAGIC, LOCK_MAGIC)


def check_phrase(phrase):
    """Seule règle, appliquée aussi à la phrase gardée par Android (Vault.kt)."""
    if len(_typed(phrase)) < MIN_PHRASE:
        raise ValueError(f"Phrase secrète trop courte : {MIN_PHRASE} caractères au minimum.")


def seal(source, target, phrase):
    check_phrase(phrase)
    salt = random_bytes(argon2id.SALTBYTES)
    _encrypt(source, target, _key(phrase, salt, OPERATIONS, MEMORY),
             lambda header: _HEAD.pack(MAGIC, OPERATIONS, MEMORY, salt, header))


def make_lock(phrase):
    """Serrure : de quoi chiffrer sans la phrase, jamais de quoi déchiffrer. La clé privée X25519, dérivée de la phrase
    par Argon2id, n'est ni rendue ni écrite. `check` trahit une serrure abîmée, qui ferait des copies que rien n'ouvre."""
    check_phrase(phrase)
    salt = random_bytes(argon2id.SALTBYTES)
    public = PrivateKey.from_seed(_key(phrase, salt, OPERATIONS, MEMORY)).public_key
    lock = {"operations": OPERATIONS, "memory": MEMORY, "salt": salt.hex(), "public": bytes(public).hex()}
    return {**lock, "check": _lock_check(lock)}


def _lock_check(lock):
    return hashlib.sha256("|".join(str(lock[k]) for k in ("operations", "memory", "salt", "public")).encode()).hexdigest()


def check_lock(lock):
    try:
        sound = lock["check"] == _lock_check(lock) and len(bytes.fromhex(lock["salt"])) == argon2id.SALTBYTES and len(bytes.fromhex(lock["public"])) == PublicKey.SIZE
    except (KeyError, TypeError, ValueError):
        sound = False
    if not sound:
        raise BadLock("La clé de chiffrement gardée par le serveur est abîmée : définissez de nouveau la phrase secrète.")


def seal_for(source, target, lock):
    """Chiffre pour qui connaît la phrase de cette serrure. → clé de ce seul fichier, pour le relire tout de suite ;
    ne jamais l'écrire. La clé publique n'est pas dans le fichier : sans elle, on ne peut pas en fabriquer un autre."""
    check_lock(lock)
    key = random_bytes(sodium.crypto_secretstream_xchacha20poly1305_KEYBYTES)
    try:
        boxed = SealedBox(PublicKey(bytes.fromhex(lock["public"]))).encrypt(key)
    except (CryptoError, SodiumRefusal) as error:
        raise BadLock("Chiffrement impossible : définissez de nouveau la phrase secrète.") from error
    _encrypt(source, target, key, lambda header: _LOCK_HEAD.pack(LOCK_MAGIC, lock["operations"], lock["memory"], bytes.fromhex(lock["salt"]), boxed, header))
    return key


def made_with(path, lock):
    """Ce fichier a-t-il été chiffré avec cette serrure ? (le sel est propre à chaque phrase définie)"""
    with open(path, "rb") as file:
        head = file.read(_LOCK_HEAD.size)
    return len(head) == _LOCK_HEAD.size and head.startswith(LOCK_MAGIC) and _LOCK_HEAD.unpack(head)[3].hex() == lock["salt"]


def _encrypt(source, target, key, head_of):
    state = sodium.crypto_secretstream_xchacha20poly1305_state()
    head = head_of(sodium.crypto_secretstream_xchacha20poly1305_init_push(state, key))
    with open(source, "rb") as clear, open(target, "wb") as sealed:
        sealed.write(head)
        chunk = clear.read(CHUNK)
        while True:
            following = clear.read(CHUNK)
            tag = 0 if following else _FINAL
            sealed.write(sodium.crypto_secretstream_xchacha20poly1305_push(state, chunk, head, tag))
            if not following:
                return
            chunk = following


def _read_head(sealed, phrase, key):
    """→ (en-tête entier, en-tête secretstream, clé). `key` : celle rendue par `seal_for`, à la place de la phrase."""
    magic = sealed.read(len(MAGIC))
    shape = {MAGIC: _HEAD, LOCK_MAGIC: _LOCK_HEAD}.get(magic)
    if len(magic) < len(MAGIC):
        raise Damaged("Fichier tronqué.")
    if not shape:
        raise Damaged("Ce fichier n'est pas une sauvegarde chiffrée de MangaTrack.")
    head = magic + sealed.read(shape.size - len(magic))
    if len(head) < shape.size:
        raise Damaged("Fichier tronqué.")
    _, operations, memory, salt, *boxed, header = shape.unpack(head)
    if not (1 <= operations <= MAX_OPERATIONS and 8192 <= memory <= MAX_MEMORY):
        raise Damaged("Fichier chiffré abîmé (paramètres hors limites).")
    if key is None:
        key = _key(phrase, salt, operations, memory)
        if boxed:
            try:
                key = SealedBox(PrivateKey.from_seed(key)).decrypt(boxed[0])
            except (CryptoError, SodiumRefusal) as error:
                raise WrongPhrase("Phrase secrète incorrecte, ou fichier abîmé.") from error
    return head, header, key


def unseal(source, target, phrase=None, key=None):
    """Déchiffre et authentifie. WrongPhrase au premier bloc refusé, Damaged ensuite ou si la fin manque."""
    with open(source, "rb") as sealed, open(target, "wb") as clear:
        head, header, key = _read_head(sealed, phrase, key)
        first, tag = head.startswith(MAGIC), None  # LOCK_MAGIC : la phrase est déjà reconnue, un refus vient du fichier
        state = sodium.crypto_secretstream_xchacha20poly1305_state()
        sodium.crypto_secretstream_xchacha20poly1305_init_pull(state, header, key)
        while chunk := sealed.read(_SEALED_CHUNK):
            if tag == _FINAL:
                raise Damaged("Fichier abîmé : données après la fin.")
            try:
                plain, tag = sodium.crypto_secretstream_xchacha20poly1305_pull(state, chunk, head)
            except (CryptoError, ValueError) as error:
                if first:
                    raise WrongPhrase("Phrase secrète incorrecte, ou fichier abîmé.") from error
                raise Damaged("Fichier tronqué ou abîmé.") from error
            clear.write(plain)
            first = False
        if tag != _FINAL:
            raise Damaged("Fichier tronqué.")


def main(arguments):
    """Secours sans interface (base principale illisible) : python -m app.sealed ARCHIVE.chiffre SORTIE.zip"""
    if len(arguments) != 2:
        raise SystemExit("Usage : python -m app.sealed ARCHIVE.zip.chiffre SORTIE.zip")
    source, target = map(Path, arguments)
    if target.exists():
        raise SystemExit(f"{target} existe déjà : rien n'a été écrit.")
    partial = target.with_name(target.name + ".part")
    try:
        if not is_sealed(source):  # avant de demander la phrase
            raise Damaged("Ce fichier n'est pas une sauvegarde chiffrée de MangaTrack.")
        unseal(source, partial, getpass.getpass("Phrase secrète : "))
        partial.replace(target)
    except (OSError, ValueError) as error:
        raise SystemExit(f"Échec : {error}") from error
    finally:
        partial.unlink(missing_ok=True)
    print(f"{target} : déchiffrée, à effacer après usage.")


if __name__ == "__main__":
    main(sys.argv[1:])
