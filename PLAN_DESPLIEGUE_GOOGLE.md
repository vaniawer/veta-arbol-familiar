# Plan de Despliegue en el Ecosistema Google

## 1. Objetivo

Definir **dónde y cómo servir el Árbol Familiar dentro del ecosistema Google** minimizando costos (idealmente **$0/mes** dentro de capas gratuitas), aprovechando al máximo el código actual ([`server.py`](server.py) + [`public/`](public/)) y cerrando las brechas de seguridad indispensables antes de exponer la app en internet.

---

## 2. Comparativa de Alternativas en el Ecosistema Google

| Opción en Google | Costo real estimado (familia 10–50 personas) | ¿Pide tarjeta? | Qué tanto hay que cambiar el código | Persistencia de datos / archivos | Veredicto |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Google Cloud Run** *(contenedor Docker con `server.py`)* + **Google Drive / Cloud Storage** | **$0/mes** *(Always Free: 2M requests/mes, escala a 0 cuando nadie entra)* | **Sí** *(obligatoria para habilitar GCP, pero no cobra dentro del cupo; poner alerta de $1)* | **Bajo** (`Dockerfile` de ~15 líneas + OAuth real + guardar estado en volumen Cloud Storage o Firestore) | Disco del contenedor es efímero → **Cloud Storage (GCS) / Firestore** para JSON + **Google Drive del Propietario** (15 GB gratis o 5 TB con AI Pro) para fotos/cartas/audios | **⭐ Recomendada #1 (Mejor equilibrio costo/mantenimiento)** |
| **2. Google Compute Engine (`e2-micro` Always Free)** *(VM Linux 24/7)* | **$0/mes** *(siempre que sea `us-west1/central1/east1`, disco **Standard** ≤30 GB y ≤1 GB egress/mes)* | **Sí** | **Mínimo** (corre [`server.py`](server.py) + Caddy HTTPS casi sin cambios, salvo OAuth real) | Disco persistente real de 30 GB (pero hay que cuidar backups y el **límite de 1 GB/mes de salida** si servís fotos/videos desde la VM) | **Opción #2** si preferís una Linux clásica (moviendo videos/fotos a Drive/YouTube) |
| **3. Firebase Hosting + Firestore (Plan Spark)** *(sin servidor Python)* | **$0/mes** *(10 GB/mes transferencia + 1 GiB Firestore / 50k lecturas/día)* | **No** *(100% sin tarjeta en plan Spark)* | **Alto** (obliga a reescribir todo [`server.py`](server.py) en Firestore Rules + JS; se pierden `pdftotext`, `antiword`, `espeak-ng` y proxy oculto de Gemini) | Firestore (JSON) + Google Drive desde el navegador | Descartada por esfuerzo de reescritura (salvo que **no** quieras vincular tarjeta bajo ningún concepto) |

> [!TIP]
> **Alternativa intermedia sin tarjeta:** Si ya tenés una PC local con **Ollama (`gemma3:4b`)** y **Tailscale**, podés publicar desde tu equipo con **Tailscale Funnel** o **Cloudflare Tunnel** ($0, sin tarjeta, sin límite de 1 GB de salida y con OCR local en GPU), y migrar luego a **Cloud Run** cuando quieras disponibilidad 24/7 sin depender de tu PC encendida.

---

## 3. Arquitectura Recomendada en Google: Cloud Run + Drive + Google Sign-In

```mermaid
flowchart LR
    USR["Familiares (Celular / PC)\nhttps://familia-apellido.web.app\no dominio propio"] --> FH["Firebase Hosting (*.web.app)\nHTTPS gratis + Multi-sitio"]
    FH --> CR["Google Cloud Run (Always Free)\nContenedor Docker: server.py\n+ Pillow + pdftotext + antiword + espeak-ng"]

    CR --> AUTH["Google Sign-In (OAuth 2.0)\nVerifica ID Token real + cookie __session HMAC"]
    CR --> DATA["Persistencia de Árboles (*.json)\nVolumen Cloud Storage (GCS) o Firestore Free"]
    CR --> DRIVE["Google Drive del Propietario (5 TB con AI Pro)\nFotos, Cartas, Audios, Videos y Papelera real (trashed=true)"]
    CR --> YT["YouTube (Videos Ocultos, opcional)\nSin gastar ancho de banda de GCP"]
    CR --> GEM["Google AI Studio · Gemini Flash (Paid Tier con créditos AI Pro)\nClave del Propietario en Secret Manager · Sin entrenamiento con tus fotos\n+ BYOK efímero para Co-editores"]
```

