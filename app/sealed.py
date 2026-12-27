"""Fichiers chiffrés par une phrase secrète, avant tout envoi vers un cloud (app/vault.py).

Aucune cryptographie maison : libsodium par PyNaCl, seule bibliothèque maintenue dont le même code tourne sur le
serveur et dans l'application Android (Chaquopy). Argon2id dérive la clé de la phrase ; « secretstream »
(XChaCha20-Poly1305) chiffre et authentifie bloc par bloc, sans tout garder en mémoire, et sa marque de fin
trahit un fichier tronqué. La phrase suffit partout : rien ne dépend du téléphone d'origine.

Fichier = signature (8) · opérations, mémoire (2 × 4) · sel (16) · en-tête secretstream (24) · blocs."""
import struct
import unicodedata

import nacl.bindings as sodium
from nacl.exceptions import CryptoError
from nacl.exceptions import RuntimeError as SodiumRefusal
from nacl.pwhash import argon2id
from nacl.utils import random as random_bytes

MAGIC = b"MTCOFFR1"
OPERATIONS, MEMORY = 4, 128 * 1024 * 1024
MAX_OPERATIONS, MAX_MEMORY = 10, 256 * 1024 * 1024   # un fichier piégé ne doit pas épuiser l'appareil
CHUNK = 64 * 1024
MIN_PHRASE = 12
_HEAD = struct.Struct(">8sII16s24s")
_FINAL = sodium.crypto_secretstream_xchacha20poly1305_TAG_FINAL
_SEALED_CHUNK = CHUNK + sodium.crypto_secretstream_xchacha20poly1305_ABYTES


class WrongPhrase(ValueError):
    pass


class Damaged(ValueError):
    pass


class NoMemory(ValueError):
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
        return file.read(len(MAGIC)) == MAGIC


def check_phrase(phrase):
    """Seule règle, appliquée aussi à la phrase gardée par Android (Vault.kt)."""
    if len(_typed(phrase)) < MIN_PHRASE:
        raise ValueError(f"Phrase secrète trop courte : {MIN_PHRASE} caractères au minimum.")


def seal(source, target, phrase):
    check_phrase(phrase)
    salt = random_bytes(argon2id.SALTBYTES)
    state = sodium.crypto_secretstream_xchacha20poly1305_state()
    header = sodium.crypto_secretstream_xchacha20poly1305_init_push(state, _key(phrase, salt, OPERATIONS, MEMORY))
    head = _HEAD.pack(MAGIC, OPERATIONS, MEMORY, salt, header)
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


def unseal(source, target, phrase):
    """Déchiffre et authentifie. WrongPhrase au premier bloc refusé, Damaged ensuite ou si la fin manque."""
    with open(source, "rb") as sealed, open(target, "wb") as clear:
        head = sealed.read(_HEAD.size)
        if len(head) < _HEAD.size:
            raise Damaged("Fichier tronqué.")
        magic, operations, memory, salt, header = _HEAD.unpack(head)
        if magic != MAGIC:
            raise Damaged("Ce fichier n'est pas une sauvegarde chiffrée de MangaTrack.")
        if not (1 <= operations <= MAX_OPERATIONS and 8192 <= memory <= MAX_MEMORY):
            raise Damaged("Fichier chiffré abîmé (paramètres hors limites).")
        state = sodium.crypto_secretstream_xchacha20poly1305_state()
        sodium.crypto_secretstream_xchacha20poly1305_init_pull(state, header, _key(phrase, salt, operations, memory))
        first, tag = True, None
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
