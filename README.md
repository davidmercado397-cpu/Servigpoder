# Plataforma Servigpoder · Desarrollos internos

Plataforma única para los desarrollos a la medida ("desarrollos Z") que complementan SIESA. Un solo
repositorio, un solo despliegue, un portal de inicio y un núcleo común de acceso, usuarios, roles y
auditoría. Cada usuario ve en el portal solo las apps para las que tiene permisos.

**Apps actuales**

| App | Ruta | Descripción |
|---|---|---|
| Capacidad Operativa | `/capacidad` | Compara lo **vendido** (matriz comercial) contra lo **programado** (Excel de SIESA): huecos de cobertura, sobreprogramación, cubrimientos, bolsas y alertas |
| Validación de nómina | `/nomina` | Revisa la nómina de las modalidades fijas (quincenal y mensual) contra la programación, los maestros de SIESA y las cuotas; genera alertas para revisar y un informe |
| Reporte de programación | `/reporte` | Convierte el Excel de programación de SIESA en un PDF ordenado por ubicación y puesto (Carta horizontal), con índice, marcadores, domingos/festivos sombreados y leyenda |
| Liquidador de horas | `/liquidador` | Cuenta las horas de cada turno por quincena o por mes completo (diurnas, nocturnas, dominicales, festivas y extras), genera el archivo de liquidación y liquida la nómina (devengado, salud, pensión, préstamos, embargos y neto) con recargos configurables por vigencia. Reemplaza la app "Payroll Manager" de otra empresa del holding |

## Stack

| Capa | Tecnología |
|---|---|
| Frontend | Next.js 15 (App Router, TypeScript, Tailwind) |
| Backend | Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic |
| Análisis | Polars |
| Base de datos | PostgreSQL 16 |
| Despliegue | Docker Compose (Coolify) |

## Estructura

```
backend/
  app/core/            núcleo: configuración, seguridad, sesión, middlewares, auditoría, contrato App
  app/models/          modelos del núcleo (usuarios, roles, permisos, auditoría)
  app/api/routes/      rutas del núcleo: /api/auth, /api/usuarios, /api/roles, /api/plataforma
  app/apps/__init__.py registro de apps (APPS)
  app/apps/capacidad/  app Capacidad Operativa: manifest.py, models/, routes/, services/, schemas/
  app/apps/liquidador/ app Liquidador de horas: dominio/ (cálculo puro), models.py, routes/, services/, datos/
  app/apps/reporte/    app Reporte de programación: lector del Excel de SIESA y generador del PDF (sin base de datos)
  app/apps/nomina/     app Validación de nómina: lectores de los archivos de SIESA, motor de reglas (puro) y rutas
  alembic/versions/    migraciones (una sola historia para toda la plataforma)
  tests/
frontend/src/app/
  login/                     ingreso en dos pasos
  (plataforma)/page.tsx      portal de aplicaciones
  (plataforma)/admin/        usuarios, roles, auditoría
  (plataforma)/cuenta/       seguridad de mi cuenta
  (plataforma)/capacidad/    app Capacidad Operativa
  (plataforma)/liquidador/   app Liquidador de horas
  (plataforma)/reporte/      app Reporte de programación
  (plataforma)/nomina/       app Validación de nómina
components/shell-app.tsx     menú lateral, barra superior y asistente comunes a las apps
```

## Agregar un desarrollo nuevo

1. **Backend**: crear `backend/app/apps/<codigo>/` con `manifest.py`:
   `APP = App(codigo="<codigo>", nombre=..., descripcion=..., icono=..., color=..., permisos={"<codigo>.x.ver": (...)}, roles_base=..., router=..., seed=...)`.
   Los permisos **deben** empezar por `<codigo>.`; las rutas quedan bajo `/api/<codigo>`.
   Nombrar las tablas con el prefijo de la app para evitar choques. Los modelos heredan de **`BaseEmpresa`**
   (`app.core.db`): sus tablas existen en el esquema de cada empresa.
2. Registrar la app en `backend/app/apps/__init__.py` (`APPS`).
3. Las tablas nuevas las crea el arranque en el esquema de cada empresa (no necesitan migración). Para
   cambiar una tabla existente, la migración se aplica en cada esquema:
   `for esquema in esquemas(op.get_bind()): op.add_column("tabla", ..., schema=esquema)`.
