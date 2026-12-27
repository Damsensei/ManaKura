"""Identité et signature d'un APK, vérifiées sans outil Android (serveur seulement).

Le bloc de signature d'un APK (schémas v2 et v3) contient les empreintes de tout le fichier, signées par la clé de
l'éditeur. On recalcule ces empreintes et on vérifie la signature avec `cryptography` ; l'appelant compare ensuite le
certificat à la référence gardée dans le code. Un SHA-256 publié à côté du fichier ne dirait rien de son auteur.
Format : https://source.android.com/docs/security/features/apksigning/v2 et v3."""
import hashlib
import io
import struct
import zipfile

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

V2, V3, V31 = 0x7109871A, 0xF05368C0, 0x1B93AD61
_V3_EXPECTED, _V31_EXPECTED = 0xBEEFF00D, 0x559F8B02   # attributs signés : « ce fichier porte aussi une signature v3 », « v3.1 »
_MAGIC = b"APK Sig Block 42"
_CHUNK = 1024 * 1024


def _pss(digest):
    return padding.PSS(padding.MGF1(digest), digest.digest_size)


# identifiant → (empreinte, remplissage RSA ou None pour une courbe elliptique)
_ALGORITHMS = {0x0101: (hashes.SHA256(), _pss(hashes.SHA256())), 0x0102: (hashes.SHA512(), _pss(hashes.SHA512())),
               0x0103: (hashes.SHA256(), padding.PKCS1v15()), 0x0104: (hashes.SHA512(), padding.PKCS1v15()),
               0x0201: (hashes.SHA256(), None), 0x0202: (hashes.SHA512(), None)}
_VERSION_CODE, _VERSION_NAME, _NAME, _VALUE = 0x0101021B, 0x0101021C, 0x01010003, 0x01010024


class BadApk(ValueError):
    pass


class _Reader:
    """Lecture bornée de valeurs préfixées par leur longueur."""

    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, size):
        if size < 0 or self.at + size > len(self.data):
            raise BadApk("bloc de signature abîmé")
        part = self.data[self.at:self.at + size]
        self.at += size
        return part

    def number(self):
        return struct.unpack("<I", self.take(4))[0]

    def block(self):
        return self.take(self.number())

    def blocks(self):
        inner = _Reader(self.block())
        while inner.at < len(inner.data):
            yield inner.block()


