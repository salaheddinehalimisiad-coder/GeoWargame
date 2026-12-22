"""Chiffrement TLS des échanges multi-postes (lot P0, exigence Q8) — serveur TCP, serveur HTTPS, clients.

Modèle de confiance (réseau local, sans Internet ni autorité publique) :
- Le poste Arbitre crée UNE FOIS une autorité de certification locale (« Al Qarar — AC locale », clé EC P-256,
  10 ans) dans `config/tls/` (dossier non versionné). Sa clé privée ne quitte jamais ce poste.
- À chaque démarrage, l'Arbitre (re)génère si nécessaire le certificat de son serveur, signé par cette AC, dont le
  champ SAN liste ses adresses IP et noms courants : il est régénéré si l'adresse change (autre Wi-Fi), s'il
  expire sous 30 jours ou s'il manque. L'AC, elle, ne change pas : les postes joueurs n'ont à l'importer qu'une fois.
- Les postes joueurs font confiance à cette AC seulement : le client Qt la charge depuis `config/tls/ca_arbitre.crt`
  (ou `config/tls/ca.crt` sur le poste Arbitre lui-même) ; le navigateur l'importe dans le magasin de certificats
  de l'utilisateur. L'import se vérifie HORS BANDE en comparant l'empreinte SHA-256 affichée sur l'écran Arbitre.
- Côté client, la validation est TOUJOURS active : chaîne de certificats ET nom d'hôte / adresse IP (SAN).
  Aucune option ne permet de la désactiver. TLS 1.2 minimum.
"""
from __future__ import annotations

import datetime as _dt
import ipaddress
import os
import socket
import ssl
from pathlib import Path

from wargame.config import CONFIG_DIR

DOSSIER_TLS = CONFIG_DIR / "tls"
FICHIER_CA = "ca.crt"               # certificat (public) de l'AC locale — à distribuer aux postes joueurs
FICHIER_CLE_CA = "ca.key"           # clé privée de l'AC — reste sur le poste Arbitre
FICHIER_CERT = "serveur.crt"
FICHIER_CLE = "serveur.key"
FICHIER_CA_IMPORTEE = "ca_arbitre.crt"   # sur un poste joueur : AC de l'Arbitre importée après vérification
DUREE_CA_JOURS = 3650
DUREE_CERT_JOURS = 397
MARGE_RENOUVELLEMENT_JOURS = 30
PORT_HTTPS = 8443
PORT_AMORCE = 8080                  # HTTP sans données de jeu : uniquement la page d'import de l'AC


class ErreurTLS(RuntimeError):
    """Problème de configuration TLS (certificat absent, illisible ou invalide)."""


def _maintenant() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _ecrire_cle_privee(chemin: Path, cle) -> None:
    from cryptography.hazmat.primitives import serialization
    pem = cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(chemin), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)


def _charger_certificat(chemin: Path):
    from cryptography import x509
    return x509.load_pem_x509_certificate(Path(chemin).read_bytes())


def empreinte_sha256(chemin_cert: Path | str) -> str:
    """Empreinte SHA-256 d'un certificat PEM, au format « AB:CD:… » (comparaison hors bande)."""
    from cryptography.hazmat.primitives import hashes
    brut = _charger_certificat(Path(chemin_cert)).fingerprint(hashes.SHA256())
    return ":".join(f"{b:02X}" for b in brut)


def empreinte_courte(empreinte: str) -> str:
    """Forme lisible à l'oral : les 8 premiers octets de l'empreinte."""
    return ":".join(empreinte.split(":")[:8])


