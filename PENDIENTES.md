# Lista de Pendientes y Mejoras (Backlog para Ejecución en Lote)

Este documento reúne las mejoras, correcciones y definiciones de diseño pendientes para implementar en lote en la próxima iteración del proyecto **Árbol Familiar**.

---

## 1. Selector de fechas con calendario interactivo
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Reemplazar el ingreso manual de texto en los campos de fecha (nacimiento, fallecimiento, cartas, fotos, videos) por un selector de calendario visual (`<input type="date">` o selector con opción de "solo año / fecha aproximada" cuando no se conoce el día exacto).
- **Archivos involucrados:**
  - `public/index.html` (`#member-birth-input`, `#member-death-input`, `#upload-date-input`)
  - `public/app.js` (`openMemberModal()`, `setupMemberModal()`, formateo de fecha ISO `YYYY-MM-DD` a formato legible)
  - `public/styles.css` (estilos del calendario acorde a la estética pergamino/editorial)

---

## 2. Eliminar opción de maximizar/restaurar en el panel lateral de biografía
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Quitar el botón y la lógica que alterna entre vista lateral normal y vista maximizada en el cajón de biografía (`#member-drawer`), manteniendo un único tamaño fijo y cómodo.
- **Archivos involucrados:**
  - `public/index.html` (`#btn-Expand-drawer` / botón de maximizar en `.drawer-header-actions`)
  - `public/app.js` (listener del botón de expandir y clase `.drawer-maximized`)
  - `public/styles.css` (reglas `.member-drawer.drawer-maximized`)

---

## 3. Modo adaptativo para teléfonos (independiente de la versión de escritorio)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Diseñar e implementar una experiencia móvil dedicada e independiente del lienzo libre de escritorio, optimizada para pantallas verticales y gestos táctiles.
- **Propuesta técnica para evaluar al implementar:**
  - Detectar vista móvil (por viewport `< 768px` o selector manual Escritorio / Móvil).
  - Navegación centrada en un **"Familiar Foco"**: muestra al familiar seleccionado en el centro con sus padres arriba, parejas al costado e hijos abajo mediante tarjetas grandes táctiles, más pestaña de **Lista por Generaciones** y **Ficha Biográfica** en pantalla completa (`bottom-sheet`).
- **Archivos involucrados:**
  - `public/index.html`, `public/styles.css`, `public/app.js`

---

## 4. Corregir bug: clic en algunas partes de las tarjetas abre "Crear familiar"
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Actualmente, hacer clic en ciertas zonas o elementos internos de las tarjetas del árbol (`g.tree-node`) dispara la acción de "Crear familiar" (o clic en el lienzo/botón superpuesto) en lugar de abrir la biografía del familiar.
- **Causa probable a revisar en lote:**
  - Propagación de eventos (`e.stopPropagation()`) entre `setupNodeDragging()`, el `click` del nodo y los manejadores del canvas o botones rápidos, o superposición de áreas de clic.
- **Archivos involucrados:**
  - `public/app.js` (`renderNodes()`, `setupNodeDragging()`, listeners de `.tree-node`)
  - `public/styles.css` (`pointer-events` en elementos internos del SVG)

---

## 5. Foto de retrato circular con encuadre facial centrado
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Permitir subir o elegir una foto real de retrato para cada perfil del árbol, recortada en un círculo y con ajuste/encuadre centrado en el rostro (reemplazando la ilustración SVG genérica cuando el familiar tiene foto de perfil).
- **Propuesta técnica para evaluar al implementar:**
  - Selector de imagen en el modal de familiar con vista previa circular interactiva (arrastrar para centrar cara + deslizador de zoom, o detección automática con `FaceDetector` API / recorte manual en `<canvas>` de `256x256` WebP/JPEG).
  - Guardar en `member.avatarUrl` (o `member.portraitPhoto` con `{ url, offsetX, offsetY, zoom }`) y renderizar dentro de un `<clipPath>` circular en la tarjeta del árbol y en la cabecera de la biografía.
- **Archivos involucrados:**
  - `public/index.html`, `public/app.js` (`renderPortraitSVG()`, `openMemberModal()`), `server.py`

---

## 6. Sistema de comentarios y sugerencias de lectores para editores/coeditores
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Crear un canal para que los usuarios con rol **Lector** puedan dejar comentarios, correcciones históricas, sugerencias o peticiones (generales o asociadas a una persona específica del árbol) que sean visibles en una bandeja para **Editores** y **Coeditores**.
- **Propuesta técnica para evaluar al implementar:**
  - Botón **"💬 Dejar sugerencia / comentario"** visible para lectores en la barra superior y dentro de la ficha de cada familiar.
  - Formulario simple: *Nombre del familiar que comenta*, *Persona del árbol relacionada (opcional)*, *Tipo (Corrección de dato, Sugerencia, Pedido de alta, Comentario)* y *Mensaje*.
  - Bandeja de **Comentarios de Lectores** visible solo para Editores y Coeditores (con opción de marcar como "Leído / Resuelto" o "Descartar").
- **Archivos involucrados:**
  - `server.py` (endpoints `GET /api/comments`, `POST /api/comments`, `POST /api/comments/resolve`)
  - `public/index.html`, `public/app.js`, `public/styles.css`

---

## 7. Bloquear acceso de Lectores al panel de "Administración y seguridad" (incluso en modo local)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Los usuarios en modo **Lector** no deben ver ni poder abrir el botón ni el modal de **Administración y seguridad** (`#btn-approvals-modal` / `#approvals-modal`), ni siquiera cuando la aplicación corre en modo local.
- **Nota de diseño a contemplar:**
  - Separar el **cambio de sesión / ingreso como editor** (un botón discreto de *"🔑 Ingresar como editor"* con clave/PIN o cuenta) del panel de **Administración y seguridad**, de modo que el panel administrativo completo solo exista y sea accesible cuando el rol activo sea `admin` (Editor) o `coeditor`.
- **Archivos involucrados:**
  - `public/index.html` (`#btn-approvals-modal`, `#approvals-modal`)
  - `public/app.js` (`updateRoleUI()`, `openApprovalsModal()`)
  - `server.py` (verificación de rol en endpoints administrativos)

---

## 8. Alternativa de verificación para parientes sin cuenta de Google
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Muchos familiares (especialmente personas mayores) no tienen cuenta de Google o no recuerdan su contraseña para autenticarse con Google OAuth. Se necesita un método alternativo sencillo y seguro.
- **Alternativas propuestas para elegir o combinar:**
  1. **Código de Invitación Familiar / PIN Personal (Recomendado):** El Editor genera desde el panel un código corto o enlace único para ese familiar (ej. `FAM-MARTA-4821` o un link directo con token). El familiar entra con su nombre y ese código, sin necesitar correo electrónico ni cuenta de Google.
  2. **Enlace Mágico / Código por WhatsApp o Email:** El Editor aprueba al familiar y le comparte por WhatsApp un link de acceso directo firmado criptográficamente (HMAC en `server.py`) que activa su sesión en su teléfono o navegador con un solo toque.
  3. **Usuario + Contraseña / PIN local de 4-6 dígitos:** Registro directo en el servidor familiar con nombre + PIN elegido por el pariente y aprobado por el Editor.