def _sections(data):
    """(début du bloc de signature, début du répertoire, début de la fin de zip, blocs {id: contenu})."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if end < 0 or end + 22 + struct.unpack_from("<H", data, end + 20)[0] != len(data):
        raise BadApk("ce n'est pas un APK")
    directory = struct.unpack_from("<I", data, end + 16)[0]
    if directory < 32 or directory + struct.unpack_from("<I", data, end + 12)[0] != end or data[directory - 16:directory] != _MAGIC:
        raise BadApk("aucune signature v2 ou v3")
    size = struct.unpack_from("<Q", data, directory - 24)[0]
    start = directory - size - 8
    if start < 0 or struct.unpack_from("<Q", data, start)[0] != size:
        raise BadApk("bloc de signature abîmé")
    found, at = {}, start + 8
    while at < directory - 24:
        length = struct.unpack_from("<Q", data, at)[0]
        if length < 4 or at + 8 + length > directory - 24:
            raise BadApk("bloc de signature abîmé")
        name = struct.unpack_from("<I", data, at + 8)[0]
        if name in found:  # Android lit le premier, un autre outil le dernier : lequel serait vérifié ?
            raise BadApk("bloc de signature en double")
        found[name] = data[at + 12:at + 8 + length]
        at += 8 + length
    return start, directory, end, found


def _content_digest(data, sections, name):
    start, directory, end, _ = sections
    tail = bytearray(data[end:])
    struct.pack_into("<I", tail, 16, start)  # la fin de zip est signée comme si le bloc de signature n'existait pas
    view, digests = memoryview(data), []
    for part in (view[:start], view[directory:end], memoryview(tail)):
        for at in range(0, len(part), _CHUNK):
            chunk = part[at:at + _CHUNK]
            digest = hashlib.new(name, b"\xa5" + struct.pack("<I", len(chunk)))
            digest.update(chunk)
            digests.append(digest.digest())
    return hashlib.new(name, b"\x5a" + struct.pack("<I", len(digests)) + b"".join(digests)).digest()


def _signer(block, is_v3, data, sections):
    """Vérifie l'unique signataire d'un bloc. → empreinte SHA-256 de son certificat."""
    signers = list(_Reader(block).blocks())
    if len(signers) != 1:
        raise BadApk("plusieurs signataires")
    signer = _Reader(signers[0])
    signed = signer.block()
    bounds = signer.take(8) if is_v3 else b""
    signatures, key_bytes = list(signer.blocks()), signer.block()
    key = serialization.load_der_public_key(key_bytes)
    checked = set()
    for entry in signatures:
        entry = _Reader(entry)
        algorithm, signature = entry.number(), entry.block()
        if algorithm not in _ALGORITHMS:
            continue
        digest, scheme = _ALGORITHMS[algorithm]
        if scheme is None and isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, signed, ec.ECDSA(digest))
        elif scheme is not None and isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, signed, scheme, digest)
        else:
            raise BadApk("signature incohérente")
        checked.add(algorithm)
    content = _Reader(signed)
    digests = {}
    for entry in content.blocks():
        entry = _Reader(entry)
        algorithm = entry.number()
        digests[algorithm] = entry.block()
    certificates = list(content.blocks())
    if is_v3 and content.take(8) != bounds:
        raise BadApk("signature incohérente")
    for entry in content.blocks():
        entry = _Reader(entry)
        attribute = entry.number()
        if attribute == _V31_EXPECTED or (attribute == _V3_EXPECTED and not is_v3 and entry.number() == 3 and V3 not in sections[3]):
            raise BadApk("une de ses signatures a été retirée")
    if not checked or not certificates:
        raise BadApk("algorithme de signature inconnu")
    for algorithm in checked:
        if digests.get(algorithm) != _content_digest(data, sections, _ALGORITHMS[algorithm][0].name):
            raise BadApk("contenu modifié après la signature")
    public = x509.load_der_x509_certificate(certificates[0]).public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    if public != key_bytes:
        raise BadApk("signature incohérente")
    return hashlib.sha256(certificates[0]).hexdigest()


def _strings(chunk):
    count, _, flags, start = struct.unpack_from("<IIII", chunk, 8)
    result = []
    for index in range(count):
        at = start + struct.unpack_from("<I", chunk, 28 + 4 * index)[0]
        if flags & 0x100:  # UTF-8 : longueur en caractères puis en octets, un ou deux octets chacune
            at += 2 if chunk[at] & 0x80 else 1
            size = chunk[at]
            at += 1
            if size & 0x80:
                size, at = (size & 0x7F) << 8 | chunk[at], at + 1
            result.append(chunk[at:at + size].decode("utf-8", "replace"))
        else:
            size = struct.unpack_from("<H", chunk, at)[0]
            result.append(chunk[at + 2:at + 2 + 2 * size].decode("utf-16-le", "replace"))
    return result


def _manifest(data):
    """AndroidManifest.xml binaire → {package, code, version, schema}."""
    found, strings, resources, at = {"package": None, "code": None, "version": None, "schema": None}, [], (), 8
    while at + 8 <= len(data):
        kind, _, size = struct.unpack_from("<HHI", data, at)
        if size < 8 or at + size > len(data):
            raise BadApk("manifeste illisible")
        chunk = data[at:at + size]
        if kind == 0x0001:
            strings = _strings(chunk)
        elif kind == 0x0180:
            resources = struct.unpack_from(f"<{(size - 8) // 4}I", chunk, 8)
        elif kind == 0x0102:
            tag, first, width, count = strings[struct.unpack_from("<I", chunk, 20)[0]], *struct.unpack_from("<HHH", chunk, 24)
            values = {}
            for index in range(count):
                _, name, raw, _, _, value = struct.unpack_from("<IIIHHI", chunk, 16 + first + index * width)
                key = resources[name] if name < len(resources) else strings[name]
                values[key] = (strings[raw] if raw != 0xFFFFFFFF else None, value)
            if tag == "manifest":
                found.update(package=values["package"][0], code=values[_VERSION_CODE][1], version=values.get(_VERSION_NAME, (None,))[0])
            elif tag == "meta-data" and values.get(_NAME, (None,))[0] == "fr.mangatrack.schema":
                found["schema"] = values[_VALUE][1]
        at += size
    if not found["package"]:
        raise BadApk("manifeste illisible")
    return found


def identify(path):
    """{package, code, version, schema, signer} d'un APK dont la signature couvre bien tout le contenu ; BadApk sinon."""
    with open(path, "rb") as file:
        data = file.read()
    try:
        sections = _sections(data)
        if V31 in sections[3]:  # changement de clé : Android suivrait cette signature, que rien ici ne vérifie
            raise BadApk("signature v3.1 non prise en charge")
        blocks = [(key, sections[3][key]) for key in (V2, V3) if key in sections[3]]
        signers = {_signer(block, key == V3, data, sections) for key, block in blocks}
        if len(signers) != 1:
            raise BadApk("aucune signature v2 ou v3" if not signers else "signataires différents")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.getinfo("AndroidManifest.xml").file_size > 5_000_000:
                raise BadApk("manifeste illisible")
            return {**_manifest(archive.read("AndroidManifest.xml")), "signer": signers.pop()}
    except BadApk:
        raise
    except InvalidSignature as error:
        raise BadApk("signature invalide") from error
    except Exception as error:  # noqa: BLE001 - fichier non fiable : ce qui ne se lit pas est refusé, quelle qu'en soit la raison
        raise BadApk("APK illisible") from error