4. **Frontend**: crear `frontend/src/app/(plataforma)/<codigo>/` con su `layout.tsx` y páginas; agregar su ícono
   en `ICONOS` del portal (`(plataforma)/page.tsx`).
5. Habilitarla en las empresas que la usan (Administración → Empresas), asignar sus permisos a roles y, en
   cada usuario, marcar a qué empresas entra con ella: aparece en el portal de quien tenga las tres cosas.

El navegador solo habla con el frontend; Next.js reenvía `/api/*` al backend, por lo que la cookie
de sesión funciona sin configurar CORS. El backend no se publica hacia afuera.

## Ejecutar con Docker (igual que en producción)

```bash
cp .env.example .env      # y cambiar las claves
docker compose up -d --build
```

Abrir http://localhost:3000 e ingresar con `ADMIN_USERNAME` / `ADMIN_PASSWORD` del `.env`; en el primer
ingreso se configura la verificación en dos pasos con la app Authenticator.
El administrador inicial solo se crea si la base de datos no tiene usuarios.

Al arrancar, el backend aplica las migraciones (`alembic upgrade head`) y sincroniza permisos y roles base.

## Desarrollo local

Backend (requiere PostgreSQL; se puede usar el de Docker exponiendo el puerto 5432):

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest
.venv/Scripts/uvicorn app.main:app --reload
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Documentación de la API: http://localhost:8000/api/docs

## Despliegue en Coolify

1. Nuevo recurso → **Docker Compose** → repositorio de GitHub, rama `main`.
2. Configurar las variables de `.env.example` (claves nuevas, `ENVIRONMENT=production`, `COOKIE_SECURE=true` con HTTPS).
3. Asignar el dominio al servicio **frontend** (puerto 3000). No exponer `backend` ni `db`.
4. El volumen `pgdata` guarda la base de datos; configurar respaldos en Coolify.

## Motor de cobertura (F2)

`backend/app/services/cobertura.py` cruza la matriz comercial del mes con la última carga de SIESA.
Cada puesto se evalúa en bloques de 30 minutos comparando personas vendidas contra personas
programadas trabajando: el faltante son **horas descubiertas** y el sobrante **horas en exceso**.
Los turnos que cruzan la medianoche se atribuyen al día en que empiezan. Las novedades (VAC, IEG,
IND, PSA…) no cuentan como cobertura. El **titular** de una persona es el puesto donde más turnos
tiene en el mes; los titulares de cada puesto se comparan con los hombres presupuestados.

El análisis se calcula al subir la programación (si existe la matriz del mes) o con "Recalcular",
y se marca como desactualizado si la matriz cambia o llega una carga más reciente.

## Cubrimientos y bolsas (F3)

`backend/app/services/cubrimientos.py`: un cubrimiento es un turno de una persona en un puesto donde
no es titular. Se justifica solo si un titular del puesto tiene una **novedad** que requiere
cubrimiento o está de **descanso** ese día, y el turno no se cruza con horas en exceso. Lo demás queda
**pendiente** para nómina. Las decisiones de nómina se guardan por (mes, cédula, puesto, día) y se
conservan al recalcular. El reporte de **personas en bolsa** lista quienes tienen turnos en 05/06 los
días en que no cubren ningún puesto.

## Histórico y alertas (F4)

Cada carga de SIESA queda guardada con su análisis. Se puede comparar una carga con la anterior del
mismo mes (turnos agregados, eliminados o cambiados y su impacto en la cobertura). Las alertas de
Inicio se evalúan con los umbrales de Administración → Parámetros de alertas.

## Asistente de IA (F6)

`backend/app/core/ia.py` es el motor, independiente del proveedor: habla el formato de chat compatible
con OpenAI, así que sirve con **OpenRouter** (por defecto), OpenAI, Azure o un servidor local cambiando
`IA_BASE_URL`, `IA_API_KEY` e `IA_MODELO`. Cada app aporta sus instrucciones y sus **herramientas de solo
lectura** (p. ej. `app/apps/capacidad/services/asistente.py`) que verifican los permisos del usuario que
pregunta. Con OpenRouter se envía `provider.data_collection=deny` (nunca proveedores que guarden o
entrenen con los datos) y, con `IA_ZDR=true`, solo proveedores de retención cero. Controles: permiso `<app>.asistente.usar`, rate limit, tope diario
por usuario, auditoría de cada pregunta (pregunta recortada, herramientas y tokens) y conversación
guardada solo en la pestaña del navegador. `ASISTENTE_DATOS_PERSONALES=false` reemplaza nombres y
cédulas por seudónimos.

