# Nexo CRM

[English](README.md)

**Publicada: v1.1. Implementación v1.2 en verificación.**

CRM en inglés y español para servicios profesionales, con packs configurables de seguros, admisión jurídica y búsqueda laboral. El código incluye una SPA React, API FastAPI y PostgreSQL 16 con aislamiento entre tenants.

## Funciones

- Pipeline con arrastrar y soltar y selector de etapa; etiquetas y moneda localizadas.
- Contactos con búsqueda y paginación, detalle, negocios, historial de consentimiento y cronología.
- Resúmenes, puntuación de leads y borradores de seguimiento con aceptación o rechazo humano. Aceptar guarda una nota; no envía mensajes.
- Autenticación Auth0 o JWT de desarrollo, permisos por rol, RLS forzada en PostgreSQL y auditoría por tenant.
- Datos ficticios bilingües e importación CSV para búsqueda laboral.
- Avisos por reglas del pack y vencimientos de tareas, con resumen diario de IA según la zona horaria del tenant.

Usá solo datos ficticios. No subas credenciales, datos personales ni documentos de clientes. Esto no es un despliegue de producción ni una garantía de cumplimiento jurídico.

## Demo web local

Requiere Docker Engine y Compose v2. Los comandos usan una terminal POSIX (por ejemplo Git Bash), desde la raíz del repositorio.

```sh
cp .env.example .env
```

Reemplazá cada `change-me` de `.env`. Elegí contraseñas hexadecimales aleatorias y distintas para `NEXO_POSTGRES_PASSWORD`, `NEXO_OWNER_PASSWORD`, `NEXO_APP_PASSWORD`; copiá las dos últimas en `MIGRATION_DATABASE_URL` y `DATABASE_URL`. Mantené `APP_ENV=dev`, `ANTHROPIC_API_KEY=` y `VITE_AUTH0_DOMAIN=` para usar IA Fake determinista y evitar llamadas a APIs pagas. Conservá `CORS_ORIGINS=["http://localhost:5173"]` y `VITE_API_URL=http://localhost:8000`.

```sh
docker compose up -d --build
curl --fail http://localhost:8000/health
docker compose exec api python -m app.cli dev-keys
docker compose exec api python -m app.cli seed-demo
docker compose exec api python -m app.cli dev-token --tenant 6c4297af-a20d-522b-90e5-4209f076fc01 --sub 'demo|insurance_fl|admin' --role admin --minutes 60
```

Generá las claves solo en la primera configuración; `dev-keys` rechaza sobrescribirlas. La carga crea dos tenants ficticios e imprime tokens de administrador. El último comando emite explícitamente un token nuevo de 60 minutos para el administrador demo de seguros. Tratá los tokens como credenciales; no los captures ni compartas.

Abrí <http://localhost:5173>, pegá ese token en el formulario de ingreso demo y confirmá. `/api/v1/me` lo valida. Abrí Pipeline, después Contactos y el detalle de un contacto. `/` redirige a `/pipeline`; el detalle está en `/contacts/:id`. Swagger está en <http://localhost:8000/docs>: elegí **Authorize** y pegá el token.

El token demo queda en `sessionStorage["nexo.devToken"]`; salir lo elimina. Solo el idioma queda en `localStorage["nexo.lang"]`. Un token vencido o inválido requiere ingresar otra vez. Compose publica PostgreSQL en 5432, API en 8000 y web en 5173 (puerto interno 8080). La base y las claves persisten en volúmenes nombrados. Cambiar contraseñas en `.env` no rota los roles existentes. El inicio de la API aplica migraciones antes de arrancar.

Repetir `seed-demo` conserva los cambios e imprime tokens nuevos. `seed-demo --reset` borra y recrea solo los dos tenants demo reservados, incluidos cambios, consentimientos y auditoría; usalo solo para reiniciar deliberadamente la demo.

## Avisos en segundo plano (implementación v1.2)

Compose incluye `redis` y `worker`. El worker arq revisa al arrancar y cada cinco
minutos, con el rol de aplicación y RLS por tenant. Redis no publica puertos;
la instancia privada tiene su propia cola. Iniciá la API (que aplica las
migraciones) antes de operar el worker. La carga demo crea tareas atrasadas,
una para hoy y negocios sin actividad; después ejecuta una revisión con Fake.
El resumen diario aparece desde las 08:00 de la zona horaria del tenant.
Abrí **Avisos** en la barra de navegación.

