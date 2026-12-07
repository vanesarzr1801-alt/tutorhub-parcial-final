# Documento Técnico — TutorHub (Anexo B — Parcial Final)

## 1. Resumen
- **Dominio:** TutorHub — Sistema de agenda de tutorías académicas universitarias.
- **Asignatura:** Fundamentos de Arquitectura (1419) · Ciclo VIII · Parcial Final (50 %)
- **Integrante:** Karol Vanesa Ramírez Rojas · C.C. 1072746765 · `vanesarzr1801@gmail.com` (modalidad individual)
- **URL pública del BFF:** `https://th-bff.onrender.com` (Core Tutores: `https://th-tutores.onrender.com` · Core Sesiones: `https://th-sesiones.onrender.com`)
- **Repositorio en GitHub:** `https://github.com/vanesarzr1801-alt/tutorhub-parcial-final` · Etiqueta: `entrega-final`

## 2. Arquitectura final
- **Diagrama C4 Nivel 2:** Ver fuente en [`docs/c4_nivel2.mmd`](c4_nivel2.mmd).

| Servicio | Tipo | Responsabilidad | Almacenamiento propio | Rutas públicas (`/v1`) |
| :--- | :--- | :--- | :--- | :--- |
| `th-bff` (`bff_estudiante`) | **Compuesto (BFF)** | Punto de entrada único; agrega tutores y sesiones | Sin almacenamiento | `GET /v1/panel`, `POST /v1/sesiones`, `DELETE /v1/sesiones/{id}`, `GET /v0/panel` (deprecada) |
| `th-tutores` (`tutores_service`) | **Core** | Catálogo de tutores, materias y cupos | Neon PostgreSQL (`th-tutores`) | `GET /v1/tutores`, `GET /v1/tutores/{id}`, `POST /v1/tutores`, `PATCH /v1/tutores/{id}` |
| `th-sesiones` (`sesiones_service`) | **Core** | Agenda de sesiones por estudiante | Neon PostgreSQL (`th-sesiones`) | `POST /v1/sesiones`, `GET /v1/sesiones/mias`, `GET /v1/sesiones/{id}`, `DELETE /v1/sesiones/{id}` |

## 3. Diagrama de despliegue
- **Plataforma web:** Render (plan Free, región Virginia / EE. UU. Este), 3 servicios web HTTPS independientes.
- **Bases de datos:** Neon PostgreSQL gestionada (plan Free, región Virginia), un proyecto aislado por servicio core (`th-tutores` y `th-sesiones`).
- **Variables de entorno por servicio (sin valores):**
  - `th-tutores`: `TH_ENTORNO`, `TH_DATABASE_URL`, `TH_JWT_PUBLIC_KEY`, `TH_JWT_AUDIENCE`, `TH_JWT_ISSUER`.
  - `th-sesiones`: `TH_ENTORNO`, `TH_DATABASE_URL`, `TH_JWT_PUBLIC_KEY`, `TH_JWT_AUDIENCE`, `TH_JWT_ISSUER`.
  - `th-bff`: `TH_ENTORNO`, `TH_URL_TUTORES`, `TH_URL_SESIONES`, `TH_TIMEOUT_CONEXION_MS`, `TH_TIMEOUT_LECTURA_MS`.

## 4. Modelo de datos
- **`tutores_service` (tabla `tutores`):**
  - `id` (`VARCHAR(20)`, PK), `nombre` (`VARCHAR(80)`, NOT NULL), `materia` (`VARCHAR(80)`, NOT NULL, **índice** para consultas por materia), `cupos_disponibles` (`INTEGER`, NOT NULL).
- **`sesiones_service` (tabla `sesiones`):**
  - `id` (`INTEGER`, PK autoincremental), `tutor_id` (`VARCHAR(20)`, NOT NULL, **índice** — referencia lógica sin FK cruzada entre bases), `materia` (`VARCHAR(80)`, NOT NULL), `duracion_min` (`INTEGER`, NOT NULL), `modalidad` (`VARCHAR(20)`, NOT NULL), `estudiante_id` (`VARCHAR(80)`, NOT NULL, **índice** para filtrado rápido por dueño), `creado` (`TIMESTAMPTZ`, NOT NULL).
