# 🌳 Árbol Genealógico Interactivo ("Lienzo Familiar")

Aplicación web local y PWA instalable para explorar, preservar y editar de forma colaborativa la historia familiar (con soporte **multi-árbol** para vincular distintas familias entre sí), cartas manuscritas con OCR inteligente, álbum multimedia, narración por voz y control de permisos por rol.

---

## ✨ Características Principales

### 🗺️ Visualización y Navegación
- **Múltiples vistas:** Lienzo genealógico amplio (`6000 × 3200`, arrastre libre incluso hacia la izquierda en `x` negativo, zoom mínimo `20%`) con curvas Bézier, bandas de generación y minimapa dinámicos, y **auto-ordenado por rama y edad** (rama paterna a la izquierda, pareja puente al centro, rama materna a la derecha, siempre de **mayor a menor** de izquierda a derecha con desempate por mes y día; en familias descentradas a la izquierda se alinea el hijo **menor** bajo el progenitor más cercano al centro y los mayores hacia la izquierda, mientras que en familias a la derecha se alinea el hijo **mayor** y los menores hacia la derecha; las parejas se separan dinámicamente según la cantidad de hijos en común); además de vista **Foco en Familiar**, vista **Lista** y ficha de biografía ordenadas con el mismo criterio de rama y edad.
- **N-nupcias y vínculos complejos:** Soporte para múltiples parejas/matrimonios con símbolos distintivos (`♡ / ♥ / †`) y relaciones familiares extendidas.
- **Edad dinámica automática:** Calcula y muestra la edad actual o la edad de fallecimiento (`84 años` / `† 81 años`) en tarjetas, foco, lista y ficha de perfil.
- **Interfaz responsiva y PWA offline:** Menú lateral colapsable (con nombre de la familia, contador de integrantes y rol), panel deslizable de vistas exclusivo en móvil, favicon SVG y título dinámico en la pestaña del navegador (`🌳 Familia ...`) y URL sincronizada (`?tree=<id>`).
- **Visor de fotos con zoom y paneo real:** Zoom fluido sin recorte en bordes superiores/izquierdos y arrastre (drag-to-pan) en escritorio y táctil.

### 🌲 Múltiples Árboles Familiares Vinculados
- **Creación y cambio de árboles independientes:** Cada familia vive en su propio archivo JSON (`data/tree_<id>.json`, conservando `data/familia_estado.json` como árbol principal) gestionado mediante `data/trees_index.json`.
- **Vínculos entre familias:** Permite enlazar integrantes con otro árbol mediante chips de acceso directo (`🌳 Ir a: <Familia> →`) con **lectura cruzada automática en modo solo lectura** para los familiares de un árbol vinculado.

### 📁 Archivos Multimedia, Google Drive y YouTube
- **Álbum familiar completo:** Carga de fotos (con recortador circular de retrato), documentos/cartas (`.txt`, `.pdf`, `.doc`, `.docx`, imágenes), videos (preparado para enlaces ocultos de **YouTube** y archivos locales) y grabaciones/lectura de audio (TTS con `espeak-ng` y grabación directa).
- **Arquitectura preparada para Google Drive / YouTube:** Estructura de carpetas separadas por tipo (`drive_fotos`, `drive_cartas`, `drive_audios`, `drive_videos`) y **borrado seguro a papelera** (`public/uploads/_papelera/`), mapeable directo a la Papelera nativa de Google Drive (`trashed=true`) al desplegar en la nube.
- **Gestión de borrado por rol:** El Propietario elimina medios directamente hacia la papelera; los Co-editores generan una solicitud de borrado pendiente de aprobación.

### ✍️ OCR Inteligente para Cartas Impresas y Manuscritas (Local + Nube)
- **Procesamiento 100 % local y privado con Ollama (`gemma3:4b`):** Reconocimiento de letra cursiva/manuscrita y texto impreso acelerado por GPU (Vulkan/ROCm/CUDA) o CPU en tu propio equipo, con fallback rápido sin bloquear el servidor si Ollama está apagado.
- **Fallback gratuito local:** Extracción directa de texto en `.pdf` (`pdftotext`), `.doc`/`.docx` (`antiword`/`catdoc`/XML) y OCR con `tesseract` si está instalado.
- **Procesamiento en la nube con Google Gemini (`gemini-3.5-flash-lite`):**
  - El **Propietario** puede usar su propia `GEMINI_API_KEY` (configurada en `.env`, nunca expuesta al navegador).
  - Los **Co-editores** nunca consumen la cuota del Propietario sin permiso: pueden ingresar su propia clave temporal (**BYOK efímero** vía header `X-User-Gemini-Key`, nunca guardada en disco) o enviar una **solicitud de transcripción en la nube** que el Propietario aprueba con un clic.

