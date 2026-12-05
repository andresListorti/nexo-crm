# Demo de cinco minutos para CTO — v1.0

Usá solo datos ficticios de la carga demo e IA Fake local. Prepará el entorno antes de los cinco minutos: seguí la configuración `.env` del README, dejá `ANTHROPIC_API_KEY` y `VITE_AUTH0_DOMAIN` vacías y usá una terminal POSIX desde la raíz. Los comandos y resultados esperados son una guía; no prueban que se haya recorrido la demo en navegador.

## Preparación y arranque (0:00–0:40)

```sh
docker compose up -d --build
curl --fail http://localhost:8000/health
docker compose exec api python -m app.cli dev-keys
docker compose exec api python -m app.cli seed-demo
docker compose exec api python -m app.cli dev-token --tenant 6c4297af-a20d-522b-90e5-4209f076fc01 --sub 'demo|insurance_fl|admin' --role admin --minutes 60
```

Ejecutá `dev-keys` solo la primera vez; omitilo si las claves ya existen. La carga conserva cambios e imprime tokens para ambos tenants ficticios. Mantené los tokens fuera de pantallas compartidas y grabaciones. No uses `--reset` salvo que quieras descartar los cambios de demo. Abrí previamente <http://localhost:5173> y <http://localhost:8000/docs>. Prepará una base descartable separada y el entorno Python de pruebas; no uses la base demo con pytest.

## Ingreso y pipeline (0:40–1:20)

Pegá el token del administrador de seguros en el formulario de ingreso demo. La app valida `GET /api/v1/me` y abre `/pipeline`. Explicá que etapas y etiquetas vienen de `GET /api/v1/pack`. Arrastrá un negocio abierto a otra etapa. Mostrá la misma operación con el selector de etapa de la tarjeta, como alternativa de teclado. Ambos usan `POST /api/v1/deals/{id}/move` con `{"stage_key":"<pack-stage-key>"}`. Si falla, se revierte el movimiento. Abrí el enlace del contacto (`/contacts/:id`).

## Consentimiento e IA bloqueada (1:20–2:30)

Mostrá detalle, negocios relacionados, consentimiento y cronología. En el formulario de consentimiento elegí `email`, estado `revoked`, fuente `fictional-demo-walkthrough` y guardá. Este paso hace repetible la demo sin depender del historial inicial. Los canales son `email`, `sms`, `call`.

En el panel de IA elegí email y pedí un borrador de seguimiento. Esperá 409 y `No granted consent for channel email`; los controles siguen disponibles. Explicá que es un control de consentimiento, no un fallo del proveedor. Otorgá consentimiento de email en el formulario, con la misma fuente ficticia, y guardá. Pedí el seguimiento otra vez. Fake no llama a un proveedor pago.

## Revisión, aceptación y cronología (2:30–3:20)

Leé el borrador propuesto y la etiqueta de proveedor/modelo. Editá el cuerpo si sirve y aceptá. Generar usa `POST /api/v1/contacts/{id}/ai/followup` con `{"channel":"email"}`. Aceptar usa `POST /api/v1/ai/suggestions/{id}/accept` con `{}` o `{"edited_text":"Reviewed fictional demo draft"}`. La sugerencia aceptada sale de la lista de propuestas y aparece como nota en la cronología (`GET /api/v1/contacts/{id}/timeline`). No se envía nada. Se verifica otra vez el consentimiento al aceptar. Rechazar no crea una nota.

## Español y API (3:20–4:00)

Cambiá a ES con el selector de idioma. Mostrá navegación, etiquetas y fechas localizadas; volvé al pipeline para mostrar etapas y moneda. La preferencia persiste sin recargar. Explicá que el idioma de interfaz y el preferido del contacto son independientes.

En Swagger elegí **Authorize** y pegá el mismo token en privado. Ejecutá `GET /api/v1/me`, `GET /api/v1/pack` y `GET /api/v1/pipeline`. Copiá el ID ficticio de un contacto de seguros. Reemplazá la autorización por el token del tenant jurídico impreso por la carga y llamá a `GET /api/v1/contacts/{id}` con ese ID: se espera 404. Restaurá el token de seguros. Esto demuestra aislamiento de API; la prueba siguiente verifica RLS directamente.

## RLS y auditoría (4:00–5:00)

En otra terminal, con dependencias backend instaladas, `APP_ENV=test`, `DATABASE_URL` (rol app) y `MIGRATION_DATABASE_URL` (rol dueño) configuradas para una base descartable de pruebas, y `NEXO_ENV_FILE` sin definir, ejecutá desde la raíz:

```sh
cd api
python -m pytest -q tests/test_rls.py::test_rls_hides_other_tenant
```

Las fixtures derivan una base `nexo_test_<worktree-hash>`, la crean si falta y aplican migraciones; el rol dueño necesita permiso de creación de bases. La prueba se parametriza para usuarios, empresas y contactos: una fila escrita en el tenant A resulta invisible en B incluso sin filtro explícito en la consulta. Ejecutala también antes de presentar; informá los fallos sin omitirlos.

En Swagger ejecutá `GET /api/v1/audit?limit=25&offset=0` con el token de administrador de seguros. Mostrá el movimiento, los consentimientos y el evento `ai_accept` de esta demo; las entradas exponen action, entity, entity_id, actor_user_id, diff y fecha `at`. Auditoría requiere `audit:read`. Los metadatos de auditoría de IA excluyen el texto generado. Cerrá con los límites actuales: demo local, limitación de frecuencia en memoria, transacción abierta durante llamadas de IA; no se demuestra mensajería saliente ni despliegue de producción.