## Liquidador de horas

Reconstrucción de la app "Payroll Manager" (FastAPI + HTMX) dentro de la plataforma, **solo para contar
horas** (no calcula salarios). El cálculo se copió sin cambios de lógica en `app/apps/liquidador/dominio/`
(clasificación de 8 tipos de día, matriz de 12 conceptos generada desde horas ordinarias, extras, hora de
inicio y hora nocturna) con sus pruebas originales. La hora fin de un turno es informativa.

- **Quincenas**: se crea la quincena, se descarga la plantilla, se sube el Excel (cédula en A, nombre en B y
  un código por día) y las horas se cuentan al instante. *Recalcular* vuelve a contar con los turnos y
  festivos vigentes; *Cerrar* bloquea cambios hasta *Reabrir*. Clic en una persona = su día a día.
- **Calendario + Liquidación**: el archivo que se sube a nómina. Mismas 19 columnas y orden que la app
  original, más **DIAS CON NOVEDAD** al final: los códigos sin horas distintos de Z, L, AUS e incapacidad
  (V, LR, LNR, SUS, AI, LM…), que antes se sumaban en DIAS TRABAJADOS.
- **Turnos**: los 129 turnos de producción se cargan como configuración inicial (`datos/turnos_iniciales.txt`).
  `tests/test_liq_igualdad_produccion.py` comprueba que su matriz es idéntica a la de producción.
- **Festivos**: calendario nacional con ajustes manuales (agregar, quitar, restablecer).

- **Auxilios no prestacionales:** módulo por persona (valor mensual, vigencia, quincena). Suman al devengado y al
  neto pero no a la base de salud y pensión ni a la de embargos por %, salvo lo que pase del 40 % de la
  remuneración (Ley 1393 de 2010), que sí entra en la base con una alerta. Cada día de ausencia descuenta 1/30.
- **Quincena en que aplica** cada préstamo, embargo o auxilio: ambas (la mitad en cada una), solo la 1.ª o solo la
  2.ª (el valor completo en esa). El periodo mensual aplica el valor completo.
- **Umbral semanal de horas (opcional, por periodo):** en el periodo se marca «Aplicar umbral semanal» con su
  valor (p. ej. 42 h). Queda guardado para la carga o el recálculo que siga y se puede desmarcar. Por persona y
  semana (lunes a domingo) solo se pagan las extras que pasen del umbral, sin superar las del cálculo diario; las
  demás pasan a ordinarias conservando el recargo nocturno, dominical o festivo. Semanas partidas: umbral
  proporcional a sus días en el periodo. Cada día con novedad justificada (marca en Turnos; la incapacidad
  siempre) baja el umbral 7 h (editable); Z y L no. El detalle por semana sale en la persona y en el Excel de
  nómina (hoja «Umbral semanal»); el archivo de liquidación no cambia de formato.

## Reporte de programación

Lee el mismo Excel "ReporteAsignacionResumido" de SIESA que Capacidad Operativa y devuelve un PDF en hoja
Carta horizontal. No usa la base de datos: el Excel se procesa en memoria y el PDF se entrega en la misma
respuesta. Las columnas salen del rango Desde–Hasta del archivo, así que sirve para 1-15, 16-fin de mes o el
mes completo (28 a 31 días).

- Orden: ubicación (código con orden natural: 2 < 12 < 122) → puesto → empleado por nombre. Así un puesto
  como `1221-1` queda dentro de su ubicación 122 y no al final del documento.
- Portada con resumen e índice clicable de ubicaciones, marcadores del PDF por ubicación y puesto, "Página X
  de Y". Un puesto no se parte entre páginas salvo que no quepa en una (repite el encabezado).
- Códigos tal como vienen de SIESA; horarios en dos líneas; domingos y festivos sombreados; novedades en
  morado; Z/L en gris; leyenda con los códigos del periodo y cuántas veces aparecen.
- Filtros opcionales por ciudad y por ubicación. Permiso `reporte.generar` (rol base "Consulta de programación").

## Validación de nómina

