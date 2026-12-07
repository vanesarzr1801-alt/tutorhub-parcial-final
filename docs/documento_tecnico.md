# Documento Técnico — TutorHub (Anexo B)

## 1. Portada y resumen
- **Proyecto:** TutorHub — Agenda de tutorías académicas
- **Asignatura:** Fundamentos de Arquitectura (1419) · Ciclo VIII · Segundo Parcial (35 %)
- **Integrante:** *(Completar nombre, documento y correo — modalidad individual)*
- **Repositorio:** *(Enlace al repositorio)*

**Resumen:** TutorHub desacopla el catálogo de tutores (`tutores_service`) del agendamiento personal de sesiones (`sesiones_service`) detrás de un BFF (`bff_estudiante`) y un único punto de entrada (`Traefik v3`). El sistema prioriza la disponibilidad del catálogo de tutores frente a fallos parciales en el módulo de sesiones, incorpora observabilidad distribuida W3C con OpenTelemetry y protege los recursos de cada estudiante mediante JWT, scopes y prevención de BOLA.

---

## 2. Requerimientos (A1 y A2)

### 2.1 Requerimientos No Funcionales (A1)

| ID | Atributo | Métrica | Umbral objetivo | Justificación en TutorHub |
| :--- | :--- | :--- | :--- | :--- |
| **RNF-01** | Latencia | p95 / p99 en `GET /v1/panel` | p95 ≤ 450 ms · p99 ≤ 1800 ms | El panel estudiantil debe cargar rápido en horarios pico de parciales. |
| **RNF-02** | Disponibilidad | Disponibilidad mensual ruta crítica | ≥ 99,5 % (máx. 3,6 h/mes de caída) | Los estudiantes necesitan consultar tutores disponibles continuamente. |
| **RNF-03** | Carga / Capacidad | Peticiones por segundo (rps) | ≥ 40 rps globales; límite 20 rps/cliente (burst 5) | Evitar saturación por ráfagas automatizadas en el Edge. |
| **RNF-04** | Resiliencia | Tiempo de degradación parcial | Respuesta `200` degradada en ≤ 1800 ms | Si cae `sesiones_service`, el estudiante sigue viendo tutores disponibles. |
| **RNF-05** | Seguridad | Autenticación y aislamiento (BOLA) | 100 % endpoints privados con JWT RS256; 0 accesos cruzados | Ningún estudiante puede ver ni cancelar sesiones de otro estudiante. |

### 2.2 Clasificación de servicios (A2)

| Servicio | Tipo | Responsabilidad única | Almacenamiento propio | Razón arquitectónica (ligada a RNF) |
| :--- | :--- | :--- | :--- | :--- |
| `tutores_service` | **Core** | Catálogo de tutores, materias y cupos | SQLite propio (`tutores`) | Alta lectura; replicable (×2) para cumplir **RNF-02** y **RNF-03**. |
| `sesiones_service` | **Core** | CRUD de sesiones de tutoría por estudiante | SQLite propio (`sesiones`) | Aísla datos personales y reglas JWT/anti-BOLA (**RNF-05**). |
| `bff_estudiante` | **Compuesto (BFF)** | Agregación paralela para el panel del estudiante | Sin almacenamiento | Reduce llamadas del cliente y aplica degradación parcial (**RNF-01**, **RNF-04**). |
| `edge` (Traefik v3) | **Edge / Gateway** | Enrutamiento, balanceo y rate limit | N/A | Único puerto expuesto al exterior; protege los cores (**RNF-03**, **RNF-05**). |

---

## 3. Arquitectura (A3)

- **Diagrama C4 Nivel 2:** Ver fuente en [`docs/c4_nivel2.mmd`](c4_nivel2.mmd).
- **Diagrama de secuencia del flujo de falla:** Ver fuente en [`docs/secuencia_falla.mmd`](secuencia_falla.mmd).

### Rutas expuestas por el Edge (`Host: api.tutorhub.local`)

| Ruta | Servicio destino | Política |
| :--- | :--- | :--- |
| `GET /v1/panel` | `bff_estudiante` (`:8005`) | Ruta vigente; rate limit (20 req/s, burst 5). |
| `GET /v0/panel` | `bff_estudiante` (`:8005`) | Deprecada (`Deprecation: true`, `Sunset: Wed, 31 Dec 2026 23:59:59 GMT`). |
| `GET /health/*` | Internos (`:8001`, `:8002`, `:8005`) | **No expuestos** al anfitrión (`exposedbydefault=false`). |

---

## 4. Cálculos (A4)