- **Archivos involucrados:**
  - `server.py` (emisión y validación de códigos de invitación / tokens firmados)
  - `public/index.html`, `public/app.js` (pantalla de ingreso unificada: Google o Código Familiar / PIN)

---

## 9. Visor de fotos en tamaño completo con zoom, edición/sugerencias y descarga original (solo Google)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:**
  - Verificar e implementar un visor modal (*lightbox*) para ver las fotografías cargadas en tamaño completo y hacer zoom (pellizco táctil o botones `+`/`−`).
  - Agregar en cada foto una opción de **"Añadir/modificar información"** disponible tanto para editores (edición directa) como para lectores (se envía automáticamente como **Sugerencia de lector**).
  - Habilitar el botón de **"Descargar foto en tamaño original"** únicamente para usuarios autenticados con **cuenta de Google** (los usuarios que ingresaron solo con Código/PIN no podrán descargar por el momento).
  - Registrar toda modificación, sugerencia o descarga en el historial/registro.
- **Archivos involucrados:**
  - `public/index.html`, `public/styles.css`, `public/app.js`, `server.py`

---

## 10. Soporte de documentos (PDF, Word, Google Docs, LibreOffice/ODT) para OCR y enlace externo
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:**
  - Ampliar los formatos aceptados para carga y procesamiento (opcional) con OCR, sumando a las imágenes: **PDF** (`.pdf`), **MS Word** (`.doc`, `.docx`), **LibreOffice/OpenOffice** (`.odt`) y exportaciones/enlaces de **Google Docs**.
  - Evaluar e implementar un modo para **enlazar un documento desde una fuente externa** (por ejemplo, un enlace de Google Docs) directamente en la ficha o carta del familiar.
- **Archivos involucrados:**
  - `server.py` (`pdftotext` / extracción de texto de `.docx` y `.odt` + validación de enlaces externos)
  - `public/index.html`, `public/app.js`

---

## 11. Ir al pariente o zona del mapa directamente desde la bandeja de sugerencias
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Cada entrada en la bandeja de **Sugerencias de Lectores** debe incluir un botón o acceso rápido (ej. `🎯 Ir al familiar` / `🗺️ Ver en el mapa`) que cierre el modal y lleve la cámara (o el modo *Familiar Foco*) directamente al pariente o zona del lienzo donde se sugirió la modificación.
- **Archivos involucrados:**
  - `public/app.js` (`renderCommentsInbox()`, `flyToMember()`, `renderFocusView()`)

---

## 12. Registro obligatorio en historial de decisiones de co-editores sobre sugerencias
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Evitar que los co-editores puedan marcar sugerencias como aprobadas o eliminarlas sin dejar rastro para el propietario del árbol. Todas las decisiones que toman los **co-editores** (aprobar, resolver o descartar sugerencias) deben quedar registradas en el historial de modificaciones; las acciones del **propietario** no requieren registrarse en esa auditoría.
- **Archivos involucrados:**
  - `server.py` (`/api/family/comments/resolve` registrando `add_history_entry` cuando el actor sea `Co-editor`)
  - `public/app.js` (`renderCommentsInbox()`, `renderHistoryModalContent()`)

---

## 13. Pasar automáticamente la nupcia anterior a "Ex-pareja" al agregar una (n+1) nupcia
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Al agregar una `(n+1)` nupcia con estado actual (`♥`) a un familiar que ya tenía una pareja actual previa, la nupcia anterior debe pasar automáticamente a estado **"Ex-pareja" (`♡`)**, de modo que un mismo pariente no figure "casado" con varias personas simultáneamente, manteniendo su línea conectada con la última nupcia.
- **Archivos involucrados:**
  - `server.py` (`sync_member_into_tree()`)
  - `public/app.js` (`setupMemberModal()`, `appendPartnershipRow()`)

---

## 14. Validar que no se agreguen parientes con fecha de nacimiento futura
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Impedir crear o guardar un familiar cuya fecha (o año) de nacimiento sea posterior a la fecha actual del sistema, tanto en el selector de calendario como en el ingreso manual de año/texto.
- **Archivos involucrados:**
  - `public/app.js` (`setupMemberModal()`, `setupDatePickers()`)
  - `server.py` (`POST /api/family/member`)

---

## 15. Mostrar advertencias de campos vacíos o incompletos en versión móvil
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** En la versión móvil actualmente no se visualizan con claridad las advertencias cuando se dejan campos obligatorios vacíos o incompletos al enviar formularios. Reemplazar/complementar la validación nativa oculta del navegador con mensajes visibles en pantalla y desplazamiento automático al campo faltante.
- **Archivos involucrados:**
  - `public/app.js`, `public/styles.css`, `public/index.html`

---

## 16. Mostrar la edad de cada pariente en la tarjeta
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Debe figurar la edad de cada pariente en su tarjeta (calculada según su fecha/año de nacimiento y, si corresponde, su fecha/año de fallecimiento o la fecha actual).
- **Archivos involucrados:**
  - `public/app.js` (`renderNodes()`, `renderFocusView()`, `renderCompactListView()`)
  - `public/styles.css`

---

## 17. Corregir desplazamiento (pan/scroll) en el zoom de fotos para alcanzar todos los bordes
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Al ampliar una fotografía en el visor (*lightbox*), el recorte/centrado con `flexbox` + `transform: scale()` impide hacer scroll hasta el borde superior y, en algunos casos, tampoco permite alcanzar el borde izquierdo de la imagen ampliada.
- **Causa probable / pista técnica:**
  - `.lightbox-stage` usa `display: flex; align-items: center; justify-content: center;` junto con `transform: scale(...)` y `transform-origin: center center;`, lo que hace que el área ampliada hacia arriba y la izquierda quede fuera del rango alcanzable del scroll.
- **Archivos involucrados:**
  - `public/styles.css` (`.lightbox-stage`, `.lightbox-media-wrap`)
  - `public/app.js` (`updateLightboxZoom()`, `setupPhotoLightbox()`)

---

## 18. Permitir borrar contenidos multimedia (cartas con o sin OCR, fotos, videos y audios) con decisión final del propietario del Drive
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Actualmente no es posible eliminar cartas (hayan pasado o no por OCR) ni otros contenidos cargados (**fotografías, videos, audios de biografía o de cartas**) desde la ficha del familiar. Incorporar la opción de borrado de todos estos contenidos reutilizando el flujo de validación: los **co-editores** pueden proponer/solicitar la eliminación indicando un motivo, pero únicamente el **propietario del Drive** tiene la decisión final para aprobar y ejecutar el borrado definitivo (o eliminar directamente).
- **Archivos involucrados:**
  - `server.py` (extender `pendingApprovals` / `/api/family/resolve-approval` y unificar borrado de contenidos multimedia)
  - `public/app.js` (`renderMemberLetters()`, `renderMemberPhotos()`, `renderMemberVideos()`, `renderMemberBioAudio()`, `renderApprovalsModalContent()`, `resolveApprovalRequest()`)