Cada **revisión** es de una nómina: quincenal de la **1.ª quincena** (días 1 a 15), quincenal de la
**2.ª quincena** (días 16 a 30) o mensual (días 1 a 30; el 31 no suma). Las tres pueden existir para el mismo mes.
Las cuotas marcadas "solo 1.ª quincena" (600, 630–632) se validan en la 1.ª y se omiten en la 2.ª; las de
"solo 2.ª quincena" (135 auxilio de movilidad administrativo) al revés. Ambas listas son parámetros editables. Se exigen todos los archivos del día: maestro de modalidades, ubicaciones y puestos con modalidad,
contratos, cuotas, programación y la nómina. Después se puede **recargar solo la nómina** cuantas veces haga
falta: cada carga recalcula y deja una revisión con alertas corregidas, que persisten y nuevas. Las revisiones
de alertas (revisada, justificada, error) se conservan.

- Días pagables = días con código que no tiene el check **Descuenta** (turnos, Z, L, IND…); el maestro de
  códigos se alimenta solo con los códigos nuevos de la programación.
- Modalidad por día según el puesto donde trabajó: modalidad del puesto > de la ubicación; sin ninguna, el
  puesto va al segmento "sin modalidad" para aprobarlo o marcarlo como error de SIESA.
- Grupos de empleados del contrato: se validan, administrativos (solo contrato y cuotas) o excluidos ("los 7":
  Operativos Full y Ecopetrol). Parámetros editables: tolerancia ($1.000), SMLMV, auxilio de transporte,
  horas por día, cuotas solo de 1.ª quincena y base del embargo.
- El motor (`services/motor.py`) es puro y está probado con un escenario sintético que cubre cada alerta.

## Respaldos

La base vive en el volumen `pgdata`. En Coolify, programe una tarea (Scheduled Task) sobre el servicio
`db`, por ejemplo diaria:

```bash
pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /var/lib/postgresql/data/respaldo_$(date +%F).dump
```

y copie los respaldos fuera del servidor. Restaurar:

```bash
docker compose exec -T db pg_restore -U capacidad -d capacidad --clean < respaldo.dump
```

## Validación QA

Lista completa de pruebas funcionales y de seguridad, con valores esperados: [`docs/QA.md`](docs/QA.md).

## Formato de respuesta de la API

Todas las respuestas JSON usan el mismo sobre (`backend/app/core/respuestas.py`):

```json
{ "success": true,  "data": { },  "error": null,
  "meta": { "api_version": "v1", "request_id": "…", "timestamp": "…", "extra": { "total": 10 } } }

{ "success": false, "data": null,
  "error": { "code": "SIN_PERMISO", "message": "No tiene permiso…", "details": [] },
  "meta": { "api_version": "v1", "request_id": "…", "timestamp": "…" } }
```

`request_id` también viaja en la cabecera `X-Request-ID` y en los logs, para rastrear un error reportado.

## Base de datos y migraciones

El esquema se versiona con **Alembic** (`backend/alembic/versions`). Al arrancar, el contenedor ejecuta
`alembic upgrade head`. Para un cambio de modelo:

```bash
cd backend
.venv/Scripts/alembic revision --autogenerate -m "descripcion del cambio"
.venv/Scripts/alembic upgrade head
.venv/Scripts/alembic check   # confirma que modelos y migraciones coinciden
```

## Seguridad (OWASP)

| Riesgo OWASP Top 10 | Medida |
|---|---|
| A01 Control de acceso | Denegar por defecto; cada endpoint exige un permiso; roles dinámicos; sesiones revocadas al cambiar contraseña, roles o estado |
| A02 Fallas criptográficas | bcrypt (12 rondas); JWT HS256 con `SECRET_KEY` ≥ 32 caracteres obligatoria en producción; cookie `HttpOnly`, `SameSite=Strict`, `Secure` con HTTPS; HSTS |
| A03 Inyección | ORM con consultas parametrizadas; validación estricta de entradas con Pydantic; Excel procesado con `defusedxml` |
| A04 Diseño inseguro | Rate limit en endpoints críticos; bloqueo temporal por intentos fallidos; límites de tamaño |
| A05 Configuración | Cabeceras de seguridad (CSP, X-Frame-Options, nosniff, Referrer/Permissions-Policy); `/api/docs` deshabilitado en producción; errores sin trazas internas; `TrustedHost` |
| A07 Autenticación | Política de contraseñas (10+ caracteres, letras y números); mensaje genérico de login; tiempo constante exista o no el usuario |
| A08 Integridad | Validación de archivos subidos: extensión, firma ZIP, estructura de libro Excel y tamaño descomprimido |
| A09 Registro y monitoreo | Bitácora `auditoria` (login, cambios de usuarios, roles, matriz y cargas) con IP y `request_id`; log de acceso por petición |
| CSRF | Cabecera obligatoria `X-Requested-With` en peticiones que modifican datos + cookie `SameSite=Strict` |