### 🧰 Herramientas: Carga Masiva de Parientes (Hoja de Cálculo / CSV)
Disponible exclusivamente para **Propietario** y **Co-editores** desde **Menú lateral → `🧰 Herramientas` → `📥 Carga masiva`** (ubicado debajo de *Administración y Seguridad* y por encima de *Proyecto y Contacto*):
- **Mismo nivel genealógico por lote:** está pensada para cargar rápidamente varios parientes de un **único nivel** a la vez (por ejemplo, todos hermanos o todos hijos de una misma persona/pareja). No se usa para cargar múltiples niveles en una misma operación.
- **Configuración de vínculo:** se elige el **pariente de referencia**, el **parentesco** (`Hijos/as`, `Hermanos/as`, `Padres/Madres` con tope de 2 en total, o `Parejas`), el **segundo progenitor opcional** (al agregar hijos) y la **rama familiar** (herencia automática o explícita).
- **Tabla estilo hoja de cálculo:** columnas `Nombre`, `Apellido` y `Nacimiento` (opcional, ej. `1985` o `15/03/1985`). Permite escribir fila por fila usando **`Tab`** o **`Enter`** (agrega filas automáticamente al llegar al final), **pegar celdas directamente desde Excel / Google Sheets / CSV** (detecta tabulación, coma o punto y coma) o **importar un archivo `.csv`/`.txt`/`.tsv`**.
- **Validación atómica y edición posterior:** valida todas las filas en vivo y en el servidor (`POST /api/family/bulk-members`, máx. 100 por lote); si alguna fila tiene error (nombre faltante, fecha futura o cupo de padres excedido), no se guarda ningún registro parcial. El resto de los datos (fotos, biografía, ocupación, lugar de origen, etc.) se completa luego gráficamente en cada tarjeta.

### 🔐 Roles, Colaboración y Seguridad
- **Control de acceso por rol:** **Propietario** (edición directa, aprobaciones, códigos de acceso, motor OCR en la nube), **Co-editor** (propone cambios, cargas, borrados y OCR sujetos a aprobación) y **Lector** (acceso vía cuenta o Código/PIN familiar).
- **Comentarios familiares y flujo de aprobaciones:** Panel unificado para revisar y aprobar/rechazar ediciones, eliminaciones y transcripciones pendientes.

---

## 📂 Estructura del Proyecto

- [`server.py`](server.py): Servidor Python (`ThreadingHTTPServer`) con API REST completa (`/api/family`, `/api/trees`, `/api/ocr`, `/api/family/upload`, `/api/family/delete-media`, `/api/family/request-cloud-ocr`, `/api/family/resolve-approval`, `/api/family/link-tree`, `/api/family/member`, `/api/family/bulk-members`, `/api/family/comments`, `/api/family/access-codes`, etc.), soporte Wi-Fi / Tailscale y lector `.env`.
- [`data/familia.json`](data/familia.json): Semilla inicial del árbol de ejemplo (*Familia Álvarez – Conti*). El estado editable en ejecución (`data/familia_estado.json`, `data/trees_index.json`, `data/tree_*.json`) y los archivos subidos (`public/uploads/`) se excluyen de Git mediante [`.gitignore`](.gitignore).
- [`public/index.html`](public/index.html): Interfaz responsiva (escritorio, Android e iOS), modales de edición, **carga masiva en tabla/CSV**, carga multimedia, creación/vinculación de árboles, recortador de retrato y revisión OCR.
- [`public/styles.css`](public/styles.css): Estilos editoriales, áreas seguras (`safe-area-inset`), hojas de papel antiguo y visor con zoom real.
- [`public/app.js`](public/app.js): Motor del lienzo infinito, curvas Bézier, vistas Foco/Lista/Línea de tiempo, multi-árbol, grabador de audio, gestión de OCR local/nube y PWA.
- [`public/sw.js`](public/sw.js): Service Worker para funcionamiento offline y actualización de caché.
- [`.env.example`](.env.example): Plantilla de variables de entorno para `GEMINI_API_KEY` y `OLLAMA_MODEL`.
- [`test_server.py`](test_server.py): Suite de pruebas unitarias de integridad, seguridad, OCR, multi-árbol y endpoints.
- [`PENDIENTES.md`](PENDIENTES.md): Historial completo de mejoras resueltas (1 al 55).
- [`PLAN_DESPLIEGUE_GOOGLE.md`](PLAN_DESPLIEGUE_GOOGLE.md): Guía arquitectónica para desplegar gratis en el ecosistema Google (Firebase Hosting `*.web.app` + Cloud Run + Google Drive 5 TB / Google AI Pro + Google Sign-In real).

---

## 🚀 Cómo ejecutarlo manualmente en cualquier momento