### 4.1 Disponibilidad compuesta de la ruta crítica
La ruta crítica para `GET /v1/panel` involucra en serie:
1. **Edge (Traefik):** $A_{\text{edge}} = 99{,}95\% = 0{,}9995$
2. **BFF (`bff_estudiante`):** $A_{\text{bff}} = 99{,}90\% = 0{,}9990$
3. **`tutores_service` (2 réplicas activas en paralelo):** con disponibilidad individual $A_t = 99{,}5\% = 0{,}995$:
   $$A_{\text{tutores}} = 1 - (1 - 0{,}995)^2 = 1 - 0{,}005^2 = 0{,}999975 \text{ (99,9975 \%)}$$

*(Nota: `sesiones_service` es fuente opcional, por lo que no reduce la disponibilidad de respuesta exitosa del BFF).*

$$A_{\text{compuesta}} = A_{\text{edge}} \times A_{\text{bff}} \times A_{\text{tutores}} = 0{,}9995 \times 0{,}9990 \times 0{,}999975 \approx 0{,}998475 \text{ (99,85 \%)}$$

Cumple **RNF-02** ($\ge 99{,}5\%$).

### 4.2 Presupuesto de tiempo en cascada
- **Presupuesto del padre (`bff_estudiante`):** `TH_TIMEOUT_TOTAL_MS = 2000 ms`.
- **Presupuesto por dependencia hija:** `connect = 200 ms`, `read = 650 ms` $\rightarrow$ máximo por intento = $850\text{ ms}$.
- **Con `intentos = 2` y jitter máximo `base_s = 100 ms`:**
  $$T_{\text{peor caso hijo}} = 850\text{ ms} + 100\text{ ms} + 850\text{ ms} = 1800\text{ ms}$$
- Como `tutores` y `sesiones` se ejecutan en **paralelo** (`asyncio.gather`), el peor caso de los hijos es $\max(1800, 1800) = 1800\text{ ms} \le 2000\text{ ms}$, dejando $200\text{ ms}$ de margen para agregación y red del Edge. Se cumple la invariante de tiempo.

### 4.3 Presupuesto de error (SLO)
Para **SLO de disponibilidad = 99,5 %** en una ventana de **30 días** ($43\,200\text{ minutos}$):
$$\text{Error Budget} = (1 - 0{,}995) \times 43\,200\text{ min} = 0{,}005 \times 43\,200 = 216\text{ minutos/mes (3,6 horas)}$$

---

## 5. Decisiones de Arquitectura (ADR)

1. **ADR-01: Clasificar `tutores_service` como crítico y `sesiones_service` como opcional en el BFF**
   - *Contexto:* En horarios de alta demanda, el servicio de sesiones puede saturarse.
   - *Decisión:* Si falla `sesiones_service`, el BFF degrada con `X-Degradado: sesiones` y `sesiones: null`; si falla `tutores_service`, responde `503`.
   - *Alternativa descartada:* Devolver `503` si falla cualquiera de los dos (aumentaría fallos visibles para el estudiante).
   - *Consecuencia:* Mayor resiliencia percibida; requiere que el cliente interprete la cabecera `X-Degradado`.

2. **ADR-02: Reintentos únicamente en la capa del BFF con `breaker(retry(llamada))`**
   - *Contexto:* Reintentar en múltiples capas amplifica la carga (retry storm).
   - *Decisión:* Solo `bff_estudiante` reintenta (`intentos=2`) con backoff exponencial y jitter, envuelto por el `Breaker`.
   - *Alternativa descartada:* `retry(breaker(llamada))` (contaminaría las métricas del breaker o agotaría intentos contra circuito abierto).
   - *Consecuencia:* Fallo rápido cuando el circuito está en `OPEN`.

3. **ADR-03: Identificador de propietario derivado del claim `sub` del JWT (Anti-BOLA)**
   - *Contexto:* Un estudiante podría manipular el cuerpo o el ID de ruta para leer sesiones ajenas.
   - *Decisión:* `estudiante_id` se toma exclusivamente de `yo.sub` tras validar el JWT, y las consultas ajenas devuelven `404`.
   - *Alternativa descartada:* Recibir `estudiante_id` en el JSON de creación o responder `403` (filtraría existencia de IDs).
   - *Consecuencia:* Mitigación efectiva contra BOLA y Mass Assignment.

---

## 6. Resiliencia y Caos (D1–D4)