---

## 19. Reorganizar barras en móvil con segundo menú lateral exclusivo para vistas
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** En teléfonos, las opciones de alternar vistas (`🗺️ Mapa` / `👤 Foco` / `📋 Lista`), dejar comentarios/sugerencias, agregar parientes y subir material se ven comprimidas o desbordadas en la barra superior.
- **Diseño propuesto:**
  - Crear un **segundo menú lateral (cajón rápido)** dedicado exclusivamente al selector de vistas (y controles de visualización/zoom del mapa) accesible desde un único botón compacto en la barra.
  - Ubicar dentro del **menú principal** (hamburguesa `☰`) los accesos para **dejar comentarios/sugerencias**, **agregar pariente** y **subir material**, liberando la barra superior en pantallas móviles.
- **Archivos involucrados:**
  - `public/index.html`, `public/styles.css`, `public/app.js`

---

## 20. Vincular diferentes árboles familiares para distintas familias
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Incorporar un mecanismo para administrar y **vincular múltiples árboles familiares** pertenecientes a distintas familias (por ejemplo, conectar la rama de un cónyuge o pariente político con el árbol independiente de su propia familia, permitiendo navegar entre árboles vinculados o alternar de árbol manteniendo permisos y propietarios separados).
- **Aspectos a definir al planificar:**
  - Modelo multi-árbol (selector de árbol / archivos o colecciones separadas por familia + enlaces cruzados entre nodos puente de dos árboles distintos).
  - Control de permisos y privacidad entre árboles vinculados (qué datos ve un usuario al saltar a un árbol emparentado).
- **Archivos involucrados:**
  - `server.py`, `data/`, `public/index.html`, `public/app.js`

---

## 21. Vencimiento temporal de códigos de acceso sin cuenta de Google (máximo 30 días)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Establecer que todos los códigos de acceso / PIN familiares generados para ingresar sin cuenta de Google sean temporales, con una vigencia máxima de **30 días** desde su emisión. Permitir configurar la duración (con tope de 30 días), mostrar la fecha de vencimiento en el panel de administración y rechazar el acceso (tanto en el ingreso como en sesiones activas) una vez vencido el código.
- **Archivos involucrados:**
  - `server.py` (`POST /api/family/access-codes`, `POST /api/family/auth-code`, `get_user_role()`)
  - `public/index.html`, `public/app.js` (creación y listado de códigos en el panel de administración)

---

## 22. Mostrar hermanos en el panel lateral de la infografía
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Mostrar la información de los hermanos dentro del panel lateral de la infografía (`#member-drawer`) y la vista foco. No es necesario unirlos mediante líneas adicionales en el mapa, pero deben figurar visibles en la ficha del familiar.
- **Propuesta técnica:**
  - Calcular la lista de hermanos tanto por coincidencia en `parentIds` (hermanos y medio hermanos) como por vínculos explícitos `siblingIds`.
  - Renderizar una sección con chips clickeables de hermanos en `#member-drawer` y `renderFocusView()`.
- **Archivos involucrados:**
  - `public/app.js` (`openMemberDrawer()`, `renderFocusView()`), `public/index.html`, `public/styles.css`

---

## 23. Permitir agregar hermanos directamente (con o sin padres establecidos)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Permitir agregar hermanos solamente, ya sea que compartan padres o no con otro pariente (por ejemplo, hermanos de abuelos sin bisabuelos establecidos desde la vista del propietario), pudiendo luego completar normalmente sus correspondientes familias (parejas, hijos, etc.).
- **Propuesta técnica:**
  - Incorporar el campo recíproco `siblingIds` en cada integrante, sincronizado en `sync_member_into_tree()` y limpiado en `remove_member_from_tree()`.
  - Añadir acción rápida *"Agregar hermano/a"* que preseleccione el mismo nivel generacional, vincule ambos perfiles y herede `parentIds` si existieran.
- **Archivos involucrados:**
  - `server.py` (`sync_member_into_tree()`, `remove_member_from_tree()`, `tidy_family_layout()`)
  - `public/index.html`, `public/app.js`

---

## 24. Orden del mapa independiente por Co-editor y estructura global exclusiva del Propietario
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Hacer que la disposición de las fichas en el mapa sea independiente para cada Co-editor: si un Co-editor mueve fichas de lugar, esa organización debe quedar guardada únicamente para ese usuario. Solo el Propietario puede fijar la estructura base compartida para todos los usuarios, incluidos los co-editores.
- **Propuesta técnica:**
  - Guardar un diccionario `userLayouts[userEmail]` (`{ memberId: { x, y } }`) en el JSON del árbol cuando el actor en `POST /api/family/positions` sea `Co-editor`; cuando sea `Propietario`, actualizar las coordenadas base (`member.x`, `member.y`).
  - Al servir `GET /api/family`, aplicar automáticamente `userLayouts[sessionEmail]` si existe (con opción para el Co-editor de restablecer la vista del Propietario).
- **Archivos involucrados:**
  - `server.py` (`_post_positions()`, `GET /api/family`)
  - `public/app.js` (`saveNodePositions()`, `fetchFamilyTree()`)

---

## 25. Corregir desborde horizontal del cuadro de texto en el formulario de carga de archivos
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** El `<textarea>` redimensionable del formulario de carga de archivos (`#form-upload-media`) permite estirarse hacia afuera de los márgenes del modal. Debe limitarse el redimensionamiento para que solo se extienda verticalmente hacia abajo (o ensanchar levemente el modal completo dentro de los márgenes).
- **Propuesta técnica:**
  - Fijar `resize: vertical; max-width: 100%; box-sizing: border-box;` en `.modal-form textarea` y otorgar un ancho máximo más cómodo al modal de carga en escritorio.
- **Archivos involucrados:**
  - `public/styles.css` (`.modal-form textarea`, `.modal-card`), `public/index.html` (`#form-upload-media`)

---

## 26. Aprobación del Propietario para videos "solo Drive" de Co-editores y migración Drive → YouTube
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Los videos que los Co-editores definan subir únicamente al Drive del Propietario deberán requerir aprobación del titular; si la solicitud es rechazada, el video se envía a la papelera (`_papelera/`). De igual modo, un video ya cargado en Drive deberá poder subirse/migrarse luego a YouTube (Oculto) para liberar espacio del Drive.
- **Propuesta técnica:**
  - Extender `pendingApprovals` con el tipo `approve_drive_video` cuando un Co-editor sube un video con `youtubeUpload: false` (quedando pendiente de aprobación; si se rechaza, mover archivo físico con `move_upload_to_trash()`).
  - Agregar acción y endpoint para migrar un video de Drive a YouTube Oculto (asociando `youtubeUnlistedId` y enviando el archivo local a `_papelera/`).
