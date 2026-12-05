# Nexo CRM

[English](README.md)

**Estado: v0.1 - foundation**

Nexo es un CRM bilingüe (inglés/español) para pequeñas empresas de servicios
profesionales de Estados Unidos, con una agencia de seguros de Florida como
demo. Es un proyecto de portfolio para roles de ingeniería full-stack con IA,
un núcleo reutilizable mediante packs configurables por rubro y la base de una
instancia privada del dueño para su búsqueda laboral. Los datos privados reales
nunca van en este repositorio.

La base apunta a Python 3.13, FastAPI, PostgreSQL 16, SQLAlchemy, Alembic,
Auth0/JWT de desarrollo y CRUD de empresas y contactos bajo `/api/v1`. Swagger
es la interfaz de demo de v0.1. Esta rama prepara el contenedor y CI; las
migraciones, CLI, autenticación, CRUD y defensas HTTP se integran por separado.
Los comandos siguientes describen la base integrada, todavía en desarrollo.
Acá no se verificaron el arranque con Docker, la demo completa ni CI en GitHub.

## Solo datos de demostración (Demo data only)

Usá empresas, contactos e identidades inventadas. No subas credenciales,
documentos de clientes, datos personales ni registros privados de búsqueda
laboral. Esto no es un despliegue de producción ni una garantía de cumplimiento
normativo.

## Inicio rápido (después de integrar la base)

Necesitás Docker Engine con Compose v2. Ejecutá desde la raíz del repositorio
en una terminal POSIX, por ejemplo Git Bash.

```sh
cp .env.example .env
```

Editá `.env`: reemplazá todos los valores `change-me` por tu configuración local.
Usá contraseñas hexadecimales aleatorias y distintas para
`NEXO_POSTGRES_PASSWORD`, `NEXO_OWNER_PASSWORD` y `NEXO_APP_PASSWORD`; copiá las
dos últimas en las URL de base correspondientes. Mantené `APP_ENV=dev` para la
demo sin Auth0; producción requiere tu configuración de Auth0. Esta base no
necesita una clave de IA. Compose cambia el host de las URL a `db` dentro del
contenedor; los comandos Python locales usan las URL con `localhost` de `.env`.

```sh
docker compose up -d --build
curl --fail http://localhost:8000/health
# Resultado esperado después de integrar: {"status":"ok"}

docker compose exec api python -m app.cli dev-keys
docker compose exec api python -m app.cli create-tenant --name "Demo Insurance" --pack insurance_fl --locale en
# Copiá el UUID del tenant que se imprimió:
TENANT_ID='<printed-tenant-uuid>'
docker compose exec api python -m app.cli add-user --tenant "$TENANT_ID" --sub demo-admin --email admin@example.com --role admin
docker compose exec api python -m app.cli dev-token --tenant "$TENANT_ID" --sub demo-admin --role admin --minutes 60
```

Abrí <http://localhost:8000/docs>, elegí **Authorize** y pegá el JWT que imprimió
la CLI. Creá y listá una empresa; después, un contacto vinculado a esa empresa.
Estos comandos dan de alta la demo explícitamente; no se promete una carga
automática de datos. La API espera el healthcheck de PostgreSQL, ejecuta
`alembic upgrade head` con `MIGRATION_DATABASE_URL` y arranca Uvicorn en el puerto
8000 con `DATABASE_URL` del rol de aplicación. El usuario del contenedor no es root.

El volumen de la base persiste al recrear contenedores. Las claves de desarrollo
creadas dentro del contenedor de la API no persisten al recrearlo: volvé a
generarlas y emití otro token. La inicialización de PostgreSQL corre solo con
un volumen vacío; cambiar contraseñas en `.env` no cambia las de roles existentes.

## Demo bilingüe (v0.2)

Después de configurar la base local, aplicar las migraciones y generar las
claves con `dev-keys` como se indica arriba, cargá los datos ficticios:

```sh
docker compose exec api python -m app.cli seed-demo
# Opcional: reemplazá solo estos dos tenants demo y todos sus registros:
docker compose exec api python -m app.cli seed-demo --reset
```

Si usás Python local, ejecutá `python -m app.cli seed-demo` desde `api/`.
El comando necesita la URL de base del dueño y rechaza `APP_ENV=prod`, incluso
con `--reset`. Guardá en privado los tokens de administrador que imprime:
vencen a los 60 minutos. Volvé a ejecutarlo para obtener tokens nuevos. Sin
`--reset`, los datos demo existentes no cambian, incluidos tus cambios de prueba.

- **Sunshine Coast Insurance (Demo)**: Miami, `insurance_fl`, 30 contactos (15
  prefieren español), 10 hogares ficticios, 20 negocios repartidos entre todas
  las etapas del pack, aseguradoras y fechas de renovación realistas, historial
  mixto de consentimiento y 40 actividades, con tareas pendientes y completadas.
- **Ríos & Partners Law (Demo)**: `law_intake`, 8 contactos (4 prefieren español),
  4 negocios que cubren todas las etapas, historial de consentimiento y 8 actividades.