**Middlewares** (`backend/app/core/middleware.py`): RequestId → SecurityHeaders → TrustedHost →
RateLimitGlobal → CsrfHeader → BodySizeLimit.

**Rate limit** (por IP): global 300/min; login 10/min y 50/hora; importaciones 10/min; escritura de
usuarios y roles 30/min; matriz 60/min; proyección 5/min. Bloqueo de un usuario tras 5 intentos
fallidos durante 15 minutos. El almacenamiento es en memoria (un contenedor); si se escala a varias
réplicas debe pasarse a Redis.

**IP del cliente**: el backend solo confía en `X-Forwarded-For` de proxies de la red interna
(`FORWARDED_ALLOW_IPS`), así un cliente no puede falsificar su IP.

## Autenticación

Usuario y contraseña **más verificación en dos pasos obligatoria** (TOTP con Microsoft/Google Authenticator):

1. Usuario y contraseña → cookie temporal de pre-autenticación (5 min, solo para `/api/auth`). Nunca da acceso a la API.
2. Código de 6 dígitos de la app (o un **código de recuperación** de un solo uso) → sesión.
   En el primer ingreso el usuario escanea un QR y recibe 10 códigos de recuperación.
3. Si la contraseña la asignó un administrador (temporal), la sesión solo permite cambiarla.

Controles: bloqueo tras 5 contraseñas o códigos incorrectos (15 min), códigos TOTP no reutilizables,
secreto TOTP cifrado en la base (Fernet), códigos de recuperación guardados como hash, sesión que vence
tras **30 min de inactividad** y a las **12 h** en cualquier caso, cierre de las demás sesiones al cambiar
la contraseña, y auditoría de cada ingreso (con el método de MFA usado). Si alguien pierde el celular y
sus códigos, un administrador puede **restablecer su MFA** desde Administración → Usuarios.


La verificación en dos pasos se exige solo a quienes tienen el rol **Administrador** (`MFA_SOLO_ADMINISTRADORES=true`, por defecto). Los demás entran con usuario y contraseña. Si a alguien se le asigna el rol Administrador, su sesión se cierra y en el siguiente ingreso debe configurar la app Authenticator. Con `MFA_SOLO_ADMINISTRADORES=false` vuelve a exigirse a todos.

## Instructivos SIESA

Chat aparte (`/siesa`) que responde **solo** con los instructivos de SIESA cargados en su base de conocimiento.

- **Base de conocimiento**: se cargan muchos PDF a la vez (hasta `SIESA_MAX_PDF_MB` cada uno). De cada PDF se
  guarda solo el texto por página, dividido en fragmentos; el archivo no se almacena. Un PDF repetido no se
  duplica; los escaneados como imagen no tienen texto y se rechazan (o se avisan las páginas sin texto).
- **Troceo**: cada fragmento (~1.000 caracteres) pertenece a una sola sección y a una sola página. La sección sale
  del índice (marcadores) del PDF o, si no tiene, de los títulos detectados en el texto (numerados "2.1 …" o en
  mayúsculas). Se quitan los encabezados y pies de página que se repiten en las hojas y los números de página.
- **Metadatos**: documento, sección, página, módulo de SIESA (se elige al cargar y se puede editar) y fecha del
  instructivo (la del PDF, editable). El chat puede buscar solo en un módulo: el filtro se aplica antes de buscar.
- **Objetivo**: cada instructivo tiene un objetivo (para qué sirve, qué cubre), editable en la Base de conocimiento.
  La IA recibe una vez por instructivo consultado su título, módulo, fecha y objetivo; en la búsqueda, que el objetivo
  coincida con la pregunta sube el puntaje de sus fragmentos (que igual deben coincidir por sí mismos).
- **Contexto en el encabezado**: cada fragmento lleva su ruta, p. ej. `Nómina · Manual de vacaciones > Solicitud >
  Plazos`; la ruta se indexa junto con el texto y se entrega al modelo.