- **Archivos involucrados:**
  - `server.py` (`/api/family/upload`, `/api/family/resolve-approval`, endpoint de migración de video)
  - `public/app.js` (`renderMemberVideos()`, `renderApprovalsModalContent()`)

---

## 27. Actualización automática del campo "Rol / parentesco" y datos derivados en tarjetas
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Actualizar automáticamente el campo *"Rol / parentesco"* y cualquier otro campo derivado que se muestre en las tarjetas cuando cambie algún parámetro de la biografía o estado vincular del pariente (por ejemplo, al pasar una nupcia de pareja actual a ex-pareja, actualizar *"Pareja de…"* a *"Ex-pareja de…"* o *"Viudo/a de…"*).
- **Propuesta técnica:**
  - Centralizar el recalculo/sincronización de etiquetas derivadas de rol/parentesco en `sync_member_into_tree()` y en el renderizado de tarjetas, vista foco y ficha lateral cuando el rol derive de una relación existente.
- **Archivos involucrados:**
  - `server.py` (`sync_member_into_tree()`), `public/app.js` (`renderNodes()`, `renderFocusView()`, `openMemberDrawer()`, `setupMemberModal()`)

---

## 28. Reglas estrictas de cardinalidad y parentesco (tope de 2 padres sin duplicados)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Impedir agregar parientes en vínculos que ya están completos o habilitados: un padre puede tener muchos hijos, pero un hijo no puede tener más de 2 padres. Cuando una persona ya tiene sus 2 padres definidos, no debe ofrecerse agregar un tercero sino editar los padres actualmente cargados. Ante una separación entre padres, solo cambia la relación entre los adultos (`♥` → `♡`), conservando ambos padres del hijo. Aplicar reglas equivalentes de no-duplicación y coherencia al resto de parentescos (evitar auto-vínculos, ciclos ancestrales y relaciones duplicadas).
- **Propuesta técnica:**
  - Validar en backend (`sync_member_into_tree()` / `_post_member()`) el tope `len(parentIds) <= 2`, ausencia de ciclos generacionales y vínculos únicos.
  - En el frontend, ocultar *"Agregar padre/madre"* cuando `parentIds.length >= 2` y reemplazarlo por *"✏️ Editar padres actuales"*.
- **Archivos involucrados:**
  - `server.py` (`sync_member_into_tree()`, `_post_member()`), `public/app.js` (`openMemberDrawer()`, `openMemberModal()`, `setupMemberModal()`)

---

## 29. Reemplazar "Generación 1, 2, 3…" por niveles genealógicos dinámicos
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Eliminar el sistema numérico fijo (*Generación 1, 2, 3…*) y reemplazarlo por niveles genealógicos nombrados (*Tatarabuelos, Bisabuelos, Abuelos, Padres, Hijos, Nietos, Bisnietos, Tataranietos…*) que se creen o actualicen dinámicamente a medida que se cargan familiares en niveles superiores o inferiores.
- **Propuesta técnica:**
  - Conservar un índice entero relativo (admitiendo valores negativos y positivos al agregar ancestros o descendientes) y traducirlo dinámicamente en `getGenerationLabel()` según la generación de referencia del árbol, actualizando bandas del mapa, vista lista, vista foco y selectores del formulario sin romper IDs existentes.
- **Archivos involucrados:**
  - `public/app.js` (`getGenerationLabel()`, `renderGenerationBands()`, `renderCompactListView()`, `renderFocusView()`, `openMemberModal()`)
  - `public/index.html`, `server.py` (`tidy_family_layout()`)

---

## 30. Advertencias de eliminación por apartado, vista previa en aprobaciones y código de referencia por archivo
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:**
  - Mostrar las advertencias de eliminación pendiente dentro de cada apartado específico del panel lateral (fotos, videos, cartas o audios).
  - En la notificación que llega al panel del Propietario, incluir un modo para previsualizar el material que se pretende eliminar.
  - Asignar además un código interno discreto y fácil de identificar para cada elemento (ej. iniciales del pariente + referencia de nivel + `foto`/`video`/`carta`/`voz` + número secuencial, como `vr-nivel2-foto-0023`), visible discretamente en la descripción del ítem y aprovechable a futuro para una subida masiva vía cliente.
- **Propuesta técnica:**
  - Generar y persistir un código `refCode` secuencial atado al `member.id` (mostrando el nivel dinámicamente), mostrar avisos por sección/ítem en `#member-drawer`, agregar vista previa multimedia en `renderApprovalsModalContent()`, y dejar la convención lista para futura carga masiva por lote/ZIP en cliente.
- **Archivos involucrados:**
  - `server.py` (`/api/family/upload`, `/api/family/delete-media`, generador de `refCode`)
  - `public/app.js` (`renderMemberPhotos()`, `renderMemberLetters()`, `renderMemberVideos()`, `renderMemberBioAudio()`, `renderApprovalsModalContent()`)
  - `public/styles.css`

---

## 31. En sugerencias, permitir editar solo el nombre y registrar identidad real de sesión
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** En el campo de sugerencias enviadas por cualquier persona (incluido el Propietario), solo debe poder editarse su nombre visible. La notificación que llega al panel debe mostrar automáticamente la cuenta de Google asociada al perfil o, en su defecto, el perfil/nombre y código preestablecido con el que ingresó al árbol.
- **Propuesta técnica:**
  - Mantener editable únicamente `#comment-author-input` en `#modal-comment` y adjuntar en `_post_comments()` los metadatos verificados de la sesión (`sessionEmail`, método Google o código/etiqueta PIN), mostrándolos en `renderCommentsInbox()`.
- **Archivos involucrados:**
  - `server.py` (`_post_comments()`), `public/index.html` (`#modal-comment`), `public/app.js` (`setupCommentsModal()`, `renderCommentsInbox()`)

---

## 32. Temas del lienzo por usuario (claro, oscuro y color personalizado)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Implementar temas visuales en el lienzo (*Claro*, *Oscuro* y *Color personalizado*). Esta configuración debe guardarse por usuario de forma privada y nadie más puede modificarla, ni siquiera el Propietario.
- **Propuesta técnica:**
  - Definir variantes por variables CSS en `:root` (`[data-theme="light"]`, `[data-theme="dark"]`, `[data-theme="custom"]` con color personalizado) y persistir la preferencia exclusivamente para el usuario activo (`localStorage` por perfil + opcionalmente preferencia privada por sesión en `server.py` editable solo por su titular).
- **Archivos involucrados:**
  - `public/styles.css`, `public/index.html`, `public/app.js`, `server.py`

---