Cada tenant tiene un administrador y un agente. Las personas y los hogares son
inventados y están marcados como demo; los correos y sitios de empresas usan
`example.com`. Los nombres de aseguradoras son ilustrativos y no implican
afiliación. El reset borra solo los datos de los tenants demo reservados,
incluidos tus cambios de prueba y los historiales de auditoría y consentimiento.

Abrí <http://localhost:8000/docs>, elegí **Authorize** y pegá un token de admin.
Explorá `GET /api/v1/pack`, `GET /api/v1/contacts`, `GET /api/v1/deals` y
`GET /api/v1/pipeline`. Mové un negocio con `POST /api/v1/deals/{id}/move`
usando una etapa de su pack. Consultá el consentimiento en
`GET /api/v1/contacts/{id}/consents`. Después de integrar Task 8, revisá
`GET /api/v1/contacts/{id}/timeline` y `GET /api/v1/tasks`, y registrá una llamada
para un contacto con consentimiento de llamada revocado: vas a ver
`consent_warning: true`. Autorizate con el otro token para explorar el pack
jurídico. Esta es una guía local; no afirma que se haya verificado Docker ni el
recorrido en el navegador.

## Asistente de IA

Ofrece resúmenes de contactos, borradores de seguimiento y puntajes de leads
(0–100 con motivos). Generar guarda una sugerencia `proposed`; requiere revisión
humana y aceptación explícita antes de guardarse como actividad de tipo nota.
No envía mensajes al contacto. Rechazar no crea una actividad.

Todos los endpoints requieren `ai:use`; aceptar y rechazar también requieren
`contacts:write`. El seguimiento exige consentimiento vigente `granted` para
`email`, `sms` o `call`: si falta, devuelve 409. Se comprueba otra vez al aceptar;
si se revocó, devuelve 409. Una sugerencia ya decidida tampoco puede volver a
aceptarse o rechazarse (409).

Sin clave funciona Fake, determinista y sin conexión. `APP_ENV=test` siempre
usa Fake, incluso con clave. Para habilitar Claude fuera de tests, configurá tu
propio `.env`, ignorado por Git, con estos placeholders y valores por defecto:

```dotenv
ANTHROPIC_API_KEY=<your-own-anthropic-api-key>
AI_MODEL=claude-haiku-5-5
AI_MAX_CALLS_PER_DAY=200
```

Claude requiere autorización de gasto y consume tus tokens. Nunca subas la clave
a Git ni al frontend. El límite cuenta generaciones guardadas por tenant desde
medianoche UTC; al alcanzarlo devuelve 429 (`AI daily limit reached`). Un fallo
del proveedor devuelve 502 (`AI provider unavailable`).

Se envían nombre y apellido, idioma preferido, nombre de empresa, clave del pack,
campos personalizados, negocios (título, etapa traducida, monto, moneda y
resultado) y las últimas 20 actividades (tipo, cuerpo y fecha). Se excluyen UUID,
correo, teléfono y registros de consentimiento. Los campos personalizados y los
cuerpos sí se incluyen: usá datos ficticios y evitá contenido sensible ahí.

Desde una terminal POSIX, usá un token y contacto de demo local. Los valores son
placeholders. Revisá el `output` antes de copiar el `id` devuelto y aceptarlo:

```sh
TOKEN='<your-demo-jwt>'
CONTACT_ID='<your-demo-contact-uuid>'
curl --fail -X POST "http://localhost:8000/api/v1/contacts/$CONTACT_ID/ai/summary" \
  -H "Authorization: Bearer $TOKEN"
# Revisá la respuesta antes de aceptar:
SUGGESTION_ID='<returned-suggestion-uuid>'
curl --fail -X POST "http://localhost:8000/api/v1/ai/suggestions/$SUGGESTION_ID/accept" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"edited_text": null}'
```

Aceptar devuelve `activity_id` de la nota. `edited_text` permite reemplazar el
texto generado (máximo 4000 caracteres). Otros endpoints:
`POST /api/v1/contacts/{id}/ai/score`,
`POST /api/v1/contacts/{id}/ai/followup` con cuerpo
`{"channel":"email","language":null}` (null usa el idioma del contacto),
`GET /api/v1/contacts/{id}/ai/suggestions?status=proposed` y
`POST /api/v1/ai/suggestions/{id}/reject`.

Evaluaciones con el entorno Python configurado, desde `api/`:

```sh
cd api
python scripts/run_evals.py --provider fake
# Opcional: con tu clave y autorización de gasto; consume tus tokens:
python scripts/run_evals.py --provider anthropic
```

## Modelo de seguridad

Controles previstos para la base (la integración y las pruebas siguen en curso):

- JWT de Auth0 con RS256, validación de firma, emisor, audiencia y vencimiento,
  y JWKS en caché. Los permisos salen de `permissions`; los roles son `admin`,
  `agent` y `viewer`. El tenant sale únicamente del claim
  `https://nexo-crm.dev/tenant_id`, nunca del cuerpo o URL del pedido.
