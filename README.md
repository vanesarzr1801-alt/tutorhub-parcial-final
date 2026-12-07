# TutorHub — Sistema de Agenda de Tutorías Académicas

Proyecto del Parcial Final (Fundamentos de Arquitectura, código 1419).
Arquitectura de microservicios resiliente, observable, segura y con persistencia real en **PostgreSQL (Neon)** sobre **Python 3.13**, **FastAPI**, **SQLAlchemy (asyncpg)**, **Pydantic v2**, **httpx**, **PyJWT (RS256)**, **OpenTelemetry** y **Render**.

## Estructura del proyecto

- `nucleo/`: Biblioteca transversal compartida (`config.py`, `db.py`, `salud.py`, `sonda.py`, `resiliencia.py`, `telemetria.py`, `seguridad.py`).
- `tutores_service/`: Servicio **core** con catálogo de tutores en su propia base PostgreSQL (`GET/POST/PATCH /v1/tutores`).
- `sesiones_service/`: Servicio **core** con agenda de sesiones en su propia base PostgreSQL, protegido con JWT, scopes y anti-BOLA (`POST/GET/DELETE /v1/sesiones`).
- `bff_estudiante/`: Servicio **compuesto (BFF)** como punto de entrada único (`/v1/panel`, `/v1/sesiones`) con timeouts para plan gratuito, retry con jitter, Circuit Breaker y degradación declarada.
- `tools/`: Utilidades `emitir_token.py` (par RS256 y tokens de demostración) y `calentar.py` (precalentamiento antes de sustentar).
- `tests/`: 30 pruebas automatizadas compatibles con SQLite y PostgreSQL real.
- `render.yaml`: Blueprint de Render para publicar los tres servicios web.
- `.github/workflows/ci.yml`: Integración continua con GitHub Actions.

## Ejecución local y pruebas

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# Pruebas con SQLite (por defecto)
python -m pytest -v

# Pruebas contra PostgreSQL real
TH_DATABASE_URL="postgresql://usuario:clave@host/neondb?sslmode=require" python -m pytest -v
```

## Despliegue en la nube (Neon + Render)

1. **Bases de datos en Neon (`neon.com`)**:
   - Crear dos proyectos gratuitos en la misma región (EE. UU. Este): `th-tutores` y `th-sesiones`.
   - Copiar las cadenas `postgresql://...` (nunca versionarlas en el repositorio).

2. **Generar claves RS256 y tokens**:
   ```bash
   python tools/emitir_token.py claves
   # Copiar la clave pública de una línea (con \n) en TH_JWT_PUBLIC_KEY en Render

   # Token de prueba (60 min)
   python tools/emitir_token.py token --sub ana --scope "tutores:escribir sesiones:leer sesiones:escribir"

   # Token para el docente (vigente hasta el 31/12/2026)
   python tools/emitir_token.py token --sub docente --scope "tutores:escribir sesiones:leer sesiones:escribir" --minutos 60000
   ```

3. **Servicios en Render (`render.com`)**:
   - **th-tutores**: `uvicorn tutores_service.main:app --host 0.0.0.0 --port $PORT`, Health Check `/health/ready`, variables `TH_DATABASE_URL` y `TH_JWT_PUBLIC_KEY`.
   - **th-sesiones**: `uvicorn sesiones_service.main:app --host 0.0.0.0 --port $PORT`, Health Check `/health/ready`, variables `TH_DATABASE_URL` y `TH_JWT_PUBLIC_KEY`.
   - **th-bff**: `uvicorn bff_estudiante.main:app --host 0.0.0.0 --port $PORT`, Health Check `/health/live`, variables `TH_URL_TUTORES`, `TH_URL_SESIONES`, `TH_TIMEOUT_CONEXION_MS=15000`, `TH_TIMEOUT_LECTURA_MS=60000`.
   - Alternativa: usar `render.yaml` (Blueprint).

4. **Calentamiento previo a la sustentación**:
   ```bash
   python tools/calentar.py https://th-tutores-xxxx.onrender.com https://th-sesiones-xxxx.onrender.com https://th-bff-xxxx.onrender.com
   ```

5. **Etiqueta y empaquetado final**:
   ```bash
   git tag entrega-final
   git push origin entrega-final
   git archive --format=zip entrega-final -o PF_G00_Apellido.zip
   ```

## Respaldo local con Docker Compose (Anexo D)

```bash
cp .env.example .env   # definir POSTGRES_PASSWORD
docker compose up -d
```