## 33. Auditoría Ponytail: aislamiento de layouts/medios, validaciones, caché, PWA 100% offline y cobertura de tests
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Corrección integral de los 13 hallazgos detectados tras implementar los pendientes 22–32 para reforzar consistencia de layouts, seguridad de archivos subidos, eficiencia en servidor, operación 100% offline y cobertura automática.
- **Mejoras implementadas:**
  - **Layouts Co-editor vs. Propietario:** `_post_member()`, `_post_upload()`, `_post_update_photo()`, `_post_update_letter_ocr()` y `_post_link_tree()` preservan las coordenadas globales del Propietario y devuelven al Co-editor su layout personal; `setupMemberModal()` solo persiste posiciones tras `ensurePositiveCanvasCoordinates()` cuando hubo desplazamiento real y el actor es Propietario.
  - **Validación genealógica estricta:** `validate_family_relations()` contempla hijos ya existentes en el árbol para impedir que un padre/madre sea vinculado como pareja o hermano/a de su propio hijo/a.
  - **Medios, `_papelera/` y caché de lecturas:** reemplazar `avatarUrl`, `bioAudioUrl` o `customAudioUrl` envía el archivo previo a `_papelera/`; `_can_read_upload_path()` restringe archivos huérfanos únicamente a usuarios de `"default"` y oculta videos `pending` a lectores; `_get_cached_trees_and_uploads()` cachea el mapa de permisos/archivos con invalidación automática al guardar.
  - **Endurecimiento de carga y sesiones:** `_post_upload()` valida tempranamente `mediaType` antes de escribir en disco, pospone `enhancedDataUrl` hasta validar la carta y verifica `target_letter` antes de guardar audios; `POST /api/session/theme` rechaza sesiones/PINs revocados (`403`); `/api/session/demo` y `/api/family/auth-code` devuelven `theme` directamente evitando consultas extra.
  - **UI y PWA 100% offline:** vista previa en vivo del rol derivado al editar estado vital/fallecimiento, visualización de todas las alertas pendientes acumuladas por carta (`letter`, `letter_audio`, `cloud_ocr`) y reemplazo completo del CDN de Tailwind por utilidades locales en `public/styles.css` (Service Worker `v17`).
  - **Cobertura de tests:** suite ampliada a 15 pruebas en `test_server.py` cubriendo limpieza de `siblingIds`/`userLayouts`, roles derivados de viudez/fallecimiento y todas las regresiones anteriores.
- **Archivos involucrados:**
  - `server.py`, `test_server.py`, `public/index.html`, `public/styles.css`, `public/app.js`, `public/sw.js`

---

## 34. Respaldo automático en la nube (Google Drive) con `rclone`
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Automatizar copias de seguridad incrementales de la base de datos familiar (`data/*.json`) con snapshots diarios retenidos por 30 días y sincronización de archivos multimedia (`public/uploads/`) hacia Google Drive mediante `rclone` y un timer de `systemd`.
- **Archivos involucrados:**
  - `deploy/backup-gdrive.sh.example`, `deploy/arbol-familiar-backup.service.example`, `deploy/arbol-familiar-backup.timer.example`, `README.md`

---

## 35. Videos desde Google Drive o YouTube Oculto con calidad adaptativa y aviso de red móvil
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Permitir enlazar videos directamente desde Google Drive (con selector de calidad nativo de Google) o YouTube Oculto sin consumir ancho de banda ni espacio del servidor, y proteger conexiones móviles mostrando el peso en MB, advertencia automática en red celular / ahorro de datos y carga bajo clic (`preload="none"`).
- **Archivos involucrados:**
  - `server.py` (`parse_external_video_url()`, `_post_upload()`, `_post_migrate_video_youtube()`), `public/index.html`, `public/app.js` (`getMobileConnectionInfo()`, `renderMemberVideos()`), `public/styles.css`

---

## 36. Selector de lugar de origen con buscador de localidades y mapa interactivo
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Incorporar un buscador de localidades y selector interactivo en mapa (OpenStreetMap + Nominatim + Leaflet, sin requerir API key) al editar/crear familiares, y enlace directo al mapa desde la ficha de biografía.
- **Archivos involucrados:**
  - `server.py` (`nominatim_geocode_query()`, `GET /api/geocode`), `public/index.html`, `public/app.js` (`initPlacePickerEvents()`, `openMemberDrawer()`), `public/styles.css`

---

## 37. Cola de carga en segundo plano con indicador de progreso
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Evitar bloquear la ventana modal durante la subida de archivos: al confirmar el formulario, el ítem se encola, se cierra el modal y un widget flotante muestra la cola activa y el porcentaje real de subida (`XMLHttpRequest.upload.onprogress`).
- **Archivos involucrados:**
  - `public/index.html` (`#upload-queue-widget`), `public/app.js` (`processUploadQueue()`, `renderUploadQueueWidget()`, `sendUploadViaXhr()`), `public/styles.css`

---

## 38. Ampliar límite de carga de videos a 100 MB mediante streaming binario
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Subir el límite máximo de videos de 18 MB a **100 MB** usando streaming binario directo (`POST /api/family/upload-file`) en lugar de codificación Base64 en JSON.
- **Archivos involucrados:**
  - `server.py` (`MAX_VIDEO_UPLOAD_BYTES`, `_handle_post_upload_file()`), `public/app.js`, `public/index.html`

---

## 39. Rama familiar opcional (parejas y familiares políticos)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Permitir guardar integrantes sin rama asignada (`"ninguna"`), preseleccionándola automáticamente al agregar parejas.
- **Archivos involucrados:**
  - `public/index.html` (`#member-branch-select`), `public/app.js`, `server.py` (`_post_member()`)

---

## 40. Estabilidad HTTP detrás de túnel/proxy (fix 502 Bad Gateway y `ConnectionResetError`)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Corregir errores `502 Bad Gateway` tras inactividad y `ConnectionResetError` en descargas/rangos mediante `HTTP/1.1` con `Connection: close`, manejo silencioso de desconexiones de socket, soporte `do_HEAD` y `daemon_threads = True`.
- **Archivos involucrados:**
  - `server.py` (`FamilyTreeHandler`), `deploy/arbol-familiar.service.example`

---

## 41. Creación de árboles restringida a cuentas de Google con aprobación del propietario
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Impedir que invitados con Código/PIN creen árboles familiares, exigir aprobación del propietario del servidor para solicitudes de usuarios Google, y ofrecer el enlace al repositorio en GitHub si no tiene cuenta Google o si la solicitud es rechazada.
- **Archivos involucrados:**
  - `server.py` (`_is_server_owner()`, `_post_create_tree()`, `_handle_post_resolve_approval()`, `GET /api/trees`), `public/index.html`, `public/app.js`, `test_server.py`

---

## 42. Enlace al repositorio de GitHub en el panel lateral
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Agregar acceso directo al repositorio oficial en GitHub al final del menú lateral principal (`#sidebar-menu`).
- **Archivos involucrados:**
  - `public/index.html`, `public/sw.js` (`v19`)

---