- **Timeouts:** `connect=200 ms`, `read=650 ms`, `write=1000 ms`, `pool=200 ms`, `max_connections=20` por dependencia (bulkhead aislado).
- **Retry:** `intentos=2`, `base_s=0.1`, `tope_s=1.0`, solo sobre errores transitorios (`TimeoutException`, `ConnectError`, `ReadError`, `PoolTimeout`). Los `4xx` no se reintentan.
- **Circuit Breaker:** `umbral=0.5`, `minimo=10`, `ventana_s=30`, `reposo_s=15`, `pruebas=2`. Los `4xx` no cuentan como fallo del servicio.
- **Experimento de caos documentado:**
  - *Hipótesis:* Al detener `sesiones_service` (`docker compose stop sesiones`), `GET /v1/panel` seguirá respondiendo `200 OK` en menos de 2 s, con `degradado: true`, `sesiones: null` y cabecera `X-Degradado: sesiones`.
  - *Falla inyectada:* Parada abrupta del contenedor `sesiones`.
  - *Radio de impacto:* Solo las consultas de sesiones agendadas del estudiante; el catálogo de tutores permanece operativo.
  - *Resultado observado:* *(Adjuntar captura en `/evidencias` tras ejecutar en Docker).*

---

## 7. Observabilidad (E1–E3)

- **Correlación Logs-Trazas:** `FormatoJson` inyecta `trace_id` (hex 32) y `span_id` (hex 16) del span activo de OpenTelemetry. `HTTPXClientInstrumentor` propaga `traceparent` W3C entre `bff_estudiante`, `tutores_service` y `sesiones_service`.
- **Protección de datos personales:** Ningún log registra tokens JWT, claves (`SecretStr`) ni correos o nombres completos de estudiantes en texto plano.
- **SLI / SLO (Método RED — sin etiquetas de alta cardinalidad como `user_id` o `sesion_id`):**

| Servicio | SLI (RED) | Etiquetas permitidas | SLO |
| :--- | :--- | :--- | :--- |
| `bff_estudiante` | **Errors:** tasa de respuestas `5xx` sobre total | `ruta`, `codigo` | `< 0,5 %` mensual |
| `bff_estudiante` | **Duration:** latencia p95 en `/v1/panel` | `ruta` | `≤ 450 ms` |
| `tutores_service` | **Rate / Errors:** tasa de disponibilidad de `/v1/tutores` | `ruta`, `codigo` | `≥ 99,5 %` mensual |

---

## 8. Seguridad (F1–F4)

### 8.1 Matriz de permisos (Scope × Endpoint)

| Endpoint | Autenticación | Scope requerido | Propiedad (Anti-BOLA) |
| :--- | :--- | :--- | :--- |
| `GET /v1/tutores` | Pública (catálogo) | N/A | N/A |
| `GET /v1/panel` | Token relay opcional/requerido | `sesiones:leer` (para sesiones) | `yo.sub` |
| `POST /v1/sesiones` | JWT RS256 obligatorio (`401`) | `sesiones:escribir` (`403`) | `estudiante_id = yo.sub` |
| `GET /v1/sesiones/mias` | JWT RS256 obligatorio (`401`) | `sesiones:leer` (`403`) | Filtra por `yo.sub` |
| `GET /v1/sesiones/{id}` | JWT RS256 obligatorio (`401`) | `sesiones:leer` (`403`) | `404` si `estudiante_id != yo.sub` |
| `DELETE /v1/sesiones/{id}` | JWT RS256 obligatorio (`401`) | `sesiones:escribir` (`403`) | `404` si `estudiante_id != yo.sub` |

### 8.2 Riesgos OWASP API Security Top 10 (2023) y mitigación

1. **API1:2023 — Broken Object Level Authorization (BOLA):** Mitigado derivando `estudiante_id` del `sub` del JWT verificado y respondiendo `404` cuando otro usuario intenta leer o cancelar una sesión ajena (`test_bola_otro_usuario_recibe_404`).
2. **API2:2023 — Broken Authentication:** Mitigado fijando `algorithms=[cfg.jwt_algoritmo]` en el servidor (rechaza `alg: none`), validando `kid`, `iss`, `aud`, `exp`, `nbf` y claims obligatorios (`test_tokens_invalidos_401`, `test_alg_none_rechazado`).
3. **API4:2023 — Unrestricted Resource Consumption:** Mitigado con `ratelimit` en el Edge Traefik (`average=20`, `burst=5` -> `429`), pools acotados (`max_connections=20`) y timeouts estrictos en `httpx`.

---

## 9. Reproducción
Ver pasos exactos en [`README.md`](../README.md):
1. `cp .env.example .env`
2. `python -m pytest -q` (24 pruebas en verde)
3. `docker compose up -d` y `docker compose ps`
4. `docker compose down` para apagar.

---

## 10. Declaración de uso de herramientas
*(Completar y firmar por los integrantes antes de entregar: indicar qué herramientas e IA generativa se utilizaron, para qué partes y qué partes fueron diseñadas/validadas por el grupo).*
