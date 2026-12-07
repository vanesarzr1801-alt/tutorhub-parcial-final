# Declaración de Uso de Herramientas (Entregable 5)

**Proyecto:** TutorHub — Agenda de tutorías académicas  
**Asignatura:** Fundamentos de Arquitectura (1419) — Parcial Final (Tercer Corte)  
**Modalidad:** Individual  
**Integrante:** Karol Vanesa Ramírez Rojas — C.C. 1072746765  

## 1. Herramientas utilizadas

| Herramienta / Recurso | Propósito de uso |
| :--- | :--- |
| **Código de referencia BiblioLab v2** | Referencia de estructura modular (`nucleo/db.py`, `nucleo/config.py`), normalización de URL para `asyncpg` y pool tolerante a reposo en Neon. |
| **Python 3.13 / FastAPI / SQLAlchemy / asyncpg / PyJWT / OpenTelemetry** | Implementación de los servicios core con persistencia en PostgreSQL, BFF, validación RS256 y trazabilidad W3C. |
| **Neon PostgreSQL / Render / GitHub Actions** | Bases de datos PostgreSQL gestionadas por servicio, despliegue público HTTPS y flujo de integración continua. |
| **pytest / pytest-asyncio** | Ejecución de 30 pruebas automatizadas (compatibles con SQLite y PostgreSQL real). |
| **IA Generativa (asistente de programación)** | Apoyo en la migración de SQLite en memoria a SQLAlchemy/PostgreSQL, creación de utilidades (`tools/emitir_token.py`, `tools/calentar.py`), ampliación de pruebas y actualización documental. |

## 2. Trabajo propio y validación

La estudiante mantuvo el dominio **TutorHub** del Parcial 2, definiendo el modelo de datos por servicio (`Tutor` y `Sesion`), las rutas `/v1` del BFF, la separación estricta de bases de datos entre servicios core y las reglas de seguridad (scopes y anti-BOLA). Todo el código fuente, las variables de entorno, el despliegue en Neon/Render y las pruebas automatizadas fueron revisados y comprendidos para su explicación y modificación en vivo durante la sustentación.

**Firma:**
- Integrante: Karol Vanesa Ramírez Rojas  C.C. 1072746765