## 43. Fix OpenStreetMap 403 en el mapa interactivo de localidades
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Cambiar `Referrer-Policy` a `strict-origin-when-cross-origin` y actualizar la URL de tiles de Leaflet a `https://tile.openstreetmap.org/{z}/{x}/{y}.png` para cumplir con la política de uso de OpenStreetMap y evitar el error `403`.
- **Archivos involucrados:**
  - `server.py` (`FamilyTreeHandler.end_headers()`), `public/app.js` (`initPlacePickerEvents()`)

---

## 44. Aviso de códec de video no compatible sin transcodificación en el servidor
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Detectar códecs de video no compatibles con navegadores (`mpeg4`, etc.) usando `ffprobe` al subir (y evento `error`/metadata en el reproductor del cliente) para mostrar un aviso corto exclusivo a Propietario y Co-editores, sin consumir recursos de CPU transcodificando en el servidor.
- **Archivos involucrados:**
  - `server.py` (`probe_video_codec()`, `_handle_post_upload_file()`, `_post_upload()`), `public/app.js` (`renderMemberVideos()`, `processUploadQueue()`), `public/styles.css`

---

## 45. Restricciones estrictas para invitados por Código/PIN
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Limitar los códigos PIN únicamente al rol **Solo Lector** (sin posibilidad de crear PINs de Co-editor), bloquear comentarios/sugerencias y OCR para invitados por PIN (tanto en backend como ocultando botones en interfaz) y aislar la sesión PIN exclusivamente al árbol al que fue invitado (sin acceso a otros árboles ni enlaces cruzados).
- **Archivos involucrados:**
  - `server.py` (`make_session_token()`, `get_user_role()`, `has_cross_tree_read_access()`, `_check_tree_read_access()`, `_post_access_codes()`, `_post_comments_create()`, `GET /api/trees`, `GET /api/session/me`), `public/index.html`, `public/app.js`, `test_server.py`

---

## 46. Contacto con el propietario del proyecto en el panel lateral
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Agregar un acceso de contacto con el propietario del proyecto original en la sección inferior del menú lateral (`#sidebar-contact-owner-link`), configurable mediante `PROJECT_CONTACT_URL` en `.env` (con fallback a Issues de GitHub).
- **Archivos involucrados:**
  - `server.py` (`get_project_contact_url()`, `GET /api/session/me`), `.env.example`, `public/index.html`, `public/app.js`

---

## 47. Reubicación del indicador de cola de carga arriba del minimapa
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Mover `#upload-queue-widget` justo encima de `.minimap-card` con su mismo ancho (`165px` en escritorio) para evitar solapamiento visual.
- **Archivos involucrados:**
  - `public/styles.css`, `public/app.js`, `public/index.html`, `public/sw.js` (`v20`)

---

## 48. Voces neurales gratuitas (`edge-tts`) con 2 voces claras y fix de doble reproducción
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Simplificar el selector a 2 voces claras (**Masculina** / **Femenina**) usando `edge-tts` (`es-AR-TomasNeural` / `es-AR-ElenaNeural`) con caché en memoria y fallback afinado en `espeak-ng` (`es-419+m3` / `es-419+f4`). Corregir la doble reproducción en `playSpanishAudioWithFallback()` y precargar `#member-voice-select` al editar familiares.
- **Archivos involucrados:**
  - `server.py` (`synthesize_tts_audio()`, `_find_edge_tts_bin()`, `GET /api/tts`), `public/index.html`, `public/app.js`, `public/sw.js` (`v21`), `test_server.py`

---

## 49. Servicio `systemd` resiliente con watchdog, limpieza al arranque y reintento de subidas
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Configurar servicio `systemd` con `Type=notify`, `WatchdogSec=45`, `KillMode=control-group`, `PrivateTmp=true`, `MemoryMax=512M` y `Restart=always`; limpiar archivos residuales (`*.tmp`, `.uploading-*`) y cachés en memoria al arrancar; escribir subidas binarias de forma atómica y reintentar automáticamente subidas pendientes ante reconexiones.
- **Archivos involucrados:**
  - `server.py` (`cleanup_stale_temp_files()`, `sd_notify()`, `start_systemd_watchdog()`, `_handle_post_upload_file()`), `deploy/arbol-familiar.service.example`, `public/app.js`, `public/index.html`, `public/sw.js` (`v22`), `test_server.py`

---

## 50. Ubicación direccional por rama, "Foco en Familiar" y sección "Contacto" + "Informar de un error"
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Ubicar rama `paterna` a la izquierda del familiar más cercano, `materna` a la derecha, `ambas` en el centro simétrico y `ninguna` junto a su pareja tanto al agregar como en `tidy_family_layout()` (con margen izquierdo seguro); renombrar "Familiar Foco" a **"Foco en Familiar"**; reemplazar "Contactar al propietario" por **"Informar de un error"** y agregar sección **"Contacto"** configurable vía `.env`.
- **Archivos involucrados:**
  - `server.py` (`tidy_family_layout()`, `normalize_canvas_left_margin()`, `get_owner_contacts()`, `GET /api/session/me`), `.env.example`, `README.md`, `public/index.html`, `public/app.js`, `public/sw.js` (`v23`), `test_server.py`

---

## 51. Sección unificada "Recuerdos" (Cartas + Audios con transcripción editable y límite de 10 min)
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Renombrar "Cartas / Voz" a **"Recuerdos"**, permitir subir o grabar con micrófono audios de hasta **10 minutos** (validados en navegador y servidor) para transcribirlos a texto editable con Gemini (con solicitud de aprobación para co-editores sin clave), más soporte interno oculto de fallback offline (`LOCAL_STT_FALLBACK=1`) en servidor.
- **Archivos involucrados:**
  - `server.py` (`transcribe_audio_via_gemini()`, `probe_audio_duration()`, `_transcribe_audio_local_fallback()`, `extract_document_text()`, `_post_upload()`, `_post_request_cloud_ocr()`, `_handle_post_resolve_approval()`), `public/index.html`, `public/app.js`, `public/sw.js` (`v24`), `test_server.py`

---

## 52. Lienzo ampliado con margen izquierdo holgado y ordenamiento automático por rama corregido
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Ampliar los límites del lienzo (`6000 × 3200`, arrastre libre en `x: -6000..12000` / `y: -2000..8000`, zoom mínimo `0.20`), calcular dinámicamente las bandas de generación y el minimapa (soportando coordenadas negativas y árboles muy anchos) y corregir `tidy_family_layout()` para detectar parejas puente (`paterna ↔ materna`), ubicar todos los hermanos paternos estrictamente a la izquierda y todos los maternos estrictamente a la derecha con margen izquierdo amplio (`TARGET_LEFT_MARGIN = 1400`) y corrimiento par para preservar el redondeo de puntos medios `.5`.
- **Archivos involucrados:**
  - `server.py` (`tidy_family_layout()`, `normalize_canvas_left_margin()`, `_post_member()`), `public/app.js` (`renderGenerationBands()`, `setupCanvasInteractions()`, `fitTreeToScreen()`, `renderMinimap()`), `public/styles.css`, `public/index.html`, `public/sw.js` (`v25`), `test_server.py`