### 1. Arranque básico del servidor local
```bash
git clone https://github.com/vaniawer/veta-arbol-familiar.git
cd veta-arbol-familiar
python3 server.py
```
Luego abrí **`http://localhost:8765`** en tu navegador.
- Si el puerto `8765` ya está ocupado, podés elegir otro al vuelo:
  ```bash
  PORT=8766 python3 server.py
  ```
- Para acceder desde un celular en la misma red Wi-Fi o vía **Tailscale**, abrí `http://<IP-de-tu-PC>:8765` (el servidor escucha en `0.0.0.0` y muestra las direcciones disponibles al iniciar).

### 2. (Opcional) Activar OCR manuscrito local con Ollama (GPU / CPU)
Si querés transcribir cartas manuscritas **100 % local y gratis** usando `gemma3:4b`, iniciá Ollama en otra terminal antes de usar el OCR local:

```bash
# En Linux con GPU AMD (Radeon RX 6000 / Vulkan):
OLLAMA_VULKAN=1 HSA_OVERRIDE_GFX_VERSION=10.3.0 ollama serve

# O estándar (CPU / CUDA / configuración por defecto):
ollama serve
```
La primera vez descargá el modelo (si aún no está en el equipo):
```bash
ollama pull gemma3:4b
```
*(Si Ollama no está encendido, el servidor funciona igual y hace fallback instantáneo a extracción local/Tesseract o Gemini en la nube.)*

### 3. (Opcional) Activar OCR manuscrito en la nube con Gemini
Copiá `.env.example` a `.env` (archivo ignorado por Git) y agregá tu clave gratuita de [Google AI Studio](https://aistudio.google.com/apikey):
```bash
cp .env.example .env
# Editá .env y completá:
# GEMINI_API_KEY=tu_clave_aqui
# OLLAMA_MODEL=gemma3:4b
```
Reiniciá `python3 server.py` para que cargue las variables de `.env`.

### 4. Ejecutar las pruebas unitarias
```bash
cd arbol-familiar
python3 -m unittest discover -p "test_*.py" -v
```

---

## ☁️ Despliegue en Servidor Descabezado (Tailscale Funnel + Google Sign-In)

Para publicar en un servidor Linux sin pantalla (y con tu cuenta real de Google como primer Propietario):

1. **Clonar en el servidor y configurar `.env` privado:**
   ```bash
   git clone https://github.com/vaniawer/veta-arbol-familiar.git
   cd veta-arbol-familiar
   cp .env.example .env
   chmod 600 .env
   ```
   Completá en `.env`:
   - `HOST=127.0.0.1` y `PORT=8765`
   - `ALLOW_DEMO_LOGIN=0` y `COOKIE_SECURE=1`
   - `CLEAN_START=1`, `INITIAL_OWNER_EMAIL=tu_correo@gmail.com`, `INITIAL_FAMILY_NAME="Familia ..."`, `INITIAL_FOUNDER_NAME="Nombre Inicial"`
   - `GOOGLE_CLIENT_ID=<tu_client_id>.apps.googleusercontent.com` (OAuth 2.0 Web en Google Cloud Console, agregando `https://<equipo>.<tailnet>.ts.net` en *Authorized JavaScript origins* y dejando la pantalla de consentimiento en *Production*)
   - `PUBLIC_ORIGIN=https://<equipo>.<tailnet>.ts.net`

2. **Publicar con Tailscale Funnel y `systemd`:**
   ```bash
   sudo cp deploy/arbol-familiar.service.example /etc/systemd/system/arbol-familiar.service
   # Editá <TU_USUARIO> y <RUTA_REPO> en /etc/systemd/system/arbol-familiar.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now arbol-familiar
   sudo tailscale funnel --bg 8765
   ```

3. **Respaldo automático en Google Drive con `rclone` (base de datos + multimedia):**
   ```bash
   # Configurá tu remoto "gdrive" una sola vez con: rclone config
   cp deploy/backup-gdrive.sh.example deploy/backup-gdrive.sh
   chmod +x deploy/backup-gdrive.sh
   sudo cp deploy/arbol-familiar-backup.service.example /etc/systemd/system/arbol-familiar-backup.service
   sudo cp deploy/arbol-familiar-backup.timer.example /etc/systemd/system/arbol-familiar-backup.timer
   # Editá <TU_USUARIO> y <RUTA_REPO> en arbol-familiar-backup.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now arbol-familiar-backup.timer
   ```
   - Los snapshots JSON de `data/` se guardan con retención de **30 días** en Drive junto con la sincronización incremental de `public/uploads/`.
   - Para videos pesados sin consumir ancho de banda del servidor, podés pegar directamente un enlace de **Google Drive** (con selector de calidad adaptativo) o de **YouTube Oculto**.

Cuando decidas migrar al ecosistema Google Cloud, revisá [`PLAN_DESPLIEGUE_GOOGLE.md`](PLAN_DESPLIEGUE_GOOGLE.md) (**Firebase Hosting + Google Cloud Run + Google Drive**).
