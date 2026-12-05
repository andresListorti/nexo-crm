# Private job-search instance / Instancia privada de búsqueda laboral

## English

This local development setup uses a separate `nexo-private` Compose project,
database volume `nexo_private_pgdata`, signing-key volume `nexo_private_devkeys`,
and loopback ports 5433 (Postgres), 8001 (API), 5174 (web). It does not seed demo
tenants or load the root `.env`. No AI key is configured: the fake provider is
free and deterministic. Docker and Compose v2 must already be installed.
The web service requires the web Dockerfile from stage 1 Task 1.

From the repository root:

```sh
python scripts/private_instance.py init
python scripts/private_instance.py up
python scripts/private_instance.py token
```

`init` copies the settings structure from `.env.example` into `PRIVATE/.env`,
replaces passwords with three independent `secrets.token_hex(32)` values, and
leaves an existing file untouched. `up` builds and starts only this project.
The helper removes inherited application and Compose environment overrides.
`token` creates the `job_search` tenant and its owner admin once, generates
local signing keys if neither key exists, and writes a fresh 12-hour token to
`PRIVATE/token.txt`. Its only output is the file path. Open that file privately
and paste the token into the dev sign-in form at <http://localhost:5174>.
Re-run `token` after expiration. Do not paste tokens into commands, logs or URLs.

The private tenant ID is `b16a9a35-881f-5c3b-bdc7-279d682a619a`. Provisioning is
idempotent and refuses to overwrite a conflicting tenant or owner role.

### Import

Put your UTF-8 CSV in `PRIVATE/applications.csv`. That directory is mounted read
only inside the API container. Use a shell without exported application or
Compose overrides when invoking Compose directly; the Python helper clears
those overrides automatically for its own commands.

```sh
docker compose --env-file PRIVATE/.env -f docker-compose.private-instance.yml exec -T api python -m app.cli import-csv --tenant b16a9a35-881f-5c3b-bdc7-279d682a619a --file PRIVATE/applications.csv --dry-run
docker compose --env-file PRIVATE/.env -f docker-compose.private-instance.yml exec -T api python -m app.cli import-csv --tenant b16a9a35-881f-5c3b-bdc7-279d682a619a --file PRIVATE/applications.csv
```

The same CLI is available locally from `api/` when the process environment uses
the private database URLs. The file limit is 5 MiB and 5000 data rows; a header
is mandatory and a UTF-8 BOM is supported. See
[`examples/job_search_example.csv`](../examples/job_search_example.csv) for three
fictional rows. Columns:

| Column | Rule |
| --- | --- |
| `company`, `role` | Required, trimmed |
| `stage` | Required: `saved`, `applied`, `screening`, `interview`, `offer`, `rejected` |
| `source` | Optional: `linkedin`, `referral`, `company_site`, `job_board`, `other` |
| `salary_range` | Optional text |
| `remote` | Optional: `true`, `false`, `yes`, `no`, `sí`, `si` |
| `applied_on` | Optional ISO date `YYYY-MM-DD` |
| `url` | Optional HTTP/HTTPS URL |
| `contact_name`, `contact_email` | Optional; absent name becomes `Hiring Team` |
| `notes` | Optional plain text |

Companies match by case-insensitive name. Each accepted row creates a linked
contact and a zero-value deal titled `role — company`; optional custom fields
are omitted when blank. Offer/rejected stages set the normal closing metadata.
Notes, URL and application date form one note activity when any are present.
A single-word contact name uses `Team` as the last name.
Existing company + role deals are duplicates (case-insensitive); invalid rows
are skipped independently. Soft-deleted records do not block a new import.
Counts and safe `row N: reason` lines are the only import output; row 2 is the
first data record. File-level errors exit 2 before writing any data. A tenant
must use `job_search` and have an admin user. Writes use tenant-scoped sessions,
per-row savepoints and audit records. `--dry-run` reports prospective counts
and rolls back all import writes, including audit entries.

### Privacy, lifecycle and verification

`PRIVATE/`, `*.private.*`, `.env*` and `.dev-keys/` are ignored by Git. Never add
real CSVs, database exports, keys or tokens to the repository. Local files and
Docker volumes still contain private data: restrict OS access and protect backups.
This is a local dev instance with dev tokens, not a production deployment.

Stop without deleting data:

```sh
docker compose --env-file PRIVATE/.env -f docker-compose.private-instance.yml down
```

Do not use `down -v` unless you intend to delete the private database and keys.
Do not delete/regenerate `PRIVATE/.env` while retaining initialized database
volumes: their passwords must remain consistent.
Run `python scripts/verify_worktree.py` for lint, backend tests (including
import rollback, audit and PostgreSQL RLS), and web lint/test/build.
Compose and helper tests validate configuration and mocked orchestration;
they do not establish that Docker or the browser walkthrough has run.

## Español

La instancia local usa el proyecto Compose exclusivo `nexo-private`, sus propios
volúmenes y los puertos locales 5433/8001/5174. Requiere Docker y Compose v2;
el contenedor web depende del Dockerfile de Task 1. No carga el `.env` raíz ni
crea datos de demo. Usa el proveedor de IA simulado, sin consumo pago.

Desde la raíz, ejecutá `python scripts/private_instance.py init`, luego
`python scripts/private_instance.py up` y finalmente
`python scripts/private_instance.py token`. El primer comando crea
`PRIVATE/.env` con contraseñas aleatorias sin sobrescribirlo si existe; el último
crea una sola vez el tenant `job_search` y su administrador, y guarda un token
de 12 horas en `PRIVATE/token.txt`. Solo imprime la ruta. Abrí el archivo de
forma privada y pegá el token en <http://localhost:5174>; repetí `token` cuando
venza. Los comandos del helper descartan variables heredadas de aplicación y
Compose para evitar mezclar configuraciones.

Guardá tu CSV en `PRIVATE/applications.csv` y usá los dos comandos de importación
de la sección inglesa: primero con `--dry-run` y después sin esa opción.
Al invocar Compose directamente, usá una terminal sin variables exportadas que
reemplacen la configuración privada. El CSV requiere encabezado, UTF-8 (con o
sin BOM), un máximo de 5 MiB y 5000 filas. `company`, `role` y `stage` son
obligatorios; la tabla anterior detalla columnas y valores permitidos.

Cada fila válida crea un contacto y una oportunidad vinculados a la empresa.
La empresa se reutiliza por nombre sin distinguir mayúsculas; empresa + puesto
repetidos se omiten. Las filas inválidas se informan individualmente y las demás
continúan. La salida solo muestra contadores y motivos, nunca celdas.
`--dry-run` revierte todas las escrituras de la importación, incluida la auditoría.
El archivo de ejemplo contiene únicamente tres filas ficticias.

Los archivos privados están excluidos de Git, pero los volúmenes y copias locales
contienen datos sensibles. Protegé su acceso. `down` detiene la instancia sin
borrar datos; `down -v` elimina los volúmenes. Conservá `PRIVATE/.env` mientras
exista la base inicializada. Esta configuración usa tokens de desarrollo y no
constituye un despliegue de producción. La verificación automatizada es
`python scripts/verify_worktree.py`; las pruebas simuladas de Compose no
equivalen a ejecutar Docker ni a verificar la interfaz en un navegador.