---

## 53. Apartado "Herramientas → Carga masiva" con tabla estilo hoja de cálculo e importación CSV
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Incorporar el apartado **`🧰 Herramientas`** con **`📥 Carga masiva`** en el menú lateral (debajo de *Administración y Seguridad* y por encima de *Proyecto y Contacto*, visible solo para Propietario y Co-editores). Incluye aviso explícito de que todos los ingresos del lote deben pertenecer a un mismo nivel genealógico, selectores de pariente de referencia, parentesco (`Hijos/as`, `Hermanos/as`, `Padres/Madres`, `Parejas`), segundo progenitor opcional y rama, tabla editable estilo hoja de cálculo (`Nombre`, `Apellido`, `Nacimiento`) con navegación por `Tab`/`Enter`, pegado directo desde Excel/Google Sheets/CSV, importación de `.csv`, validación en vivo y endpoint atómico `POST /api/family/bulk-members` (máx. 100 por lote).
- **Archivos involucrados:**
  - `server.py` (`parse_bulk_members_csv()`, `_post_bulk_members()`), `public/index.html`, `public/styles.css`, `public/app.js` (`parseBulkCsvClient()`, `setupBulkImportModal()`, `updateRoleUI()`), `public/sw.js` (`v25`), `test_server.py`

---

## 54. Alineación del primer hijo con el progenitor más cercano al centro y separación dinámica entre padres
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** En el ordenamiento automático (`tidy_family_layout()`) y la carga masiva de hijos (`_post_bulk_members()`), las familias descentradas respecto del eje central alinean su **1er hijo** en vertical exacta bajo el progenitor más cercano al centro (`max(parent_xs)` a la izquierda, `min(parent_xs)` a la derecha) y acumulan el resto de los hijos hacia afuera (izquierda o derecha según corresponda), manteniendo centrados los hijos de la pareja central. Además, las parejas vinculadas se separan dinámicamente según la cantidad de hijos en común (`295 px` con 0–1 hijo, `+28 px` por hijo adicional hasta un tope de `435 px` con 6+ hijos) para dejar más visible el inicio de las líneas de descendencia.
- **Archivos involucrados:**
  - `server.py` (`tidy_family_layout()`, `_partner_step()`, `_resolve_row_overlaps()`, `_post_bulk_members()`), `test_server.py`, `README.md`

---

## 55. Ordenamiento cronológico izquierda → derecha (mayor a menor) por rama en todas las vistas
- **Estado:** `[x] Arreglado/Incorporado`
- **Descripción:** Mantener siempre el orden cronológico de **izquierda a derecha de mayor a menor** (con desempate completo por `(año, mes, día)` en `_birth_date_sort_key()` y `compareMembersByBirthDate()`), preservando **rama paterna a la izquierda** y **rama materna a la derecha**. En familias descentradas a la izquierda, el hijo **menor** se alinea verticalmente bajo el progenitor más cercano al centro y los hermanos mayores se extienden hacia la izquierda; en familias a la derecha, el hijo **mayor** se alinea bajo el progenitor más cercano al centro y los hermanos menores se extienden hacia la derecha. El ordenamiento por rama y edad se aplica también a **Foco en Familiar**, **Lista**, chips de la biografía y carga masiva de hijos. El reordenamiento del lienzo en producción permanece manual por usuario (**✨ Ordenar mapa**).
- **Archivos involucrados:**
  - `server.py` (`_birth_date_sort_key()`, `tidy_family_layout()`, `_post_bulk_members()`), `public/app.js` (`parseDateParts()`, `compareMembersByBranchAndAge()`, `getMemberSiblings()`, `renderCompactListView()`, `renderFocusView()`), `public/sw.js` (`v26`), `public/index.html`, `test_server.py`, `README.md`

---

## Implementación Guía de Web Moderna