- **Búsqueda**: texto completo en español de PostgreSQL (índice GIN sobre encabezado + texto), por raíces de
  palabras. Se quitan de la pregunta las palabras genéricas de los instructivos ("crear", "configurar", "pantalla",
  "sistema"…) y se exigen todos los términos importantes (con tres o más, se tolera que falte uno). Se recuperan
  hasta 5 fragmentos y se descartan los que puntúan menos del 25 % del mejor. Sin coincidencias no se consulta a la IA.
- **Troceo**: se descartan el índice del manual (renglones con puntos suspensivos), guiones sueltos y encabezados o
  pies de página (la misma línea en la misma posición en el 15 % de las hojas o más). Si el documento numera sus
  títulos, solo esos abren secciones. Si el PDF trae una sección "Objetivo", su texto llena el objetivo inicial.
- **Tokens**: instrucciones cortas, cada instructivo descrito una sola vez (D1, D2…), fragmentos con solo su
  referencia, página y sección, historial reducido a la pregunta y respuesta anteriores (recortada) y respuesta de
  máximo 600 tokens. Para respuestas rápidas conviene un modelo ligero en `SIESA_MODELO` (p. ej. Claude Haiku).
- **Respuesta**: el modelo recibe solo los fragmentos encontrados, con temperatura 0 y reglas estrictas: no usar
  conocimiento general, no suponer, citar cada dato. Si no hay fragmentos relevantes no se consulta al modelo; si
  la respuesta no cita ningún fragmento se descarta. En ambos casos responde que no está en los instructivos.
- Cada respuesta muestra sus fuentes (instructivo y página, con el texto). La base es por empresa (habilitada
  en Servigpoder). Permisos: `siesa.consultar` (chat) y `siesa.gestionar` (cargar y quitar PDF).

## Marca

**Administración → Marca** (permiso `marca.gestionar`): nombre y subtítulo de la plataforma, color principal y de
acento, degradado de la barra y del menú, logo, favicon y fondo de la pantalla de ingreso (degradado, color sólido o
imagen con oscurecimiento ajustable). Tiene vista previa en vivo; los cambios se aplican al guardar.

- Las imágenes se validan por su contenido (PNG, JPG, WEBP, GIF o ICO; SVG no), se vuelven a codificar sin
  metadatos y se ajustan: logo hasta 800×400, favicon 64×64, fondo hasta 2560 px. Se guardan en la base (tabla
  `marca_imagen`), no como archivos.
- La marca se lee sin iniciar sesión (`GET /api/marca`), porque la usa la pantalla de ingreso. Los tonos del color
  principal se calculan en el navegador y reemplazan las variables `--color-marca-*` del tema.
- "Valores de fábrica" vuelve a la marca original.
- **Por empresa:** arriba se elige qué marca se edita: la *General* o la de cada empresa. Una empresa sin marca
  propia usa la general; la primera vez que se guarda o se sube una imagen en una empresa, nace su marca propia
  (copia de la general). Lo que esa empresa no cargue (logo, favicon o fondo) se toma de la general.
  `GET /api/marca` devuelve la marca de la empresa pedida (`?empresa=`) o la de la cookie `empresa` (la última con
  la que se trabajó en ese navegador, también en la pantalla de ingreso); sin empresa, la general.
  "Usar la marca general" quita la marca propia de la empresa.

## Planos SIESA

Deja listos para cargar a SIESA los planos de **empleados** (63 columnas, A–BK) y **contratos** (94 columnas, A–CP)
de Servigpoder, con las reglas de los prompts maestros que antes se aplicaban en el chat. Regla de oro: un dato se
convierte con una regla o se reporta; nunca se inventa.

- El plano trae **una sola hoja con información**; las hojas de errores de una corrida anterior se reemplazan.
  El archivo no se guarda: se procesa en memoria y se devuelve `<nombre>_CARGUE.xlsx` con la hoja **Errores**
  (fila de origen, cédula, columna, tipo y problema). Tipos: Error, Revisar (convertido por parecido), Advertencia
  (el dato es válido pero no cuadra) e Informativo.