- Un operador da de alta tenants y usuarios. Un JWT válido necesita una fila
  de `users` en ese tenant (si falta, 403); sin autenticación válida se devuelve
  401 y el acceso a otro tenant devuelve 404. No hay registro público ni cambio
  de tenant desde la aplicación.
- Los repositorios filtran por tenant y PostgreSQL aplica Row-Level Security
  forzada con `app.tenant_id` local a cada transacción. La aplicación usa un rol
  que no es dueño, superusuario ni puede saltear RLS; la URL del dueño se reserva
  para migraciones y comandos del operador. Los JWT RSA locales solo se aceptan
  en dev/test; producción rechaza Auth0 ausente o con placeholders.
- Las defensas HTTP incluyen límites de tamaño, CORS con orígenes permitidos,
  headers de seguridad y límite de pedidos en memoria por proceso. El límite
  con Redis está previsto para M2. La base incluye trabajo de pruebas BOLA/RLS,
  JWT inválidos y permisos por rol.
- Cada instalación aporta sus credenciales mediante `.env`, ignorado por Git;
  solo se versiona configuración de ejemplo. CI incorpora Gitleaks sobre el
  historial y `pip-audit` para dependencias. No registres secretos ni datos
  personales en logs.

El asistente usa la configuración del backend descripta arriba. La SPA prevista
usa Auth0 Authorization Code + PKCE sin secreto de cliente en el frontend.

## Verificación

Con Python 3.13 y PostgreSQL local configurado (o el servicio `db` de Compose):

```sh
cd api
python -m pip install -e ".[dev]"
ruff check .
# Exportá DATABASE_URL y MIGRATION_DATABASE_URL para nexo_test con los roles
# de aplicación y dueño respectivamente; mantené APP_ENV=test.
env -u NEXO_ENV_FILE pytest -q
pip-audit
```

No apuntes las pruebas a datos privados o de producción. CI crea ambas bases
y roles con el mismo SQL que `docker/init-db.sh` y credenciales descartables.
No hay un verificador de tipos separado configurado. Desde la raíz podés correr
`python -m unittest discover -s tests -v` (requiere PyYAML) para validar YAML y
contratos de configuración. Esas pruebas no ejecutan contenedores ni demuestran
el arranque de la aplicación completa.

## Roadmap

El alcance de IA de v0.3 figura completado; las demás filas son metas
de diseño. Si hay demoras, se recorta en este
orden: pack jurídico, evaluaciones, pantalla de contactos y arrastrar/soltar
(se reemplaza por un selector de etapa). Se mantiene la calidad del backend.

| Día previsto (2026) | Versión | Resultado previsto |
|---|---|---|
| 5 de diciembre | v0.1 | Base: Compose, migraciones, Auth0/JWT locales, tenants/empresas/contactos, pruebas RLS/BOLA, CI y demo en Swagger |
| 6 de diciembre | v0.2 | Packs, negocios/pipeline, actividades, consentimiento, auditoría y datos de demo |
| 7 de diciembre | v0.3 | **Completado (alcance IA):** Fake y Claude opcional, sugerencias y evaluaciones; web pendiente |
| 8 de diciembre | v1.0 | Web EN/ES de tres pantallas, arquitectura/ADRs, guion de demo e instancia privada de búsqueda laboral |

| Hito | Resultado previsto |
|---|---|
| M2 | Redis/arq, recordatorios de renovación y seguimiento, tareas y resúmenes de IA |
| M3 | Importación CSV con mapeo, detección/unión de duplicados, exportación y solicitudes de borrado |
| M4 | Invitaciones, gestión de usuarios, Auth0 Organizations, propiedad y asignación |
| M5 | Tableros de conversión, cierres, proyección y actividad; vistas guardadas |
| M6 | Formularios de leads, claves de API, webhooks e integración con lead-qualifier |
| M7 | Gmail/Outlook en la cronología, envío con consentimiento, plantillas y reuniones |
| M8 | Búsqueda con pgvector, próximas acciones, MCP con permisos y más evaluaciones |
| M9 | SMS/WhatsApp con Twilio, consentimiento y baja mediante STOP |
| M10 | Despliegue cloud, demo pública de solo lectura, backups, observabilidad y manual operativo |
| M11 | Carga, accesibilidad, revisión de seguridad, documentación de controles y evaluación de preparación HIPAA para un pack médico |
| M12 | Notas de entrevistas, cadencias de seguimiento y analítica de postulaciones privadas |

Cada hito posterior incluye pruebas, documentación y demo antes de empezar el
siguiente. La instancia privada tendrá su propio `.env`, volumen, tenant e
importación CSV; el dueño cargará los datos reales por separado. Consultá el
[diseño](docs/superpowers/specs/2026-12-05-nexo-crm-design.md) y el
[plan de la base](docs/superpowers/plans/2026-12-05-v0.1-foundation.md).

Licencia MIT; mirá [LICENSE](LICENSE).