def assurer_autorite(dossier: Path = DOSSIER_TLS) -> Path:
    """Crée l'AC locale si elle n'existe pas ; renvoie le chemin de son certificat."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    dossier = Path(dossier)
    cert_ca, cle_ca = dossier / FICHIER_CA, dossier / FICHIER_CLE_CA
    if cert_ca.exists() and cle_ca.exists():
        return cert_ca
    if cert_ca.exists() != cle_ca.exists():
        raise ErreurTLS(f"AC locale incomplète dans {dossier} : restaurez {FICHIER_CA} et {FICHIER_CLE_CA} "
                        "ensemble (ne pas en régénérer une silencieusement : les postes joueurs ne la "
                        "reconnaîtraient plus).")
    cle = ec.generate_private_key(ec.SECP256R1())
    nom = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Al Qarar - AC locale"),
                     x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Al Qarar (poste Arbitre)")])
    t0 = _maintenant() - _dt.timedelta(minutes=5)
    cert = (x509.CertificateBuilder().subject_name(nom).issuer_name(nom).public_key(cle.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(t0)
            .not_valid_after(t0 + _dt.timedelta(days=DUREE_CA_JOURS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False, data_encipherment=False,
                                         key_agreement=False, encipher_only=False, decipher_only=False),
                           critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(cle.public_key()), critical=False)
            .sign(cle, hashes.SHA256()))
    _ecrire_cle_privee(cle_ca, cle)
    cert_ca.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_ca


def noms_serveur() -> list[str]:
    """Noms et adresses que le certificat serveur doit couvrir : boucle locale, nom du poste, IPv4 locales."""
    from wargame.reseau.decouverte import adresses_locales
    noms = ["localhost", "127.0.0.1"]
    try:
        noms.append(socket.gethostname())
    except OSError:
        pass
    noms.extend(adresses_locales())
    vus, out = set(), []
    for n in noms:
        if n and n not in vus:
            vus.add(n)
            out.append(n)
    return out


def _san(noms: list[str]):
    from cryptography import x509
    entrees = []
    for n in noms:
        try:
            entrees.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            entrees.append(x509.DNSName(n))
    return x509.SubjectAlternativeName(entrees)


def _certificat_a_jour(chemin: Path, noms: list[str], cert_ca) -> bool:
    from cryptography import x509
    if not chemin.exists():
        return False
    try:
        cert = _charger_certificat(chemin)
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except Exception:  # noqa: BLE001 — illisible : on le régénère
        return False
    voulus = {str(e.value) for e in _san(noms)}
    presents = {str(v) for v in san.get_values_for_type(x509.IPAddress)} | set(san.get_values_for_type(x509.DNSName))
    expire = cert.not_valid_after_utc - _maintenant() < _dt.timedelta(days=MARGE_RENOUVELLEMENT_JOURS)
    return voulus <= presents and not expire and cert.issuer == cert_ca.subject


def assurer_certificat_serveur(noms: list[str], dossier: Path = DOSSIER_TLS) -> tuple[Path, Path]:
    """Certificat serveur signé par l'AC locale, couvrant `noms` ; (re)généré si absent, expirant ou incomplet."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    dossier = Path(dossier)
    chemin_ca = assurer_autorite(dossier)
    cert_ca = _charger_certificat(chemin_ca)
    chemin_cert, chemin_cle = dossier / FICHIER_CERT, dossier / FICHIER_CLE
    if _certificat_a_jour(chemin_cert, noms, cert_ca) and chemin_cle.exists():
        return chemin_cert, chemin_cle
    cle_ca = serialization.load_pem_private_key((dossier / FICHIER_CLE_CA).read_bytes(), password=None)
    cle = ec.generate_private_key(ec.SECP256R1())
    t0 = _maintenant() - _dt.timedelta(minutes=5)
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Al Qarar - serveur Arbitre")]))
            .issuer_name(cert_ca.subject).public_key(cle.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(t0)
            .not_valid_after(t0 + _dt.timedelta(days=DUREE_CERT_JOURS))
            .add_extension(_san(noms), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(cle_ca.public_key()), critical=False)
            .sign(cle_ca, hashes.SHA256()))
    _ecrire_cle_privee(chemin_cle, cle)
    chemin_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM)
                            + chemin_ca.read_bytes())          # chaîne complète : serveur puis AC
    return chemin_cert, chemin_cle


def contexte_serveur(noms: list[str] | None = None, dossier: Path = DOSSIER_TLS) -> ssl.SSLContext:
    """Contexte TLS du poste Arbitre (serveur TCP et HTTPS)."""
    cert, cle = assurer_certificat_serveur(noms or noms_serveur(), dossier)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(cert), str(cle))
    return ctx


def contexte_client(cafile: Path | str) -> ssl.SSLContext:
    """Contexte TLS d'un poste joueur : n'accepte QUE les serveurs certifiés par l'AC `cafile`, et vérifie que le
    certificat couvre l'adresse contactée. La validation ne peut pas être désactivée."""
    chemin = Path(cafile)
    if not chemin.exists():
        raise ErreurTLS(f"Certificat de l'Arbitre introuvable ({chemin}).")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)          # CERT_REQUIRED et check_hostname activés par défaut
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        ctx.load_verify_locations(cafile=str(chemin))
    except ssl.SSLError as exc:
        raise ErreurTLS(f"Certificat de l'Arbitre illisible ({chemin.name}).") from exc
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    return ctx


def ca_client_par_defaut(dossier: Path = DOSSIER_TLS) -> Path | None:
    """AC à utiliser par un client : celle importée de l'Arbitre, sinon celle du poste local (poste Arbitre)."""
    for nom in (FICHIER_CA_IMPORTEE, FICHIER_CA):
        p = Path(dossier) / nom
        if p.exists():
            return p
    return None


def verifier_pem_autorite(pem: bytes) -> str:
    """Contrôle qu'un fichier reçu est bien un certificat d'AC ; renvoie son empreinte SHA-256."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    try:
        cert = x509.load_pem_x509_certificate(pem)
        bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
    except Exception as exc:  # noqa: BLE001
        raise ErreurTLS("Le fichier reçu n'est pas un certificat valide.") from exc
    if not bc.ca:
        raise ErreurTLS("Le certificat reçu n'est pas une autorité de certification.")
    return ":".join(f"{b:02X}" for b in cert.fingerprint(hashes.SHA256()))


def importer_autorite(pem: bytes, dossier: Path = DOSSIER_TLS) -> Path:
    """Enregistre l'AC de l'Arbitre sur un poste joueur (après vérification de l'empreinte par l'utilisateur)."""
    verifier_pem_autorite(pem)
    chemin = Path(dossier) / FICHIER_CA_IMPORTEE
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_bytes(pem)
    return chemin


def message_erreur_tls(exc: BaseException) -> str:
    """Message utilisateur pour un échec TLS côté client (sans jamais proposer de contourner la vérification)."""
    if isinstance(exc, ssl.SSLCertVerificationError):
        return ("Certificat de l'Arbitre non reconnu : importez le certificat de CET Arbitre (bouton « Importer le "
                "certificat de l'Arbitre ») en vérifiant son empreinte sur l'écran Arbitre. Connexion refusée.")
    return f"Échec de la connexion chiffrée (TLS) : {exc.__class__.__name__}. Connexion refusée."