- **Empleados:** país/departamento/ciudad → códigos DANE (catálogo en `app/apps/planos/datos`). Solo la
  coincidencia exacta o un alias se acepta en silencio; un nombre parecido se escribe y se marca "aproximada".
  Fechas YYYYMMDD (anteriores a 1920 son inválidas), documento expedido antes de los 17 años y 6 meses, menor de
  16 al ingresar, cédulas repetidas. Modos: todo el plano o solo códigos y fechas.
- **Contratos:** bancos, AFP, EPS, cesantías, cajas y cargos → código (catálogos editables). Fijos, defectos,
  copias de la fecha de ingreso, vigilantes (032, 033 y 052: salario mínimo, 999, 406999, 004), auxilio de
  transporte (3 hasta 2 SMLV, 0 si gana más), "contrato hasta" vacía = ingreso + 3 meses − 1 día, ingreso fuera
  del año en curso = error, salario menor al mínimo (salvo aprendices), cuentas repetidas.
- **Cruce:** si en la misma sesión se procesa primero el plano de empleados, el de contratos verifica que cada
  cédula exista y que la fecha de ingreso coincida (el cruce vive solo en el navegador).
- **Configuración:** alias (texto → código, se crean desde la tabla de errores con un clic), correcciones manuales
  por cédula y columna, catálogos de entidades y salario mínimo por año.

## Costeo y MFP's

Desarrollo de Servigpoder para el costeo de servicios y el control de las **MFP** (matriz de fortalecimiento de
puesto: lo que se pacta con el cliente a nivel de contrato y el software contable no controla).

- **MFP:** cada MFP tiene sus ítems pactados en pesos (bono, equipos, capacitación, nota crédito), pesos por mes
  (plan celular, mantenimientos: se causan mes a mes) u horas (bolsa de horas de obsequio **por cada año de
  contrato**; lo no usado en el año se pierde). Cada pago, aplicación o solicitud de horas es un movimiento con
  fecha, soporte y quién lo registró. Un movimiento que supera lo pactado (o la bolsa del año) se rechaza; solo
  quien tiene el permiso `costeo.autorizar` lo registra, escribiendo la autorización.
- **Soporte contable:** cada pago o aplicación de un ítem en pesos lleva el tipo de documento contable (catálogo
  editable) y su número, y puede llevar hasta 5 archivos de soporte (PDF, PNG o JPG; 10 MB). Es la única parte de
  la plataforma que guarda archivos: quedan en la base (tabla `cst_soporte`), se validan por su contenido y cada
  consulta queda en la auditoría. En el resto de desarrollos los archivos se procesan y se descartan.
- **Reembolso por terminación anticipada:** ejecutado × meses que faltaban ÷ duración, solo en los ítems
  reembolsables (configurable por tipo de ítem); lo pactado sin ejecutar se cancela; nunca es negativo. Se
  calcula a hoy, a una fecha simulada o a la fecha de terminación.
- **Vistas:** resumen general y por ítem, MFP con totales y filtros, clientes con totales, bolsas de horas
  (para programación y comercial) y Excel. Alertas: ejecutado mayor que lo pactado, % de MFP mayor que el
  comercial, contratos por vencer con saldo, bolsa agotada, datos incompletos.
- **Carga inicial:** importa el Excel "MFP GENERAL" (hoja de Servigpoder; la de otras empresas queda fuera) sin
  duplicar lo ya importado.
- **Costeo:** por cliente, con versiones y estados (borrador, enviado, aprobado, rechazado). Todos los valores
  son editables en Configuración (parámetros laborales, impuestos, publicidad, representación, cupo de
  inversión, tabla de comisiones con la carga prestacional, servicios, catálogos de dotación y otros costos,
  tipos de ítem). Las horas extras son el valor negociado con el cliente. Un costeo aprobado congela los
  parámetros con que se aprobó y crea la MFP del contrato (nota crédito, cupo de inversión, otros costos, bolsa
  de horas y bolsas internas de publicidad y representación). El motor (`services/calculo.py`) está probado
  contra los valores del Excel de Palmaseca.

## Validación Simetric

Quién está en un puesto con arma letal y si tiene vigente el examen Simetric (un año). Empresa Servigpoder, código `armados`,
tablas `arm_`.

- **En vivo:** la base comercial (ubicaciones y puestos) y la programación se leen de Capacidad operativa, sin copia. El arma
  apunta a la ubicación y al puesto, no al texto del PODER: si allá lo corrigen, el arma lo sigue.
