"""Validación completa de JWT (RS256 por PEM o JWKS), autorización por scopes y anti-BOLA."""

from __future__ import annotations

from collections.abc import Callable

import jwt
from fastapi import HTTPException, Security, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
    SecurityScopes,
)
from pydantic import BaseModel, ConfigDict

from nucleo.config import ajustes

bearer = HTTPBearer(auto_error=True)
ProveedorClave = Callable[[str], object]
_proveedor: ProveedorClave | None = None


def fijar_proveedor_clave(p: ProveedorClave | None) -> None:
    global _proveedor
    _proveedor = p


class Identidad(BaseModel):
    model_config = ConfigDict(frozen=True)
    sub: str
    scopes: frozenset[str] = frozenset()


def _clave_publica(token: str) -> object:
    cfg = ajustes()
    kid = jwt.get_unverified_header(token).get("kid", "")
    if _proveedor is not None:
        return _proveedor(kid)
    if cfg.jwks_url:
        return (
            jwt.PyJWKClient(cfg.jwks_url)
            .get_signing_key_from_jwt(token)
            .key
        )
    if cfg.jwt_public_key:
        return cfg.jwt_public_key.replace("\\n", "\n")
    raise jwt.InvalidKeyError("Sin clave pública configurada")


def decodificar(token: str) -> dict:
    cfg = ajustes()
    clave = _clave_publica(token)
    return jwt.decode(
        token,
        clave,
        # Algoritmo fijado en el servidor: nunca se lee `alg` del token.
        algorithms=[cfg.jwt_algoritmo],
        audience=cfg.jwt_audience,
        issuer=cfg.jwt_issuer,
        leeway=cfg.jwt_tolerancia_s,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )


async def identidad_actual(
    alcances: SecurityScopes,
    cred: HTTPAuthorizationCredentials = Security(bearer),
) -> Identidad:
    try:
        claims = decodificar(cred.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Token inválido",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    otorgados = frozenset(str(claims.get("scope", "")).split())
    faltan = set(alcances.scopes) - otorgados
    if faltan:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Faltan scopes: {sorted(faltan)}",
        )
    return Identidad(sub=str(claims["sub"]), scopes=otorgados)