Modernización quirúrgica en **2 fases** integrada sobre `post-tailscale` (`f17fb60`, ítems #52–#55 incluidos) siguiendo las directivas de **Google Modern Web Guidance** filtradas bajo criterio **Ponytail (`full`)** (cero dependencias externas nuevas, cero paso de build y arquitectura vanilla preservada), con verificación real en navegador mediante **Playwright** y pruebas unitarias completas.

### Fase 1 — Accesibilidad, Modo Oscuro Nativo, Formularios, Rendimiento, UX Móvil y Limpieza Estática
- **Estado:** `[x] Arreglado/Incorporado` (verificado con `legacy-scan`, `unittest` y Playwright)
- **Zoom táctil desbloqueado y semántica accesible (`public/index.html`, `public/styles.css`):**
  - Se eliminaron `maximum-scale=1.0, user-scalable=no` de `<meta name="viewport">` para permitir hacer zoom en cartas, recuerdos y formularios (WCAG 1.4.4), conservando `touch-action: none` exclusivamente sobre `.canvas-viewport`.
  - Se envolvió el buscador en `<search>`, se añadieron `aria-label` explícitos a todos los botones de solo ícono (`✕`, `−`, `+`, `⟲`, vistas y acciones rápidas), `scope="col"` en la tabla de carga masiva y `aria-hidden="true"` en los SVGs decorativos.
  - Se agregaron estilos globales de `:focus-visible`, validación no intrusiva `:user-invalid`, `@media (prefers-reduced-motion: reduce)` y áreas táctiles mínimas de `44×44px` en `@media (pointer: coarse)` manteniendo la barra superior en una sola fila en móvil (`375×812`).
- **Panel familiar a pantalla completa y pestañas deslizables en móvil (`public/styles.css`, `public/index.html`, `public/app.js`):**
  - En móvil (`<= 768px`), `.member-drawer` ocupa el 100 % de la pantalla (`inset: 0; height: 100dvh; border-radius: 0;`), evitando la franja superior desperdiciada y permitiendo salto de línea limpio en `.drawer-name-row` para que el nombre del familiar nunca quede colapsado.
  - `.drawer-tabs` (`Bio`, `Recuerdos`, `Fotos`, `Videos`) pasa a barra horizontal deslizable hacia ambos costados (`overflow-x: auto`, `touch-action: pan-x`, `overscroll-behavior-x: contain`, `scroll-snap-type: x proximity`, `flex: 1 0 auto`, `role="tablist"`/`role="tab"`/`aria-selected`), con difuminado progresivo en bordes (`animation-timeline: scroll()`) y centrado automático de la pestaña activa (`scrollIntoView`).
- **Modo oscuro real de toda la interfaz (`public/index.html`, `public/styles.css`, `public/app.js`, `server.py`, `test_server.py`):**
  - Se declaró `<meta name="color-scheme" content="light dark" />` y `:root { color-scheme: light dark; accent-color: var(--accent-warm); }` con tokens `light-dark()` y fallback `@media (prefers-color-scheme: dark)` + sincronización por `:has(> head > meta[name="color-scheme"]...)` y `[data-color-scheme]`.
  - Se añadió el modo `"system"` (**Auto**) como valor por defecto en backend y frontend (`get_user_theme()`, `set_user_theme()`, `applyCanvasTheme()`), adaptando tarjetas, barra superior, cajones, modales (incluida la tabla de carga masiva `#modal-bulk-import`), inputs y utilidades locales al esquema activo (conservando tinta oscura legible en las hojas vintage `.paper-sheet`).
- **Tabla de carga masiva responsiva en móvil (`public/styles.css`, `public/index.html`, `public/sw.js`):**
  - Se aplicó el patrón **`responsive-table`** con `@container (width < 520px)` sobre `.bulk-sheet-scroll` (`tabindex="0" role="region"`) para transformar cada fila de `#bulk-sheet-table` en una tarjeta apilada cómoda en pantallas angostas (sin scroll horizontal ni campos recortados, inputs de `40px` y fuente `16px`), manteniendo la tabla clásica en escritorio.
- **Formulario semántico de acceso por Código/PIN (`public/index.html`, `public/app.js`):**
  - Se convirtió `#auth-panel-code` en `<form novalidate>` con `type="submit"`, `autocomplete="name"`, `autocomplete="one-time-code"`, `autocorrect="off"`, `spellcheck="false"` y `enterkeyhint`, permitiendo ingresar directamente pulsando `Enter`.
- **Rendimiento CSS/Medios, Service Worker y resolución de `legacy-scan` (`public/styles.css`, `public/app.js`, `public/sw.js`):**
  - Se agregó `defer` al script principal (`app.js`), `content-visibility: auto` emparejado con `contain-intrinsic-size` en listas fuera del pliegue (`.list-gen-group`, `.photo-card`, `.video-card`, `.paper-sheet`, `.perm-item`), `loading="lazy" decoding="async"` en imágenes dinámicas y `preload="none"` en videos de vista previa.
  - Se optimizó `public/sw.js` con estrategia `NetworkFirst` para navegaciones HTML y `CacheFirst` para estáticos versionados (`?v=`), excluyendo `/api/` y `/uploads/`.
  - Se resolvieron todos los hallazgos válidos de `legacy-scan` (incluidos los aportados por carga masiva): vaciados `.innerHTML = ""` migrados a `.replaceChildren()`, copias con `.sort()` migradas a `.toSorted()` y guarda segura de composición IME en `Enter` dentro de la tabla de carga masiva (descartando como falso positivo el campo `#input-user-gemini-key` por tratarse de una API key externa opcional).
  - En la verificación Playwright + revisión Ponytail post-fusión se corrigió un bug de ordenamiento en `server.py:_post_bulk_members()` cuando se agregan hijos a padres del lado izquierdo sobre una fila ya ocupada (antes un hijo menor podía saltar por encima del mayor); ahora se precalculan y ordenan los espacios libres (`batch_child_xs`) preservando siempre mayor → menor de izquierda a derecha.

### Fase 2 — Overlays Nativos (`<dialog>`), Fin de `confirm`/`prompt`, Top-Layer `#toast`, SRI y Seguridad HTTP
- **Estado:** `[x] Arreglado/Incorporado` (verificado con `unittest` y Playwright)
- **Migración de los 12 modales a `<dialog>` nativo (`public/index.html`, `public/styles.css`, `public/app.js`):**
  - Se convirtieron los 12 overlays `.modal-backdrop` (`#modal-permissions`, `#modal-upload`, `#modal-member`, `#modal-approvals`, `#modal-history`, `#modal-ocr-review`, `#modal-submit-comment`, `#modal-comments-inbox`, `#modal-photo-lightbox`, `#modal-new-tree`, `#modal-link-tree` y `#modal-bulk-import`) a `<dialog class="modal-dialog" closedby="any" aria-labelledby="...">` gestionados con `.showModal()` / `.close()`, contención de scroll en `dialog:modal` y `dialog::backdrop`, cierre con `Esc` y retorno automático de foco al invocador, limpieza de grabación de audio al evento `close` de `#modal-upload`, y fallback de coordenadas `pointerdown`/`pointerup` para navegadores sin `closedby` (Safari).
  - Se mantuvo `#auth-modal` como overlay accesible (`role="dialog" aria-modal="true"` + cierre con `Esc` cuando ya hay sesión activa) para no interferir con los elementos inyectados por Google Identity Services en `document.body`.
- **Reemplazo total de los 7 `window.confirm()` / `window.prompt()` (`public/index.html`, `public/app.js`):**
  - Se incorporó un único `<dialog id="modal-confirm-prompt">` reutilizable (`askConfirmDialog()` y `askPromptDialog()` con `<form method="dialog">`, `formnovalidate` en Cancelar, foco en la acción segura en confirmaciones destructivas y limpieza de `returnValue`), apilable en el top-layer sobre otros `<dialog>` abiertos.
- **Notificaciones `#toast` en Top Layer (`public/index.html`, `public/styles.css`, `public/app.js`):**
  - Se promovió `#toast` con `popover="manual"` (`role="status" aria-live="polite"`) y re-promoción en `showToast()` para permanecer visible por encima de cualquier `<dialog>` abierto.
- **Seguridad Web: SRI verificada y cabeceras HTTP modernas (`public/app.js`, `server.py`, `public/sw.js`, `test_server.py`):**
  - Se fijó `tesseract.js@5.1.1` y se añadieron hashes reales `integrity="sha384-..."` + `crossOrigin="anonymous"` a Leaflet `1.9.4` (CSS/JS) y Tesseract `5.1.1` (sin SRI en `accounts.google.com/gsi/client` por ser un recurso dinámico no versionado).
  - En `server.py` se agregaron `Cross-Origin-Opener-Policy: same-origin-allow-popups`, `Permissions-Policy: camera=(), geolocation=(), microphone=(self)`, `Content-Security-Policy` aplicada para `object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'`, `Content-Security-Policy-Report-Only` completa (0 violaciones en pruebas Playwright), y `Clear-Site-Data: "cookies", "storage"` en `POST /api/session/logout`.
  - Caché PWA actualizada a `arbol-familiar-v29` y prueba unitaria `test_modern_web_security_headers_and_logout_clear_site_data`.

### Decisiones de Alcance (Filtro Ponytail `full`)
- **Descartado intencionalmente por sobre-ingeniería (YAGNI):** reescribir `public/app.js` en framework/Web Components o agregar bundler/Vite, reemplazar las plantillas `innerHTML` ya escapadas con `escapeHTML()` por `setHTML()` + DOMPurify, y reimplementar los cajones laterales con polyfills de Popover/Anchor Positioning o `scroll-snap` + `animation-timeline`.
- **Archivos involucrados:**
  - `public/index.html`, `public/styles.css`, `public/app.js`, `public/sw.js` (`v29`), `server.py`, `test_server.py`, `PENDIENTES.md`