- **A quién revisa un arma** (configurable, `arm_config.alcance`): a toda su ubicación (la regla de familia: 57-4 cubre a 57, 57A…) o
  solo a su puesto exacto. En el modo por puesto, un arma de la que solo se sabe la ubicación cuenta para toda la ubicación hasta que se
  diga su puesto (Armas → Falta el puesto). En Capacidad operativa → Maestros, «Lleva arma» lo cambia por puesto: Automático, Sí o No.
- **Asignado** es cualquiera con turno ahí, incluidos los relevos, desde hace 15 días (configurable) en adelante. Cada fecha se toma
  de la última carga que la trae.
- **Archivos** (se leen y se descartan): control de armamento, contratos activos y exámenes Simetric (`.xls` o `.xlsx`). El de
  armamento pesa más de 100 MB por las fotos: el navegador las quita antes de subirlo (`frontend/src/lib/aligerar-xlsx.ts`).
- **PODER:** `257 10`, `257.10` y `257-10` son el mismo código. Manda el código; solo si falta o no existe, el arma queda «Por resolver» con una
  sugerencia por el nombre del cliente (el de la base comercial o el que usa SIESA); lo confirmado se recuerda por el número de serie mientras el archivo no
  cambie el PODER, el cliente o el lugar.
- **Vale el último examen:** un «no apto» posterior anula el certificado anterior. Una cita no vuelve vigente a nadie.
- **Correo semanal:** `app/core/tareas.py` revisa cada 5 minutos la `tarea` de cada desarrollo; el envío se aparta en la base antes de
  mandarlo, así sale una sola vez aunque haya dos servidores durante un Deploy.

## Empresas

Los desarrollos son por empresa (Servigpoder, SERA…) y **no comparten datos**: cada empresa tiene su propio
esquema de PostgreSQL (`emp_servigpoder`, `emp_sera`) con todas las tablas de los desarrollos. Los usuarios,
roles, empresas y la auditoría están en `public` y son compartidos.

- **Administración → Empresas**: crear una empresa crea su esquema con las tablas vacías y la configuración
  inicial de cada desarrollo (turnos, tarifas, catálogos); se eligen los desarrollos habilitados.
- **Administración → Usuarios**: en cada usuario se marca a qué desarrollos entra en cada empresa. Los roles
  son los mismos en todas las empresas. Entra a un desarrollo de una empresa si: la empresa está activa y lo
  tiene habilitado, está marcado en su usuario y su rol le da algún permiso en él.
- La empresa con la que se trabaja se elige arriba a la derecha (portal y cada desarrollo); viaja en una
  cookie y se valida en cada petición. Sin empresa válida, el backend no consulta ninguna tabla de datos.
- Datos al migrar (0014): el liquidador de horas quedó en SERA; capacidad y validación de nómina en Servigpoder.
- La auditoría registra en qué empresa se hizo cada acción. Los respaldos (`pg_dump`) incluyen todos los
  esquemas; para una sola empresa: `pg_dump -n emp_sera …`.

## Permisos

Los permisos del núcleo están en `backend/app/core/permisos.py` y los de cada app en su `manifest.py`
(con prefijo, p. ej. `capacidad.analisis.ver`). Los **roles** y los **usuarios** se administran desde
Administración. Roles base: Administrador (todo), Programador y Nómina (Capacidad Operativa) y
Liquidador (Liquidador de horas: carga, revisa, cierra y configura).

## Fases

- [x] F0 Base: acceso, usuarios, roles dinámicos, Docker
- [x] F1 Maestros, matriz comercial (con proyección mensual) y carga de programación SIESA
- [x] F2 Motor de cobertura, tablero y vista de puesto
- [x] F3 Cubrimientos, bandeja de nómina y bolsas
- [x] F4 Histórico, comparación de cargas, alertas y parámetros
- [ ] F5 Puesta en producción en Coolify (ver guía QA en `docs/QA.md`)
- [x] F6 Asistente de IA que explica de dónde salen los datos (OpenRouter u otro proveedor compatible)
- [x] Plataforma multi-app (portal) y autenticación con MFA obligatoria
- [x] Liquidador de horas (reconstrucción de Payroll Manager) y asistente sobre OpenRouter
- [x] Reporte de programación en PDF por ubicación y puesto
- [x] Validación de nómina (modalidades fijas, cuotas y cruces con la programación)