Para ejecutar una revisión sin Redis:

```sh
docker compose exec api python -m app.cli run-reminders
docker compose exec api python -m app.cli run-reminders --tenant 6c4297af-a20d-522b-90e5-4209f076fc01
```

La salida incluye solo UUIDs de tenants y cantidades creadas, resueltas y de
resúmenes. Para una demo local gratuita, dejá `ANTHROPIC_API_KEY` vacío tanto
para la API como para el worker. Los avisos quedan dentro de la aplicación;
no se envían correos, SMS ni notificaciones push.

## Web con Auth0

Configurá una aplicación Single Page Application propia en Auth0 con Allowed Callback URLs, Allowed Logout URLs y Allowed Web Origins en `http://localhost:5173`. La SPA usa Authorization Code + PKCE y tokens en memoria, sin secreto de cliente en el frontend.

Definí las variables públicas de compilación `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID`, `VITE_AUTH0_AUDIENCE` y `VITE_API_URL` en `.env`. El dominio y la audiencia deben coincidir con `AUTH0_DOMAIN` y `AUTH0_AUDIENCE` del backend. Reconstruí con `docker compose up -d --build` al cambiarlas: Vite las incorpora en los archivos compilados. No pongas secretos en `VITE_*`.

Creá el tenant y su usuario con `create-tenant --name "Demo Insurance" --pack insurance_fl --locale en`, después `add-user --tenant <tenant-uuid> --sub <auth0-subject> --email <fictional-email> --role admin`, ambos precedidos por `docker compose exec api python -m app.cli`. Configurá el claim `https://nexo-crm.dev/tenant_id` y los `permissions` del access token para ese tenant y usuario. Un token firmado sin usuario correspondiente devuelve 403. No hay registro público ni cambio de tenant. `APP_ENV=prod` deshabilita comandos de desarrollo y exige configuración Auth0 válida; eso solo no constituye un procedimiento de despliegue a producción.

## IA y seguridad

Los seguimientos requieren consentimiento vigente otorgado para `email`, `sms` o `call`; sin él, generar devuelve 409. Se verifica otra vez al aceptar. Las sugerencias quedan propuestas hasta revisarlas; aceptar crea una nota en la cronología, rechazar no crea actividad. Sin clave de backend se usa Fake; las pruebas siempre usan Fake. Un proveedor real requiere autorización de gasto separada. `AI_MODEL` y `AI_MAX_CALLS_PER_DAY` configuran el modelo y el límite diario por tenant (UTC); el límite devuelve 429 y los fallos del proveedor 502. Evitá contenido sensible en campos personalizados y actividades, que entran en el contexto de IA.

El tenant del JWT determina `app.tenant_id` local a la transacción y la RLS forzada con un rol de base que no es dueño. Los recursos de otro tenant devuelven 404. Auditoría requiere `audit:read`; generar IA requiere `ai:use`, y aceptar/rechazar también `contacts:write`. Las defensas HTTP incluyen CORS, límites de solicitudes, encabezados de seguridad y limitación de frecuencia en memoria por proceso. La deuda conocida incluye transacciones abiertas durante llamadas de IA y creación del proveedor por solicitud.

## Documentación y verificación

- [Arquitectura](docs/architecture.md) y [ADRs](docs/adr/).
- [Configuración de instancia separada](docs/private-instance.md).
- [Demo de cinco minutos](docs/demo-script.md) / [Guion en español](docs/demo-script.es.md).

Con el entorno local configurado y una base descartable de pruebas, ejecutá desde la raíz:

```sh
python scripts/verify_worktree.py
```

El helper espera `api/.venv`, `.env` local y dependencias web instaladas en el checkout principal. Ejecuta Ruff, pytest, lint web, pruebas y compilación. No apuntes las pruebas a datos reales. Para verificar la web por separado:

```sh
cd web
npm run typecheck
npm run lint
npm test
npm run build
```

La compilación incluye el chequeo TypeScript. Las pruebas de backend incluyen `api/tests/test_rls.py`; el guion indica una prueba específica de aislamiento.

## Próximos pasos

Los avisos de M2 están implementados localmente; quedan la integración de la
versión y la verificación de la demo. M3–M12 siguen siendo metas del roadmap:

| Hito | Resultado previsto |
|---|---|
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

Licencia MIT; ver [LICENSE](LICENSE).
