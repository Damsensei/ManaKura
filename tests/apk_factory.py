"""Petits APK signés (schémas v2 et v3) avec des clés jetables, pour les tests de app/apkfile.py et app/releases.py."""
import datetime
import hashlib
import io
import struct
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID


def _lp(data):
    return struct.pack("<I", len(data)) + data


class Signer:
    def __init__(self, name="Essai"):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        now = datetime.datetime(2026, 1, 1)
        self.certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(self.key.public_key())
                            .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=9999))
                            .sign(self.key, hashes.SHA256()).public_bytes(serialization.Encoding.DER))
        self.fingerprint = hashlib.sha256(self.certificate).hexdigest()

    def block(self, unsigned, v3=False, attributes=()):
        """Contenu d'un bloc de signature. `attributes` : [(identifiant, nombre)] signés avec le reste."""
        end = unsigned.rfind(b"PK\x05\x06")
        directory = struct.unpack_from("<I", unsigned, end + 16)[0]
        digests = [hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest() for part in (unsigned[:directory], unsigned[directory:end], unsigned[end:])
                   for c in (part[i:i + 1048576] for i in range(0, len(part), 1048576))]
        top = hashlib.sha256(b"\x5a" + struct.pack("<I", len(digests)) + b"".join(digests)).digest()
        signed = _lp(_lp(struct.pack("<I", 0x0103) + _lp(top))) + _lp(_lp(self.certificate))
        bounds = struct.pack("<II", 24, 2**31 - 1) if v3 else b""
        signed += bounds + _lp(b"".join(_lp(struct.pack("<II", *a)) for a in attributes))
        signature = self.key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
        public = self.key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return _lp(_lp(_lp(signed) + bounds + _lp(_lp(struct.pack("<I", 0x0103) + _lp(signature))) + _lp(public)))

    def sign(self, unsigned):
        return join(unsigned, [(0x7109871A, self.block(unsigned))])


def join(unsigned, blocks):
    """APK portant ces blocs de signature : [(identifiant, contenu)]."""
    end = unsigned.rfind(b"PK\x05\x06")
    directory = struct.unpack_from("<I", unsigned, end + 16)[0]
    pairs = b"".join(struct.pack("<QI", len(b) + 4, k) + b for k, b in blocks)
    size = len(pairs) + 24
    tail = bytearray(unsigned[end:])
    struct.pack_into("<I", tail, 16, directory + size + 8)
    return unsigned[:directory] + struct.pack("<Q", size) + pairs + struct.pack("<Q", size) + b"APK Sig Block 42" + unsigned[directory:end] + bytes(tail)


def _axml(package, code, version, schema):
    names = ["versionCode", "versionName", "name", "value"]
    texts = names + ["package", "manifest", "meta-data", package, version, "fr.mangatrack.schema"]
    at = {t: i for i, t in enumerate(texts)}
    blob, offsets = b"", []
    for text in texts:
        offsets.append(len(blob))
        blob += struct.pack("<H", len(text)) + text.encode("utf-16-le") + b"\0\0"
    blob += b"\0" * (-len(blob) % 4)
    start = 28 + 4 * len(texts)
    pool = struct.pack("<HHIIIIII", 1, 28, start + len(blob), len(texts), 0, 0, start, 0) + struct.pack(f"<{len(texts)}I", *offsets) + blob
    resources = struct.pack("<HHI4I", 0x0180, 8, 24, 0x0101021B, 0x0101021C, 0x01010003, 0x01010024)

    def element(tag, attributes):
        body = b"".join(struct.pack("<IIIHBBI", 0xFFFFFFFF, at[n], at[v] if isinstance(v, str) else 0xFFFFFFFF, 8, 0, 3 if isinstance(v, str) else 16,
                                    at[v] if isinstance(v, str) else v) for n, v in attributes)
        return struct.pack("<HHIII", 0x0102, 16, 36 + len(body), 1, 0xFFFFFFFF) + struct.pack("<IIHHHHHH", 0xFFFFFFFF, at[tag], 20, 20, len(attributes), 0, 0, 0) + body
    content = pool + resources + element("manifest", [("versionCode", code), ("versionName", version), ("package", package)])
    if schema is not None:
        content += element("meta-data", [("name", "fr.mangatrack.schema"), ("value", schema)])
    return struct.pack("<HHI", 3, 8, 8 + len(content)) + content


def unsigned(code=2000, version="0.20.0", schema=None, package="fr.mangatrack.app", filler=300_000):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("AndroidManifest.xml", _axml(package, code, version, schema))
        archive.writestr("assets/contenu.bin", bytes(i * 7 % 251 for i in range(filler)))
    return out.getvalue()


def apk(signer, *args, **values):
    return signer.sign(unsigned(*args, **values))
