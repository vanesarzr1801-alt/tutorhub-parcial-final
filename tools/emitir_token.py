"""Emisor local de claves RS256 y tokens JWT de demostración para TutorHub.

La clave privada se guarda en .claves/privada.pem (excluida en .gitignore).
Nunca se sube la clave privada al repositorio ni se entrega al docente.
"""

from __future__ import annotations

import argparse
import pathlib
import time

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

DIR_CLAVES = pathlib.Path(".claves")
PRIVADA = DIR_CLAVES / "privada.pem"
PUBLICA = DIR_CLAVES / "publica.pem"


def generar_claves() -> None:
    DIR_CLAVES.mkdir(exist_ok=True)
    clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = clave.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pub_pem = clave.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    PRIVADA.write_bytes(priv_pem)
    PUBLICA.write_bytes(pub_pem)
    en_una_linea = pub_pem.decode("utf-8").strip().replace("\n", "\\n")
    print(f"Claves guardadas en {DIR_CLAVES}/")
    print("\nCopie esta línea en TH_JWT_PUBLIC_KEY (Render -> Environment):")
    print(en_una_linea)


def emitir_token(
    sub: str,
    scope: str,
    minutos: int,
    aud: str,
    iss: str,
) -> None:
    if not PRIVADA.exists():
        raise SystemExit(
            "No existe .claves/privada.pem. Ejecute primero: python tools/emitir_token.py claves"
        )
    priv_pem = PRIVADA.read_bytes()
    ahora = int(time.time())
    payload = {
        "sub": sub,
        "scope": scope,
        "aud": aud,
        "iss": iss,
        "iat": ahora,
        "nbf": ahora,
        "exp": ahora + minutos * 60,
    }
    tok = jwt.encode(payload, priv_pem, algorithm="RS256", headers={"kid": "k1"})
    print(tok)


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestor de claves y JWT de TutorHub")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("claves", help="Genera el par RS256 en .claves/")

    p_tok = sub.add_parser("token", help="Emite un JWT firmado con RS256")
    p_tok.add_argument("--sub", required=True, help="Identificador del usuario (ej. ana, docente)")
    p_tok.add_argument(
        "--scope",
        default="sesiones:leer sesiones:escribir",
        help="Scopes separados por espacio",
    )
    p_tok.add_argument("--minutos", type=int, default=60, help="Vigencia en minutos")
    p_tok.add_argument("--aud", default="tutorhub-api", help="Audiencia (aud)")
    p_tok.add_argument(
        "--iss",
        default="https://auth.tutorhub.local/realms/th",
        help="Emisor (iss)",
    )

    args = parser.parse_args()
    if args.cmd == "claves":
        generar_claves()
    else:
        emitir_token(args.sub, args.scope, args.minutos, args.aud, args.iss)


if __name__ == "__main__":
    main()