- **Esquema reproducible y tolerancia:** `BaseDatos.crear_tablas()` crea el esquema al iniciar; `pool_pre_ping=True`, `pool_recycle=240` y `timeout=30` en `asyncpg` toleran la suspensión automática de Neon.

## 5. Resiliencia
- **Timeouts adaptados al plan gratuito:** `TH_TIMEOUT_CONEXION_MS = 15000`, `TH_TIMEOUT_LECTURA_MS = 60000`, `TH_TIMEOUT_TOTAL_MS = 75000` (un servicio dormido en Render tarda ~50–60 s en despertar).
- **Retry y Circuit Breaker:** `breaker(retry(llamada))` solo en el BFF (`intentos=2`, backoff exponencial con jitter completo, sin reintentar `4xx`; umbral `0.5`, mínimo `10` eventos, reposo `15 s`).
- **Prueba de caos:** Al suspender `th-sesiones`, `GET /v1/panel` responde `200 OK` con `degradado: true`, `sesiones: null` y cabecera `X-Degradado: sesiones`. Si falla `th-tutores` (fuente crítica), responde `503`.

## 6. Seguridad
- **Emisión y verificación:** Par RS256 generado con `tools/emitir_token.py`. Los servicios core validan `alg=RS256` fijado en servidor, `aud`, `iss`, `exp`, `iat` y `sub` usando `TH_JWT_PUBLIC_KEY` (o `TH_JWKS_URL`).
- **Matriz de permisos y anti-BOLA:**
  - `tutores:escribir`: `POST /v1/tutores`, `PATCH /v1/tutores/{id}`.
  - `sesiones:leer`: `GET /v1/sesiones/mias`, `GET /v1/sesiones/{id}`.
  - `sesiones:escribir`: `POST /v1/sesiones`, `DELETE /v1/sesiones/{id}`.
  - Sin token / token inválido (`alg: none`, vencido, audiencia o emisor ajeno) $\rightarrow$ `401`. Sin scope $\rightarrow$ `403`. Recurso de otro `sub` $\rightarrow$ `404` (OWASP API1:2023 BOLA y API3:2023 Mass Assignment mitigados).

## 7. Observabilidad
- **Logs JSON:** `FormatoJson` en `nucleo/telemetria.py` emite logs estructurados a `stdout` visibles en el panel **Logs** de Render con `trace_id` y `span_id` (OpenTelemetry) propagados vía `traceparent`.
- **SLI / SLO:** Latencia p95 en caliente $\le 500\text{ ms}$ (arranque en frío $\le 65\text{ s}$); disponibilidad ruta crítica $\ge 99{,}5\%$; tasa de error 5xx $< 0{,}5\%$. *(Completar valores medidos tras el despliegue).*

## 8. Runbook
1. **Despliegue:** Conectar repositorio a Render (`render.yaml` o 3 Web Services), configurar variables de entorno de Neon y clave pública, y desplegar en orden: `th-tutores`, `th-sesiones`, `th-bff`.
2. **Reinicio / Reversión:** En Render $\rightarrow$ *Manual Deploy* $\rightarrow$ *Restart* o seleccionar un despliegue previo estable (*Rollback*).
3. **Calentamiento previo a sustentar (10 min antes):**
   ```bash
   python tools/calentar.py <URL_TUTORES> <URL_SESIONES> <URL_BFF>
   ```
   *(No ejecutar en bucle ni con cron para no agotar las 750 h/mes).*

## 9. Límites, costos y migración
- **Límites del plan gratuito:** Render (750 h/mes por workspace, suspensión tras 15 min sin tráfico, disco efímero) y Neon (1 GB por proyecto, 100 h cómputo/mes, suspensión tras 5 min).
- **Riesgos:** Arranque en frío de ~1 min en la primera petición y consumo de horas si se dejan *pings* continuos.
- **Plan de migración a pago:** Subir a Render Starter (\$7 USD/mes por servicio = \$21 USD/mes) para eliminar el *cold start* y Neon Launch (\$19 USD/mes) para mayor cómputo y retención.

## 10. Declaración de uso de herramientas
Ver [`docs/declaracion_herramientas.md`](declaracion_herramientas.md).
