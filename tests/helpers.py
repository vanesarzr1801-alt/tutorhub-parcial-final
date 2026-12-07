import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTRA = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(
    sub: str = "est-1",
    scope: str = "sesiones:leer sesiones:escribir",
    aud: str = "tutorhub-api",
    iss: str = "https://auth.tutorhub.local/realms/th",
    exp_en: int = 300,
    nbf_en: int = 0,
    clave=CLAVE,
    alg: str = "RS256",
) -> str:
    ahora = int(time.time())
    return jwt.encode(
        {
            "sub": sub,
            "scope": scope,
            "aud": aud,
            "iss": iss,
            "iat": ahora,
            "nbf": ahora + nbf_en,
            "exp": ahora + exp_en,
        },
        clave,
        algorithm=alg,
        headers={"kid": "k1"},
    )