### Por qué Cloud Run gana
1. **Cero administración de servidores Linux:** Google gestiona HTTPS automático, parches del SO, reinicios y escalado a cero (cuando nadie mira el árbol a las 3 AM, no consume recursos).
2. **Conserva el stack entero:** En el `Dockerfile` entran Python 3, Pillow, `poppler-utils` (`pdftotext`/`pdftoppm`), `antiword` y `espeak-ng` sin reescribir [`server.py`](server.py).
3. **Resuelve el tráfico de fotos/videos gratis:** Al guardar fotos, cartas y audios en el **Google Drive del Propietario** (y opcionalmente videos pesados en YouTube Oculto), no consumís el límite de tráfico saliente de Google Cloud.
4. **URL con el apellido:** Permite usar subdominios gratis `*.web.app` (vía Firebase Hosting) o un dominio propio con certificado TLS gratis automático.

---

## 4. Ventajas Extra de una Cuenta Google AI Pro (5 TB)

Además del espacio de **5 TB**, la suscripción **Google AI Pro** incluye beneficios de desarrollador (vía **Google Developer Program**) y del ecosistema que encajan directamente con el Árbol Familiar:

| Beneficio de Google AI Pro | Cómo se aprovecha en el Árbol Familiar | Detalle clave / Requisito |
| :--- | :--- | :--- |
| **1. $10 USD/mes en créditos Google Cloud / GenAI** *(acumulables hasta 12 meses)* | **OCR manuscrito en Paid Tier + colchón para Cloud Run:** Cubre miles de cartas manuscritas/mes con **Gemini 2.5 Flash** sin los límites bajos del Free Tier y cubre picos de consumo en **Cloud Run** (ej. una reunión familiar con 50 personas entrando a la vez). | **Privacidad extra:** Al usar la API de Gemini en Paid Tier (pagada con estos créditos), Google **no usa las fotos de tus cartas familiares para entrenar modelos**. Requiere reclamarlos como titular en `aistudio.google.com` o `me.developers.google.com/benefits` y vincular facturación GCP. |
| **2. Hasta 30 workspaces en Firebase Studio + mayores cuotas de herramientas dev** | Podés mantener, probar y desplegar [`server.py`](server.py) hacia Cloud Run desde cualquier navegador (sin depender de tu PC local), con mayores cuotas en Gemini CLI / Code Assist / Antigravity. | Solo aplica a la cuenta titular del plan. |
| **3. Drive (5 TB) + NotebookLM (límites Pro) + Google Photos IA** | • **Archivo sin compresión:** Guardás fotos en calidad original, cartas, audios y videos caseros en tu Drive (usando su Papelera nativa).<br>• **Bonus NotebookLM:** Al vivir las cartas transcriptas y biografías en tu Drive, podés conectar esa carpeta a **NotebookLM** para consultar la historia familiar con IA o generar resúmenes en audio tipo podcast.<br>• **Google Photos:** Herramientas IA ampliadas para mejorar/restaurar fotos antiguas antes de subirlas. | Podés compartir los 5 TB con hasta **5 familiares** (sus archivos siguen siendo privados), aunque los $10/mes en créditos Cloud son exclusivos del titular. |

> [!WARNING]
> **Qué NO cubre Google AI Pro (para evitar sorpresas):**
> 1. **No activa el Paid Tier de la API automáticamente:** Una API key creada en AI Studio sigue en *Free Tier* hasta que vinculás GCP Billing y reclamás tus $10/mes del Developer Program.
> 2. **No reemplaza el dominio propio ni el hosting:** Cloud Run necesita desplegarse igual (gratis dentro de Always Free + tus $10/mes), y un dominio personalizado (`familia-apellido.com`) se compra aparte (~$10–12 USD/año).
> 3. **Almacenamiento GCP estándar excluido:** Los buckets genéricos de Cloud Storage suelen quedar fuera de los créditos promocionales GenAI/developer, por eso conviene guardar los JSON chiquitos (kilobytes, gratis en Always Free) y dejar **fotos/cartas/audios en tu Google Drive de 5 TB**.
> 4. **No resuelve la seguridad de acceso:** Sigue siendo obligatoria la **Fase 1 (Google Sign-In real + sesiones firmadas)** antes de abrir la app a internet.

---

## 5. Alternativas 100 % Gratuitas Sin Comprar Dominio Propio

No necesitás comprar ningún dominio para tener un enlace **limpio, con HTTPS automático y con el apellido de la familia** en la URL. Estas son las 3 rutas reales a **$0/mes**:

| Alternativa gratuita | Ejemplo de enlace resultante | Costo | Requiere GCP Billing | Pros / Contras clave |
| :--- | :--- | :--- | :--- | :--- |
| **⭐ 1. Firebase Hosting (`.web.app`) como fachada de Cloud Run** *(Recomendada #1)* | `https://familia-alvarez-conti.web.app` *(y opcional `https://familia-rossi.web.app` para otro árbol)* | **$0/mes** *(10 GB/mes transferencia gratis)* | Sí *(el mismo de Cloud Run + créditos AI Pro)* | **La más prolija:** sin números raros, HTTPS oficial de Google, **nunca vence** y te deja crear **varios sitios `.web.app` gratis** apuntando al mismo contenedor Cloud Run. |
| **2. URL nativa de Cloud Run (`.run.app`)** | `https://familia-alvarez-conti-123456.us-central1.run.app/familia-alvarez-conti` | **$0/mes** | Sí | **Cero configuración extra** (no hace falta crear proyecto Firebase). La URL es más larga, pero si tus familiares la instalan como PWA o entran por link de WhatsApp funciona perfecto. |
| **3. Tailscale Funnel (`.ts.net`) desde tu PC actual** | `https://familia-alvarez-conti.<tu-red>.ts.net` | **$0/mes** | **No** *(100 % sin tarjeta)* | Aprovecha tu PC actual con **Ollama** y sin tocar GCP. Contra: solo funciona mientras tu PC esté encendida. |

### Cómo funciona la Opción #1 (`*.web.app` → Cloud Run)
Solo agregás un archivo **`firebase.json`** mínimo (~12 líneas) que reenvía todas las rutas al servicio de Cloud Run:

```json
{
  "hosting": {
    "public": "empty_public",
    "rewrites": [
      {
        "source": "**",
        "run": {
          "serviceId": "arbol-familiar",
          "region": "us-central1"
        }
      }
    ]
  }
}
```

> [!TIP]
> **Ventaja multi-árbol gratis:** Si mañana vinculás otra familia, desde la consola de Firebase Hosting tocás *"Add another site"* y registrás gratis `familia-segundofamiliar.web.app` apuntando al **mismo** servicio Cloud Run. [`server.py`](server.py) detecta el subdominio o la ruta `/familia-<slug>` y abre directo el árbol correcto.

> [!NOTE]
> **Qué evitar si no comprás dominio:**
> * **DuckDNS (`*.duckdns.org`) NO sirve directo con Cloud Run** porque DuckDNS no permite los registros `CNAME`/`TXT` que exige Google Cloud para validar dominios (solo serviría con Caddy en una VM `e2-micro`).
> * Evitá registradores "gratis" externos tipo Freenom (`.tk/.ml/.ga`) o subdominios que piden renovarse cada 30 días: suelen caerse o ser marcados como sospechosos por WhatsApp/Gmail. **`.web.app`** pertenece a Google y tiene reputación máxima.

---

## 6. Checklist Indispensable Antes de Subirlo a Internet (Seguridad)

> [!CAUTION]
> **No publiques el prototipo tal como está en internet abierto sin el paso 1:**
> Hoy el login es un selector de cuentas de prueba y [`server.py`](server.py) confía en el `userEmail` que envía el navegador. En internet público cualquiera podría enviar `userEmail=martin.alvarez@gmail.com` en un `POST` y actuar como Propietario.

### Fases de preparación (pendientes para cuando se decida desplegar)

#### Fase 1 — Autenticación Real (Obligatoria para la nube)
* Reemplazar el `<select>` de cuentas de prueba por el botón oficial **Google Identity Services (Sign in with Google)** (gratis en Google Cloud Console → OAuth Client ID).
* En [`server.py`](server.py): verificar el **JWT / ID Token** de Google en el servidor y emitir una **cookie llamada `__session` (`HttpOnly; Secure; SameSite=Lax`)** firmada con `HMAC-SHA256` (tanto para usuarios Google como para usuarios que entren con Código/PIN).
  * *Detalle técnico clave:* Nombrarla exactamente **`__session`** garantiza que **Firebase Hosting** la reenvíe intacta al backend Cloud Run (Firebase descarta cualquier otro nombre de cookie en los `rewrites`).

#### Fase 2 — Contenedor + Persistencia en Google Cloud
* **[NEW] `Dockerfile`** (~15 líneas sobre `python:3.12-slim` instalando `poppler-utils`, `antiword`, `espeak-ng` y `Pillow`).
* Montar un **bucket de Google Cloud Storage (GCS FUSE)** en `/app/data` (solo los archivos `.json`, pocos kilobytes) y conectar `uploads/` a la **Google Drive API** del Propietario (**5 TB con Google AI Pro**, donde `_papelera/` pasa a ser la Papelera nativa de Drive).
* Guardar `GEMINI_API_KEY` y `SESSION_SECRET` como variables secretas en **Cloud Run** (nunca en el repositorio).
* Configurar **`--max-instances=2`**, **`--min-instances=0`** y una **Alerta de Presupuesto en $1 USD** en Google Cloud Billing.

#### Fase 3 — URL Limpia Gratis con el Apellido de la Familia
* **[NEW] `firebase.json`** para servir el sitio en `https://familia-<apellido>.web.app` (100 % gratis, HTTPS automático) apuntando a Cloud Run.
* Cambiar las referencias `./styles.css`, `./app.js`, `./manifest.json` a rutas absolutas `/styles.css`, `/app.js`, `/manifest.json` en [`public/index.html`](public/index.html).
* En [`server.py`](server.py): servir `index.html` para rutas `/familia-<slug>` (ej. `https://familia-alvarez-conti.web.app/familia-rossi`) y/o detectar el árbol por host (`X-Forwarded-Host`).
