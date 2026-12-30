/**
 * Aplicación Frontend Mobile-First - Árbol Genealógico Interactivo ("Lienzo Familiar")
 * Incluye:
 * 0) Diseño Mobile-First con barra superior compacta (1 sola fila), Menú Hamburguesa lateral (☰)
 *    y Panel Deslizable de Familiar con cabecera compacta (80% libre para cartas, voz, fotos y videos).
 * 1) Navegación táctil desbloqueada: arrastrar con 1 dedo en cualquier parte mueve el lienzo por defecto
 *    (✋ Modo Lienzo), con interruptor para mover tarjetas (✥) y pellizco con 2 dedos (Pinch-to-Zoom).
 * 2) Ordenamiento inteligente (↺ Ordenar) que alinea todos los parientes actuales SIN borrar ninguno.
 * 3) Propietario Único + Co-editores + Lectores con botones de íconos responsivos (✏️, ⬆️, ⬇️, 🗑️).
 * 4) Sistema de Validación de Decisiones e Historial detallado de modificaciones.
 * 5) Subida de Fotos, Cartas y Videos al Google Drive del propietario + Switch de precarga en YouTube.
 */

const state = {
  familyData: null,
  members: [],
  pendingApprovals: [],
  historyLog: [],
  historyFilter: "all",
  selectedMemberId: null,
  activeFilter: "all",
  viewMode: "canvas",
  authenticated: false,
  demoLoginEnabled: true,
  demoUsers: [],
  googleClientId: "",
  gisScriptPromise: null,
  currentUserEmail: "",

  // Estado de cámara del lienzo interactivo
  panX: 60,
  panY: 70,
  scale: 0.85,
  isPanning: false,
  panStartX: 0,
  panStartY: 0,
  pointerDownClientX: 0,
  pointerDownClientY: 0,

  // Modo táctil: false = 1 dedo mueve siempre el lienzo (✋); true = 1 dedo mueve tarjetas (✥)
  allowCardDrag: false,
  tappedNodeId: null,

  // Estado de arrastre de tarjetas (nodos)
  draggingNodeId: null,
  nodeDragOffsetX: 0,
  nodeDragOffsetY: 0,
  nodeMoved: false,
  dragRafId: null,

  // Estado Pinch-to-Zoom multitáctil (2 dedos)
  isPinching: false,
  pinchStartDist: 0,
  pinchStartScale: 1,
  pinchMidX: 0,
  pinchMidY: 0,

  // Estado del reproductor de voz en español
  speakingLetterId: null,
  speechTimer: null,
  waveInterval: null,
  currentAudio: null,
  cursiveMode: true,

  // Archivo temporal seleccionado en el modal de subida
  pendingUploadDataUrl: null,
  pendingUploadFileName: "",
  pendingUploadAudioDataUrl: null,
  pendingEnhancedScanUrl: null,
  ocrStatus: "manual",
  ocrRawText: "",

  // Visor de fotografía en tamaño completo con zoom (Punto 9 & 17)
  lightbox: {
    memberId: null,
    photoId: null,
    scale: 1,
    baseW: 0,
    baseH: 0,
    pinchStartDist: 0,
    pinchStartScale: 1,
    dragging: false,
    dragStartX: 0,
    dragStartY: 0,
    scrollStartL: 0,
    scrollStartT: 0
  },

  // Soporte multi-árbol y vínculos entre familias (Punto 20)
  currentTreeId: "default",
  previousTree: null,
  availableTrees: [],
  treeAccessMeta: {
    canCreateDirectly: false,
    isGoogleAccount: false,
    githubRepoUrl: "https://github.com/vaniawer/veta-arbol-familiar",
    pendingTreeRequests: [],
    rejectedTreeRequests: []
  },
  uploadQueue: [],
  uploadQueueRunning: false,
  pendingUploadFile: null,
  placeMap: null,
  placeMarker: null,
  leafletPromise: null,

  // Grabación de audio en vivo (Android / iOS / PC)
  mediaRecorder: null,
  recordingChunks: [],
  recordingTimer: null,
  recordingSeconds: 0,

  // Edición/revisión OCR sobre una carta ya guardada
  ocrReviewMemberId: null,
  ocrReviewLetterId: null,

  // Estado para modo móvil Foco en Familiar, comentarios y acceso por PIN
  focusMemberId: null,
  readerComments: [],
  currentAccessRole: null,
  currentDisplayName: "",
  canvasTheme: { mode: "light", customColor: "#f4efe6" },

  // Recorte circular de retrato (Punto 5)
  avatarCrop: {
    img: null,
    zoom: 1,
    offsetX: 0,
    offsetY: 0,
    dragging: false,
    startX: 0,
    startY: 0,
    modified: false
  }
};

const NODE_WIDTH = 235;
const NODE_HEIGHT = 122;

const GENERATION_OFFSET_LABELS = {
  "-3": "Trastatarabuelos",
  "-2": "Tatara-tatarabuelos",
  "-1": "Tatarabuelos",
  "0": "Bisabuelos",
  "1": "Abuelos",
  "2": "Padres y Tíos",
  "3": "Hermanos y Primos",
  "4": "Hijos y Sobrinos",
  "5": "Nietos",
  "6": "Bisnietos",
  "7": "Tataranietos"
};

document.addEventListener("DOMContentLoaded", async () => {
  registerServiceWorker();
  setupNativeDialogsFallback();
  setupAuthEvents();
  setupSidebarAndToolbarEvents();
  setupCanvasThemeUI();
  setupViewsDrawer();
  setupMultiTreeUI();
  setupCanvasInteractions();
  setupDrawerEvents();
  setupPermissionsModal();
  setupApprovalsModal();
  setupHistoryModal();
  setupUploadModal();
  setupOcrReviewModal();
  setupCommentsModals();
  setupPhotoLightbox();
  setupDatePickers();
  setupAvatarCropper();
  setupMemberModal();
  setupBulkImportModal();

  const urlTree = new URLSearchParams(window.location.search).get("tree");
  if (urlTree) state.currentTreeId = urlTree.trim().toLowerCase();

  await checkUrlInviteCode();
  await initSessionAndLoadTree();
  updateRoleUI();
  updateTouchModeUI();
  fitTreeToScreen(false);

  // Punto 3: En teléfonos móviles iniciar automáticamente en el modo adaptativo "Foco en Familiar"
  if (window.innerWidth < 768) {
    switchViewMode("focus");
  }
});

function registerServiceWorker() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./sw.js").catch(() => {});
  }
}

function nowFormatted() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function escapeHTML(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function openModalDialog(elOrId) {
  const el = typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
  if (!el) return;
  if (typeof HTMLDialogElement !== "undefined" && el instanceof HTMLDialogElement) {
    if (!el.open) el.showModal();
  } else {
    el.classList.remove("hidden");
  }
}

function closeModalDialog(elOrId) {
  const el = typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
  if (!el) return;
  if (typeof HTMLDialogElement !== "undefined" && el instanceof HTMLDialogElement) {
    if (el.open) el.close();
  } else {
    el.classList.add("hidden");
  }
}

function setupNativeDialogsFallback() {
  // Fallback oficial para navegadores sin <dialog closedby="any"> (p. ej. Safari)
  if (typeof HTMLDialogElement === "undefined" || "closedBy" in HTMLDialogElement.prototype) return;
  const isOutside = (e, dialog) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  document.querySelectorAll('dialog[closedby="any"]').forEach((dialog) => {
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (e) => {
      pressedOutside = isOutside(e, dialog);
    });
    dialog.addEventListener("pointerup", (e) => {
      if (pressedOutside && isOutside(e, dialog)) dialog.close();
      pressedOutside = false;
    });
  });
}

function openConfirmOrPromptDialog(opts = {}) {
  const dialog = document.getElementById("modal-confirm-prompt");
  const titleEl = document.getElementById("confirm-prompt-title");
  const msgEl = document.getElementById("confirm-prompt-msg");
  const inputWrap = document.getElementById("confirm-prompt-input-wrap");
  const labelEl = document.getElementById("confirm-prompt-label");
  const inputEl = document.getElementById("confirm-prompt-input");
  const cancelBtn = document.getElementById("btn-confirm-prompt-cancel");
  const okBtn = document.getElementById("btn-confirm-prompt-ok");

  const isPrompt = Boolean(opts.isPrompt);
  if (titleEl) titleEl.textContent = opts.title || (isPrompt ? "Ingresar dato" : "Confirmar acción");
  if (msgEl) msgEl.textContent = opts.message || "";
  if (cancelBtn) cancelBtn.textContent = opts.cancelText || "Cancelar";
  if (okBtn) {
    okBtn.textContent = opts.confirmText || (isPrompt ? "Guardar" : "Confirmar");
    okBtn.classList.toggle("btn-danger", Boolean(opts.danger));
    okBtn.classList.toggle("btn-primary", !opts.danger);
  }
  if (inputWrap && inputEl) {
    inputWrap.classList.toggle("hidden", !isPrompt);
    inputEl.disabled = !isPrompt;
    if (isPrompt) {
      if (labelEl) labelEl.textContent = opts.label || "Detalle:";
      inputEl.type = opts.inputType || "text";
      inputEl.value = opts.defaultValue ?? "";
      inputEl.placeholder = opts.placeholder || "";
    } else {
      inputEl.type = "text";
      inputEl.value = "";
      inputEl.placeholder = "";
    }
  }

  return new Promise((resolve) => {
    const onClose = () => {
      const rv = dialog.returnValue;
      dialog.returnValue = "";
      if (rv !== "confirm") {
        resolve(isPrompt ? null : false);
        return;
      }
      resolve(isPrompt ? String(inputEl?.value ?? "") : true);
    };
    dialog.addEventListener("close", onClose, { once: true });
    dialog.returnValue = "";
    openModalDialog(dialog);
    if (isPrompt && inputEl) {
      requestAnimationFrame(() => {
        inputEl.focus();
        inputEl.select();
      });
    } else if (opts.danger && cancelBtn) {
      requestAnimationFrame(() => cancelBtn.focus());
    }
  });
}

function askConfirmDialog(opts) {
  return openConfirmOrPromptDialog({ ...opts, isPrompt: false });
}

function askPromptDialog(opts) {
  return openConfirmOrPromptDialog({ ...opts, isPrompt: true });
}

function getMemberVoiceConfig(member) {
  const cfg = (member && member.voiceProfile) || {};
  const rawVoice = String(cfg.espeakVoice || cfg.preset || "es-419+m3");
  const isFemale = rawVoice.toLowerCase().includes("+f");
  const espeakVoice = isFemale ? "es-419+f4" : "es-419+m3";
  const espeakSpeed = isFemale ? 142 : 138;
  const espeakPitch = isFemale ? 64 : 40;
  return {
    espeakVoice,
    espeakSpeed,
    espeakPitch,
    isFemale,
    label: cfg.label || `Voz en español de ${member?.name || "Familiar"}`,
    sampleSource: cfg.sampleSource || cfg.timbreDescription || "Síntesis de voz familiar"
  };
}

async function apiPost(path, payload = {}, opts = {}) {
  try {
    const base = {
      ...(payload.treeId === undefined ? { treeId: state.currentTreeId || "default" } : {}),
      ...payload
    };
    const res = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(base)
    });
    const json = await res.json().catch(() => ({ ok: false, error: "Respuesta inválida del servidor." }));
    if (res.status === 401) {
      state.authenticated = false;
      document.getElementById("auth-modal")?.classList.remove("hidden");
    }
    if (!res.ok || json.ok === false) {
      const msg = json.error || `Error HTTP ${res.status}`;
      if (opts.silent !== true) showToast(`⚠️ ${msg}`);
      return { ok: false, status: res.status, error: msg };
    }
    return json;
  } catch (_) {
    if (opts.silent !== true) showToast("⚠️ Sin conexión con el servidor. Intentá nuevamente.");
    return { ok: false, offline: true, error: "Sin conexión con el servidor." };
  }
}

function parseDateParts(rawVal) {
  const text = String(rawVal || "").trim();
  if (!text || text.toLowerCase() === "presente") return null;
  const iso = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (iso) return { y: Number(iso[1]), m: Number(iso[2]), d: Number(iso[3]) };
  const dmy = text.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if (dmy) return { y: Number(dmy[3]), m: Number(dmy[2]), d: Number(dmy[1]) };
  const my = text.match(/^(\d{1,2})[/-](\d{4})$/);
  if (my) return { y: Number(my[2]), m: Number(my[1]), d: null };
  const ym = text.match(/^(\d{4})-(\d{1,2})$/);
  if (ym) return { y: Number(ym[1]), m: Number(ym[2]), d: null };
  const yr = text.match(/\b(\d{4})\b/);
  return yr ? { y: Number(yr[1]), m: null, d: null } : null;
}

function getMemberBranchRank(member) {
  const br = String(member?.branch || "ninguna").trim().toLowerCase();
  if (br === "paterna") return 0;
  if (br === "materna") return 2;
  return 1;
}

function compareMembersByBirthDate(a, b) {
  const pa = parseDateParts(a?.birthYear);
  const pb = parseDateParts(b?.birthYear);
  const ta = pa ? [pa.y, pa.m ?? 99, pa.d ?? 99] : [9999, 99, 99];
  const tb = pb ? [pb.y, pb.m ?? 99, pb.d ?? 99] : [9999, 99, 99];
  for (let i = 0; i < 3; i++) {
    if (ta[i] !== tb[i]) return ta[i] - tb[i];
  }
  return String(a?.name || "").localeCompare(String(b?.name || ""), "es");
}

function compareMembersByBranchAndAge(a, b) {
  const ra = getMemberBranchRank(a);
  const rb = getMemberBranchRank(b);
  if (ra !== rb) return ra - rb;
  return compareMembersByBirthDate(a, b);
}

function formatMemberAge(member) {
  const birth = parseDateParts(member?.birthYear);
  if (!birth) return "";
  const isAlive = !member?.deathYear || String(member.deathYear).trim().toLowerCase() === "presente";
  const now = new Date();
  const end = isAlive
    ? { y: now.getFullYear(), m: now.getMonth() + 1, d: now.getDate() }
    : parseDateParts(member.deathYear);
  if (!end) return "";

  let age = end.y - birth.y;
  if (birth.m && end.m && (end.m < birth.m || (end.m === birth.m && birth.d && end.d && end.d < birth.d))) {
    age -= 1;
  }
  if (age < 0 || age > 130) return "";
  return isAlive ? `${age} años` : `† ${age} años`;
}

function formatMemberYearsWithAge(member) {
  const age = formatMemberAge(member);
  const base = `${member?.birthYear || "?"} – ${member?.deathYear || "Presente"}`;
  return age ? `${base} · ${age}` : base;
}

function isCurrentUserGoogle() {
  const email = (state.currentUserEmail || "").trim().toLowerCase();
  return Boolean(email && email.includes("@") && !email.startsWith("codigo:"));
}

function isCurrentUserPin() {
  return (state.currentUserEmail || "").trim().toLowerCase().startsWith("codigo:");
}

function isFutureBirthDate(rawVal) {
  const text = String(rawVal || "").trim();
  if (!text) return false;
  const today = new Date();
  today.setHours(0, 0, 0, 0);

  const iso = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (iso) return new Date(Number(iso[1]), Number(iso[2]) - 1, Number(iso[3])) > today;

  const dmy = text.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if (dmy) return new Date(Number(dmy[3]), Number(dmy[2]) - 1, Number(dmy[1])) > today;

  const my = text.match(/^(\d{1,2})[/-](\d{4})$/);
  if (my) {
    const y = Number(my[2]);
    const m = Number(my[1]);
    return y > today.getFullYear() || (y === today.getFullYear() && m > today.getMonth() + 1);
  }
  const yr = text.match(/\b(\d{4})\b/);
  return yr ? Number(yr[1]) > today.getFullYear() : false;
}

function clearFormValidation(formEl) {
  if (!formEl) return;
  formEl.querySelector(".form-validation-banner")?.remove();
  formEl.querySelectorAll(".field-error").forEach((el) => el.classList.remove("field-error"));
}

function validateFormVisibly(formEl, customChecks = []) {
  if (!formEl) return true;
  clearFormValidation(formEl);

  const errors = [];
  const markError = (el, msg) => {
    errors.push({ el, msg });
    if (el) {
      el.classList.add("field-error");
      const clearSelf = () => el.classList.remove("field-error");
      el.addEventListener("input", clearSelf, { once: true });
      el.addEventListener("change", clearSelf, { once: true });
    }
  };

  formEl.querySelectorAll("input, select, textarea").forEach((field) => {
    if (field.disabled || field.type === "hidden") return;
    let visibleTarget = field;
    const isHidden = field.classList.contains("hidden") || field.offsetParent === null;
    if (isHidden) {
      // Si el campo de texto está oculto porque está activo su selector de calendario hermano, validarlo igual
      const siblingDate = field.parentElement?.querySelector('input[type="date"]:not(.hidden)');
      if (siblingDate && field.required) visibleTarget = siblingDate;
      else return;
    }

    const label = field.dataset.label || field.placeholder || "Campo obligatorio";
    const val = (field.value || "").trim();

    if (field.required && !val) {
      markError(visibleTarget, `Completá "${label}".`);
      return;
    }
    if (val && field.type === "email" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val)) {
      markError(visibleTarget, `Ingresá un correo válido en "${label}".`);
    }
    if (val && field.type === "url" && !/^https?:\/\//i.test(val)) {
      markError(visibleTarget, `El enlace debe comenzar con https:// o http://.`);
    }
  });

  customChecks.forEach((chk) => {
    if (!chk.ok) markError(chk.el, chk.msg);
  });

  if (errors.length === 0) return true;

  const banner = document.createElement("div");
  banner.className = "form-validation-banner";
  banner.setAttribute("role", "alert");
  banner.innerHTML =
    `⚠️ Revisá los campos incompletos o inválidos:<ul>` +
    errors.map((e) => `<li>${escapeHTML(e.msg)}</li>`).join("") +
    `</ul>`;
  formEl.prepend(banner);

  const firstEl = errors[0].el || banner;
  firstEl.scrollIntoView({ behavior: "smooth", block: "center" });
  if (errors[0].el && typeof errors[0].el.focus === "function") {
    errors[0].el.focus({ preventScroll: true });
  }
  showToast(`⚠️ ${errors[0].msg}`);
  return false;
}

/* ==========================================================================
   PERMISOS: PROPIETARIO ÚNICO, CO-EDITORES Y VISITANTES (SOLO LECTURA)
   ========================================================================== */
function getMetadata() {
  if (!state.familyData) state.familyData = { metadata: {} };
  if (!state.familyData.metadata) state.familyData.metadata = {};
  const meta = state.familyData.metadata;
  if (!meta.ownerEmail) meta.ownerEmail = "";
  if (!Array.isArray(meta.coEditors)) meta.coEditors = [];
  if (!Array.isArray(meta.allowedEmails)) meta.allowedEmails = [];
  return meta;
}

function isCurrentUserOwner() {
  const meta = getMetadata();
  return state.currentUserEmail.toLowerCase() === meta.ownerEmail.toLowerCase();
}

function canCurrentUserEdit() {
  const meta = getMetadata();
  if (meta.crossTreeReadOnly) return false;
  const email = state.currentUserEmail.toLowerCase();
  if (email === meta.ownerEmail.toLowerCase()) return true;
  if (meta.coEditors.some((ce) => ce.toLowerCase() === email)) return true;
  if (email.startsWith("codigo:")) {
    return false;
  }
  return false;
}

function getUserRoleLabel(email) {
  const meta = getMetadata();
  const clean = (email || "").toLowerCase();
  if (clean === meta.ownerEmail.toLowerCase()) return "👑 Propietario";
  if (meta.coEditors.some((ce) => ce.toLowerCase() === clean)) return "✍️ Co-editor";
  if (clean.startsWith("codigo:")) {
    return "👁️ Lector (PIN)";
  }
  return "👁️ Lector";
}

function updateRoleUI() {
  const canEdit = canCurrentUserEdit();
  const isOwner = isCurrentUserOwner();
  const roleBadge = document.getElementById("role-status-badge");
  const editorGroup = document.getElementById("editor-actions-group");
  const editorQuickIcons = document.getElementById("editor-quick-icons");
  const adminSecuritySection = document.getElementById("admin-security-section");
  const quickSwitchWrap = document.getElementById("sidebar-quick-switch-wrap");
  const drawerEditBox = document.getElementById("drawer-edit-actions");
  const roleTag = document.getElementById("user-role-tag");
  const emailLabel = document.getElementById("user-email-label");
  const approvalsBtn = document.getElementById("btn-open-approvals");
  const approvalsBadge = document.getElementById("approvals-count-badge");
  const commentsBadge = document.getElementById("comments-count-badge");
  const hamburgerBadge = document.getElementById("hamburger-badge");
  const touchModeBtn = document.getElementById("btn-toggle-touch-mode");

  if (!canEdit && state.allowCardDrag) {
    state.allowCardDrag = false;
    updateTouchModeUI();
  }

  if (emailLabel) {
    emailLabel.textContent = state.currentDisplayName
      ? `${state.currentDisplayName} (${state.currentUserEmail})`
      : state.currentUserEmail;
  }
  if (roleTag) {
    roleTag.textContent = isOwner ? "👑 Propietario" : canEdit ? "✍️ Co-editor" : "👁️ Solo Lectura";
  }

  if (roleBadge) {
    if (isOwner) {
      roleBadge.textContent = "👑 Editor";
      roleBadge.title = "Modo Edición (Propietario Único)";
    } else if (canEdit) {
      roleBadge.textContent = "✍️ Co-editor";
      roleBadge.title = "Modo Edición (Co-editor)";
    } else {
      roleBadge.textContent = "👁️ Lectura";
      roleBadge.title = "Modo Solo Lectura";
    }
  }

  if (editorGroup) editorGroup.classList.toggle("hidden", !canEdit);
  const resetPersonalBtn = document.getElementById("btn-reset-personal-layout");
  if (resetPersonalBtn) {
    resetPersonalBtn.classList.toggle("hidden", !(!isOwner && canEdit && Boolean(getMetadata().hasPersonalLayout)));
  }
  if (editorQuickIcons) editorQuickIcons.classList.toggle("hidden", !canEdit);
  // Punto 7: Bloquear acceso de Lectores a "Administración y Seguridad" incluso en modo local
  if (adminSecuritySection) adminSecuritySection.classList.toggle("hidden", !canEdit);
  document.getElementById("tools-section")?.classList.toggle("hidden", !canEdit);
  if (quickSwitchWrap) quickSwitchWrap.classList.toggle("hidden", !(canEdit && state.demoLoginEnabled));
  if (drawerEditBox) drawerEditBox.classList.toggle("hidden", !canEdit);
  if (touchModeBtn) touchModeBtn.classList.toggle("hidden", !canEdit);

  const isPin = isCurrentUserPin();
  document.getElementById("btn-quick-comment")?.classList.toggle("hidden", isPin);
  document.getElementById("btn-drawer-suggest-comment")?.classList.toggle("hidden", isPin);
  document.getElementById("btn-open-submit-comment")?.classList.toggle("hidden", isPin);
  document.getElementById("sidebar-trees-section")?.classList.toggle("hidden", isPin);

  const pendingCount = (state.pendingApprovals || []).length;
  const pendingComments = (state.readerComments || []).filter((c) => c.status !== "resolved").length;
  if (approvalsBadge) {
    approvalsBadge.textContent = pendingCount;
    approvalsBadge.style.background = pendingCount > 0 ? "#d94b38" : "#e9dfd0";
    approvalsBadge.style.color = pendingCount > 0 ? "#fff" : "var(--ink-primary)";
  }
  if (commentsBadge) {
    commentsBadge.textContent = pendingComments;
    commentsBadge.style.background = pendingComments > 0 ? "#c8963e" : "#e9dfd0";
    commentsBadge.style.color = pendingComments > 0 ? "#fff" : "var(--ink-primary)";
  }
  if (approvalsBtn) {
    approvalsBtn.style.borderColor = pendingCount > 0 ? "#d94b38" : "var(--border-soft)";
  }
  if (hamburgerBadge) {
    hamburgerBadge.classList.toggle("hidden", !canEdit || (pendingCount === 0 && pendingComments === 0));
  }

  renderAuthSelectOptions();
  renderSidebarRoleSwitcher();
}

function renderAuthSelectOptions() {
  const select = document.getElementById("auth-email-select");
  if (!select) return;
  if (Array.isArray(state.demoUsers) && state.demoUsers.length > 0) {
    const roleIcon = (r) => (r === "Propietario" ? "👑" : r === "Co-editor" ? "✍️" : "👁️");
    let html = state.demoUsers
      .map(
        (u) =>
          `<option value="${escapeHTML(u.email)}">${roleIcon(u.role)} ${escapeHTML(u.email)} (${escapeHTML(u.role)})</option>`
      )
      .join("");
    html += `<option value="desconocido@gmail.com">⛔ desconocido@gmail.com (No autorizado)</option>`;
    select.innerHTML = html;
    if (state.demoUsers.some((u) => u.email === state.currentUserEmail)) {
      select.value = state.currentUserEmail;
    }
    return;
  }

  const meta = getMetadata();
  const owner = meta.ownerEmail;
  const coEditors = meta.coEditors || [];
  const viewers = (meta.allowedEmails || []).filter(
    (e) => e.toLowerCase() !== owner.toLowerCase() && !coEditors.some((c) => c.toLowerCase() === e.toLowerCase())
  );

  let html = `<option value="${escapeHTML(owner)}">👑 ${escapeHTML(owner)} (Propietario)</option>`;
  coEditors.forEach((ce) => {
    html += `<option value="${escapeHTML(ce)}">✍️ ${escapeHTML(ce)} (Co-editor)</option>`;
  });
  viewers.forEach((vw) => {
    html += `<option value="${escapeHTML(vw)}">👁️ ${escapeHTML(vw)} (Solo Lectura)</option>`;
  });
  html += `<option value="desconocido@gmail.com">⛔ desconocido@gmail.com (No autorizado)</option>`;
  select.innerHTML = html;
  if ([owner, ...coEditors, ...viewers].includes(state.currentUserEmail)) {
    select.value = state.currentUserEmail;
  }
}

function renderSidebarRoleSwitcher() {
  const sidebarSwitcher = document.getElementById("sidebar-role-switcher");
  if (!sidebarSwitcher) return;
  if (!state.demoLoginEnabled) {
    sidebarSwitcher.replaceChildren();
    return;
  }
  const meta = getMetadata();
  const allUsers = Array.from(new Set([meta.ownerEmail, ...(meta.coEditors || []), ...(meta.allowedEmails || [])]));
  sidebarSwitcher.innerHTML = allUsers
    .map(
      (u) =>
        `<option value="${escapeHTML(u)}" ${u === state.currentUserEmail ? "selected" : ""}>${escapeHTML(getUserRoleLabel(u))} · ${escapeHTML(u)}</option>`
    )
    .join("");
}

async function fetchTreesList() {
  if (!state.authenticated) return;
  try {
    const res = await fetch("/api/trees", { credentials: "same-origin" });
    const json = await res.json();
    if (json.ok && Array.isArray(json.trees)) {
      state.availableTrees = json.trees;
      state.treeAccessMeta = {
        canCreateDirectly: Boolean(json.canCreateDirectly),
        isGoogleAccount: Boolean(json.isGoogleAccount),
        githubRepoUrl: json.githubRepoUrl || "https://github.com/vaniawer/veta-arbol-familiar",
        pendingTreeRequests: Array.isArray(json.pendingTreeRequests) ? json.pendingTreeRequests : [],
        rejectedTreeRequests: Array.isArray(json.rejectedTreeRequests) ? json.rejectedTreeRequests : []
      };
      renderTreeSelector();
    }
  } catch (_) {}
}

function renderTreeSelector() {
  const sel = document.getElementById("sidebar-tree-selector");
  if (!sel) return;
  const list = state.availableTrees.length > 0
    ? state.availableTrees
    : [{ id: state.currentTreeId, name: getMetadata().familyName || "Familia Álvarez – Conti" }];
  sel.innerHTML = list
    .map((t) => {
      const roTag = t.accessType === "cross_tree_readonly" ? " (👁️ Lectura cruzada)" : "";
      return `<option value="${escapeHTML(t.id)}" ${t.id === state.currentTreeId ? "selected" : ""}>🌳 ${escapeHTML(t.name)}${roTag}</option>`;
    })
    .join("");
}

function updateTreeBrandBanner() {
  const meta = getMetadata();
  const titleText = meta.familyName || "Familia Álvarez – Conti";
  const sideEl = document.querySelector(".sidebar-title");
  if (sideEl) sideEl.textContent = titleText;
  document.title = `🌳 ${titleText}`;

  // Reflejar el árbol activo en la URL sin recargar la página
  try {
    const url = new URL(window.location.href);
    if (state.currentTreeId && state.currentTreeId !== "default") {
      url.searchParams.set("tree", state.currentTreeId);
    } else {
      url.searchParams.delete("tree");
    }
    window.history.replaceState(null, "", url.toString());
  } catch (_) {}

  const banner = document.getElementById("cross-tree-banner");
  const bannerText = document.getElementById("cross-tree-banner-text");
  const btnReturn = document.getElementById("btn-return-prev-tree");
  if (banner) {
    const showBanner = Boolean(state.previousTree || meta.crossTreeReadOnly);
    banner.classList.toggle("hidden", !showBanner);
    if (bannerText) {
      bannerText.textContent = meta.crossTreeReadOnly
        ? `👁️ Solo lectura (vínculo familiar) · ${titleText}`
        : `🌳 Árbol actual: ${titleText}`;
    }
    if (btnReturn) {
      btnReturn.classList.toggle("hidden", !state.previousTree);
      if (state.previousTree) btnReturn.textContent = `↩️ Volver a ${state.previousTree.name}`;
    }
  }
}

async function switchToTree(targetTreeId, targetMemberId = "", savePrevious = true) {
  const cleanId = (targetTreeId || "default").trim().toLowerCase();
  if (cleanId === state.currentTreeId && !targetMemberId) return;
  if (savePrevious && cleanId !== state.currentTreeId) {
    state.previousTree = {
      id: state.currentTreeId,
      name: getMetadata().familyName || "Árbol anterior"
    };
  }
  state.currentTreeId = cleanId;
  state.selectedMemberId = null;
  state.focusMemberId = targetMemberId || null;
  closeMemberDrawer();
  await fetchFamilyTree(targetMemberId);
  await fetchTreesList();
  if (targetMemberId && state.members.some((m) => m.id === targetMemberId)) {
    if (state.viewMode === "canvas") flyToMember(targetMemberId);
    else {
      state.focusMemberId = targetMemberId;
      renderFocusView();
      openMemberDrawer(targetMemberId);
    }
  } else {
    fitTreeToScreen(true);
  }
  showToast(`🌳 Árbol cargado: ${getMetadata().familyName || cleanId}`);
}

async function fetchFamilyTree(presetFocusId = null) {
  try {
    const res = await fetch(
      `/api/family?treeId=${encodeURIComponent(state.currentTreeId || "default")}`,
      { credentials: "same-origin" }
    );
    if (!res.ok) {
      const errJson = await res.json().catch(() => ({}));
      if (res.status === 401) {
        state.authenticated = false;
        document.getElementById("auth-modal")?.classList.remove("hidden");
        return;
      }
      if (res.status === 403 && errJson.error) {
        showToast(`⛔ ${errJson.error}`);
        return;
      }
      throw new Error("API local no disponible");
    }
    const data = await res.json();
    state.familyData = data;
    state.members = data.members || [];
    state.pendingApprovals = data.pendingApprovals || [];
    state.historyLog = data.historyLog || [];
    state.readerComments = data.readerComments || [];
    if (presetFocusId && state.members.some((m) => m.id === presetFocusId)) {
      state.focusMemberId = presetFocusId;
    } else if ((!state.focusMemberId || !state.members.some((m) => m.id === state.focusMemberId)) && state.members.length > 0) {
      state.focusMemberId = state.members[0].id;
    }
    ensurePositiveCanvasCoordinates();
    updateTreeBrandBanner();
    renderAll();
  } catch (err) {
    showToast("⚠️ No se pudo cargar el árbol familiar desde el servidor.");
  }
}

function renderAll() {
  renderGenerationBands();
  renderNodes();
  renderConnections();
  renderMinimap();
  renderCompactListView();
  renderFocusView();
  updateMemberCountBadge();
  updateRoleUI();
}

function updateMemberCountBadge() {
  const badge = document.getElementById("member-count-badge");
  if (badge) {
    badge.textContent = `${state.members.length}`;
  }
}

/* ==========================================================================
   ORDENAMIENTO GEOMÉTRICO DEL LIENZO SIN BORRAR PARIENTES NUEVOS
   ========================================================================== */
function getMemberPartnerships(member) {
  if (!member) return [];
  if (Array.isArray(member.partnerships) && member.partnerships.length > 0) {
    return member.partnerships
      .filter((p) => p && p.partnerId)
      .map((p, idx) => ({
        partnerId: p.partnerId,
        order: Number(p.order || idx + 1),
        status: p.status || "current",
        period: p.period || ""
      }));
  }
  if (member.spouseId) {
    return [
      {
        partnerId: member.spouseId,
        order: 1,
        status: "current",
        period: ""
      }
    ];
  }
  return [];
}

function arePartnersLinked(m1, m2) {
  if (!m1 || !m2) return false;
  return (
    getMemberPartnerships(m1).some((p) => p.partnerId === m2.id) ||
    getMemberPartnerships(m2).some((p) => p.partnerId === m1.id)
  );
}

/* ==========================================================================
   NIVELES GENEALÓGICOS DINÁMICOS Y HERMANOS (PUNTOS 22, 23, 27 & 29)
   ========================================================================== */
function getGenerationLabel(gen) {
  const refGen = Number(getMetadata().referenceGeneration ?? 1);
  const gNum = Number.isFinite(Number(gen)) ? Number(gen) : 1;
  const offset = gNum - refGen + 1;
  const key = String(offset);
  if (GENERATION_OFFSET_LABELS[key]) return GENERATION_OFFSET_LABELS[key];
  if (offset < -3) return `Ancestros (${Math.abs(offset)} niveles arriba)`;
  return `Descendientes (${offset} niveles abajo)`;
}

function getMemberSiblings(member) {
  if (!member) return [];
  const myParents = member.parentIds || [];
  const explicitSet = new Set(member.siblingIds || []);
  const results = [];
  const seen = new Set();

  state.members.forEach((other) => {
    if (!other || other.id === member.id || seen.has(other.id)) return;
    const otherParents = other.parentIds || [];
    const sharedCount = myParents.filter((pid) => otherParents.includes(pid)).length;
    const isExplicit = explicitSet.has(other.id) || (other.siblingIds || []).includes(member.id);
    if (sharedCount > 0 || isExplicit) {
      seen.add(other.id);
      const isHalf = sharedCount === 1 && myParents.length === 2 && otherParents.length === 2 && !isExplicit;
      results.push({ member: other, isHalf });
    }
  });
  results.sort((a, b) => compareMembersByBranchAndAge(a.member, b.member));
  return results;
}

function buildDerivedRoleLabel(roleText, partnerships, selfDeathYear = "Presente") {
  const raw = String(roleText || "").trim();
  const re = /^(pareja|ex-pareja|cónyuge|conyuge|viudo\/a|viudo|viuda)\s+(?:\(†\)\s+)?de\s+(.+?)(?:\s*\(\d+ª[^)]*\))?$/i;
  const match = raw.match(re);
  if (!match || !Array.isArray(partnerships) || partnerships.length === 0) return raw;

  const refName = match[2].trim().toLowerCase();
  const byId = Object.fromEntries(state.members.map((m) => [m.id, m]));
  let targetP = partnerships.find((p) => {
    const partner = byId[p.partnerId];
    if (!partner) return false;
    const full = (partner.name || "").trim().toLowerCase();
    const first = full.split(/\s+/)[0] || "";
    return first === refName || full === refName || full.startsWith(refName);
  });
  if (!targetP && partnerships.length === 1) targetP = partnerships[0];
  if (!targetP || !byId[targetP.partnerId]) return raw;

  const partnerFirst = (byId[targetP.partnerId].name || "").trim().split(/\s+/)[0] || match[2].trim();
  const ord = Number(targetP.order || 1);
  const st = targetP.status || "current";
  const ordSuffix = ord > 1 ? ` (${ord}ª ${st === "current" ? "♥" : st === "previous" ? "♡" : "†"})` : "";

  if (st === "previous") return `Ex-pareja de ${partnerFirst}${ordSuffix}`;
  if (st === "deceased") {
    const selfAlive = (selfDeathYear || "Presente") === "Presente";
    return `${selfAlive ? "Viudo/a de" : "Cónyuge (†) de"} ${partnerFirst}${ordSuffix}`;
  }
  return `Pareja de ${partnerFirst}${ordSuffix}`;
}

function ensurePositiveCanvasCoordinates() {
  if (state.members.length === 0) return false;
  const minY = Math.min(...state.members.map((m) => m.y));
  if (minY < 75) {
    const shiftY = 100 - minY;
    state.members.forEach((m) => {
      m.y += shiftY;
    });
    return true;
  }
  return false;
}

function getIdealYForGeneration(targetGen) {
  const sameGen = state.members.filter((m) => Number(m.generation) === Number(targetGen));
  if (sameGen.length > 0) {
    return sameGen[0].y;
  }
  const refMember = state.members[0];
  if (!refMember) return 110 + (targetGen - 1) * 270;
  const diffGen = targetGen - Number(refMember.generation || 1);
  return refMember.y + diffGen * 270;
}

function renderGenerationBands() {
  const container = document.getElementById("gen-bands-layer");
  if (!container) return;

  const gensMap = new Map();
  state.members.forEach((m) => {
    const g = Number(m.generation ?? 1);
    if (!gensMap.has(g)) {
      gensMap.set(g, []);
    }
    gensMap.get(g).push(m.y);
  });

  const sortedGens = Array.from(gensMap.keys()).sort((a, b) => a - b);
  const minX = state.members.length ? Math.min(60, ...state.members.map((m) => m.x - 140)) : 60;
  const maxX = Math.max(minX + 1800, ...state.members.map((m) => m.x + 380));
  const bandWidth = maxX - minX;

  container.innerHTML = sortedGens
    .map((g) => {
      const ys = gensMap.get(g);
      const minY = Math.min(...ys);
      const bandTop = Math.max(16, minY - 58);
      return `
        <div class="gen-band" style="left: ${minX}px; top: ${bandTop}px; width: ${bandWidth}px;">
          <span class="gen-tag">${getGenerationLabel(g)}</span>
        </div>
      `;
    })
    .join("");
}

/* ==========================================================================
   ILUSTRACIONES SVG ULTRALIGERAS (RETRATOS Y FOTOS DE ÉPOCA)
   ========================================================================== */
function renderPortraitSVG(member) {
  if (member && member.avatarUrl) {
    return `<img src="${escapeHTML(member.avatarUrl)}" alt="${escapeHTML(member.name)}" loading="lazy" decoding="async" class="w-full h-full object-cover rounded-full block" />`;
  }
  const bg = escapeHTML(member.avatarColor || "#8C5A3C");
  const initials = escapeHTML(member.avatarInitials || (member.name || "").slice(0, 2).toUpperCase());
  const isElder = Number(member.generation) <= 1;
  const hairColor = isElder ? "#d9d2c5" : "#3d2b1f";

  return `
    <svg viewBox="0 0 80 80" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
      <rect width="80" height="80" fill="${bg}" />
      <circle cx="40" cy="40" r="36" fill="rgba(255,255,255,0.08)" />
      <path d="M14 78 C16 58, 64 58, 66 78 Z" fill="rgba(25,18,14,0.38)" />
      <circle cx="40" cy="34" r="15" fill="#f1d2b6" />
      <path d="M25 32 C25 18, 55 18, 55 32 C52 24, 28 24, 25 32 Z" fill="${hairColor}" />
      <rect x="4" y="4" width="24" height="16" rx="4" fill="rgba(0,0,0,0.32)" />
      <text x="16" y="15" text-anchor="middle" fill="#fff" font-size="9" font-weight="bold" font-family="sans-serif">${initials}</text>
    </svg>
  `;
}

function renderVintagePhotoSVG(photo, member) {
  return `
    <svg viewBox="0 0 400 220" width="100%" height="100%" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="sepia-${escapeHTML(photo.id)}" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#e8d8be" />
          <stop offset="100%" stop-color="#bfa582" />
        </linearGradient>
      </defs>
      <rect width="400" height="220" fill="url(#sepia-${escapeHTML(photo.id)})" />
      <rect x="14" y="14" width="372" height="192" fill="none" stroke="#6e563a" stroke-width="1.5" stroke-dasharray="4 3" />
      <circle cx="135" cy="95" r="26" fill="#7c6244" opacity="0.55" />
      <path d="M90 185 C95 135, 175 135, 180 185 Z" fill="#634c32" opacity="0.65" />
      <rect x="215" y="65" width="120" height="85" rx="6" fill="#8c7150" opacity="0.35" stroke="#5b452d" stroke-width="2" />
      <text x="275" y="105" text-anchor="middle" fill="#473521" font-family="Georgia, serif" font-size="13" font-style="italic">
        Archivo ${escapeHTML(photo.year)}
      </text>
      <text x="275" y="125" text-anchor="middle" fill="#5b452d" font-family="sans-serif" font-size="11" font-weight="bold">
        ${escapeHTML(member.name)}
      </text>
      <text x="26" y="196" fill="#4a3826" font-family="Georgia, serif" font-size="11">
        ☁️ Google Drive · Miniatura optimizada (${escapeHTML(photo.sizeKB || 14)} KB)
      </text>
    </svg>
  `;
}

/* ==========================================================================
   RENDERIZADO DE NODOS Y CURVAS BÉZIER EN EL LIENZO
   ========================================================================== */
function matchesFilter(member) {
  if (state.activeFilter === "all") return true;
  if (state.activeFilter === "paterna") return member.branch === "paterna" || member.branch === "ambas";
  if (state.activeFilter === "materna") return member.branch === "materna" || member.branch === "ambas";
  if (state.activeFilter === "letters") return member.letters && member.letters.length > 0;
  return true;
}

function renderNodes() {
  const layer = document.getElementById("nodes-layer");
  layer.replaceChildren();

  const byId = Object.fromEntries(state.members.map((m) => [m.id, m]));
  const pendingDeleteIds = new Set(
    (state.pendingApprovals || []).filter((r) => (r.type || "delete_member") === "delete_member").map((r) => r.targetMemberId)
  );
  const pendingMediaIds = new Set(
    (state.pendingApprovals || []).filter((r) => r.type && r.type !== "delete_member").map((r) => r.targetMemberId)
  );

  state.members.forEach((member) => {
    const card = document.createElement("div");
    card.className = "family-node";
    if (member.id === state.selectedMemberId) card.classList.add("selected");
    if (!matchesFilter(member)) card.classList.add("dimmed");

    const partnerships = getMemberPartnerships(member);
    const isOnlyExPartner =
      partnerships.length === 1 && partnerships[0].status === "previous";
    const isOnlyDeceasedPartner =
      partnerships.length === 1 &&
      partnerships[0].status === "deceased" &&
      member.deathYear &&
      member.deathYear !== "Presente";

    if (isOnlyExPartner) card.classList.add("is-ex-partner");
    if (isOnlyDeceasedPartner) card.classList.add("is-deceased-partner");

    card.style.left = `${member.x}px`;
    card.style.top = `${member.y}px`;
    card.dataset.id = member.id;

    const lettersCount = (member.letters || []).length;
    const photosCount = (member.photos || []).length;
    const videosCount = (member.videos || []).length;

    let badgesHTML = "";
    if (partnerships.length >= 2) {
      badgesHTML += `<span class="nupcias-pill multi" title="Persona con ${partnerships.length} uniones/nupcias registradas">💍 ${partnerships.length} nupcias</span>`;
    } else if (partnerships.length === 1) {
      const p = partnerships[0];
      const partnerObj = byId[p.partnerId];
      const partnerTotal = partnerObj ? getMemberPartnerships(partnerObj).length : 1;
      const ordPrefix = partnerTotal > 1 || (p.order && p.order > 1) ? `${p.order || 1}ª ` : "";
      if (p.status === "previous") {
        badgesHTML += `<span class="nupcias-pill ex" title="Ex-pareja (${ordPrefix}nupcias)">${ordPrefix}♡ Ex-pareja</span>`;
      } else if (p.status === "deceased") {
        const isDeceasedSelf = member.deathYear && member.deathYear !== "Presente";
        badgesHTML += `<span class="nupcias-pill deceased" title="Unión con cónyuge fallecido/a">${ordPrefix}† ${isDeceasedSelf ? "Cónyuge †" : "Viudo/a"}</span>`;
      } else if (partnerTotal > 1 || (p.order && p.order > 1)) {
        badgesHTML += `<span class="nupcias-pill current" title="Pareja actual en ${p.order || 2}ª nupcias">${p.order || 2}ª ♥ Actual</span>`;
      }
    }

    if (pendingDeleteIds.has(member.id)) {
      badgesHTML += `<span class="media-pill" style="background:#fdeceb;border-color:#f3b7b3;color:#8f2620;">⏳ Baja pendiente</span>`;
    } else if (pendingMediaIds.has(member.id)) {
      badgesHTML += `<span class="media-pill" style="background:#fff4ed;border-color:#f5c2a3;color:#9a3412;">⏳ Archivo en revisión</span>`;
    } else if (lettersCount > 0) {
      badgesHTML += `<span class="media-pill has-voice">✉️ ${lettersCount} · 🔊 Voz</span>`;
    } else {
      badgesHTML += `<span class="media-pill">🔊 Voz</span>`;
    }
    if (photosCount > 0) {
      badgesHTML += `<span class="media-pill">📷 ${photosCount}</span>`;
    }
    if (videosCount > 0) {
      badgesHTML += `<span class="media-pill">🎬 ${videosCount}</span>`;
    }

    card.innerHTML = `
      <div class="node-top">
        <div class="node-avatar">${renderPortraitSVG(member)}</div>
        <div class="node-info">
          <span class="node-role-pill">${escapeHTML(member.role)}</span>
          <div class="node-name" title="${escapeHTML(member.name)}">${escapeHTML(member.name)}</div>
          <div class="node-years">${escapeHTML(formatMemberYearsWithAge(member))}</div>
        </div>
      </div>
      <div class="node-occupation" title="${escapeHTML(member.occupation)}">${escapeHTML(member.occupation)}</div>
      <div class="node-badges">${badgesHTML}</div>
    `;

    layer.appendChild(card);
  });
}

function renderConnections() {
  const svg = document.getElementById("connections-svg");
  const byId = Object.fromEntries(state.members.map((m) => [m.id, m]));
  let pathsHTML = "";

  const drawnUnions = new Set();
  const unionMidpoints = {};

  state.members.forEach((m) => {
    const mParts = getMemberPartnerships(m);
    mParts.forEach((p) => {
      const spouse = byId[p.partnerId];
      if (!spouse) return;

      const pairKey = [m.id, spouse.id].sort().join("--");
      if (drawnUnions.has(pairKey)) return;
      drawnUnions.add(pairKey);

      const spouseParts = getMemberPartnerships(spouse);
      const reciprocal = spouseParts.find((sp) => sp.partnerId === m.id);
      const order = Math.max(Number(p.order || 1), Number(reciprocal?.order || 1));
      const status = p.status || reciprocal?.status || "current";
      const isMultiNupcias = mParts.length > 1 || spouseParts.length > 1 || order > 1;

      const left = m.x <= spouse.x ? m : spouse;
      const right = m.x <= spouse.x ? spouse : m;

      // Detectar si existe otra tarjeta intermedia en la misma fila entre ambos miembros de la pareja
      const hasCardBetween = state.members.some(
        (other) =>
          other.id !== left.id &&
          other.id !== right.id &&
          Math.abs((other.y || 0) - (left.y || 0)) < 80 &&
          other.x > left.x + 40 &&
          other.x < right.x - 40
      );

      let strokeColor = "#b5835a";
      let strokeDash = "";
      let strokeWidth = "2.8";
      let badgeBg = "#fdf0ed";
      let badgeBorder = "#b5835a";
      let badgeInk = "#7c3224";
      let symbol = "♥";

      if (status === "previous") {
        strokeColor = "#8e8276";
        strokeDash = 'stroke-dasharray="5 5"';
        strokeWidth = "2.2";
        badgeBg = "#f2efe9";
        badgeBorder = "#8e8276";
        badgeInk = "#4e463e";
        symbol = "♡";
      } else if (status === "deceased") {
        strokeColor = "#7d6856";
        strokeDash = 'stroke-dasharray="8 4"';
        strokeWidth = "2.3";
        badgeBg = "#efe8df";
        badgeBorder = "#7d6856";
        badgeInk = "#4a3c30";
        symbol = "†";
      }

      const labelText = isMultiNupcias || status !== "current" ? `${order}ª ${symbol}` : symbol;
      const pillWidth = labelText.length > 2 ? 44 : 26;
      const pillHeight = 20;

      let midX, midY;
      let childOriginX, childOriginY;

      if (!hasCardBetween) {
        const x1 = left.x + NODE_WIDTH;
        const y1 = left.y + NODE_HEIGHT / 2;
        const x2 = right.x;
        const y2 = right.y + NODE_HEIGHT / 2;
        midX = (x1 + x2) / 2;
        midY = (y1 + y2) / 2;
        childOriginX = midX;
        childOriginY = midY;

        pathsHTML += `
          <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"
                stroke="${strokeColor}" stroke-width="${strokeWidth}" ${strokeDash} />
        `;
      } else {
        // Si hay una tarjeta en el medio, trazar un arco superior limpio para no cruzar la tarjeta central
        const x1 = left.x + NODE_WIDTH / 2;
        const y1 = left.y;
        const x2 = right.x + NODE_WIDTH / 2;
        const y2 = right.y;
        midX = (x1 + x2) / 2;
        const ctrlY = Math.min(y1, y2) - 48;
        midY = 0.25 * y1 + 0.5 * ctrlY + 0.25 * y2;
        childOriginX = midX;
        childOriginY = Math.max(left.y, right.y) + NODE_HEIGHT / 2;

        pathsHTML += `
          <path d="M ${x1} ${y1} Q ${midX} ${ctrlY} ${x2} ${y2}"
                fill="none" stroke="${strokeColor}" stroke-width="${strokeWidth}" ${strokeDash} />
        `;
      }

      unionMidpoints[pairKey] = { x: childOriginX, y: childOriginY, status };

      // Ubicar el rectángulo redondeado POR ENCIMA de la línea para dejar la línea 100% libre y visible
      const badgeCenterY = midY - 19;
      pathsHTML += `
        <rect x="${midX - pillWidth / 2}" y="${badgeCenterY - pillHeight / 2}" width="${pillWidth}" height="${pillHeight}" rx="6"
              fill="${badgeBg}" stroke="${badgeBorder}" stroke-width="1.5" />
        <text x="${midX}" y="${badgeCenterY + 4}" text-anchor="middle" font-size="11" font-weight="700" fill="${badgeInk}">
          ${labelText}
        </text>
      `;
    });
  });

  state.members.forEach((child) => {
    const parents = (child.parentIds || []).map((pid) => byId[pid]).filter(Boolean);
    if (parents.length === 0) return;

    let originX, originY;
    if (parents.length >= 2) {
      const p1 = parents[0];
      const p2 = parents[1];
      const pairKey = [p1.id, p2.id].sort().join("--");
      if (unionMidpoints[pairKey]) {
        originX = unionMidpoints[pairKey].x;
        originY = unionMidpoints[pairKey].y;
      } else {
        originX = (p1.x + p2.x + NODE_WIDTH) / 2;
        originY = (p1.y + p2.y + NODE_HEIGHT) / 2;
      }
    } else {
      originX = parents[0].x + NODE_WIDTH / 2;
      originY = parents[0].y + NODE_HEIGHT;
    }

    const targetX = child.x + NODE_WIDTH / 2;
    const targetY = child.y;
    const ctrlY = originY + (targetY - originY) * 0.52;

    pathsHTML += `
      <path d="M ${originX} ${originY} C ${originX} ${ctrlY}, ${targetX} ${ctrlY}, ${targetX} ${targetY}"
            fill="none" stroke="#8c6d53" stroke-width="2.4" stroke-linecap="round" opacity="0.82" />
      <circle cx="${originX}" cy="${originY}" r="3.2" fill="#8c6d53" />
      <circle cx="${targetX}" cy="${targetY}" r="4" fill="#8c4f30" />
    `;
  });

  svg.innerHTML = pathsHTML;
}

/* ==========================================================================
   INTERACCIÓN DEL LIENZO TÁCTIL Y ESCRITORIO (PAN DESBLOQUEADO + PINCH ZOOM)
   ========================================================================== */
function updateTouchModeUI() {
  const pillBtn = document.getElementById("btn-toggle-touch-mode");
  const iconEl = document.getElementById("touch-mode-icon");
  const textEl = document.getElementById("touch-mode-text");
  const sbIcon = document.getElementById("sidebar-drag-icon");
  const sbLabel = document.getElementById("sidebar-drag-label");

  const viewsDragLbl = document.getElementById("views-drag-status-label");
  if (state.allowCardDrag) {
    pillBtn?.classList.remove("active-pan");
    pillBtn?.classList.add("active-drag");
    if (iconEl) iconEl.textContent = "✥";
    if (textEl) textEl.textContent = "Mover Tarjetas";
    if (sbIcon) sbIcon.textContent = "✥";
    if (sbLabel) sbLabel.textContent = "Modo: Mover Tarjetas";
    if (viewsDragLbl) viewsDragLbl.textContent = "✥ Modo táctil: Mover Tarjetas";
  } else {
    pillBtn?.classList.add("active-pan");
    pillBtn?.classList.remove("active-drag");
    if (iconEl) iconEl.textContent = "✋";
    if (textEl) textEl.textContent = "Lienzo";
    if (sbIcon) sbIcon.textContent = "✋";
    if (sbLabel) sbLabel.textContent = "Modo: Mover Mapa";
    if (viewsDragLbl) viewsDragLbl.textContent = "✋ Modo táctil: Mover Mapa";
  }
}

function toggleCardDragMode() {
  if (!canCurrentUserEdit()) {
    showToast("👁️ Solo el Propietario y los Co-editores pueden reubicar tarjetas.");
    return;
  }
  state.allowCardDrag = !state.allowCardDrag;
  updateTouchModeUI();
  showToast(
    state.allowCardDrag
      ? "✥ Modo Mover Tarjetas activado: arrastra cualquier familiar para reubicarlo"
      : "✋ Modo Lienzo activado: desliza con 1 dedo en cualquier parte para recorrer el árbol"
  );
}

function updateCanvasTransform(smooth = false) {
  const world = document.getElementById("canvas-world");
  world.style.transition = smooth ? "transform 0.36s cubic-bezier(0.22, 1, 0.36, 1)" : "none";
  world.style.transform = `translate(${state.panX}px, ${state.panY}px) scale(${state.scale})`;

  const label = document.getElementById("zoom-level-label");
  if (label) label.textContent = `${Math.round(state.scale * 100)}%`;

  renderMinimap();
}

function setupCanvasInteractions() {
  const viewport = document.getElementById("canvas-viewport");

  // Botones para alternar entre Modo Lienzo (✋) y Modo Mover Tarjetas (✥)
  document.getElementById("btn-toggle-touch-mode")?.addEventListener("click", () => {
    toggleCardDragMode();
  });
  document.getElementById("btn-sidebar-toggle-drag")?.addEventListener("click", () => {
    toggleCardDragMode();
    closeSidebarMenu();
  });

  // 1) Eventos Pointer (unificados para táctil y mouse - Punto 4 fix propagación)
  viewport.addEventListener("pointerdown", (e) => {
    if (state.isPinching) return;
    if (document.querySelector("dialog[open]")) return;
    if (
      e.target.closest(".canvas-hud-bottom") ||
      e.target.closest(".minimap-card") ||
      e.target.closest(".topbar") ||
      e.target.closest(".member-drawer") ||
      e.target.closest(".sidebar-drawer")
    ) {
      return;
    }

    state.pointerDownClientX = e.clientX;
    state.pointerDownClientY = e.clientY;
    state.nodeMoved = false;

    const cardEl = e.target.closest(".family-node");
    const memberId = cardEl ? cardEl.dataset.id : null;

    // Si tocó una tarjeta Y está activo el modo de arrastrar tarjetas (✥), arrastramos la tarjeta
    if (memberId && state.allowCardDrag && canCurrentUserEdit()) {
      const member = state.members.find((m) => m.id === memberId);
      if (member) {
        state.draggingNodeId = member.id;
        state.tappedNodeId = member.id;
        state.nodeDragOffsetX = (e.clientX - state.panX) / state.scale - member.x;
        state.nodeDragOffsetY = (e.clientY - state.panY) / state.scale - member.y;
        return;
      }
    }

    // Por defecto (✋ Modo Lienzo): arrastrar en CUALQUIER parte de la pantalla (incluso sobre una tarjeta)
    // mueve el lienzo con suavidad, y un toque corto sobre una tarjeta abre su panel deslizable.
    state.tappedNodeId = memberId;
    state.isPanning = true;
    state.panStartX = e.clientX - state.panX;
    state.panStartY = e.clientY - state.panY;
    viewport.classList.add("dragging-canvas");
  });

  window.addEventListener("pointermove", (e) => {
    if (state.isPinching) return;

    const movedDist = Math.hypot(
      e.clientX - state.pointerDownClientX,
      e.clientY - state.pointerDownClientY
    );
    if (movedDist > 8) {
      state.nodeMoved = true;
    }

    if (state.isPanning) {
      state.panX = e.clientX - state.panStartX;
      state.panY = e.clientY - state.panStartY;
      updateCanvasTransform(false);
      return;
    }

    if (state.draggingNodeId) {
      if (!canCurrentUserEdit()) return;
      const member = state.members.find((m) => m.id === state.draggingNodeId);
      if (!member) return;

      const newX = (e.clientX - state.panX) / state.scale - state.nodeDragOffsetX;
      const newY = (e.clientY - state.panY) / state.scale - state.nodeDragOffsetY;

      member.x = Math.max(-6000, Math.min(12000, newX));
      member.y = Math.max(-2000, Math.min(8000, newY));

      const card = document.querySelector(`.family-node[data-id="${member.id}"]`);
      if (card) {
        card.style.left = `${member.x}px`;
        card.style.top = `${member.y}px`;
      }
      if (!state.dragRafId) {
        state.dragRafId = requestAnimationFrame(() => {
          state.dragRafId = null;
          renderGenerationBands();
          renderConnections();
          renderMinimap();
        });
      }
    }
  });

  window.addEventListener("pointerup", () => {
    if (state.isPinching) return;

    const wasMoved = state.nodeMoved;
    const tappedId = state.tappedNodeId;
    const draggedId = state.draggingNodeId;

    if (state.isPanning) {
      state.isPanning = false;
      viewport.classList.remove("dragging-canvas");
    }

    state.draggingNodeId = null;
    state.tappedNodeId = null;
    state.nodeMoved = false;

    if (draggedId && wasMoved && canCurrentUserEdit()) {
      saveNodePositions();
      return;
    }

    // Si fue un toque corto (< 8px) sobre un familiar, abrimos su panel deslizable
    if (tappedId && !wasMoved) {
      openMemberDrawer(tappedId);
    }
  });

  // 2) Soporte nativo Pinch-to-Zoom con 2 dedos para celulares
  viewport.addEventListener(
    "touchstart",
    (e) => {
      if (e.touches.length === 2) {
        e.preventDefault();
        state.isPinching = true;
        state.isPanning = false;
        state.draggingNodeId = null;
        state.tappedNodeId = null;
        viewport.classList.remove("dragging-canvas");

        const t1 = e.touches[0];
        const t2 = e.touches[1];
        state.pinchStartDist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
        state.pinchStartScale = state.scale;

        const rect = viewport.getBoundingClientRect();
        state.pinchMidX = (t1.clientX + t2.clientX) / 2 - rect.left;
        state.pinchMidY = (t1.clientY + t2.clientY) / 2 - rect.top;
      }
    },
    { passive: false }
  );

  viewport.addEventListener(
    "touchmove",
    (e) => {
      if (state.isPinching && e.touches.length === 2) {
        e.preventDefault();
        const t1 = e.touches[0];
        const t2 = e.touches[1];
        const dist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
        if (state.pinchStartDist < 10) return;

        const factor = dist / state.pinchStartDist;
        const newScale = Math.min(1.75, Math.max(0.20, state.pinchStartScale * factor));

        state.panX = state.pinchMidX - ((state.pinchMidX - state.panX) / state.scale) * newScale;
        state.panY = state.pinchMidY - ((state.pinchMidY - state.panY) / state.scale) * newScale;
        state.scale = newScale;

        updateCanvasTransform(false);
      }
    },
    { passive: false }
  );

  viewport.addEventListener("touchend", (e) => {
    if (state.isPinching && e.touches.length < 2) {
      state.isPinching = false;
    }
  });

  // 3) Zoom con rueda del ratón en escritorio
  viewport.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const zoomFactor = e.deltaY < 0 ? 1.09 : 0.91;
      const newScale = Math.min(1.75, Math.max(0.20, state.scale * zoomFactor));

      const rect = viewport.getBoundingClientRect();
      const mouseX = e.clientX - rect.left;
      const mouseY = e.clientY - rect.top;

      state.panX = mouseX - ((mouseX - state.panX) / state.scale) * newScale;
      state.panY = mouseY - ((mouseY - state.panY) / state.scale) * newScale;
      state.scale = newScale;

      updateCanvasTransform(false);
    },
    { passive: false }
  );

  document.getElementById("btn-zoom-in")?.addEventListener("click", () => {
    state.scale = Math.min(1.75, state.scale * 1.16);
    updateCanvasTransform(true);
  });
  document.getElementById("btn-zoom-out")?.addEventListener("click", () => {
    state.scale = Math.max(0.20, state.scale * 0.85);
    updateCanvasTransform(true);
  });
  document.getElementById("btn-zoom-fit")?.addEventListener("click", () => fitTreeToScreen(true));
  document.getElementById("btn-brand-center")?.addEventListener("click", () => fitTreeToScreen(true));
}

async function saveNodePositions() {
  if (!canCurrentUserEdit()) return;
  const positions = {};
  state.members.forEach((m) => {
    positions[m.id] = { x: m.x, y: m.y };
  });
  const json = await apiPost("/api/family/positions", { positions }, { silent: true });
  if (json.ok && json.scope === "personal") {
    getMetadata().hasPersonalLayout = true;
    updateRoleUI();
    showToast("📌 Posición guardada solo en tu vista personal (el orden global del Propietario no cambia)");
  }
}

function fitTreeToScreen(smooth = true) {
  if (state.members.length === 0) return;
  const vw = window.innerWidth;
  const vh = window.innerHeight - 52;

  const minX = Math.min(...state.members.map((m) => m.x)) - 35;
  const maxX = Math.max(...state.members.map((m) => m.x + NODE_WIDTH)) + 35;
  const minY = Math.min(...state.members.map((m) => m.y)) - 45;
  const maxY = Math.max(...state.members.map((m) => m.y + NODE_HEIGHT)) + 45;

  const treeW = maxX - minX;
  const treeH = maxY - minY;

  const scaleX = (vw - 28) / treeW;
  const scaleY = (vh - 70) / treeH;
  state.scale = Math.min(1.0, Math.max(0.20, Math.min(scaleX, scaleY)));

  state.panX = (vw - treeW * state.scale) / 2 - minX * state.scale;
  state.panY = 20 + (vh - 60 - treeH * state.scale) / 2 - minY * state.scale;

  updateCanvasTransform(smooth);
}

function flyToMember(memberId) {
  const member = state.members.find((m) => m.id === memberId);
  if (!member) return;

  const vw = window.innerWidth;
  const vh = window.innerHeight - 52;
  const targetScale = vw < 768 ? 0.82 : 1.0;

  state.scale = targetScale;
  const offsetX = vw > 860 ? -160 : 0;
  const offsetY = vw < 768 ? -110 : 0;

  state.panX = vw / 2 - (member.x + NODE_WIDTH / 2) * state.scale + offsetX;
  state.panY = vh / 2 - (member.y + NODE_HEIGHT / 2) * state.scale + offsetY;

  updateCanvasTransform(true);
  openMemberDrawer(memberId);
}

function renderMinimap() {
  const dotsContainer = document.getElementById("minimap-dots");
  const rectEl = document.getElementById("minimap-viewport-rect");
  if (!dotsContainer || !rectEl) return;

  const mapW = 148;
  const mapH = 82;
  const vpLeft = -state.panX / state.scale;
  const vpTop = -state.panY / state.scale;
  const vpRight = vpLeft + window.innerWidth / state.scale;
  const vpBottom = vpTop + window.innerHeight / state.scale;

  const xs = state.members.map((m) => m.x);
  const ys = state.members.map((m) => m.y);
  const worldMinX = Math.min(0, vpLeft, ...(xs.length ? xs.map((x) => x - 200) : [0]));
  const worldMaxX = Math.max(1650, vpRight, ...(xs.length ? xs.map((x) => x + NODE_WIDTH + 200) : [1650]));
  const worldMinY = Math.min(0, vpTop, ...(ys.length ? ys.map((y) => y - 160) : [0]));
  const worldMaxY = Math.max(950, vpBottom, ...(ys.length ? ys.map((y) => y + NODE_HEIGHT + 180) : [950]));
  const worldW = Math.max(1650, worldMaxX - worldMinX);
  const worldH = Math.max(950, worldMaxY - worldMinY);

  dotsContainer.innerHTML = state.members
    .map((m) => {
      const left = Math.round(((m.x - worldMinX) / worldW) * mapW);
      const top = Math.round(((m.y - worldMinY) / worldH) * mapH);
      const color = m.id === state.selectedMemberId ? "#8c4f30" : "#62564c";
      return `<div class="minimap-dot" style="left:${left}px;top:${top}px;background:${color}"></div>`;
    })
    .join("");

  const vx = Math.max(0, Math.min(mapW, ((vpLeft - worldMinX) / worldW) * mapW));
  const vy = Math.max(0, Math.min(mapH, ((vpTop - worldMinY) / worldH) * mapH));
  const vw = Math.max(8, Math.min(mapW - vx, ((vpRight - vpLeft) / worldW) * mapW));
  const vh = Math.max(6, Math.min(mapH - vy, ((vpBottom - vpTop) / worldH) * mapH));

  rectEl.style.left = `${vx}px`;
  rectEl.style.top = `${vy}px`;
  rectEl.style.width = `${vw}px`;
  rectEl.style.height = `${vh}px`;
}

/* ==========================================================================
   PANEL DESLIZABLE DEL FAMILIAR (CABECERA COMPACTA + 80% MULTIMEDIA)
   ========================================================================== */
function findPendingMediaApprovals(memberId, mediaTypes, mediaId) {
  const types = Array.isArray(mediaTypes) ? mediaTypes : [mediaTypes];
  return (state.pendingApprovals || []).filter(
    (r) =>
      r.targetMemberId === memberId &&
      r.type !== "delete_member" &&
      (types.includes(r.mediaType) || (types.includes("letter") && r.type === "cloud_ocr")) &&
      (r.mediaId === mediaId || r.targetLetterId === mediaId)
  );
}

function findPendingMediaApproval(memberId, mediaType, mediaId) {
  return findPendingMediaApprovals(memberId, [mediaType], mediaId)[0];
}

function renderPendingMediaBannerHTML(req) {
  if (!req) return "";
  const isApproveVideo = req.type === "approve_drive_video";
  const isCloudOcr = req.type === "cloud_ocr";
  const isAudioCloud = isCloudOcr && req.mediaKind === "audio";
  const msg = isApproveVideo
    ? `⏳ <strong>Video "solo Drive" pendiente de autorización</strong> del Propietario.`
    : isAudioCloud
    ? `⏳ <strong>Transcripción de audio solicitada</strong> por <em>${escapeHTML(req.requestedBy)}</em>.`
    : isCloudOcr
    ? `⏳ <strong>OCR IA en la nube solicitado</strong> por <em>${escapeHTML(req.requestedBy)}</em>.`
    : `⏳ <strong>Eliminación pendiente</strong> solicitada por <em>${escapeHTML(req.requestedBy)}</em> (${escapeHTML(req.reason || "")}).`;
  const ownerBtns = isCurrentUserOwner()
    ? `<div style="margin-top:5px;display:flex;gap:6px;flex-wrap:wrap;">
         <button type="button" class="btn-primary text-[11px] py-0.5 px-2" data-inline-approve="${escapeHTML(req.id)}" data-inline-type="${escapeHTML(req.type)}">✅ Aprobar</button>
         <button type="button" class="btn-ghost text-[11px] py-0.5 px-2 bg-white" data-inline-reject="${escapeHTML(req.id)}" data-inline-type="${escapeHTML(req.type)}">❌ Rechazar</button>
       </div>`
    : "";
  return `<div class="media-pending-banner">${msg}${ownerBtns}</div>`;
}

function bindInlineApprovalButtons(container) {
  if (!container) return;
  container.querySelectorAll("[data-inline-approve]").forEach((btn) => {
    btn.addEventListener("click", () => resolveApprovalRequest(btn.dataset.inlineApprove, "approve", btn.dataset.inlineType, btn));
  });
  container.querySelectorAll("[data-inline-reject]").forEach((btn) => {
    btn.addEventListener("click", () => resolveApprovalRequest(btn.dataset.inlineReject, "reject", btn.dataset.inlineType, btn));
  });
}

function openMemberDrawer(memberId) {
  stopVoicePlayback();
  state.selectedMemberId = memberId;
  state.focusMemberId = memberId;
  if (state.viewMode === "canvas") {
    renderNodes();
    renderMinimap();
  } else if (state.viewMode === "focus") {
    renderFocusView();
  }

  const member = state.members.find((m) => m.id === memberId);
  if (!member) return;

  const drawer = document.getElementById("member-drawer");
  const backdrop = document.getElementById("member-drawer-backdrop");
  drawer.classList.remove("hidden");
  backdrop?.classList.remove("hidden");

  document.getElementById("drawer-portrait").innerHTML = renderPortraitSVG(member);
  document.getElementById("drawer-role").textContent = `${member.role} · ${getGenerationLabel(member.generation)}`;
  document.getElementById("drawer-years").textContent = formatMemberYearsWithAge(member);
  document.getElementById("drawer-name").textContent = member.name;
  document.getElementById("drawer-nickname").textContent = `“${member.nickname}” · ${member.occupation}`;

  const bpEl = document.getElementById("bio-birthplace");
  if (bpEl) {
    const placeTxt = (member.birthPlace || "").trim();
    if (placeTxt) {
      const mapsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(placeTxt)}`;
      bpEl.innerHTML = `<a href="${mapsUrl}" target="_blank" rel="noopener noreferrer" class="underline text-terracotta" title="Ver en Google Maps">${escapeHTML(placeTxt)} 📍</a>`;
    } else {
      bpEl.textContent = "—";
    }
  }
  document.getElementById("bio-occupation").textContent = member.occupation || "—";
  document.getElementById("bio-text").textContent = member.bio || "";

  // Punto 28: Si ya tiene 2 padres cargados, ofrecer editar los actuales en lugar de agregar un 3º
  const addParentBtn = document.getElementById("btn-add-parent-to-member");
  if (addParentBtn) {
    const hasMaxParents = (member.parentIds || []).length >= 2;
    addParentBtn.textContent = hasMaxParents ? "✏️ Editar padres" : "⬆️+ Padre";
    addParentBtn.title = hasMaxParents
      ? "Ya tiene 2 padres cargados. Editá los padres actuales."
      : "Añadir Padre/Madre (Nivel superior)";
  }

  // Punto 30: Alerta superior exclusiva para baja de familiar (type === "delete_member")
  const pendingReq = (state.pendingApprovals || []).find(
    (r) => r.targetMemberId === member.id && (r.type || "delete_member") === "delete_member"
  );
  const alertBox = document.getElementById("drawer-pending-delete-alert");
  if (alertBox) {
    if (pendingReq) {
      alertBox.classList.remove("hidden");
      alertBox.innerHTML = `
        ⏳ <strong>Eliminación del familiar en validación:</strong> Solicitada por <em>${escapeHTML(pendingReq.requestedBy)}</em> (${escapeHTML(pendingReq.reason)}).
        ${
          isCurrentUserOwner()
            ? `<div style="margin-top:6px;display:flex;gap:6px;">
                 <button class="btn-primary" style="padding:4px 10px;font-size:11.5px;" id="btn-inline-approve-del">✅ Aprobar</button>
                 <button class="btn-ghost" style="padding:4px 10px;font-size:11.5px;background:#fff;" id="btn-inline-reject-del">❌ Rechazar</button>
               </div>`
            : ""
        }
      `;
      alertBox.querySelector("#btn-inline-approve-del")?.addEventListener("click", () => {
        resolveApprovalRequest(pendingReq.id, "approve", "delete_member");
      });
      alertBox.querySelector("#btn-inline-reject-del")?.addEventListener("click", () => {
        resolveApprovalRequest(pendingReq.id, "reject", "delete_member");
      });
    } else {
      alertBox.classList.add("hidden");
    }
  }

  // Indicadores de aprobación pendiente por apartado (Bio, Voz/Cartas, Fotos, Videos)
  const memberReqs = (state.pendingApprovals || []).filter((r) => r.targetMemberId === member.id);
  document.getElementById("tab-pending-bio")?.classList.toggle(
    "hidden",
    !memberReqs.some((r) => r.type === "delete_media" && r.mediaType === "bio_audio")
  );
  document.getElementById("tab-pending-letters")?.classList.toggle(
    "hidden",
    !memberReqs.some(
      (r) =>
        r.type === "cloud_ocr" ||
        (r.type === "delete_media" && (r.mediaType === "letter" || r.mediaType === "letter_audio"))
    )
  );
  document.getElementById("tab-pending-photos")?.classList.toggle(
    "hidden",
    !memberReqs.some((r) => r.type === "delete_media" && r.mediaType === "photo")
  );
  document.getElementById("tab-pending-videos")?.classList.toggle(
    "hidden",
    !memberReqs.some(
      (r) => (r.type === "delete_media" && r.mediaType === "video") || r.type === "approve_drive_video"
    )
  );

  renderFamilyRelationshipChips(member);

  const milestonesEl = document.getElementById("bio-milestones");
  milestonesEl.innerHTML = (member.milestones || [])
    .map((ms) => `<li><strong>${escapeHTML(ms.year)}:</strong> ${escapeHTML(ms.event)}</li>`)
    .join("");

  const letters = member.letters || [];
  const photos = member.photos || [];
  const videos = member.videos || [];

  document.getElementById("tab-count-letters").textContent = letters.length;
  document.getElementById("tab-count-photos").textContent = photos.length;
  document.getElementById("tab-count-videos").textContent = videos.length;

  updateRoleUI();
  renderMemberBioAudio(member);
  renderMemberLetters(member);
  renderMemberPhotos(member);
  renderMemberVideos(member);
}

function renderMemberBioAudio(member) {
  const container = document.getElementById("bio-audio-container");
  if (!container) return;

  const hasCustomAudio = Boolean(member.bioAudioUrl);
  const bioRefBadge =
    hasCustomAudio && member.bioAudioRefCode
      ? ` <span class="media-ref-code">${escapeHTML(member.bioAudioRefCode)}</span>`
      : "";
  const subtitle = hasCustomAudio
    ? `🎙️ ${escapeHTML(member.bioAudioTitle || "Grabación original en Drive")} (${escapeHTML(member.bioAudioSizeKB || 40)} KB)`
    : `🔊 Voz en español generada desde la biografía`;
  const pendingBioReq = hasCustomAudio ? findPendingMediaApproval(member.id, "bio_audio", "bio") : null;

  const uploadBtnHTML = canCurrentUserEdit()
    ? `<div class="flex items-center gap-1 shrink-0">
         <button type="button" id="btn-upload-bio-audio" class="btn-secondary text-[11px] py-1 px-2.5 whitespace-nowrap">
           🎙️ ${hasCustomAudio ? "Cambiar" : "+ Audio Bio"}
         </button>
         ${hasCustomAudio ? `<button type="button" id="btn-delete-bio-audio" class="btn-ghost text-[11px] py-1 px-2 text-red-200" title="Eliminar audio de biografía">🗑️</button>` : ""}
       </div>`
    : "";

  container.innerHTML = `
    <div class="bio-audio-card">
      <div class="flex items-center gap-2.5 min-w-0">
        <button type="button" id="btn-play-bio-audio" class="btn-play-voice" data-play-bio="${escapeHTML(member.id)}" title="Escuchar biografía">
          ▶
        </button>
        <div class="min-w-0">
          <div class="text-xs font-bold text-white truncate">
            ${hasCustomAudio ? "Audio de Biografía (Real)" : "Escuchar Biografía en Español"}${bioRefBadge}
          </div>
          <div class="text-[11px] text-amber-100/80 truncate">${subtitle}</div>
        </div>
      </div>
      ${uploadBtnHTML}
    </div>
    ${renderPendingMediaBannerHTML(pendingBioReq)}
  `;
  bindInlineApprovalButtons(container);

  container.querySelector("#btn-play-bio-audio")?.addEventListener("click", (e) => {
    const btn = e.currentTarget;
    if (state.speakingLetterId === "bio-voice") {
      stopVoicePlayback();
      return;
    }
    if (hasCustomAudio) {
      playDirectAudioUrl(member.bioAudioUrl, "bio-voice", btn, `🎙️ Reproduciendo audio de ${member.name}`);
    } else {
      speakTextWithMemberVoice(member, [member.bio], "bio-voice", btn);
    }
  });

  container.querySelector("#btn-upload-bio-audio")?.addEventListener("click", () => {
    openUploadModal(member.id, "audio", "bio");
  });

  container.querySelector("#btn-delete-bio-audio")?.addEventListener("click", () => {
    requestOrExecuteMediaDeletion(member, "bio_audio", "bio", member.bioAudioTitle || "Audio de biografía");
  });
}

function closeMemberDrawer() {
  stopVoicePlayback();
  const drawer = document.getElementById("member-drawer");
  const backdrop = document.getElementById("member-drawer-backdrop");
  drawer?.classList.add("hidden");
  backdrop?.classList.add("hidden");
  state.selectedMemberId = null;
  renderNodes();
}

function renderFamilyRelationshipChips(member) {
  const container = document.getElementById("bio-family-links");
  const byId = Object.fromEntries(state.members.map((m) => [m.id, m]));
  const chips = [];

  const partnerships = getMemberPartnerships(member).toSorted(
    (a, b) => (a.order || 1) - (b.order || 1)
  );
  const hasMultipleNupcias = partnerships.length > 1;

  partnerships.forEach((p) => {
    const s = byId[p.partnerId];
    if (!s) return;
    const sParts = getMemberPartnerships(s);
    const showOrder = hasMultipleNupcias || sParts.length > 1 || (p.order && p.order > 1);
    const ordTag = showOrder ? ` (${p.order || 1}ª nupcias)` : "";
    const periodTag = p.period ? ` · ${p.period}` : "";

    if (p.status === "previous") {
      chips.push({
        label: `♡ Ex-pareja${ordTag}: ${s.name}${periodTag}`,
        id: s.id,
        cls: "chip-ex"
      });
    } else if (p.status === "deceased") {
      const isDeceasedPartner = s.deathYear && s.deathYear !== "Presente";
      const roleTxt = isDeceasedPartner ? "Pareja fallecida" : "Cónyuge (viudo/a)";
      chips.push({
        label: `† ${roleTxt}${ordTag}: ${s.name}${periodTag}`,
        id: s.id,
        cls: "chip-deceased"
      });
    } else {
      chips.push({
        label: `♥ Pareja actual${ordTag}: ${s.name}${periodTag}`,
        id: s.id,
        cls: "chip-current"
      });
    }
  });

  (member.parentIds || []).forEach((pid) => {
    if (byId[pid]) chips.push({ label: `⬆️ Padre/Madre: ${byId[pid].name}`, id: pid, cls: "" });
  });

  // Punto 22: Mostrar hermanos y medio hermanos en el panel lateral de la infografía
  getMemberSiblings(member).forEach(({ member: sib, isHalf }) => {
    chips.push({
      label: `↔️ ${isHalf ? "Medio hermano/a" : "Hermano/a"}: ${sib.name}`,
      id: sib.id,
      cls: "chip-sibling"
    });
  });

  state.members
    .filter((m) => (m.parentIds || []).includes(member.id))
    .sort(compareMembersByBranchAndAge)
    .forEach((child) => {
      const coParentId = (child.parentIds || []).find((pid) => pid !== member.id && byId[pid]);
      const coParentTxt = coParentId ? ` (con ${byId[coParentId].name})` : "";
      chips.push({
        label: `⬇️ Hijo/a: ${child.name}${coParentTxt}`,
        id: child.id,
        cls: ""
      });
    });

  const linkedTrees = member.linkedTrees || [];
  const linkedHTML = isCurrentUserPin()
    ? ""
    : linkedTrees
        .map(
          (lt) =>
            `<button class="rel-chip chip-current" data-jump-tree="${escapeHTML(lt.treeId)}" data-jump-member="${escapeHTML(lt.targetMemberId || "")}" title="${escapeHTML(lt.relationNote || "Ir al árbol vinculado")}">🌳 Ir a: ${escapeHTML(lt.treeName || lt.treeId)} →</button>`
        )
        .join("");
  const linkActionBtn =
    canCurrentUserEdit() && state.availableTrees.length > 1
      ? `<button class="rel-chip" id="btn-open-link-tree-for-member" title="Vincular este familiar con otro árbol familiar">🔗 + Vincular otro árbol</button>`
      : "";

  if (chips.length === 0 && !linkedHTML && !linkActionBtn) {
    container.innerHTML = `<span style="font-size:12px;color:var(--ink-muted);">Sin vínculos conectados aún.</span>`;
    return;
  }

  container.innerHTML =
    chips
      .map((c) => `<button class="rel-chip ${escapeHTML(c.cls || "")}" data-target="${escapeHTML(c.id)}">${escapeHTML(c.label)}</button>`)
      .join("") +
    linkedHTML +
    linkActionBtn;

  container.querySelectorAll(".rel-chip[data-target]").forEach((btn) => {
    btn.addEventListener("click", () => flyToMember(btn.dataset.target));
  });

  container.querySelectorAll("[data-jump-tree]").forEach((btn) => {
    btn.addEventListener("click", () => switchToTree(btn.dataset.jumpTree, btn.dataset.jumpMember || "", true));
  });

  container.querySelector("#btn-open-link-tree-for-member")?.addEventListener("click", () => {
    openLinkTreeModal(member);
  });
}

function renderMemberLetters(member) {
  const container = document.getElementById("letters-container");
  const letters = member.letters || [];
  const voice = getMemberVoiceConfig(member);

  const uploadBtnHTML = canCurrentUserEdit()
    ? `<div class="flex gap-1.5 flex-wrap justify-end">
         <button class="btn-secondary text-xs py-1.5 px-2.5" id="btn-upload-letter-audio-inline">🎙️ + Audio</button>
         <button class="btn-primary text-xs py-1.5 px-3" id="btn-upload-letter-inline">📜 + Subir Recuerdo</button>
       </div>`
    : "";

  if (letters.length === 0) {
    container.innerHTML = `
      <div class="bio-story-card" style="text-align:center;">
        <p style="margin-bottom:12px;">Todavía no hay recuerdos (cartas o audios) para <strong>${escapeHTML(member.name)}</strong>, pero su voz en español está lista.</p>
        <div style="display:flex;gap:8px;justify-content:center;flex-wrap:wrap;">
          <button class="btn-secondary" id="btn-listen-bio-voice">🔊 Escuchar biografía en español</button>
          ${canCurrentUserEdit() ? `<button class="btn-primary" id="btn-upload-letter-inline">📜 + Subir Recuerdo (Carta o Audio)</button>` : ""}
        </div>
      </div>
    `;
    container.querySelector("#btn-listen-bio-voice")?.addEventListener("click", () => {
      speakTextWithMemberVoice(member, [member.bio], "bio-voice");
    });
    container.querySelector("#btn-upload-letter-inline")?.addEventListener("click", () => {
      openUploadModal(member.id, "letter");
    });
    return;
  }

  container.innerHTML =
    (canCurrentUserEdit()
      ? `<div style="margin-bottom:10px;display:flex;justify-content:flex-end;">${uploadBtnHTML}</div>`
      : "") +
    letters
      .map((letter) => {
        const bars = Array.from({ length: 24 })
          .map((_, idx) => `<div class="wave-bar" data-bar="${idx}"></div>`)
          .join("");

        const hasCustomAudio = Boolean(letter.customAudioUrl);
        const paragraphs = letter.paragraphs || [];
        const emptyNote =
          letter.documentUrl || letter.externalDocUrl
            ? "📄 Documento adjunto/enlazado disponible arriba."
            : hasCustomAudio && !letter.scanImageUrl
            ? "🎙️ Recuerdo en audio guardado sin transcripción aún."
            : "🖼️ Recuerdo guardado como escaneo visual sin transcripción aún.";
        const paragraphsHTML =
          paragraphs.length > 0
            ? paragraphs.map((p, idx) => `<p data-pidx="${idx}">${escapeHTML(p)}</p>`).join("")
            : `<p style="color:#7c6a58;font-style:italic;font-size:12.5px;">${emptyNote}</p>`;

        const scanImgHTML = letter.scanImageUrl
          ? `<div style="margin-bottom:10px;border-radius:8px;overflow:hidden;border:1px solid #cbbba4;">
               <img src="${escapeHTML(letter.scanImageUrl)}" alt="${escapeHTML(letter.title)}" loading="lazy" decoding="async" style="width:100%;max-height:220px;object-fit:cover;display:block;" />
             </div>`
          : "";

        const docLinksHTML =
          letter.documentUrl || letter.externalDocUrl
            ? `<div class="flex flex-wrap gap-1.5 mb-2.5">
                 ${
                   letter.documentUrl
                     ? `<a href="${escapeHTML(letter.documentUrl)}" target="_blank" rel="noopener noreferrer" class="btn-secondary text-[11px] py-1 px-2.5" style="text-decoration:none;">📄 ${escapeHTML(letter.documentName || "Abrir archivo adjunto")}</a>`
                     : ""
                 }
                 ${
                   letter.externalDocUrl
                     ? `<a href="${escapeHTML(letter.externalDocUrl)}" target="_blank" rel="noopener noreferrer" class="btn-secondary text-[11px] py-1 px-2.5" style="text-decoration:none;">🔗 Abrir documento externo</a>`
                     : ""
                 }
               </div>`
            : "";

        let ocrBadgeHTML = "";
        if (letter.ocrStatus === "approved") {
          ocrBadgeHTML = `<span class="ocr-badge ocr-badge-approved">✅ OCR Aprobado</span>`;
        } else if (letter.ocrStatus === "pending_review") {
          ocrBadgeHTML = `<span class="ocr-badge ocr-badge-pending">⏳ OCR por revisar</span>`;
        } else if (letter.ocrStatus === "image_only") {
          ocrBadgeHTML = `<span class="ocr-badge ocr-badge-manual">🖼️ Solo escaneo</span>`;
        }

        const ocrReviewBtn =
          canCurrentUserEdit() && (letter.scanImageUrl || letter.customAudioUrl || letter.ocrEnabled || letter.ocrStatus === "pending_review")
            ? `<button class="btn-secondary text-[11px] py-1 px-2" data-open-ocr-review="${escapeHTML(letter.id)}">
                 📝 ${letter.ocrStatus === "pending_review" ? "Corregir / Aprobar" : "Editar / Transcribir"}
               </button>`
            : "";

        const attachAudioBtn = canCurrentUserEdit()
          ? `<button class="btn-ghost text-[11px] py-1 px-2" data-attach-audio-letter="${escapeHTML(letter.id)}" title="Subir o grabar audio para esta carta">
               🎙️ Audio
             </button>`
          : "";

        const deleteLetterAudioBtn =
          canCurrentUserEdit() && hasCustomAudio
            ? `<button class="btn-ghost text-[11px] py-1 px-2 text-red-700" data-delete-letter-audio="${escapeHTML(letter.id)}" title="Borrar solo el audio de esta carta">
                 🗑️ Audio
               </button>`
            : "";

        const deleteLetterBtn = canCurrentUserEdit()
          ? `<button class="btn-ghost text-[11px] py-1 px-2 text-red-700" data-delete-letter="${escapeHTML(letter.id)}" title="Eliminar carta (Papelera / Validación del Propietario)">
               🗑️
             </button>`
          : "";

        const pendingLetterReqs = findPendingMediaApprovals(
          member.id,
          ["letter", "letter_audio"],
          letter.id
        );
        const refTagHTML = letter.refCode ? `<span class="media-ref-code">${escapeHTML(letter.refCode)}</span>` : "";

        return `
          <div class="letter-block" data-letter-id="${escapeHTML(letter.id)}">
            <div class="voice-player-box">
              <div class="voice-player-top">
                <button class="btn-play-voice" data-play-letter="${escapeHTML(letter.id)}" title="${hasCustomAudio ? "Reproducir audio original" : "Leer carta en voz alta"}">
                  ▶
                </button>
                <div class="voice-meta">
                  <div class="voice-title">${hasCustomAudio ? `🎙️ Audio original · ${escapeHTML(letter.customAudioTitle || letter.title)}` : `🔊 ${escapeHTML(voice.label)}`}</div>
                  <div class="voice-subtitle">${hasCustomAudio ? `Grabación real en Drive (${escapeHTML(letter.customAudioSizeKB || 35)} KB)${letter.customAudioRefCode ? ` · ${escapeHTML(letter.customAudioRefCode)}` : ""}` : `${escapeHTML(voice.sampleSource)} · Español (${escapeHTML(letter.driveSizeKB || 18)} KB)`}</div>
                </div>
              </div>
              <div class="waveform-bars" id="waveform-${escapeHTML(letter.id)}">
                ${bars}
              </div>
            </div>

            <div class="paper-sheet ${escapeHTML(letter.paperType || "aged-cream")}">
              <div class="paper-header">
                <div>
                  <strong>${escapeHTML(letter.title)}</strong>
                  <div class="paper-date">${escapeHTML(letter.location || "")} · ${escapeHTML(letter.date)} ${refTagHTML}</div>
                </div>
                <div class="flex items-center gap-1 flex-wrap justify-end">
                  ${ocrBadgeHTML}
                  <div class="paper-stamp">Drive</div>
                </div>
              </div>

              ${pendingLetterReqs.map((r) => renderPendingMediaBannerHTML(r)).join("")}
              ${scanImgHTML}
              ${docLinksHTML}

              <div class="paper-paragraphs ${state.cursiveMode ? "cursive-mode" : "print-mode"}"
                   id="paragraphs-${escapeHTML(letter.id)}"
                   style="color: ${escapeHTML(letter.inkColor || "#251e19")}">
                ${paragraphsHTML}
              </div>

              <div class="paper-toolbar">
                <span>☁️ ${escapeHTML(letter.drivePath || "Google Drive del Propietario")}</span>
                <div class="flex items-center gap-1.5 flex-wrap">
                  ${ocrReviewBtn}
                  ${attachAudioBtn}
                  ${deleteLetterAudioBtn}
                  ${deleteLetterBtn}
                  <button class="btn-ghost btn-toggle-font" style="padding:3px 8px;font-size:11px;">
                    ${state.cursiveMode ? "🔤 Imprenta" : "✒️ Manuscrita"}
                  </button>
                </div>
              </div>
            </div>
          </div>
        `;
      })
      .join("");

  container.querySelector("#btn-upload-letter-inline")?.addEventListener("click", () => {
    openUploadModal(member.id, "letter");
  });

  container.querySelector("#btn-upload-letter-audio-inline")?.addEventListener("click", () => {
    openUploadModal(member.id, "audio", `letter:${letters[0]?.id || ""}`);
  });

  container.querySelectorAll("[data-attach-audio-letter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      openUploadModal(member.id, "audio", `letter:${btn.dataset.attachAudioLetter}`);
    });
  });

  container.querySelectorAll("[data-delete-letter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ltr = letters.find((l) => l.id === btn.dataset.deleteLetter);
      if (ltr) requestOrExecuteMediaDeletion(member, "letter", ltr.id, ltr.title || "Carta");
    });
  });

  container.querySelectorAll("[data-delete-letter-audio]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ltr = letters.find((l) => l.id === btn.dataset.deleteLetterAudio);
      if (ltr) requestOrExecuteMediaDeletion(member, "letter_audio", ltr.id, ltr.customAudioTitle || `Audio de ${ltr.title}`);
    });
  });

  container.querySelectorAll("[data-open-ocr-review]").forEach((btn) => {
    btn.addEventListener("click", () => {
      openOcrReviewModal(member.id, btn.dataset.openOcrReview);
    });
  });

  container.querySelectorAll("[data-play-letter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const letterId = btn.dataset.playLetter;
      const letter = letters.find((l) => l.id === letterId);
      if (!letter) return;

      if (state.speakingLetterId === letterId) {
        stopVoicePlayback();
      } else if (letter.customAudioUrl) {
        playDirectAudioUrl(letter.customAudioUrl, letterId, btn, `🎙️ Reproduciendo grabación de ${letter.title}`);
      } else {
        speakLetter(member, letter, btn);
      }
    });
  });

  container.querySelectorAll(".btn-toggle-font").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.cursiveMode = !state.cursiveMode;
      renderMemberLetters(member);
    });
  });
  bindInlineApprovalButtons(container);
}

/* ==========================================================================
   MOTOR DE VOZ EN ESPAÑOL (ARCHIVOS WAV + ESPEAK-NG EN SERVIDOR + FALLBACK)
   ========================================================================== */
function getSpanishBrowserVoice(isFemale = false) {
  if (!("speechSynthesis" in window)) return null;
  const voices = window.speechSynthesis.getVoices() || [];
  const esVoices = voices.filter(
    (v) => (v.lang && v.lang.toLowerCase().startsWith("es")) || /spanish|español/i.test(v.name || "")
  );
  if (esVoices.length === 0) return null;
  const genderRegex = isFemale
    ? /elena|sabina|helena|paulina|m[oó]nica|luciana|laura|sof[ií]a|dalia|valentina|female|mujer/i
    : /tom[aá]s|jorge|ra[uú]l|pablo|diego|carlos|[aá]lvaro|male|hombre/i;
  return (
    esVoices.find((v) => genderRegex.test(v.name || "")) ||
    esVoices.find((v) => v.lang && v.lang.toLowerCase().startsWith("es-ar")) ||
    esVoices.find((v) => v.lang && v.lang.toLowerCase().startsWith("es-419")) ||
    esVoices.find((v) => v.lang && v.lang.toLowerCase().startsWith("es-mx")) ||
    esVoices[0] ||
    null
  );
}

if ("speechSynthesis" in window) {
  window.speechSynthesis.onvoiceschanged = () => getSpanishBrowserVoice();
}

function playSpanishAudioWithFallback(audioUrls, text, onEnded, opts = {}) {
  let idx = 0;
  const runId = state.speechRunId || 0;
  const isFemale = Boolean(opts.isFemale);

  function tryNextUrl() {
    if (runId !== (state.speechRunId || 0)) return;
    if (idx >= audioUrls.length) {
      if ("speechSynthesis" in window) {
        try {
          window.speechSynthesis.cancel();
          const utter = new SpeechSynthesisUtterance(text);
          const esVoice = getSpanishBrowserVoice(isFemale);
          if (esVoice) utter.voice = esVoice;
          utter.lang = esVoice?.lang || "es-419";
          utter.pitch = isFemale ? 1.12 : 0.88;
          utter.rate = 0.96;
          utter.onend = () => {
            if (runId === (state.speechRunId || 0)) onEnded();
          };
          utter.onerror = () => {
            if (runId === (state.speechRunId || 0)) onEnded();
          };
          window.speechSynthesis.speak(utter);
          return;
        } catch (_) {}
      }
      state.speechTimer = setTimeout(() => {
        if (runId === (state.speechRunId || 0)) onEnded();
      }, Math.max(2000, text.length * 60));
      return;
    }

    const url = audioUrls[idx++];
    const audio = new Audio(url);
    state.currentAudio = audio;
    let settled = false;

    const failOnce = () => {
      if (settled || runId !== (state.speechRunId || 0)) return;
      settled = true;
      if (state.currentAudio === audio) state.currentAudio = null;
      tryNextUrl();
    };

    audio.onended = () => {
      if (settled || runId !== (state.speechRunId || 0)) return;
      settled = true;
      if (state.currentAudio === audio) state.currentAudio = null;
      onEnded();
    };

    audio.onerror = failOnce;
    audio.play().catch(failOnce);
  }

  tryNextUrl();
}

function speakLetter(member, letter, playBtn) {
  stopVoicePlayback();

  state.speakingLetterId = letter.id;
  playBtn.textContent = "⏸";

  const waveform = document.getElementById(`waveform-${letter.id}`);
  if (waveform) waveform.classList.add("playing");

  const paragraphsContainer = document.getElementById(`paragraphs-${letter.id}`);
  const pElements = paragraphsContainer ? Array.from(paragraphsContainer.querySelectorAll("p")) : [];
  const paragraphs = letter.paragraphs || [];
  const { espeakVoice, espeakSpeed, espeakPitch, isFemale } = getMemberVoiceConfig(member);

  state.waveInterval = setInterval(() => {
    if (state.speakingLetterId !== letter.id) {
      clearInterval(state.waveInterval);
      state.waveInterval = null;
      return;
    }
    if (waveform) {
      waveform.querySelectorAll(".wave-bar").forEach((bar) => {
        const h = 4 + Math.floor(Math.random() * 16);
        bar.style.height = `${h}px`;
      });
    }
  }, 120);

  let currentIdx = 0;

  function readNextParagraph() {
    if (state.speakingLetterId !== letter.id || currentIdx >= paragraphs.length) {
      stopVoicePlayback();
      return;
    }

    pElements.forEach((el, idx) => {
      el.classList.toggle("speaking-active", idx === currentIdx);
    });
    pElements[currentIdx]?.scrollIntoView({ behavior: "smooth", block: "nearest" });

    const text = paragraphs[currentIdx];
    const dynamicTtsUrl = `/api/tts?text=${encodeURIComponent(text)}&voice=${encodeURIComponent(espeakVoice)}&speed=${espeakSpeed}&pitch=${espeakPitch}`;

    playSpanishAudioWithFallback([dynamicTtsUrl], text, () => {
      if (state.speakingLetterId !== letter.id) return;
      state.speechTimer = setTimeout(() => {
        currentIdx++;
        readNextParagraph();
      }, 280);
    }, { isFemale });
  }

  readNextParagraph();
}

function playDirectAudioUrl(url, playingKey, playBtn, toastMsg = "") {
  stopVoicePlayback();
  state.speakingLetterId = playingKey;
  if (playBtn) playBtn.textContent = "⏸";

  const waveform = document.getElementById(`waveform-${playingKey}`);
  if (waveform) waveform.classList.add("playing");

  if (state.waveInterval) clearInterval(state.waveInterval);
  state.waveInterval = setInterval(() => {
    if (state.speakingLetterId !== playingKey) {
      clearInterval(state.waveInterval);
      state.waveInterval = null;
      return;
    }
    if (waveform) {
      waveform.querySelectorAll(".wave-bar").forEach((bar) => {
        bar.style.height = `${4 + Math.floor(Math.random() * 16)}px`;
      });
    }
  }, 120);

  const audio = new Audio(url);
  audio.setAttribute("playsinline", "true");
  state.currentAudio = audio;

  audio.onended = () => stopVoicePlayback();
  audio.onerror = () => {
    stopVoicePlayback();
    showToast("⚠️ No se pudo reproducir el archivo de audio.");
  };

  if (toastMsg) showToast(toastMsg);
  audio.play().catch(() => {
    stopVoicePlayback();
    showToast("⚠️ Tocá nuevamente para permitir la reproducción de audio.");
  });
}

function speakTextWithMemberVoice(member, paragraphs, tempId, playBtn = null) {
  stopVoicePlayback();
  state.speakingLetterId = tempId;
  if (playBtn) playBtn.textContent = "⏸";
  const { espeakVoice, espeakSpeed, espeakPitch, isFemale } = getMemberVoiceConfig(member);
  const text = paragraphs.join(" ");

  const dynamicTtsUrl = `/api/tts?text=${encodeURIComponent(text)}&voice=${encodeURIComponent(espeakVoice)}&speed=${espeakSpeed}&pitch=${espeakPitch}`;

  showToast(`🔊 Reproduciendo voz en español de ${member.name}...`);
  playSpanishAudioWithFallback([dynamicTtsUrl], text, () => {
    stopVoicePlayback();
  }, { isFemale });
}

function stopVoicePlayback() {
  state.speechRunId = (state.speechRunId || 0) + 1;
  state.speakingLetterId = null;
  if (state.waveInterval) {
    clearInterval(state.waveInterval);
    state.waveInterval = null;
  }
  if (state.speechTimer) {
    clearTimeout(state.speechTimer);
    state.speechTimer = null;
  }
  if (state.currentAudio) {
    try {
      state.currentAudio.onended = null;
      state.currentAudio.onerror = null;
      state.currentAudio.pause();
      state.currentAudio.currentTime = 0;
    } catch (_) {}
    state.currentAudio = null;
  }
  if ("speechSynthesis" in window) {
    try {
      window.speechSynthesis.cancel();
    } catch (_) {}
  }
  document.querySelectorAll(".btn-play-voice").forEach((b) => (b.textContent = "▶"));
  document.querySelectorAll(".waveform-bars").forEach((w) => {
    w.classList.remove("playing");
    w.querySelectorAll(".wave-bar").forEach((bar) => (bar.style.height = "5px"));
  });
  document.querySelectorAll(".speaking-active").forEach((p) => p.classList.remove("speaking-active"));
}

/* ==========================================================================
   FOTOS Y VIDEOS DEL FAMILIAR (GOOGLE DRIVE + SWITCH YOUTUBE OCULTO)
   ========================================================================== */
function renderMemberPhotos(member) {
  const container = document.getElementById("photos-container");
  const photos = member.photos || [];
  const addPhotoBtn = canCurrentUserEdit()
    ? `<div style="margin-bottom:10px;display:flex;justify-content:flex-end;">
         <button class="btn-primary" id="btn-upload-photo-inline">📷 + Subir Foto a Drive</button>
       </div>`
    : "";

  if (photos.length === 0) {
    container.innerHTML = `
      ${addPhotoBtn}
      <p style="color:var(--ink-secondary);font-size:13px;">Aún no hay fotografías en la carpeta de Drive de ${escapeHTML(member.name)}.</p>
    `;
  } else {
    container.innerHTML =
      addPhotoBtn +
      photos
        .map((ph) => {
          const visualContent = ph.imageUrl
            ? `<img src="${escapeHTML(ph.imageUrl)}" alt="${escapeHTML(ph.title)}" loading="lazy" decoding="async" style="width:100%;height:100%;object-fit:cover;display:block;" />`
            : renderVintagePhotoSVG(ph, member);

          const pendingPhotoReq = findPendingMediaApproval(member.id, "photo", ph.id);
          const refTag = ph.refCode ? `<span class="media-ref-code">${escapeHTML(ph.refCode)}</span>` : "";

          return `
            <div class="photo-card">
              <div class="photo-frame photo-card-clickable" data-open-photo="${escapeHTML(ph.id)}" title="Tocar para ver en tamaño completo y hacer zoom">
                ${visualContent}
              </div>
              <div class="photo-meta">
                <span>${escapeHTML(ph.title)}</span>
                <span class="years-badge">${escapeHTML(ph.year)}</span>
              </div>
              <p class="photo-caption">${escapeHTML(ph.caption)}</p>
              ${renderPendingMediaBannerHTML(pendingPhotoReq)}
              <div class="flex flex-wrap items-center justify-between gap-1.5 mt-2 pt-1.5 border-t border-stone-200/80">
                <button type="button" class="btn-secondary text-[11px] py-1 px-2" data-open-photo="${escapeHTML(ph.id)}">
                  🔍 Ver / Zoom
                </button>
                <div class="flex items-center gap-1">
                  ${
                    canCurrentUserEdit() || !isCurrentUserPin()
                      ? `<button type="button" class="btn-ghost text-[11px] py-1 px-2" data-edit-photo="${escapeHTML(ph.id)}">
                    ✏️ Info
                  </button>`
                      : ""
                  }
                  ${
                    canCurrentUserEdit()
                      ? `<button type="button" class="btn-ghost text-[11px] py-1 px-2 text-red-700" data-delete-photo="${escapeHTML(ph.id)}" title="Eliminar fotografía">🗑️</button>`
                      : ""
                  }
                </div>
              </div>
              <div style="margin-top:6px;font-size:11px;color:var(--accent-green);display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                <span>☁️ ${escapeHTML(ph.drivePath || `Drive / Fotos / ${member.name}`)} (${escapeHTML(ph.sizeKB || 15)} KB)</span>
                ${refTag}
              </div>
            </div>
          `;
        })
        .join("");
  }

  container.querySelector("#btn-upload-photo-inline")?.addEventListener("click", () => {
    openUploadModal(member.id, "photo");
  });

  container.querySelectorAll("[data-open-photo]").forEach((el) => {
    el.addEventListener("click", () => openPhotoLightbox(member.id, el.dataset.openPhoto, false));
  });

  container.querySelectorAll("[data-edit-photo]").forEach((el) => {
    el.addEventListener("click", () => {
      const photoId = el.dataset.editPhoto;
      if (canCurrentUserEdit()) {
        openPhotoLightbox(member.id, photoId, true);
      } else {
        const photo = photos.find((p) => p.id === photoId);
        openSubmitCommentModal(member.id, {
          category: "Información de fotografía",
          prefill: photo ? `Sobre la fotografía "${photo.title}" (${photo.year || ""}): ` : ""
        });
      }
    });
  });

  container.querySelectorAll("[data-delete-photo]").forEach((el) => {
    el.addEventListener("click", () => {
      const photo = photos.find((p) => p.id === el.dataset.deletePhoto);
      if (photo) requestOrExecuteMediaDeletion(member, "photo", photo.id, photo.title || "Fotografía");
    });
  });
  bindInlineApprovalButtons(container);
}

/* ==========================================================================
   MODAL 9: VISOR DE FOTOGRAFÍAS CON ZOOM EN TODOS LOS BORDES (PUNTOS 9 & 17)
   ========================================================================== */
function measureLightboxBaseMedia() {
  const stage = document.getElementById("lightbox-stage");
  const media = document.querySelector("#lightbox-media-wrap img, #lightbox-media-wrap svg");
  if (!stage || !media) return;
  const maxW = Math.max(220, stage.clientWidth - 24);
  const maxH = Math.max(180, stage.clientHeight - 24);
  let natW = 800;
  let natH = 440;
  if (media.tagName.toLowerCase() === "img" && media.naturalWidth > 0 && media.naturalHeight > 0) {
    natW = media.naturalWidth;
    natH = media.naturalHeight;
  } else {
    const vb = (media.getAttribute("viewBox") || "").split(/\s+/).map(Number);
    if (vb.length === 4 && vb[2] > 0 && vb[3] > 0) {
      natW = vb[2];
      natH = vb[3];
    }
  }
  const fit = Math.min(maxW / natW, maxH / natH, 1.5);
  state.lightbox.baseW = Math.max(120, Math.round(natW * fit));
  state.lightbox.baseH = Math.max(90, Math.round(natH * fit));
}

function updateLightboxZoom(nextScale) {
  const stage = document.getElementById("lightbox-stage");
  const media = document.querySelector("#lightbox-media-wrap img, #lightbox-media-wrap svg");
  const resetBtn = document.getElementById("btn-lightbox-zoom-reset");
  const clamped = Math.max(1, Math.min(4, Number(nextScale) || 1));

  if (media && (!state.lightbox.baseW || !state.lightbox.baseH)) {
    measureLightboxBaseMedia();
  }

  // Conservar el centro visible del scroll al cambiar de escala (alcanza 100% de bordes superior e izquierdo)
  const prevCenterX = stage ? (stage.scrollLeft + stage.clientWidth / 2) / Math.max(1, stage.scrollWidth) : 0.5;
  const prevCenterY = stage ? (stage.scrollTop + stage.clientHeight / 2) / Math.max(1, stage.scrollHeight) : 0.5;

  state.lightbox.scale = clamped;
  if (media && state.lightbox.baseW && state.lightbox.baseH) {
    media.style.width = `${Math.round(state.lightbox.baseW * clamped)}px`;
    media.style.height = `${Math.round(state.lightbox.baseH * clamped)}px`;
  }
  if (resetBtn) resetBtn.textContent = `${Math.round(clamped * 100)}%`;

  if (stage) {
    if (clamped <= 1.01) {
      stage.scrollLeft = 0;
      stage.scrollTop = 0;
    } else {
      stage.scrollLeft = Math.max(0, Math.round(prevCenterX * stage.scrollWidth - stage.clientWidth / 2));
      stage.scrollTop = Math.max(0, Math.round(prevCenterY * stage.scrollHeight - stage.clientHeight / 2));
    }
  }
}

function openPhotoLightbox(memberId, photoId, openEditor = false) {
  const modal = document.getElementById("modal-photo-lightbox");
  const member = state.members.find((m) => m.id === memberId);
  const photo = member?.photos?.find((p) => p.id === photoId);
  if (!modal || !member || !photo) return;

  state.lightbox.memberId = memberId;
  state.lightbox.photoId = photoId;
  state.lightbox.baseW = 0;
  state.lightbox.baseH = 0;
  state.lightbox.scale = 1;

  document.getElementById("lightbox-photo-title").textContent = `📷 ${photo.title || "Fotografía"}`;
  document.getElementById("lightbox-photo-meta").textContent = `${member.name} · ${photo.year || "Sin año"}`;
  document.getElementById("lightbox-photo-caption").textContent = photo.caption || "";

  const mediaWrap = document.getElementById("lightbox-media-wrap");
  mediaWrap.innerHTML = photo.imageUrl
    ? `<img src="${escapeHTML(photo.imageUrl)}" alt="${escapeHTML(photo.title)}" />`
    : renderVintagePhotoSVG(photo, member);

  const editForm = document.getElementById("form-edit-photo");
  clearFormValidation(editForm);
  document.getElementById("edit-photo-title").value = photo.title || "";
  document.getElementById("edit-photo-year").value = photo.year || "";
  document.getElementById("edit-photo-caption").value = photo.caption || "";
  editForm?.classList.toggle("hidden", !(openEditor && canCurrentUserEdit()));

  const btnEditInfo = document.getElementById("btn-lightbox-edit-info");
  if (btnEditInfo) {
    const showEditOrSuggest = canCurrentUserEdit() || !isCurrentUserPin();
    btnEditInfo.classList.toggle("hidden", !showEditOrSuggest);
    btnEditInfo.textContent = canCurrentUserEdit()
      ? "✏️ Añadir/modificar información"
      : "💬 Sugerir información de esta foto";
  }
  document.getElementById("btn-lightbox-delete-photo")?.classList.toggle("hidden", !canCurrentUserEdit());

  const googleOk = isCurrentUserGoogle();
  document.getElementById("btn-lightbox-download")?.classList.toggle("hidden", !googleOk);
  document.getElementById("lightbox-google-only-hint")?.classList.toggle("hidden", googleOk);

  openModalDialog(modal);

  const imgEl = mediaWrap.querySelector("img");
  const applyInitialFit = () => {
    measureLightboxBaseMedia();
    updateLightboxZoom(1);
  };
  if (imgEl && !imgEl.complete) {
    imgEl.addEventListener("load", applyInitialFit, { once: true });
  } else {
    requestAnimationFrame(applyInitialFit);
  }
}

function setupPhotoLightbox() {
  const modal = document.getElementById("modal-photo-lightbox");
  const stage = document.getElementById("lightbox-stage");
  const editForm = document.getElementById("form-edit-photo");
  if (!modal) return;

  document.getElementById("btn-close-photo-lightbox")?.addEventListener("click", () => closeModalDialog(modal));
  modal.addEventListener("close", () => {
    state.lightbox.dragging = false;
    stage?.classList.remove("is-dragging");
  });
  document.getElementById("btn-lightbox-zoom-in")?.addEventListener("click", () => updateLightboxZoom(state.lightbox.scale + 0.4));
  document.getElementById("btn-lightbox-zoom-out")?.addEventListener("click", () => updateLightboxZoom(state.lightbox.scale - 0.4));
  document.getElementById("btn-lightbox-zoom-reset")?.addEventListener("click", () => updateLightboxZoom(1));

  // Zoom con rueda de ratón + arrastre libre en escritorio para alcanzar todos los bordes
  stage?.addEventListener("wheel", (e) => {
    e.preventDefault();
    updateLightboxZoom(state.lightbox.scale + (e.deltaY < 0 ? 0.25 : -0.25));
  }, { passive: false });

  stage?.addEventListener("mousedown", (e) => {
    if (state.lightbox.scale <= 1.01) return;
    state.lightbox.dragging = true;
    state.lightbox.dragStartX = e.clientX;
    state.lightbox.dragStartY = e.clientY;
    state.lightbox.scrollStartL = stage.scrollLeft;
    state.lightbox.scrollStartT = stage.scrollTop;
    stage.classList.add("is-dragging");
  });

  window.addEventListener("mousemove", (e) => {
    if (!state.lightbox.dragging || !stage) return;
    stage.scrollLeft = state.lightbox.scrollStartL - (e.clientX - state.lightbox.dragStartX);
    stage.scrollTop = state.lightbox.scrollStartT - (e.clientY - state.lightbox.dragStartY);
  });

  window.addEventListener("mouseup", () => {
    if (state.lightbox.dragging) {
      state.lightbox.dragging = false;
      stage?.classList.remove("is-dragging");
    }
  });

  stage?.addEventListener("touchstart", (e) => {
    if (e.touches.length === 2) {
      state.lightbox.pinchStartDist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
      state.lightbox.pinchStartScale = state.lightbox.scale;
    }
  }, { passive: true });

  stage?.addEventListener("touchmove", (e) => {
    if (e.touches.length === 2 && state.lightbox.pinchStartDist > 0) {
      const dist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
      updateLightboxZoom(state.lightbox.pinchStartScale * (dist / state.lightbox.pinchStartDist));
    }
  }, { passive: true });

  document.getElementById("btn-lightbox-delete-photo")?.addEventListener("click", async () => {
    const member = state.members.find((m) => m.id === state.lightbox.memberId);
    const photo = member?.photos?.find((p) => p.id === state.lightbox.photoId);
    if (!member || !photo) return;
    const done = await requestOrExecuteMediaDeletion(member, "photo", photo.id, photo.title || "Fotografía");
    if (done) closeModalDialog(modal);
  });

  document.getElementById("btn-lightbox-edit-info")?.addEventListener("click", () => {
    const member = state.members.find((m) => m.id === state.lightbox.memberId);
    const photo = member?.photos?.find((p) => p.id === state.lightbox.photoId);
    if (!member || !photo) return;
    if (canCurrentUserEdit()) {
      editForm?.classList.toggle("hidden");
      if (!editForm?.classList.contains("hidden")) {
        editForm.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    } else {
      closeModalDialog(modal);
      openSubmitCommentModal(member.id, {
        category: "Información de fotografía",
        prefill: `Sobre la fotografía "${photo.title}" (${photo.year || ""}): `
      });
    }
  });

  document.getElementById("btn-cancel-edit-photo")?.addEventListener("click", () => {
    editForm?.classList.add("hidden");
  });

  editForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!canCurrentUserEdit() || !validateFormVisibly(editForm)) return;
    const title = document.getElementById("edit-photo-title").value.trim();
    const year = document.getElementById("edit-photo-year").value.trim();
    const caption = document.getElementById("edit-photo-caption").value.trim();

    const json = await apiPost("/api/family/update-photo", {
      memberId: state.lightbox.memberId,
      photoId: state.lightbox.photoId,
      title,
      year,
      caption
    });
    if (!json.ok) return;

    const idx = state.members.findIndex((m) => m.id === state.lightbox.memberId);
    if (idx !== -1 && json.member) state.members[idx] = json.member;
    if (json.historyLog) state.historyLog = json.historyLog;

    editForm.classList.add("hidden");
    openPhotoLightbox(state.lightbox.memberId, state.lightbox.photoId, false);
    if (state.selectedMemberId === state.lightbox.memberId) {
      renderMemberPhotos(state.members[idx]);
    }
    showToast("💾 Información de la fotografía actualizada y registrada");
  });

  document.getElementById("btn-lightbox-download")?.addEventListener("click", async () => {
    if (!isCurrentUserGoogle()) {
      showToast("🔒 La descarga original está disponible solo para cuentas de Google.");
      return;
    }
    const { memberId, photoId } = state.lightbox;
    const url = `/api/family/photo-download?treeId=${encodeURIComponent(state.currentTreeId || "default")}&memberId=${encodeURIComponent(memberId)}&photoId=${encodeURIComponent(photoId)}`;
    try {
      const res = await fetch(url, { credentials: "same-origin" });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(`⚠️ ${err.error || "No se pudo descargar la fotografía."}`);
        return;
      }
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const match = cd.match(/filename="([^"]+)"/);
      const fname = match ? match[1] : `foto-${photoId}.jpg`;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      await fetchFamilyTree();
      showToast("⬇️ Fotografía original descargada y registrada en el historial");
    } catch (_) {
      showToast("⚠️ Error de conexión al descargar la fotografía.");
    }
  });
}

function getMobileConnectionInfo() {
  const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
  if (!conn) return { isMobileOrConstrained: false, label: "" };
  const type = String(conn.type || "").toLowerCase();
  const eff = String(conn.effectiveType || "").toLowerCase();
  const saveData = Boolean(conn.saveData);
  const isCellular = type === "cellular";
  const isSlow = ["slow-2g", "2g", "3g"].includes(eff);
  if (isCellular || saveData || isSlow) {
    const reason = saveData
      ? "Ahorro de datos activo"
      : isCellular
      ? `Red móvil (${eff || "datos"})`
      : `Conexión lenta (${eff})`;
    return { isMobileOrConstrained: true, label: reason };
  }
  return { isMobileOrConstrained: false, label: "" };
}

function renderMemberVideos(member) {
  const container = document.getElementById("videos-container");
  const videos = member.videos || [];
  const connInfo = getMobileConnectionInfo();
  const addVideoBtn = canCurrentUserEdit()
    ? `<div style="margin-bottom:10px;display:flex;justify-content:flex-end;">
         <button class="btn-primary" id="btn-upload-video-inline">🎬 + Subir / Enlazar Video</button>
       </div>`
    : "";

  if (videos.length === 0) {
    container.innerHTML = `
      ${addVideoBtn}
      <p style="color:var(--ink-secondary);font-size:13px;">No hay videos familiares registrados para ${escapeHTML(member.name)}.</p>
    `;
  } else {
    container.innerHTML =
      addVideoBtn +
      videos
        .map((v) => {
          const isDriveVideo = v.videoProvider === "gdrive" || Boolean(v.driveVideoId || v.drivePreviewUrl);
          const ytId = v.youtubeUnlistedId || "";
          const isRealYoutube = Boolean(ytId) && !ytId.startsWith("yt-unlisted-");
          const isYoutube = !isDriveVideo && v.uploadedToYoutube !== false && Boolean(ytId || v.uploadedToYoutube);
          const isPendingApproval = v.approvalStatus === "pending";
          const sizeMb = v.sizeKB ? (v.sizeKB / 1024).toFixed(1) : "";
          const sizeTag = sizeMb ? ` · ${sizeMb} MB` : "";

          const sourceBadge = isDriveVideo
            ? `📁 Google Drive (calidad adaptativa)`
            : isYoutube
            ? `🎬 YouTube Oculto (${escapeHTML(isRealYoutube ? ytId : "Enlace pendiente")})`
            : isPendingApproval
            ? `⏳ Esperando aprobación del Propietario${sizeTag}`
            : `💾 Video en servidor${sizeTag}`;

          const mobileWarnHTML = connInfo.isMobileOrConstrained
            ? `<div class="mobile-data-warning">📶 <strong>${escapeHTML(connInfo.label)}:</strong> este video${sizeMb ? ` (~${sizeMb} MB)` : ""} consumirá datos al cargarse.</div>`
            : "";

          let videoPlayerBody = "";
          if (isDriveVideo && (v.drivePreviewUrl || v.driveVideoId)) {
            const driveSrc = v.drivePreviewUrl || `https://drive.google.com/file/d/${v.driveVideoId}/preview`;
            videoPlayerBody = `
              ${mobileWarnHTML}
              <div class="video-screen" id="vscreen-${escapeHTML(v.id)}">
                <div style="font-size:28px;margin-bottom:4px;">📁</div>
                <strong style="font-size:14px;">${escapeHTML(v.title)} (${escapeHTML(v.year)})</strong>
                <p style="font-size:12px;color:#cbbba4;margin-top:4px;max-width:340px;">${escapeHTML(v.description || "Video desde Google Drive (selector de calidad incluido).")}</p>
                <button type="button" class="btn-primary" style="margin-top:10px;" data-embed-video="${escapeHTML(v.id)}" data-embed-src="${escapeHTML(driveSrc)}">
                  ▶ Cargar y ver desde Google Drive
                </button>
              </div>
            `;
          } else if (isRealYoutube) {
            const ytSrc = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(ytId)}?rel=0`;
            videoPlayerBody = `
              ${mobileWarnHTML}
              <div class="video-screen" id="vscreen-${escapeHTML(v.id)}">
                <div style="font-size:28px;margin-bottom:4px;">🎬</div>
                <strong style="font-size:14px;">${escapeHTML(v.title)} (${escapeHTML(v.year)})</strong>
                <p style="font-size:12px;color:#cbbba4;margin-top:4px;max-width:340px;">${escapeHTML(v.description || "")}</p>
                <button type="button" class="btn-primary" style="margin-top:10px;" data-embed-video="${escapeHTML(v.id)}" data-embed-src="${escapeHTML(ytSrc)}">
                  ▶ Cargar y ver en YouTube
                </button>
              </div>
            `;
          } else if (v.videoUrl) {
            const codecLabel = v.videoCodec ? ` (${escapeHTML(v.videoCodec)})` : "";
            const codecWarnHTML = canCurrentUserEdit()
              ? `<div class="codec-warning-note ${v.codecIncompatible ? "" : "hidden"}" id="vcodec-warn-${escapeHTML(v.id)}">⚠️ Códec no compatible con navegadores${codecLabel}. Convertilo a MP4 (H.264) o enlazalo desde Drive/YouTube.</div>`
              : "";
            videoPlayerBody = connInfo.isMobileOrConstrained
              ? `
                ${mobileWarnHTML}
                <div class="video-screen" id="vscreen-${escapeHTML(v.id)}">
                  <div style="font-size:28px;margin-bottom:4px;">💾</div>
                  <strong style="font-size:14px;">${escapeHTML(v.title)} (${escapeHTML(v.year)})</strong>
                  <p style="font-size:12px;color:#cbbba4;margin-top:4px;">Archivo de ${sizeMb || "?"} MB</p>
                  <button type="button" class="btn-primary" style="margin-top:10px;" data-load-local-video="${escapeHTML(v.id)}" data-local-src="${escapeHTML(v.videoUrl)}">
                    ▶ Cargar video (${sizeMb || "?"} MB)
                  </button>
                </div>
                ${codecWarnHTML}
              `
              : `<video data-local-video-id="${escapeHTML(v.id)}" src="${escapeHTML(v.videoUrl)}" controls preload="none" playsinline style="width:100%;max-height:220px;background:#000;"></video>${codecWarnHTML}`;
          } else {
            videoPlayerBody = `
              <div class="video-screen" id="vscreen-${escapeHTML(v.id)}">
                <div style="font-size:30px;margin-bottom:6px;">🎬</div>
                <strong style="font-size:14px;">${escapeHTML(v.title)} (${escapeHTML(v.year)})</strong>
                <p style="font-size:12px;color:#cbbba4;margin-top:4px;max-width:340px;">${escapeHTML(v.description)}</p>
                <span style="font-size:11px;color:#e7d7bf;margin-top:8px;">Usá "Migrar a YT / Drive" para enlazar un video real.</span>
              </div>
            `;
          }

          const pendingVidReq = findPendingMediaApproval(member.id, "video", v.id);
          const refTag = v.refCode ? `<span class="media-ref-code" style="color:#f0dec6;border-color:#6e5b4b;">${escapeHTML(v.refCode)}</span>` : "";
          const migrateBtn =
            canCurrentUserEdit() && ((!isYoutube && !isDriveVideo) || Boolean(v.videoUrl))
              ? `<button type="button" class="btn-secondary text-[11px] py-0.5 px-2" data-migrate-yt="${escapeHTML(v.id)}" title="Enlazar a YouTube Oculto o Google Drive y liberar espacio">🔗 Enlazar YT / Drive</button>`
              : "";

          return `
            <div class="video-card">
              ${videoPlayerBody}
              <div class="video-controls-bar" style="flex-wrap:wrap;gap:6px;">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                  <span>${sourceBadge}</span>
                  ${refTag}
                </div>
                <div class="flex items-center gap-2 flex-wrap">
                  ${migrateBtn}
                  ${
                    canCurrentUserEdit()
                      ? `<button type="button" class="btn-ghost text-[11px] py-0.5 px-2 text-red-300" data-delete-video="${escapeHTML(v.id)}" title="Eliminar video">🗑️</button>`
                      : ""
                  }
                </div>
              </div>
              ${renderPendingMediaBannerHTML(pendingVidReq)}
            </div>
          `;
        })
        .join("");
  }

  container.querySelector("#btn-upload-video-inline")?.addEventListener("click", () => {
    openUploadModal(member.id, "video");
  });

  container.querySelectorAll("[data-embed-video]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const vidId = btn.dataset.embedVideo;
      const src = btn.dataset.embedSrc;
      const screen = document.getElementById(`vscreen-${vidId}`);
      if (screen && src) {
        screen.outerHTML = `<iframe class="video-embed-frame" src="${escapeHTML(src)}" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen loading="lazy"></iframe>`;
      }
    });
  });

  const bindVideoCodecCheck = (videoEl, vidId) => {
    if (!videoEl || !canCurrentUserEdit()) return;
    const showWarn = () => {
      const warnEl = document.getElementById(`vcodec-warn-${vidId}`);
      if (warnEl) warnEl.classList.remove("hidden");
    };
    videoEl.addEventListener("error", showWarn);
    videoEl.addEventListener("loadedmetadata", () => {
      if (videoEl.videoWidth === 0 && Number.isFinite(videoEl.duration) && videoEl.duration > 0) {
        showWarn();
      }
    });
  };

  container.querySelectorAll("video[data-local-video-id]").forEach((vidEl) => {
    bindVideoCodecCheck(vidEl, vidEl.dataset.localVideoId);
  });

  container.querySelectorAll("[data-load-local-video]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const vidId = btn.dataset.loadLocalVideo;
      const src = btn.dataset.localSrc;
      const screen = document.getElementById(`vscreen-${vidId}`);
      if (screen && src) {
        screen.outerHTML = `<video data-local-video-id="${escapeHTML(vidId)}" src="${escapeHTML(src)}" controls autoplay playsinline style="width:100%;max-height:220px;background:#000;"></video>`;
        const newVid = container.querySelector(`video[data-local-video-id="${vidId}"]`);
        bindVideoCodecCheck(newVid, vidId);
      }
    });
  });

  container.querySelectorAll("[data-migrate-yt]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const videoId = btn.dataset.migrateYt;
      const vid = videos.find((v) => v.id === videoId);
      if (!vid) return;
      const ytInput = await askPromptDialog({
        title: "🔗 Enlazar video externo",
        message: `Enlazar "${vid.title}" a YouTube (Oculto) o Google Drive para liberar espacio en el servidor.`,
        label: "Enlace de YouTube o Google Drive (archivo compartido):",
        defaultValue: "",
        placeholder: "https://youtu.be/... o https://drive.google.com/file/d/...",
        inputType: "url",
        confirmText: "Enlazar video"
      });
      if (ytInput === null) return;
      const json = await apiPost("/api/family/migrate-video-youtube", {
        memberId: member.id,
        videoId,
        youtubeUrlOrId: ytInput.trim()
      });
      if (!json.ok || !json.data) return;
      state.familyData = json.data;
      state.members = json.data.members || [];
      state.pendingApprovals = json.data.pendingApprovals || [];
      state.historyLog = json.data.historyLog || [];
      renderAll();
      openMemberDrawer(member.id);
      document.querySelector('.drawer-tab[data-tab="videos"]')?.click();
      showToast("🎬 Video migrado a YouTube Oculto y archivo de Drive enviado a papelera");
    });
  });

  container.querySelectorAll("[data-delete-video]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const vid = videos.find((v) => v.id === btn.dataset.deleteVideo);
      if (vid) requestOrExecuteMediaDeletion(member, "video", vid.id, vid.title || "Video");
    });
  });
  bindInlineApprovalButtons(container);
}

/* ==========================================================================
   VISTA LISTA COMPACTA PARA CELULARES (DINÁMICA POR SUBNIVELES)
   ========================================================================== */
function renderCompactListView() {
  const container = document.getElementById("list-container");
  if (!container) return;

  const gens = Array.from(new Set(state.members.map((m) => Number(m.generation ?? 1)))).sort((a, b) => a - b);

  container.innerHTML = gens
    .map((gen) => {
      const items = state.members
        .filter((m) => Number(m.generation ?? 1) === gen && matchesFilter(m))
        .sort(compareMembersByBranchAndAge)
        .map(
          (m) => `
          <div class="family-node" style="position:static;width:100%;" data-list-member="${escapeHTML(m.id)}">
            <div class="node-top">
              <div class="node-avatar">${renderPortraitSVG(m)}</div>
              <div class="node-info">
                <span class="node-role-pill">${escapeHTML(m.role)}</span>
                <div class="node-name">${escapeHTML(m.name)}</div>
                <div class="node-years">${escapeHTML(formatMemberYearsWithAge(m))}</div>
              </div>
            </div>
            <div class="node-occupation">${escapeHTML(m.occupation)}</div>
          </div>
        `
        )
        .join("");

      return `
        <div class="list-gen-group">
          <div class="list-gen-title">${getGenerationLabel(gen)}</div>
          <div class="list-grid">${items}</div>
        </div>
      `;
    })
    .join("");

  container.querySelectorAll("[data-list-member]").forEach((el) => {
    el.addEventListener("click", () => openMemberDrawer(el.dataset.listMember));
  });
}

/* ==========================================================================
   MODO ADAPTATIVO MÓVIL: FAMILIAR FOCO (INDEPENDIENTE DEL LIENZO - PUNTO 3)
   ========================================================================== */
function renderFocusView() {
  const container = document.getElementById("focus-container");
  if (!container || !state.members || state.members.length === 0) return;

  const byId = Object.fromEntries(state.members.map((m) => [m.id, m]));
  const active =
    byId[state.focusMemberId] ||
    byId[state.selectedMemberId] ||
    state.members[0];
  state.focusMemberId = active.id;

  const parents = (active.parentIds || [])
    .map((pid) => byId[pid])
    .filter(Boolean)
    .sort(compareMembersByBranchAndAge);
  const partnerships = getMemberPartnerships(active)
    .map((p) => ({ ...p, member: byId[p.partnerId] }))
    .filter((p) => Boolean(p.member));
  const children = state.members
    .filter((m) => (m.parentIds || []).includes(active.id))
    .sort(compareMembersByBranchAndAge);
  const siblings = getMemberSiblings(active);

  const miniCardHTML = (m, badgeText = "") => `
    <button type="button" data-focus-target="${escapeHTML(m.id)}"
      class="flex items-center gap-2.5 p-2.5 bg-white border border-stone-300 rounded-xl text-left shadow-sm active:scale-95 transition">
      <div class="w-10 h-10 rounded-full overflow-hidden border border-stone-300 shrink-0">${renderPortraitSVG(m)}</div>
      <div class="min-w-0 flex-1">
        ${badgeText ? `<div class="text-[10px] font-bold text-terracotta truncate">${escapeHTML(badgeText)}</div>` : ""}
        <div class="text-xs font-bold text-stone-900 truncate">${escapeHTML(m.name)}</div>
        <div class="text-[11px] text-stone-500 truncate">${escapeHTML(formatMemberYearsWithAge(m))}</div>
      </div>
    </button>
  `;

  container.innerHTML = `
    <div class="bg-amber-50/90 border border-stone-300 rounded-xl p-2.5 flex items-center justify-between gap-2">
      <div class="text-xs font-bold text-stone-700">🎯 Foco en Familiar · ${getGenerationLabel(Number(active.generation ?? 1))}</div>
      <select id="focus-member-jump" class="border border-stone-300 rounded-lg px-2 py-1 text-xs bg-white max-w-[160px]">
        ${state.members
          .map((m) => `<option value="${escapeHTML(m.id)}" ${m.id === active.id ? "selected" : ""}>${escapeHTML(m.name)}</option>`)
          .join("")}
      </select>
    </div>

    ${
      parents.length > 0
        ? `<div>
             <div class="text-[11px] font-bold uppercase tracking-wider text-stone-500 mb-1.5 px-1">⬆️ Padres</div>
             <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
               ${parents.map((p) => miniCardHTML(p, p.role)).join("")}
             </div>
           </div>`
        : ""
    }

    <div class="bg-white border-2 border-terracotta rounded-2xl p-4 shadow-md space-y-3">
      <div class="flex items-center gap-3">
        <div class="w-16 h-16 rounded-full overflow-hidden border-2 border-stone-300 shrink-0">${renderPortraitSVG(active)}</div>
        <div class="min-w-0 flex-1">
          <span class="role-badge">${escapeHTML(active.role)}</span>
          <h3 class="text-lg font-bold text-stone-900 leading-tight mt-0.5">${escapeHTML(active.name)}</h3>
          <div class="text-xs text-stone-600">${escapeHTML(formatMemberYearsWithAge(active))} · ${escapeHTML(active.birthPlace || "")}</div>
        </div>
      </div>
      <p class="text-xs text-stone-700 line-clamp-3 leading-relaxed">${escapeHTML(active.bio || "")}</p>
      <div class="flex flex-wrap gap-2">
        <button type="button" id="btn-focus-open-drawer" class="btn-primary flex-1 text-xs py-2">
          📜 Abrir Biografía, Recuerdos (${(active.letters || []).length}) y Fotos (${(active.photos || []).length})
        </button>
      </div>
    </div>

    ${
      partnerships.length > 0
        ? `<div>
             <div class="text-[11px] font-bold uppercase tracking-wider text-stone-500 mb-1.5 px-1">💍 Parejas / Nupcias</div>
             <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
               ${partnerships
                 .map((p) => {
                   const st = p.status === "previous" ? "♡ Ex-pareja" : p.status === "deceased" ? "† Fallecida" : "♥ Actual";
                   return miniCardHTML(p.member, `${p.order || 1}ª · ${st}`);
                 })
                 .join("")}
             </div>
           </div>`
        : ""
    }

    ${
      siblings.length > 0
        ? `<div>
             <div class="text-[11px] font-bold uppercase tracking-wider text-stone-500 mb-1.5 px-1">↔️ Hermanos / as</div>
             <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
               ${siblings.map(({ member: s, isHalf }) => miniCardHTML(s, isHalf ? "Medio hermano/a" : s.role)).join("")}
             </div>
           </div>`
        : ""
    }

    ${
      children.length > 0
        ? `<div>
             <div class="text-[11px] font-bold uppercase tracking-wider text-stone-500 mb-1.5 px-1">⬇️ Hijos / Descendientes</div>
             <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
               ${children.map((c) => miniCardHTML(c, c.role)).join("")}
             </div>
           </div>`
        : ""
    }
  `;

  container.querySelector("#focus-member-jump")?.addEventListener("change", (e) => {
    state.focusMemberId = e.target.value;
    renderFocusView();
  });

  container.querySelector("#btn-focus-open-drawer")?.addEventListener("click", () => {
    openMemberDrawer(active.id);
  });

  container.querySelectorAll("[data-focus-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.focusMemberId = btn.dataset.focusTarget;
      renderFocusView();
    });
  });
}

function switchViewMode(mode) {
  state.viewMode = mode;
  const btnFocus = document.getElementById("btn-view-focus");
  const btnCanvas = document.getElementById("btn-view-canvas");
  const btnList = document.getElementById("btn-view-list");
  const focusView = document.getElementById("focus-viewport");
  const canvasView = document.getElementById("canvas-viewport");
  const listView = document.getElementById("list-viewport");

  btnFocus?.classList.toggle("active", mode === "focus");
  btnCanvas?.classList.toggle("active", mode === "canvas");
  btnList?.classList.toggle("active", mode === "list");

  focusView?.classList.toggle("hidden", mode !== "focus");
  canvasView?.classList.toggle("hidden", mode !== "canvas");
  listView?.classList.toggle("hidden", mode !== "list");

  // Sincronizar botón móvil y segundo menú lateral de vistas (Punto 19)
  const activeIcon = document.getElementById("btn-views-active-icon");
  if (activeIcon) activeIcon.textContent = mode === "focus" ? "🎯" : mode === "list" ? "📱" : "🗺️";
  document.querySelectorAll("[data-drawer-view]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.drawerView === mode);
  });

  if (mode === "focus") renderFocusView();
  else if (mode === "list") renderCompactListView();
  else {
    renderNodes();
    renderMinimap();
  }
}

/* ==========================================================================
   PUNTO 19: SEGUNDO MENÚ LATERAL EXCLUSIVO PARA VISTAS
   ========================================================================== */
function openViewsDrawer() {
  closeSidebarMenu();
  document.getElementById("views-drawer")?.classList.remove("hidden");
  document.getElementById("views-backdrop")?.classList.remove("hidden");
}

function closeViewsDrawer() {
  document.getElementById("views-drawer")?.classList.add("hidden");
  document.getElementById("views-backdrop")?.classList.add("hidden");
}

function setupViewsDrawer() {
  document.getElementById("btn-open-views-drawer")?.addEventListener("click", openViewsDrawer);
  document.getElementById("btn-close-views-drawer")?.addEventListener("click", closeViewsDrawer);
  document.getElementById("views-backdrop")?.addEventListener("click", closeViewsDrawer);

  document.querySelectorAll("[data-drawer-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchViewMode(btn.dataset.drawerView);
      closeViewsDrawer();
    });
  });

  document.getElementById("btn-views-fit-tree")?.addEventListener("click", () => {
    if (state.viewMode !== "canvas") switchViewMode("canvas");
    fitTreeToScreen(true);
    closeViewsDrawer();
  });

  document.getElementById("btn-views-toggle-drag")?.addEventListener("click", () => {
    toggleCardDragMode();
    closeViewsDrawer();
  });
}

/* ==========================================================================
   PUNTO 20: GESTIÓN MULTI-ÁRBOL Y VÍNCULOS ENTRE FAMILIAS
   ========================================================================== */
function openLinkTreeModal(member) {
  const modal = document.getElementById("modal-link-tree");
  const select = document.getElementById("link-tree-target-select");
  const form = document.getElementById("form-link-tree");
  if (!modal || !select) return;
  clearFormValidation(form);

  const others = state.availableTrees.filter((t) => t.id !== state.currentTreeId);
  if (others.length === 0) {
    showToast("🌳 Creá primero otro árbol familiar desde el menú ☰ para poder vincularlo.");
    return;
  }
  document.getElementById("link-tree-member-id").value = member.id;
  document.getElementById("link-tree-member-label").textContent = `Vincular a ${member.name} con otro árbol familiar:`;
  select.innerHTML = others.map((t) => `<option value="${escapeHTML(t.id)}">🌳 ${escapeHTML(t.name)}</option>`).join("");
  document.getElementById("link-tree-note").value = "";
  openModalDialog(modal);
}

function setupMultiTreeUI() {
  document.getElementById("sidebar-tree-selector")?.addEventListener("change", (e) => {
    closeSidebarMenu();
    switchToTree(e.target.value, "", true);
  });

  document.getElementById("btn-return-prev-tree")?.addEventListener("click", () => {
    if (!state.previousTree) return;
    const prevId = state.previousTree.id;
    state.previousTree = null;
    switchToTree(prevId, "", false);
  });

  const newTreeModal = document.getElementById("modal-new-tree");
  const newTreeForm = document.getElementById("form-new-tree");
  const guardBanner = document.getElementById("new-tree-guard-banner");
  const approvalNote = document.getElementById("new-tree-approval-note");
  const submitTreeBtn = document.getElementById("btn-submit-new-tree");

  document.getElementById("btn-open-new-tree-modal")?.addEventListener("click", async () => {
    closeSidebarMenu();
    await fetchTreesList();
    clearFormValidation(newTreeForm);
    newTreeForm?.reset();

    const meta = state.treeAccessMeta || {};
    const repoUrl = meta.githubRepoUrl || "https://github.com/vaniawer/veta-arbol-familiar";
    const rejected = Array.isArray(meta.rejectedTreeRequests) ? meta.rejectedTreeRequests : [];

    if (!meta.isGoogleAccount) {
      if (guardBanner) {
        guardBanner.classList.remove("hidden");
        guardBanner.innerHTML = `
          <div>🔒 <strong>Cuenta de Google requerida:</strong> los invitados con Código/PIN no pueden crear nuevos árboles en este servidor.</div>
          <div>Si querés crear tu propio árbol familiar gratis e independiente, podés instalar el proyecto desde GitHub:</div>
          <div><a href="${escapeHTML(repoUrl)}" target="_blank" rel="noopener noreferrer" class="underline font-bold text-terracotta">🐙 Abrir repositorio en GitHub ↗</a></div>
        `;
      }
      newTreeForm?.classList.add("hidden");
      approvalNote?.classList.add("hidden");
    } else {
      newTreeForm?.classList.remove("hidden");
      if (rejected.length > 0 && guardBanner) {
        guardBanner.classList.remove("hidden");
        guardBanner.innerHTML = `
          <div>⚠️ Tu solicitud anterior para <strong>${escapeHTML(rejected[0].treeName || "nuevo árbol")}</strong> fue rechazada por el administrador del servidor.</div>
          <div>Podés desplegar tu propia instancia siguiendo los pasos del repositorio oficial: <a href="${escapeHTML(repoUrl)}" target="_blank" rel="noopener noreferrer" class="underline font-bold text-terracotta">🐙 Ir a GitHub ↗</a></div>
        `;
      } else {
        guardBanner?.classList.add("hidden");
      }
      approvalNote?.classList.toggle("hidden", Boolean(meta.canCreateDirectly));
      if (submitTreeBtn) {
        submitTreeBtn.textContent = meta.canCreateDirectly ? "🌳 Crear Árbol" : "📩 Solicitar Nuevo Árbol";
      }
    }

    openModalDialog(newTreeModal);
  });
  document.getElementById("btn-close-new-tree")?.addEventListener("click", () => closeModalDialog(newTreeModal));
  document.getElementById("btn-cancel-new-tree")?.addEventListener("click", () => closeModalDialog(newTreeModal));

  newTreeForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const birthInput = document.getElementById("new-tree-founder-birth");
    const valid = validateFormVisibly(newTreeForm, [
      {
        el: birthInput,
        ok: !isFutureBirthDate(birthInput?.value || ""),
        msg: "La fecha de nacimiento no puede ser posterior a la fecha actual."
      }
    ]);
    if (!valid) return;

    const json = await apiPost("/api/trees", {
      name: document.getElementById("new-tree-name").value.trim(),
      founderName: document.getElementById("new-tree-founder-name").value.trim(),
      founderBirthYear: birthInput.value.trim(),
      founderRole: document.getElementById("new-tree-founder-role").value.trim() || "Fundador/a"
    });
    if (!json.ok) return;

    if (json.status === "pending_approval") {
      closeModalDialog(newTreeModal);
      await fetchTreesList();
      showToast("📩 Solicitud enviada al Propietario del servidor para su aprobación.");
      return;
    }

    if (!json.tree) return;
    closeModalDialog(newTreeModal);
    await switchToTree(json.tree.id, "", true);
    showToast(`🌳 Árbol '${json.tree.name}' creado correctamente`);
  });

  const linkModal = document.getElementById("modal-link-tree");
  const linkForm = document.getElementById("form-link-tree");
  document.getElementById("btn-close-link-tree")?.addEventListener("click", () => closeModalDialog(linkModal));
  document.getElementById("btn-cancel-link-tree")?.addEventListener("click", () => closeModalDialog(linkModal));

  linkForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!validateFormVisibly(linkForm)) return;
    const memberId = document.getElementById("link-tree-member-id").value;
    const targetTreeId = document.getElementById("link-tree-target-select").value;
    const relationNote = document.getElementById("link-tree-note").value.trim();

    const json = await apiPost("/api/family/link-tree", { memberId, targetTreeId, relationNote });
    if (!json.ok) return;

    if (json.members) state.members = json.members;
    if (json.historyLog) state.historyLog = json.historyLog;
    closeModalDialog(linkModal);
    renderAll();
    if (state.selectedMemberId === memberId) openMemberDrawer(memberId);
    showToast("🔗 Árbol familiar vinculado correctamente");
  });
}

/* ==========================================================================
   MENÚ HAMBURGUESA LATERAL (☰), BARRA COMPACTA, BUSCADOR Y LOGIN
   ========================================================================== */
function getThemeStorageKey(userEmail = state.currentUserEmail) {
  const clean = String(userEmail || "anon").trim().toLowerCase() || "anon";
  return `arbol_theme_v1:${clean}`;
}

function applyCanvasTheme(themeObj) {
  const mode = ["system", "light", "dark", "custom"].includes(themeObj?.mode) ? themeObj.mode : "system";
  const customColor = /^#[0-9a-fA-F]{6}$/.test(String(themeObj?.customColor || ""))
    ? String(themeObj.customColor).toLowerCase()
    : "#f4efe6";
  state.canvasTheme = { mode, customColor };

  const metaScheme = document.querySelector('meta[name="color-scheme"]');
  document.body.setAttribute("data-canvas-theme", mode);
  if (mode === "custom") {
    const r = parseInt(customColor.slice(1, 3), 16);
    const g = parseInt(customColor.slice(3, 5), 16);
    const b = parseInt(customColor.slice(5, 7), 16);
    const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
    const isDarkCustom = lum < 0.52;
    const resolvedScheme = isDarkCustom ? "dark" : "light";
    if (metaScheme) metaScheme.content = resolvedScheme;
    document.documentElement.dataset.colorScheme = resolvedScheme;
    document.body.style.setProperty("--custom-canvas-bg", customColor);
    document.body.style.setProperty("--custom-canvas-dot", isDarkCustom ? "rgba(255,255,255,0.22)" : "rgba(37,30,25,0.22)");
    document.body.style.setProperty("--custom-band-bg", isDarkCustom ? "rgba(25,20,17,0.75)" : "rgba(255,253,249,0.82)");
    document.body.style.setProperty("--custom-band-border", isDarkCustom ? "rgba(255,255,255,0.25)" : "rgba(37,30,25,0.22)");
    document.body.style.setProperty("--custom-band-ink", isDarkCustom ? "#f4efe6" : "#251e19");
  } else {
    if (mode === "system") {
      if (metaScheme) metaScheme.content = "light dark";
      delete document.documentElement.dataset.colorScheme;
    } else {
      if (metaScheme) metaScheme.content = mode;
      document.documentElement.dataset.colorScheme = mode;
    }
    document.body.style.removeProperty("--custom-canvas-bg");
    document.body.style.removeProperty("--custom-canvas-dot");
    document.body.style.removeProperty("--custom-band-bg");
    document.body.style.removeProperty("--custom-band-border");
    document.body.style.removeProperty("--custom-band-ink");
  }

  document.querySelectorAll("[data-canvas-theme-btn]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.canvasThemeBtn === mode);
  });
  const customWrap = document.getElementById("canvas-custom-color-wrap");
  const colorInput = document.getElementById("canvas-custom-color-input");
  if (customWrap) customWrap.classList.toggle("hidden", mode !== "custom");
  if (colorInput && colorInput.value.toLowerCase() !== customColor) {
    colorInput.value = customColor;
  }
}

function loadCanvasThemeForCurrentUser(serverTheme = null) {
  let localTheme = null;
  try {
    const raw = localStorage.getItem(getThemeStorageKey());
    if (raw) localTheme = JSON.parse(raw);
  } catch (_) {}
  const chosen = serverTheme && serverTheme.mode ? serverTheme : localTheme || { mode: "system", customColor: "#f4efe6" };
  applyCanvasTheme(chosen);
  try {
    localStorage.setItem(getThemeStorageKey(), JSON.stringify(state.canvasTheme));
  } catch (_) {}
}

async function saveCanvasTheme(mode, customColor = state.canvasTheme.customColor) {
  applyCanvasTheme({ mode, customColor });
  try {
    localStorage.setItem(getThemeStorageKey(), JSON.stringify(state.canvasTheme));
  } catch (_) {}
  if (state.authenticated) {
    await apiPost("/api/session/theme", state.canvasTheme, { silent: true });
  }
}

function setupCanvasThemeUI() {
  document.querySelectorAll("[data-canvas-theme-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const nextMode = btn.dataset.canvasThemeBtn || "system";
      saveCanvasTheme(nextMode, state.canvasTheme.customColor);
      const label =
        nextMode === "dark"
          ? "Oscuro"
          : nextMode === "light"
          ? "Claro"
          : nextMode === "custom"
          ? "Personalizado"
          : "Automático (Sistema)";
      showToast(`🎨 Tema visual: ${label} (solo para tu usuario)`);
    });
  });

  const colorInput = document.getElementById("canvas-custom-color-input");
  colorInput?.addEventListener("input", (e) => {
    applyCanvasTheme({ mode: "custom", customColor: e.target.value });
  });
  colorInput?.addEventListener("change", (e) => {
    saveCanvasTheme("custom", e.target.value);
    showToast("🎨 Color personalizado del lienzo guardado");
  });
}

function openSidebarMenu() {
  document.getElementById("sidebar-menu")?.classList.remove("hidden");
  document.getElementById("sidebar-backdrop")?.classList.remove("hidden");
}

function closeSidebarMenu() {
  document.getElementById("sidebar-menu")?.classList.add("hidden");
  document.getElementById("sidebar-backdrop")?.classList.add("hidden");
}

function loadGoogleGisScript() {
  if (window.google?.accounts?.id) return Promise.resolve(true);
  if (state.gisScriptPromise) return state.gisScriptPromise;
  state.gisScriptPromise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = () => resolve(true);
    script.onerror = () => {
      state.gisScriptPromise = null;
      reject(new Error("No se pudo cargar Google Identity Services."));
    };
    document.head.appendChild(script);
  });
  return state.gisScriptPromise;
}

async function handleGoogleCredentialResponse(response) {
  const errorBox = document.getElementById("auth-error");
  const modal = document.getElementById("auth-modal");
  const credential = response?.credential || "";
  if (!credential) return;
  try {
    const res = await fetch("/api/session/google", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ credential, treeId: state.currentTreeId || "default" })
    });
    const json = await res.json().catch(() => ({ ok: false }));
    if (!res.ok || !json.ok) {
      if (errorBox) {
        errorBox.textContent = `⚠️ ${json.error || "No se pudo validar tu cuenta de Google."}`;
        errorBox.classList.remove("hidden");
      }
      return;
    }
    errorBox?.classList.add("hidden");
    state.authenticated = true;
    state.currentUserEmail = json.userEmail;
    state.currentDisplayName = json.displayName || "";
    state.currentAccessRole = json.role || null;
    if (json.treeId && json.treeId !== state.currentTreeId) {
      state.currentTreeId = json.treeId;
      const url = new URL(window.location.href);
      url.searchParams.set("tree", json.treeId);
      window.history.replaceState({}, "", url.toString());
    }
    loadCanvasThemeForCurrentUser(json.theme || null);
    document.getElementById("btn-logout-session")?.classList.remove("hidden");
    modal?.classList.add("hidden");
    await fetchFamilyTree();
    await fetchTreesList();
    updateRoleUI();
    fitTreeToScreen(false);
    showToast(`🌐 Sesión iniciada: ${json.userEmail} (${getUserRoleLabel(json.userEmail)})`);
  } catch (_) {
    if (errorBox) {
      errorBox.textContent = "⚠️ Sin conexión con el servidor al validar Google.";
      errorBox.classList.remove("hidden");
    }
  }
}

async function mountGoogleSignInButton() {
  const gisBox = document.getElementById("auth-google-gis-box");
  const container = document.getElementById("google-signin-btn-container");
  const statusEl = document.getElementById("google-signin-status");
  if (!gisBox || !container || !state.googleClientId) {
    gisBox?.classList.add("hidden");
    return;
  }
  gisBox.classList.remove("hidden");
  if (statusEl) statusEl.textContent = "Cargando botón seguro de Google...";
  try {
    await loadGoogleGisScript();
    if (!window.google?.accounts?.id) throw new Error("GIS no disponible");
    window.google.accounts.id.initialize({
      client_id: state.googleClientId,
      callback: handleGoogleCredentialResponse
    });
    container.replaceChildren();
    window.google.accounts.id.renderButton(container, {
      theme: "outline",
      size: "large",
      text: "continue_with",
      shape: "rectangular",
      locale: "es"
    });
    if (statusEl) statusEl.textContent = "";
  } catch (_) {
    if (statusEl) {
      statusEl.textContent = "Sin conexión con Google. Si ya tenés PIN familiar, usá la pestaña Código / PIN.";
    }
  }
}

async function initSessionAndLoadTree() {
  try {
    const res = await fetch(
      `/api/session/me?treeId=${encodeURIComponent(state.currentTreeId || "default")}`,
      { credentials: "same-origin" }
    );
    const json = await res.json();
    state.demoLoginEnabled = Boolean(json.demoLoginEnabled);
    state.demoUsers = Array.isArray(json.demoUsers) ? json.demoUsers : [];
    state.googleClientId = json.googleClientId || "";

    const bugLink = document.getElementById("sidebar-bug-report-link");
    const bugUrl = json.bugReportUrl || json.projectContactUrl;
    if (bugLink && bugUrl) {
      bugLink.href = bugUrl;
      if (bugUrl.startsWith("mailto:")) {
        bugLink.removeAttribute("target");
        bugLink.removeAttribute("rel");
      }
    }
    const ghLink = document.getElementById("sidebar-github-link");
    if (ghLink && json.githubRepoUrl) {
      ghLink.href = json.githubRepoUrl;
    }
    const contactSec = document.getElementById("sidebar-contact-section");
    const contactLinksEl = document.getElementById("sidebar-contact-links");
    if (contactSec && contactLinksEl) {
      const contacts = Array.isArray(json.ownerContacts) ? json.ownerContacts : [];
      if (contacts.length === 0) {
        contactSec.classList.add("hidden");
        contactLinksEl.replaceChildren();
      } else {
        const iconFor = (t) => (t === "email" ? "✉️" : t === "telegram" ? "✈️" : "💬");
        contactLinksEl.innerHTML = contacts
          .map((c) => {
            const href = String(c.href || "#");
            const isExternal = !href.startsWith("mailto:");
            const attrs = isExternal ? `target="_blank" rel="noopener noreferrer"` : "";
            return `
              <a href="${escapeHTML(href)}" ${attrs} class="sidebar-link-btn" style="text-decoration:none;">
                <span class="truncate">${iconFor(c.type)} ${escapeHTML(c.label)}: ${escapeHTML(c.value)}</span>
                <span class="sa-arrow">↗</span>
              </a>
            `;
          })
          .join("");
        contactSec.classList.remove("hidden");
      }
    }

    const authTitle = document.querySelector("#auth-modal h1");
    if (authTitle && json.familyName) authTitle.textContent = json.familyName;

    const tabGoogle = document.getElementById("btn-auth-tab-google");
    const tabCode = document.getElementById("btn-auth-tab-code");
    const panelGoogle = document.getElementById("auth-panel-google");
    const panelCode = document.getElementById("auth-panel-code");
    const demoBox = document.getElementById("auth-demo-box");
    const gisBox = document.getElementById("auth-google-gis-box");
    const hasGoogleMethod = state.demoLoginEnabled || Boolean(state.googleClientId);

    if (state.demoLoginEnabled) {
      demoBox?.classList.remove("hidden");
    } else {
      demoBox?.classList.add("hidden");
    }
    if (state.googleClientId) {
      gisBox?.classList.remove("hidden");
    } else {
      gisBox?.classList.add("hidden");
    }

    if (!hasGoogleMethod) {
      tabGoogle?.classList.add("hidden");
      panelGoogle?.classList.add("hidden");
      panelCode?.classList.remove("hidden");
      if (tabCode) tabCode.className = "flex-1 py-1.5 px-2 rounded-md text-xs font-bold bg-white shadow-sm text-stone-800 border border-stone-200";
    } else {
      tabGoogle?.classList.remove("hidden");
    }

    const btnLogout = document.getElementById("btn-logout-session");
    if (json.authenticated) {
      state.authenticated = true;
      state.currentUserEmail = json.userEmail;
      state.currentDisplayName = json.displayName || "";
      state.currentAccessRole = json.role || null;
      if (json.isPinGuest && json.pinTreeId) {
        state.currentTreeId = json.pinTreeId;
      }
      loadCanvasThemeForCurrentUser(json.theme || null);
      document.getElementById("auth-modal")?.classList.add("hidden");
      btnLogout?.classList.remove("hidden");
      await fetchFamilyTree();
      await fetchTreesList();
    } else {
      state.authenticated = false;
      state.currentUserEmail = "";
      state.currentDisplayName = "";
      state.currentAccessRole = null;
      applyCanvasTheme({ mode: "system", customColor: "#f4efe6" });
      btnLogout?.classList.add("hidden");
      renderAuthSelectOptions();
      if (state.googleClientId) mountGoogleSignInButton();
      document.getElementById("auth-modal")?.classList.remove("hidden");
    }
  } catch (_) {
    renderAuthSelectOptions();
  }
}

async function switchDemoAccount(email) {
  try {
    const res = await fetch("/api/session/demo", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, treeId: state.currentTreeId || "default" })
    });
    const json = await res.json().catch(() => ({ ok: false }));
    if (!res.ok || !json.ok) {
      return { ok: false, error: json.error || "Esta cuenta no figura en la Lista Blanca familiar." };
    }
    state.authenticated = true;
    state.currentUserEmail = json.userEmail;
    state.currentDisplayName = "";
    state.currentAccessRole = json.role || null;
    loadCanvasThemeForCurrentUser(json.theme || null);
    document.getElementById("btn-logout-session")?.classList.remove("hidden");
    await fetchFamilyTree();
    await fetchTreesList();
    updateRoleUI();
    return { ok: true, userEmail: json.userEmail, role: json.role };
  } catch (_) {
    return { ok: false, error: "Sin conexión con el servidor." };
  }
}

async function checkUrlInviteCode() {
  const params = new URLSearchParams(window.location.search);
  const codeParam = (params.get("codigo") || "").trim().toUpperCase();
  if (!codeParam) return;
  try {
    const res = await fetch("/api/family/auth-code", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: codeParam, name: "Familiar Invitado", treeId: state.currentTreeId || "default" })
    });
    const json = await res.json();
    if (json.ok) {
      state.authenticated = true;
      state.currentUserEmail = json.sessionId;
      state.currentDisplayName = json.displayName;
      state.currentAccessRole = json.role;
      loadCanvasThemeForCurrentUser(json.theme || null);
      document.getElementById("auth-modal")?.classList.add("hidden");
      document.getElementById("btn-logout-session")?.classList.remove("hidden");
      showToast(`🔑 Ingresaste con código ${codeParam} (${json.role})`);
    }
  } catch (_) {}
}

function setupAuthEvents() {
  const modal = document.getElementById("auth-modal");
  const select = document.getElementById("auth-email-select");
  const btnLogin = document.getElementById("btn-google-login");
  const errorBox = document.getElementById("auth-error");
  const userChip = document.getElementById("user-chip");
  const btnOpenAuth = document.getElementById("btn-open-auth-modal");
  const btnLogout = document.getElementById("btn-logout-session");
  const sidebarSwitcher = document.getElementById("sidebar-role-switcher");

  // Pestañas Google vs Código PIN (Punto 8)
  const tabGoogle = document.getElementById("btn-auth-tab-google");
  const tabCode = document.getElementById("btn-auth-tab-code");
  const panelGoogle = document.getElementById("auth-panel-google");
  const panelCode = document.getElementById("auth-panel-code");

  tabGoogle?.addEventListener("click", () => {
    panelGoogle?.classList.remove("hidden");
    panelCode?.classList.add("hidden");
    tabGoogle.className = "flex-1 py-1.5 px-2 rounded-md text-xs font-bold bg-white shadow-sm text-stone-800 border border-stone-200";
    tabCode.className = "flex-1 py-1.5 px-2 rounded-md text-xs font-bold text-stone-600";
  });

  tabCode?.addEventListener("click", () => {
    panelCode?.classList.remove("hidden");
    panelGoogle?.classList.add("hidden");
    tabCode.className = "flex-1 py-1.5 px-2 rounded-md text-xs font-bold bg-white shadow-sm text-stone-800 border border-stone-200";
    tabGoogle.className = "flex-1 py-1.5 px-2 rounded-md text-xs font-bold text-stone-600";
  });

  document.getElementById("auth-panel-code")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const name = document.getElementById("auth-code-name")?.value.trim() || "Familiar Invitado";
    const code = (document.getElementById("auth-code-pin")?.value || "").trim().toUpperCase();
    const codeErr = document.getElementById("auth-code-error");

    if (!code) {
      if (codeErr) {
        codeErr.textContent = "⚠️ Ingresá un código o PIN familiar.";
        codeErr.classList.remove("hidden");
      }
      return;
    }

    try {
      const res = await fetch("/api/family/auth-code", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, name, treeId: state.currentTreeId || "default" })
      });
      const json = await res.json();
      if (json.ok) {
        codeErr?.classList.add("hidden");
        state.authenticated = true;
        state.currentUserEmail = json.sessionId;
        state.currentDisplayName = json.displayName || name;
        state.currentAccessRole = json.role;
        loadCanvasThemeForCurrentUser(json.theme || null);
        btnLogout?.classList.remove("hidden");
        modal.classList.add("hidden");
        await fetchFamilyTree();
        await fetchTreesList();
        updateRoleUI();
        fitTreeToScreen(false);
        showToast(`🔓 Bienvenido/a ${name} (${json.role})`);
      } else if (codeErr) {
        codeErr.textContent = `⚠️ ${json.error || "Código inválido"}`;
        codeErr.classList.remove("hidden");
      }
    } catch (_) {
      if (codeErr) {
        codeErr.textContent = "⚠️ No se pudo conectar con el servidor para verificar el código.";
        codeErr.classList.remove("hidden");
      }
    }
  });

  btnLogin?.addEventListener("click", async () => {
    const email = select.value;
    const res = await switchDemoAccount(email);
    if (!res.ok) {
      if (errorBox) {
        errorBox.textContent = `⚠️ ${res.error}`;
        errorBox.classList.remove("hidden");
      }
      return;
    }
    errorBox?.classList.add("hidden");
    modal.classList.add("hidden");
    fitTreeToScreen(false);
    showToast(`Sesión: ${res.userEmail} (${getUserRoleLabel(res.userEmail)})`);
  });

  btnLogout?.addEventListener("click", async () => {
    try {
      await fetch("/api/session/logout", { method: "POST", credentials: "same-origin" });
    } catch (_) {}
    window.google?.accounts?.id?.disableAutoSelect?.();
    state.authenticated = false;
    state.currentUserEmail = "";
    state.currentDisplayName = "";
    state.currentAccessRole = null;
    state.familyData = null;
    state.members = [];
    state.pendingApprovals = [];
    state.historyLog = [];
    state.readerComments = [];
    applyCanvasTheme({ mode: "system", customColor: "#f4efe6" });
    btnLogout.classList.add("hidden");
    renderAll();
    renderAuthSelectOptions();
    if (state.googleClientId) mountGoogleSignInButton();
    modal?.classList.remove("hidden");
    showToast("🚪 Sesión cerrada");
  });

  userChip?.addEventListener("click", () => {
    closeSidebarMenu();
    renderAuthSelectOptions();
    if (state.googleClientId) mountGoogleSignInButton();
    modal.classList.remove("hidden");
  });

  btnOpenAuth?.addEventListener("click", () => {
    closeSidebarMenu();
    renderAuthSelectOptions();
    if (state.googleClientId) mountGoogleSignInButton();
    modal.classList.remove("hidden");
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.authenticated && modal && !modal.classList.contains("hidden")) {
      modal.classList.add("hidden");
    }
  });

  sidebarSwitcher?.addEventListener("change", async () => {
    const res = await switchDemoAccount(sidebarSwitcher.value);
    if (!res.ok) {
      showToast(`⚠️ ${res.error}`);
      return;
    }
    if (state.selectedMemberId) openMemberDrawer(state.selectedMemberId);
    showToast(`Rol cambiado a ${getUserRoleLabel(state.currentUserEmail)}`);
  });
}

function setupSidebarAndToolbarEvents() {
  // Abrir y cerrar Menú Hamburguesa (☰)
  document.getElementById("btn-open-sidebar")?.addEventListener("click", openSidebarMenu);
  document.getElementById("btn-close-sidebar")?.addEventListener("click", closeSidebarMenu);
  document.getElementById("sidebar-backdrop")?.addEventListener("click", closeSidebarMenu);

  // Filtros de Ramas dentro del Menú Hamburguesa
  document.querySelectorAll(".sidebar-filter-btn[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".sidebar-filter-btn[data-filter]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.activeFilter = btn.dataset.filter;
      renderNodes();
      renderCompactListView();
      closeSidebarMenu();
      showToast(`🌿 Filtro aplicado: ${btn.textContent.trim()}`);
    });
  });

  // Conmutador de 3 vistas: Foco Móvil / Lienzo / Lista
  document.getElementById("btn-view-focus")?.addEventListener("click", () => switchViewMode("focus"));
  document.getElementById("btn-view-canvas")?.addEventListener("click", () => switchViewMode("canvas"));
  document.getElementById("btn-view-list")?.addEventListener("click", () => switchViewMode("list"));

  // Botones de acción rápida en la barra superior (con stopPropagation - Punto 4)
  document.getElementById("btn-quick-add-member")?.addEventListener("click", (e) => {
    e.stopPropagation();
    openMemberModal({ mode: "create" });
  });
  document.getElementById("btn-quick-upload")?.addEventListener("click", (e) => {
    e.stopPropagation();
    openUploadModal(state.selectedMemberId || "abuelo-pat", "photo");
  });

  // Buscador siempre accesible en la barra superior
  const searchInput = document.getElementById("search-input");
  const clearBtn = document.getElementById("btn-clear-search");
  const resultsBox = document.getElementById("search-results");

  searchInput?.addEventListener("input", () => {
    const q = searchInput.value.trim().toLowerCase();
    clearBtn?.classList.toggle("hidden", !q);
    if (!q) {
      resultsBox.classList.add("hidden");
      return;
    }
    const matches = state.members.filter(
      (m) =>
        m.name.toLowerCase().includes(q) ||
        m.role.toLowerCase().includes(q) ||
        (m.occupation || "").toLowerCase().includes(q) ||
        (m.birthPlace || "").toLowerCase().includes(q)
    );

    if (matches.length === 0) {
      resultsBox.innerHTML = `<div class="search-item">Sin resultados</div>`;
    } else {
      resultsBox.innerHTML = matches
        .map(
          (m) => `
          <div class="search-item" data-search-id="${escapeHTML(m.id)}">
            <strong>${escapeHTML(m.name)}</strong>
            <span style="color:var(--ink-muted);font-size:11.5px;">${escapeHTML(m.role)}</span>
          </div>
        `
        )
        .join("");
    }
    resultsBox.classList.remove("hidden");

    resultsBox.querySelectorAll("[data-search-id]").forEach((item) => {
      item.addEventListener("click", () => {
        const id = item.dataset.searchId;
        resultsBox.classList.add("hidden");
        searchInput.value = "";
        clearBtn?.classList.add("hidden");
        if (state.viewMode === "canvas") {
          flyToMember(id);
        } else if (state.viewMode === "focus") {
          state.focusMemberId = id;
          renderFocusView();
        } else {
          openMemberDrawer(id);
        }
      });
    });
  });

  clearBtn?.addEventListener("click", () => {
    searchInput.value = "";
    clearBtn.classList.add("hidden");
    resultsBox.classList.add("hidden");
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-box")) {
      resultsBox?.classList.add("hidden");
    }
  });

  // Botón ↺ Ordenar Tablero: Alinea todos los parientes actuales SIN borrar ninguno
  document.getElementById("btn-reset-layout")?.addEventListener("click", async () => {
    closeSidebarMenu();
    if (!canCurrentUserEdit()) return;
    const json = await apiPost("/api/family/tidy", {});
    if (!json.ok || !json.data) return;
    state.familyData = json.data;
    state.members = json.data.members || state.members;
    state.historyLog = json.data.historyLog || state.historyLog;
    renderAll();
    fitTreeToScreen(true);
    showToast(
      json.scope === "personal"
        ? `✨ ${state.members.length} familiares ordenados en tu vista personal`
        : `✨ ${state.members.length} familiares alineados sin borrar datos`
    );
  });

  // Punto 24: Permitir al Co-editor volver al orden global del Propietario
  document.getElementById("btn-reset-personal-layout")?.addEventListener("click", async () => {
    closeSidebarMenu();
    if (!canCurrentUserEdit()) return;
    const json = await apiPost("/api/family/positions", { resetPersonalLayout: true });
    if (!json.ok || !json.data) return;
    state.familyData = json.data;
    state.members = json.data.members || state.members;
    renderAll();
    fitTreeToScreen(true);
    showToast("↺ Vista restablecida al orden global del Propietario");
  });
}

function setupDrawerEvents() {
  document.getElementById("btn-close-drawer")?.addEventListener("click", closeMemberDrawer);
  document.getElementById("member-drawer-backdrop")?.addEventListener("click", closeMemberDrawer);

  document.querySelectorAll(".drawer-tab").forEach((tabBtn) => {
    tabBtn.addEventListener("click", () => {
      stopVoicePlayback();
      const tabName = tabBtn.dataset.tab;
      document.querySelectorAll(".drawer-tab").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));

      tabBtn.classList.add("active");
      tabBtn.setAttribute("aria-selected", "true");
      tabBtn.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
      document.getElementById(`tab-panel-${tabName}`)?.classList.add("active");
    });
  });

  // Botón Eliminar Familiar (Directo para Propietario, o Solicitud de Validación para Co-editor)
  document.getElementById("btn-delete-current-member")?.addEventListener("click", async () => {
    const member = state.members.find((m) => m.id === state.selectedMemberId);
    if (!member) return;
    await requestOrExecuteMemberDeletion(member);
  });
}

/* ==========================================================================
   MODAL 1: GESTIÓN DE PERMISOS RESPONSIVA CON BOTONES DE ÍCONO (✏️, ⬆️, ⬇️, 🗑️)
   ========================================================================== */
function setupPermissionsModal() {
  const modal = document.getElementById("modal-permissions");
  const btnOpen = document.getElementById("btn-open-permissions");
  const btnClose = document.getElementById("btn-close-permissions-modal");
  const formCoEditor = document.getElementById("form-add-coeditor");
  const formViewer = document.getElementById("form-add-viewer");
  const quickSwitcher = document.getElementById("quick-role-switcher");

  btnOpen?.addEventListener("click", async () => {
    if (!canCurrentUserEdit()) {
      showToast("⛔ El panel de Administración y Seguridad es exclusivo para Editores.");
      return;
    }
    closeSidebarMenu();
    try {
      const res = await fetch(
        `/api/family/access-codes?treeId=${encodeURIComponent(state.currentTreeId || "default")}`,
        { credentials: "same-origin" }
      );
      const json = await res.json();
      if (json.ok && Array.isArray(json.accessCodes)) {
        getMetadata().accessCodes = json.accessCodes;
      }
    } catch (_) {}
    renderPermissionsModalContent();
    openModalDialog(modal);
  });

  const formAccessCode = document.getElementById("form-add-access-code");
  formAccessCode?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!canCurrentUserEdit() || !validateFormVisibly(formAccessCode)) return;
    const label = document.getElementById("input-new-code-label").value.trim();
    const code = document.getElementById("input-new-code-pin").value.trim().toUpperCase();
    const role = "Lector";
    const days = Number(document.getElementById("input-new-code-days")?.value || 30);

    const json = await apiPost("/api/family/access-codes", { action: "create", code, label, role, days });
    if (!json.ok) return;
    getMetadata().accessCodes = json.accessCodes;
    if (json.historyLog) state.historyLog = json.historyLog;
    formAccessCode.reset();
    renderPermissionsModalContent();
    showToast(`🔑 Código ${code} creado (vigencia ${days} días)`);
  });

  btnClose?.addEventListener("click", () => closeModalDialog(modal));

  quickSwitcher?.addEventListener("change", async () => {
    const res = await switchDemoAccount(quickSwitcher.value);
    if (!res.ok) {
      showToast(`⚠️ ${res.error}`);
      return;
    }
    renderPermissionsModalContent();
    if (state.selectedMemberId) openMemberDrawer(state.selectedMemberId);
    showToast(`Vista: ${state.currentUserEmail} (${getUserRoleLabel(state.currentUserEmail)})`);
  });

  formCoEditor?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!isCurrentUserOwner()) {
      showToast("⛔ Solo el Propietario Único puede añadir co-editores.");
      return;
    }
    if (!validateFormVisibly(formCoEditor)) return;
    const input = document.getElementById("input-new-coeditor");
    const newEmail = input.value.trim().toLowerCase();

    const meta = getMetadata();
    if (newEmail === meta.ownerEmail.toLowerCase()) {
      showToast("Ese correo ya es el propietario.");
      return;
    }
    if (!meta.coEditors.includes(newEmail)) meta.coEditors.push(newEmail);
    if (!meta.allowedEmails.includes(newEmail)) meta.allowedEmails.push(newEmail);

    await syncPermissionsWithServer(`Añadió a ${newEmail} como Co-editor`);
    input.value = "";
    renderPermissionsModalContent();
    updateRoleUI();
    showToast(`✍️ ${newEmail} añadido como Co-editor`);
  });

  formViewer?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!canCurrentUserEdit()) {
      showToast("⛔ Solo el Propietario y Co-editores pueden añadir lectores.");
      return;
    }
    if (!validateFormVisibly(formViewer)) return;
    const input = document.getElementById("input-new-viewer");
    const newEmail = input.value.trim().toLowerCase();

    const meta = getMetadata();
    if (!meta.allowedEmails.includes(newEmail)) meta.allowedEmails.push(newEmail);

    await syncPermissionsWithServer(`Añadió a ${newEmail} como Familiar Lector`);
    input.value = "";
    renderPermissionsModalContent();
    updateRoleUI();
    showToast(`👁️ ${newEmail} añadido como Lector`);
  });
}

function renderPermissionsModalContent() {
  const meta = getMetadata();
  const isOwner = isCurrentUserOwner();
  const canEditViewers = canCurrentUserEdit();
  document.getElementById("perm-owner-email").textContent = meta.ownerEmail;

  const switcher = document.getElementById("quick-role-switcher");
  const switchBox = switcher?.closest(".perm-switch-box");
  if (switchBox) switchBox.classList.toggle("hidden", !state.demoLoginEnabled);
  if (switcher && state.demoLoginEnabled) {
    const allUsers = Array.from(new Set([meta.ownerEmail, ...(meta.coEditors || []), ...(meta.allowedEmails || [])]));
    switcher.innerHTML = allUsers
      .map(
        (u) =>
          `<option value="${escapeHTML(u)}" ${u === state.currentUserEmail ? "selected" : ""}>${escapeHTML(getUserRoleLabel(u))} · ${escapeHTML(u)}</option>`
      )
      .join("");
  }

  const formCoEditor = document.getElementById("form-add-coeditor");
  const formViewer = document.getElementById("form-add-viewer");
  if (formCoEditor) formCoEditor.classList.toggle("hidden", !isOwner);
  if (formViewer) formViewer.classList.toggle("hidden", !canEditViewers);

  // Lista de Co-editores con botones de íconos compactos para móviles
  const coList = document.getElementById("coeditors-list");
  if ((meta.coEditors || []).length === 0) {
    coList.innerHTML = `<div style="font-size:12px;color:var(--ink-muted);">No hay co-editores designados.</div>`;
  } else {
    coList.innerHTML = meta.coEditors
      .map(
        (ce) => `
        <div class="perm-item">
          <div class="perm-email-cell" title="${escapeHTML(ce)}">✍️ <strong>${escapeHTML(ce)}</strong></div>
          <div class="perm-actions-cell">
            ${
              isOwner
                ? `<button class="perm-icon-btn" title="Editar correo" data-edit-coeditor="${escapeHTML(ce)}">✏️</button>
                   <button class="perm-icon-btn" title="Pasar a Lector" data-demote-coeditor="${escapeHTML(ce)}">⬇️</button>
                   <button class="perm-icon-btn danger" title="Eliminar co-editor" data-remove-coeditor="${escapeHTML(ce)}">🗑️</button>`
                : `<span style="font-size:11px;color:var(--ink-muted);">Co-editor</span>`
            }
          </div>
        </div>
      `
      )
      .join("");
  }

  // Lista de Lectores con botones de íconos compactos para móviles
  const viewers = (meta.allowedEmails || []).filter(
    (e) =>
      e.toLowerCase() !== meta.ownerEmail.toLowerCase() &&
      !meta.coEditors.some((ce) => ce.toLowerCase() === e.toLowerCase())
  );
  const vwList = document.getElementById("viewers-list");
  if (viewers.length === 0) {
    vwList.innerHTML = `<div style="font-size:12px;color:var(--ink-muted);">No hay lectores registrados.</div>`;
  } else {
    vwList.innerHTML = viewers
      .map(
        (vw) => `
        <div class="perm-item">
          <div class="perm-email-cell" title="${escapeHTML(vw)}">👁️ ${escapeHTML(vw)}</div>
          <div class="perm-actions-cell">
            ${
              isOwner
                ? `<button class="perm-icon-btn" title="Promover a Co-editor" data-promote-viewer="${escapeHTML(vw)}">⬆️</button>`
                : ""
            }
            ${
              canEditViewers
                ? `<button class="perm-icon-btn" title="Editar correo" data-edit-viewer="${escapeHTML(vw)}">✏️</button>
                   <button class="perm-icon-btn danger" title="Eliminar lector" data-remove-viewer="${escapeHTML(vw)}">🗑️</button>`
                : `<span style="font-size:11px;color:var(--ink-muted);">Lector</span>`
            }
          </div>
        </div>
      `
      )
      .join("");
  }

  // Eventos para Co-editores
  coList.querySelectorAll("[data-edit-coeditor]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const oldEmail = btn.dataset.editCoeditor;
      const newEmailRaw = await askPromptDialog({
        title: "✏️ Editar correo de Co-editor",
        message: `Dirección actual: ${oldEmail}`,
        label: "Nuevo correo electrónico:",
        defaultValue: oldEmail,
        inputType: "email",
        confirmText: "Guardar correo"
      });
      if (!newEmailRaw) return;
      const newEmail = newEmailRaw.trim().toLowerCase();
      if (!newEmail || newEmail === oldEmail.toLowerCase()) return;

      meta.coEditors = meta.coEditors.map((c) => (c.toLowerCase() === oldEmail.toLowerCase() ? newEmail : c));
      meta.allowedEmails = meta.allowedEmails.map((a) => (a.toLowerCase() === oldEmail.toLowerCase() ? newEmail : a));
      if (state.currentUserEmail.toLowerCase() === oldEmail.toLowerCase()) {
        state.currentUserEmail = newEmail;
      }
      await syncPermissionsWithServer(`Actualizó el correo del co-editor ${oldEmail} → ${newEmail}`);
      renderPermissionsModalContent();
      updateRoleUI();
      showToast(`✏️ Correo actualizado a ${newEmail}`);
    });
  });

  coList.querySelectorAll("[data-demote-coeditor]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = btn.dataset.demoteCoeditor;
      meta.coEditors = meta.coEditors.filter((c) => c.toLowerCase() !== target.toLowerCase());
      await syncPermissionsWithServer(`Cambió a ${target} de Co-editor a Lector`);
      renderPermissionsModalContent();
      updateRoleUI();
      showToast(`👁️ ${target} pasó a Solo Lectura`);
    });
  });

  coList.querySelectorAll("[data-remove-coeditor]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = btn.dataset.removeCoeditor;
      meta.coEditors = meta.coEditors.filter((c) => c.toLowerCase() !== target.toLowerCase());
      meta.allowedEmails = meta.allowedEmails.filter((a) => a.toLowerCase() !== target.toLowerCase());
      await syncPermissionsWithServer(`Eliminó al co-editor ${target} del lienzo`);
      renderPermissionsModalContent();
      updateRoleUI();
      showToast(`🗑️ ${target} eliminado`);
    });
  });

  // Eventos para Lectores
  vwList.querySelectorAll("[data-promote-viewer]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = btn.dataset.promoteViewer;
      if (!meta.coEditors.includes(target)) meta.coEditors.push(target);
      await syncPermissionsWithServer(`Promovió a ${target} como Co-editor`);
      renderPermissionsModalContent();
      updateRoleUI();
      showToast(`✍️ ${target} ahora es Co-editor`);
    });
  });

  vwList.querySelectorAll("[data-edit-viewer]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const oldEmail = btn.dataset.editViewer;
      const newEmailRaw = await askPromptDialog({
        title: "✏️ Editar correo de Lector",
        message: `Dirección actual: ${oldEmail}`,
        label: "Nuevo correo electrónico:",
        defaultValue: oldEmail,
        inputType: "email",
        confirmText: "Guardar correo"
      });
      if (!newEmailRaw) return;
      const newEmail = newEmailRaw.trim().toLowerCase();
      if (!newEmail || newEmail === oldEmail.toLowerCase()) return;

      meta.allowedEmails = meta.allowedEmails.map((a) => (a.toLowerCase() === oldEmail.toLowerCase() ? newEmail : a));
      await syncPermissionsWithServer(`Actualizó el correo del lector ${oldEmail} → ${newEmail}`);
      renderPermissionsModalContent();
      updateRoleUI();
      showToast(`✏️ Correo actualizado a ${newEmail}`);
    });
  });

  vwList.querySelectorAll("[data-remove-viewer]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = btn.dataset.removeViewer;
      meta.allowedEmails = meta.allowedEmails.filter((a) => a.toLowerCase() !== target.toLowerCase());
      await syncPermissionsWithServer(`Eliminó al lector ${target} de la lista de acceso`);
      renderPermissionsModalContent();
      updateRoleUI();
      showToast(`🗑️ ${target} eliminado`);
    });
  });

  // Lista de Códigos de Invitación para parientes sin cuenta de Google (Punto 8)
  const codesList = document.getElementById("access-codes-list");
  const accessCodes = meta.accessCodes || [];
  if (codesList) {
    if (accessCodes.length === 0) {
      codesList.innerHTML = `<div style="font-size:12px;color:var(--ink-muted);">Sin códigos activos.</div>`;
    } else {
      codesList.innerHTML = accessCodes
        .map(
          (c) => `
          <div class="perm-item">
            <div class="perm-email-cell">
              🔑 <strong>${escapeHTML(c.code)}</strong> · <span class="text-xs text-stone-600">${escapeHTML(c.label)} (Solo Lector)</span>
              ${c.expiresAt ? `<div class="text-[11px] text-amber-800 mt-0.5">⏳ Vence: ${escapeHTML(c.expiresAt)}</div>` : ""}
            </div>
            <div class="perm-icon-actions">
              <button class="perm-icon-btn" title="Copiar enlace directo para WhatsApp" data-copy-code="${escapeHTML(c.code)}">📋</button>
              ${canEditViewers ? `<button class="perm-icon-btn danger" title="Eliminar código" data-delete-code="${escapeHTML(c.code)}">🗑️</button>` : ""}
            </div>
          </div>
        `
        )
        .join("");

      codesList.querySelectorAll("[data-copy-code]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const code = btn.dataset.copyCode;
          const treePrefix = state.currentTreeId && state.currentTreeId !== "default"
            ? `tree=${encodeURIComponent(state.currentTreeId)}&`
            : "";
          const url = `${window.location.origin}/?${treePrefix}codigo=${encodeURIComponent(code)}`;
          navigator.clipboard?.writeText(`Entrá al Árbol Familiar con este enlace o usando el código ${code}: ${url}`).catch(() => {});
          showToast(`📋 Enlace con código ${code} copiado`);
        });
      });

      codesList.querySelectorAll("[data-delete-code]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const code = btn.dataset.deleteCode;
          const json = await apiPost("/api/family/access-codes", { action: "delete", code });
          if (!json.ok) return;
          meta.accessCodes = json.accessCodes;
          if (json.historyLog) state.historyLog = json.historyLog;
          renderPermissionsModalContent();
          showToast(`🗑️ Código ${code} eliminado`);
        });
      });
    }
  }
}

async function syncPermissionsWithServer(actionDesc = "Actualizó permisos del lienzo") {
  const meta = getMetadata();
  const payload = {
    allowedEmails: meta.allowedEmails,
    actionDesc
  };
  if (isCurrentUserOwner()) payload.coEditors = meta.coEditors;

  const json = await apiPost("/api/family/permissions", payload);
  if (json.ok && json.historyLog) state.historyLog = json.historyLog;
}

/* ==========================================================================
   SISTEMA DE VALIDACIÓN DE DECISIONES (CO-EDITOR SOLICITA -> PROPIETARIO DECIDE)
   ========================================================================== */
function setupApprovalsModal() {
  const modal = document.getElementById("modal-approvals");
  const btnOpen = document.getElementById("btn-open-approvals");
  const btnClose = document.getElementById("btn-close-approvals-modal");

  btnOpen?.addEventListener("click", () => {
    if (!canCurrentUserEdit()) {
      showToast("⛔ Acceso restringido a Editores y Co-editores.");
      return;
    }
    closeSidebarMenu();
    renderApprovalsModalContent();
    openModalDialog(modal);
  });

  btnClose?.addEventListener("click", () => closeModalDialog(modal));
}

async function requestOrExecuteMemberDeletion(member) {
  if (!canCurrentUserEdit()) {
    showToast("👁️ Estás en Modo Solo Lectura.");
    return;
  }

  if (isCurrentUserOwner()) {
    const ok = await askConfirmDialog({
      title: "🗑️ Eliminar familiar",
      message: `👑 Como Propietario Único, ¿confirmás eliminar definitivamente a ${member.name} (${member.role}) del árbol?`,
      confirmText: "Eliminar definitivamente",
      danger: true
    });
    if (!ok) return;
    await sendDeleteMemberRequest(member, "Eliminación directa por el propietario");
  } else {
    const reason = await askPromptDialog({
      title: "⚖️ Solicitar eliminación de familiar",
      message: `✍️ Como Co-editor, eliminar a ${member.name} requiere la aprobación final del Propietario (${getMetadata().ownerEmail}).`,
      label: "Motivo de la solicitud:",
      defaultValue: "Cargado por duplicado / Corregir rama",
      confirmText: "Enviar solicitud"
    });
    if (reason === null) return;
    await sendDeleteMemberRequest(member, reason.trim() || "Solicitud de co-editor");
  }
}

async function requestOrExecuteMediaDeletion(member, mediaType, mediaId, mediaLabel) {
  if (!canCurrentUserEdit()) {
    showToast("👁️ Estás en Modo Solo Lectura.");
    return false;
  }

  let reason = "";
  if (isCurrentUserOwner()) {
    const ok = await askConfirmDialog({
      title: "🗑️ Enviar material a Papelera",
      message: `👑 Como Propietario, ¿enviar "${mediaLabel}" de ${member.name} a la Papelera (_papelera/) y quitarlo del árbol?`,
      confirmText: "Enviar a Papelera",
      danger: true
    });
    if (!ok) return false;
    reason = "Eliminación directa por el propietario (Papelera)";
  } else {
    const input = await askPromptDialog({
      title: "⚖️ Solicitar eliminación de material",
      message: `✍️ Como Co-editor, borrar "${mediaLabel}" requiere decisión final del Propietario (${getMetadata().ownerEmail}).`,
      label: "Motivo de la solicitud:",
      defaultValue: "Archivo duplicado o incorrecto",
      confirmText: "Enviar solicitud"
    });
    if (input === null) return false;
    reason = input.trim() || "Solicitud de co-editor";
  }

  const json = await apiPost("/api/family/delete-media", {
    memberId: member.id,
    mediaType,
    mediaId,
    reason
  });
  if (!json.ok || !json.data) return false;

  state.familyData = json.data;
  state.members = json.data.members || [];
  state.pendingApprovals = json.data.pendingApprovals || [];
  state.historyLog = json.data.historyLog || [];
  renderAll();
  if (state.selectedMemberId === member.id) openMemberDrawer(member.id);
  showToast(
    json.status === "deleted"
      ? `🗑️ "${mediaLabel}" enviado a la Papelera`
      : `⚖️ Solicitud enviada al propietario para borrar "${mediaLabel}"`
  );
  return true;
}

async function sendDeleteMemberRequest(member, reason) {
  const json = await apiPost("/api/family/delete-member", { memberId: member.id, reason });
  if (!json.ok || !json.data) return;

  state.familyData = json.data;
  state.members = json.data.members || [];
  state.pendingApprovals = json.data.pendingApprovals || [];
  state.historyLog = json.data.historyLog || [];

  if (json.status === "deleted") {
    closeMemberDrawer();
    renderAll();
    showToast(`🗑️ ${member.name} fue eliminado del árbol`);
  } else {
    renderAll();
    openMemberDrawer(member.id);
    showToast(`⚖️ Solicitud enviada al propietario para validar la baja de ${member.name}`);
  }
}

function buildApprovalPreviewHTML(req) {
  const member = state.members.find((m) => m.id === req.targetMemberId);
  const refBadge = req.refCode ? `<span class="media-ref-code">${escapeHTML(req.refCode)}</span>` : "";

  if (req.type === "cloud_ocr" && member) {
    const ltr = (member.letters || []).find((l) => l.id === req.targetLetterId);
    const imgUrl = ltr?.scanImageUrl || ltr?.enhancedScanUrl;
    const audioUrl = ltr?.customAudioUrl;
    const refTag = ltr?.refCode ? `<span class="media-ref-code">${escapeHTML(ltr.refCode)}</span>` : "";
    if (imgUrl || audioUrl || ltr) {
      return `
        <div class="approval-preview-box">
          <div class="flex items-center justify-between gap-2 text-[11px] font-semibold text-stone-600">
            <span>${audioUrl && !imgUrl ? "🎙️ Vista previa de audio" : "📄 Vista previa de recuerdo"}</span>${refTag}
          </div>
          ${imgUrl ? `<img src="${escapeHTML(imgUrl)}" alt="${escapeHTML(req.targetLetterTitle || "Recuerdo")}" loading="lazy" decoding="async" class="approval-preview-img" />` : ""}
          ${audioUrl ? `<audio src="${escapeHTML(audioUrl)}" controls playsinline class="w-full h-9 mt-1"></audio>` : ""}
        </div>
      `;
    }
  }

  if (req.type === "approve_drive_video" || (req.type === "delete_media" && req.mediaType === "video")) {
    const vid = member ? (member.videos || []).find((v) => v.id === req.mediaId) : null;
    const vidUrl = req.previewUrl || vid?.videoUrl;
    return `
      <div class="approval-preview-box">
        <div class="flex items-center justify-between gap-2 text-[11px] font-semibold text-stone-600">
          <span>🎬 Vista previa de video</span>${refBadge}
        </div>
        ${
          vidUrl
            ? `<video src="${escapeHTML(vidUrl)}" controls preload="none" style="width:100%;max-height:170px;border-radius:6px;background:#000;"></video>`
            : `<div class="text-xs text-stone-600">${escapeHTML(vid?.description || req.mediaTitle || "Video")}</div>`
        }
      </div>
    `;
  }

  if (req.type === "delete_media" && req.mediaType === "photo") {
    const ph = member ? (member.photos || []).find((p) => p.id === req.mediaId) : null;
    const imgUrl = req.previewUrl || ph?.imageUrl;
    return `
      <div class="approval-preview-box">
        <div class="flex items-center justify-between gap-2 text-[11px] font-semibold text-stone-600">
          <span>📷 Vista previa de fotografía</span>${refBadge}
        </div>
        ${
          imgUrl
            ? `<img src="${escapeHTML(imgUrl)}" alt="${escapeHTML(req.mediaTitle || "Foto")}" loading="lazy" decoding="async" class="approval-preview-img" data-preview-lightbox-member="${escapeHTML(req.targetMemberId)}" data-preview-lightbox-photo="${escapeHTML(req.mediaId)}" />`
            : `<div class="text-xs text-stone-600">${escapeHTML(ph?.caption || req.mediaTitle || "Fotografía")}</div>`
        }
      </div>
    `;
  }

  if (req.type === "delete_media" && req.mediaType === "letter") {
    const ltr = member ? (member.letters || []).find((l) => l.id === req.mediaId) : null;
    const imgUrl = req.previewUrl && /\.(jpg|jpeg|png|webp|gif)$/i.test(req.previewUrl) ? req.previewUrl : ltr?.scanImageUrl;
    const excerpt = (ltr?.paragraphs || []).slice(0, 2).join(" ");
    return `
      <div class="approval-preview-box">
        <div class="flex items-center justify-between gap-2 text-[11px] font-semibold text-stone-600">
          <span>✉️ Vista previa de carta</span>${refBadge}
        </div>
        ${imgUrl ? `<img src="${escapeHTML(imgUrl)}" alt="${escapeHTML(req.mediaTitle || "Carta")}" loading="lazy" decoding="async" class="approval-preview-img" />` : ""}
        ${excerpt ? `<div class="text-xs text-stone-700 italic line-clamp-2">“${escapeHTML(excerpt)}”</div>` : ""}
      </div>
    `;
  }

  if (req.type === "delete_media" && (req.mediaType === "bio_audio" || req.mediaType === "letter_audio")) {
    const audUrl = req.previewUrl || (req.mediaType === "bio_audio" ? member?.bioAudioUrl : member?.letters?.find((l) => l.id === req.mediaId)?.customAudioUrl);
    return `
      <div class="approval-preview-box">
        <div class="flex items-center justify-between gap-2 text-[11px] font-semibold text-stone-600">
          <span>🎙️ Vista previa de audio</span>${refBadge}
        </div>
        ${audUrl ? `<audio src="${escapeHTML(audUrl)}" controls preload="none" class="w-full h-9"></audio>` : ""}
      </div>
    `;
  }

  return refBadge ? `<div>${refBadge}</div>` : "";
}

function renderApprovalsModalContent() {
  const container = document.getElementById("approvals-list-container");
  const pending = state.pendingApprovals || [];
  const isOwner = isCurrentUserOwner();

  if (pending.length === 0) {
    container.innerHTML = `
      <div class="bio-story-card" style="text-align:center;margin-bottom:0;">
        ✅ <strong>No hay decisiones pendientes de validación.</strong><br/>
        <span style="font-size:12px;color:var(--ink-secondary);">
          Si cambias al rol de un <strong>Co-editor</strong> e intentas eliminar un pariente o medio, o subir un video solo a Drive, verás aparecer aquí la solicitud esperando aprobación del Propietario.
        </span>
      </div>
    `;
    return;
  }

  container.innerHTML = pending
    .map((req) => {
      const isCloudOcr = req.type === "cloud_ocr";
      const isDeleteMedia = req.type === "delete_media";
      const isDriveVideo = req.type === "approve_drive_video";
      const isCreateTree = req.type === "create_tree";
      const badgeHTML = isCreateTree
        ? `<span class="role-badge" style="background:#e7f3ec;color:#23573b;">🌳 Nuevo Árbol Familiar</span>`
        : isCloudOcr
        ? `<span class="role-badge" style="background:#e8f1fb;color:#1d4e89;">☁️ OCR IA Manuscrito (Nube)</span>`
        : isDriveVideo
        ? `<span class="role-badge" style="background:#fef3c7;color:#92400e;">🎬 Video Solo Servidor (Aprobación)</span>`
        : isDeleteMedia
        ? `<span class="role-badge" style="background:#fff3e0;color:#9a3412;">🗑️ Baja de Archivo (Papelera)</span>`
        : `<span class="role-badge" style="background:#fdeceb;color:#8f2620;">🗑️ Baja de Pariente</span>`;
      const summaryHTML = isCreateTree
        ? `<strong>${escapeHTML(req.requestedBy)}</strong> solicita crear el árbol <strong>${escapeHTML(req.treeName || "Nuevo Árbol")}</strong> (fundador/a: <em>${escapeHTML(req.founderName || "")}</em>).`
        : isCloudOcr
        ? `<strong>${escapeHTML(req.requestedBy)}</strong> solicita procesar con <strong>Google Gemini</strong> la carta <strong>${escapeHTML(req.targetLetterTitle || "Carta")}</strong> de <strong>${escapeHTML(req.targetMemberName)}</strong>.`
        : isDriveVideo
        ? `<strong>${escapeHTML(req.requestedBy)}</strong> subió el video <strong>${escapeHTML(req.mediaTitle || "Video")}</strong> al servidor para <strong>${escapeHTML(req.targetMemberName)}</strong>. Si se rechaza irá a la Papelera.`
        : isDeleteMedia
        ? `<strong>${escapeHTML(req.requestedBy)}</strong> solicita enviar a la Papelera (${escapeHTML(req.mediaTypeLabel || "archivo")}) <strong>${escapeHTML(req.mediaTitle || "Contenido")}</strong> de <strong>${escapeHTML(req.targetMemberName)}</strong>.`
        : `<strong>${escapeHTML(req.requestedBy)}</strong> solicita eliminar a <strong>${escapeHTML(req.targetMemberName)}</strong> (${escapeHTML(req.targetMemberRole)}).`;
      const reqType = req.type || "delete_member";
      const approveBtnHTML = isCreateTree
        ? `<button class="btn-primary" data-approve-req="${escapeHTML(req.id)}" data-req-type="create_tree">✅ Aprobar y Crear Árbol</button>`
        : isCloudOcr
        ? `<button class="btn-primary" data-approve-req="${escapeHTML(req.id)}" data-req-type="cloud_ocr">✅ Autorizar y Procesar</button>`
        : isDriveVideo
        ? `<button class="btn-primary" data-approve-req="${escapeHTML(req.id)}" data-req-type="approve_drive_video">✅ Aprobar Video</button>`
        : `<button class="btn-primary" style="background:#8f2620;border-color:#8f2620;" data-approve-req="${escapeHTML(req.id)}" data-req-type="${escapeHTML(reqType)}">✅ Aprobar Baja</button>`;
      const rejectLabel = isDriveVideo ? "❌ Rechazar (Papelera)" : "❌ Rechazar";

      return `
      <div class="perm-item" style="flex-direction:column;align-items:stretch;gap:8px;padding:12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px;">
          ${badgeHTML}
          <span style="font-size:11px;color:var(--ink-muted);">${escapeHTML(req.createdAt)}</span>
        </div>
        <div style="font-size:13px;">${summaryHTML}</div>
        ${buildApprovalPreviewHTML(req)}
        <div style="font-size:12px;color:var(--ink-secondary);background:#fff;padding:6px 10px;border-radius:6px;border:1px solid var(--border-soft);">
          💬 <strong>Motivo:</strong> ${escapeHTML(req.reason || "Sin motivo especificado")}
        </div>
        <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:4px;flex-wrap:wrap;">
          ${
            isOwner
              ? `<button class="btn-ghost" data-reject-req="${escapeHTML(req.id)}" data-req-type="${escapeHTML(reqType)}">${rejectLabel}</button>
                 ${approveBtnHTML}`
              : `<span style="font-size:11.5px;color:var(--accent-warm);font-weight:600;">⏳ Esperando al Propietario</span>`
          }
        </div>
      </div>
    `;
    })
    .join("");

  container.querySelectorAll("[data-preview-lightbox-photo]").forEach((imgEl) => {
    imgEl.addEventListener("click", () => {
      openPhotoLightbox(imgEl.dataset.previewLightboxMember, imgEl.dataset.previewLightboxPhoto, false);
    });
  });

  container.querySelectorAll("[data-approve-req]").forEach((btn) => {
    btn.addEventListener("click", () => resolveApprovalRequest(btn.dataset.approveReq, "approve", btn.dataset.reqType, btn));
  });
  container.querySelectorAll("[data-reject-req]").forEach((btn) => {
    btn.addEventListener("click", () => resolveApprovalRequest(btn.dataset.rejectReq, "reject", btn.dataset.reqType, btn));
  });
}

async function resolveApprovalRequest(requestId, decision, reqType = "delete_member", triggerBtn = null) {
  if (!isCurrentUserOwner()) {
    showToast("⛔ Solo el Propietario Único puede aprobar o rechazar esta decisión.");
    return;
  }

  if (triggerBtn) triggerBtn.disabled = true;
  if (reqType === "cloud_ocr" && decision === "approve") {
    showToast("☁️ Procesando recuerdo con Google Gemini...");
  }

  const json = await apiPost("/api/family/resolve-approval", { requestId, decision });
  if (triggerBtn) triggerBtn.disabled = false;
  if (!json.ok || !json.data) return;
  const prevSelected = state.selectedMemberId;
  state.familyData = json.data;
  state.members = json.data.members || [];
  state.pendingApprovals = json.data.pendingApprovals || [];
  state.historyLog = json.data.historyLog || [];

  if (reqType === "delete_member" || !state.members.some((m) => m.id === prevSelected)) {
    closeMemberDrawer();
  } else if (prevSelected) {
    openMemberDrawer(prevSelected);
  }
  renderAll();
  renderApprovalsModalContent();
  if (reqType === "create_tree") {
    await fetchTreesList();
    showToast(
      decision === "approve"
        ? `🌳 Árbol '${json.createdTree?.name || ""}' aprobado y creado`
        : "❌ Solicitud de nuevo árbol rechazada"
    );
    return;
  }
  if (reqType === "cloud_ocr") {
    showToast(
      decision === "approve"
        ? "✅ Recuerdo transcrito con Google Gemini (borrador listo en la ficha)"
        : "❌ Solicitud de transcripción rechazada (0 consumo)"
    );
  } else if (reqType === "approve_drive_video") {
    showToast(
      decision === "approve"
        ? "✅ Video aprobado y conservado en Drive"
        : "🗑️ Video rechazado y enviado a la Papelera (_papelera/)"
    );
  } else if (reqType === "delete_media") {
    showToast(
      decision === "approve"
        ? "🗑️ Contenido enviado a la Papelera (_papelera/)"
        : "❌ Solicitud rechazada: el archivo se conserva"
    );
  } else {
    showToast(
      decision === "approve"
        ? "✅ Eliminación aprobada y ejecutada"
        : "❌ Solicitud rechazada: el familiar se conserva"
    );
  }
}

/* ==========================================================================
   MODAL 5: HISTORIAL DE MODIFICACIONES
   ========================================================================== */
function setupHistoryModal() {
  const modal = document.getElementById("modal-history");
  const btnOpen = document.getElementById("btn-open-history");
  const btnClose = document.getElementById("btn-close-history-modal");

  btnOpen?.addEventListener("click", () => {
    if (!canCurrentUserEdit()) {
      showToast("⛔ Acceso restringido a Editores y Co-editores.");
      return;
    }
    closeSidebarMenu();
    renderHistoryModalContent();
    openModalDialog(modal);
  });

  btnClose?.addEventListener("click", () => closeModalDialog(modal));

  document.querySelectorAll("#history-filter-pills .pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll("#history-filter-pills .pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.historyFilter = pill.dataset.hfilter;
      renderHistoryModalContent();
    });
  });
}

function renderHistoryModalContent() {
  const container = document.getElementById("history-list-container");
  const list = (state.historyLog || []).filter((item) => {
    if (state.historyFilter === "all") return true;
    if (state.historyFilter === "coeditors") return item.actorRole === "Co-editor";
    if (state.historyFilter === "members") return item.category === "member_added" || item.category === "member_edited";
    if (state.historyFilter === "media") {
      return (
        item.category === "media_uploaded" ||
        item.category === "media_edited" ||
        item.category === "media_deleted" ||
        item.category === "photo_downloaded"
      );
    }
    if (state.historyFilter === "approvals") {
      return (
        item.category === "approval_requested" ||
        item.category === "approval_resolved" ||
        item.category === "permissions_changed" ||
        item.category === "comment_resolved" ||
        item.category === "comment_added"
      );
    }
    return true;
  });

  if (list.length === 0) {
    container.innerHTML = `<div style="font-size:13px;color:var(--ink-muted);padding:12px;text-align:center;">No hay registros para este filtro todavía.</div>`;
    return;
  }

  const iconByCat = {
    member_added: "🌳",
    member_edited: "✏️",
    media_uploaded: "📤",
    media_edited: "✏️",
    media_deleted: "🗑️",
    photo_downloaded: "⬇️",
    approval_requested: "⏳",
    approval_resolved: "⚖️",
    permissions_changed: "🔐",
    comment_added: "💬",
    comment_resolved: "📬",
    layout_tidied: "✨"
  };

  container.innerHTML = list
    .map((item) => {
      const isCoEditor = item.actorRole === "Co-editor";
      const isViewer = item.actorRole === "Lector";
      const rolePillStyle = isCoEditor
        ? "background:#e3f1ea;color:#27523b;border:1px solid #b6d8c5;"
        : isViewer
        ? "background:#e8eef4;color:#2d4a66;border:1px solid #c3d3e2;"
        : "background:#f2e2d2;color:#8c4f30;border:1px solid #dfcaa9;";
      const roleIcon = isCoEditor ? "✍️ Co-editor" : isViewer ? "👁️ Lector" : "👑 Propietario";

      return `
        <div class="perm-item" style="flex-direction:column;align-items:stretch;gap:5px;padding:10px 12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
            <span style="font-size:10.5px;font-weight:700;padding:2px 8px;border-radius:999px;${rolePillStyle}">
              ${roleIcon} · ${escapeHTML(item.actorEmail)}
            </span>
            <span style="font-size:10.5px;color:var(--ink-muted);">🕒 ${escapeHTML(item.timestamp)}</span>
          </div>
          <div style="font-size:12.5px;font-weight:600;color:var(--ink-primary);margin-top:2px;">
            ${iconByCat[item.category] || "📌"} ${escapeHTML(item.summary)}
          </div>
          ${
            item.details
              ? `<div style="font-size:11.5px;color:var(--ink-secondary);">${escapeHTML(item.details)}</div>`
              : ""
          }
        </div>
      `;
    })
    .join("");
}

/* ==========================================================================
   MOTOR OCR HÍBRIDO (PREPROCESADO EN SERVIDOR + TESSERACT.JS EN ESPAÑOL)
   ========================================================================== */
function loadTesseractScript() {
  if (window.Tesseract) return Promise.resolve(window.Tesseract);
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";
    script.integrity = "sha384-GJqSu7vueQ9qN0E9yLPb3Wtpd7OrgK8KmYzC8T1IysG1bcvxvIO4qtYR/D3A991F";
    script.crossOrigin = "anonymous";
    script.onload = () => resolve(window.Tesseract);
    script.onerror = () => reject(new Error("No se pudo cargar el módulo Tesseract.js"));
    document.head.appendChild(script);
  });
}

function cleanOcrText(raw) {
  if (!raw) return "";
  return raw
    .replace(/\r\n/g, "\n")
    .replace(/-\n([a-záéíóúñ])/gi, "$1")
    .replace(/([^\n.!?])\n([^\n])/g, "$1 $2")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function getUserGeminiKey() {
  try {
    return (localStorage.getItem("arbol_user_gemini_key") || "").trim();
  } catch (_) {
    return "";
  }
}

function setUserGeminiKey(val) {
  try {
    const clean = (val || "").trim();
    if (clean) localStorage.setItem("arbol_user_gemini_key", clean);
    else localStorage.removeItem("arbol_user_gemini_key");
  } catch (_) {}
}

function formatOcrEngineLabel(engine, isDocument = false, docFormat = "") {
  if (isDocument && !engine) return `📄 ${String(docFormat || "Documento").toUpperCase()}`;
  if (!engine) return "Tesseract.js";
  if (engine.startsWith("ollama:")) return `🖥️ ${engine.split(":")[1] || "Gemma 3"} Local`;
  if (engine === "gemini:byok") return "🔑 Google Gemini (Tu clave)";
  if (engine === "gemini:owner") return "☁️ Google Gemini (Propietario)";
  return engine;
}

function syncOcrCloudControls() {
  const isOwner = isCurrentUserOwner();
  const serverCloudOn = Boolean(getMetadata().cloudOcrEnabled);
  const byokKey = getUserGeminiKey();
  const canUseCloudDirectly = isOwner ? serverCloudOn : Boolean(byokKey);
  const cloudLabel = isOwner ? "☁️ Usar Google Gemini (Nube)" : "🔑 Usar mi Google Gemini (cuota propia)";

  const upWrap = document.getElementById("upload-ocr-cloud-wrap");
  const upLabel = document.getElementById("upload-ocr-cloud-label");
  const upToggle = document.getElementById("upload-ocr-cloud-toggle");
  const byokBox = document.getElementById("upload-byok-box");
  const byokInput = document.getElementById("input-user-gemini-key");

  if (upWrap) upWrap.classList.toggle("hidden", !canUseCloudDirectly);
  if (upLabel) upLabel.textContent = cloudLabel;
  if (upToggle && !canUseCloudDirectly) upToggle.checked = false;
  if (byokBox) byokBox.classList.toggle("hidden", isOwner || !canCurrentUserEdit());
  if (byokInput) byokInput.value = byokKey;

  const modWrap = document.getElementById("modal-ocr-cloud-wrap");
  const modLabel = document.getElementById("modal-ocr-cloud-label");
  const modToggle = document.getElementById("modal-ocr-cloud-toggle");
  const btnReqCloud = document.getElementById("btn-modal-request-cloud-ocr");

  if (modWrap) modWrap.classList.toggle("hidden", !canUseCloudDirectly);
  if (modLabel) modLabel.textContent = cloudLabel;
  if (modToggle && !canUseCloudDirectly) modToggle.checked = false;
  if (btnReqCloud) {
    const showAskOwner = !isOwner && canCurrentUserEdit() && serverCloudOn && !byokKey;
    btnReqCloud.classList.toggle("hidden", !showAskOwner);
  }

  const reqAudioWrap = document.getElementById("upload-request-cloud-audio-wrap");
  const reqAudioToggle = document.getElementById("upload-request-cloud-audio-toggle");
  const mediaType = document.getElementById("upload-type-select")?.value || "photo";
  const hasPendingAudio =
    Boolean(state.pendingUploadDataUrl && state.pendingUploadDataUrl.startsWith("data:audio/")) ||
    /\.(mp3|wav|m4a|ogg|opus|webm|aac|flac)$/i.test(state.pendingUploadFileName || "");
  if (reqAudioWrap) {
    const showReqAudio = !isOwner && canCurrentUserEdit() && serverCloudOn && !byokKey && mediaType === "letter" && hasPendingAudio;
    reqAudioWrap.classList.toggle("hidden", !showReqAudio);
    if (!showReqAudio && reqAudioToggle) reqAudioToggle.checked = false;
  }
}

async function runHybridOCR(fileDataUrl, onProgress, filename = "", useCloud = false) {
  let targetImgUrl = fileDataUrl;
  let enhancedDataUrl = null;
  let serverText = "";

  try {
    onProgress?.(15, useCloud ? "Transcribiendo con Google Gemini..." : "Procesando archivo / IA local...");
    const headers = { "Content-Type": "application/json" };
    const byokKey = useCloud && !isCurrentUserOwner() ? getUserGeminiKey() : "";
    if (byokKey) headers["X-User-Gemini-Key"] = byokKey;

    const res = await fetch("/api/ocr", {
      method: "POST",
      credentials: "same-origin",
      headers,
      body: JSON.stringify({
        treeId: state.currentTreeId || "default",
        dataUrl: fileDataUrl,
        filename,
        useCloud: Boolean(useCloud)
      })
    });
    const json = await res.json();
    if (!res.ok || json.ok === false) {
      return {
        ok: false,
        text: "",
        enhancedDataUrl: json.enhancedDataUrl || null,
        error: json.error || "No se pudo procesar el archivo."
      };
    }
    if (json.enhancedDataUrl) {
      enhancedDataUrl = json.enhancedDataUrl;
      targetImgUrl = json.enhancedDataUrl;
    }
    if (json.serverOcrUsed) {
      serverText = json.serverText || "";
      const engineLabel = formatOcrEngineLabel(json.ocrEngine, json.isDocument, json.docFormat);
      onProgress?.(100, `Extraído con ${engineLabel}`);
      return {
        ok: true,
        text: serverText,
        enhancedDataUrl,
        isDocument: json.isDocument,
        engine: json.ocrEngine || "server",
        engineLabel
      };
    }
  } catch (_) {}

  if (!targetImgUrl || !targetImgUrl.startsWith("data:image")) {
    return { ok: false, text: "", enhancedDataUrl, error: "Este archivo no pudo leerse como texto ni como imagen." };
  }

  try {
    onProgress?.(25, "Cargando motor OCR básico en español...");
    const Tesseract = await loadTesseractScript();
    const result = await Tesseract.recognize(targetImgUrl, "spa", {
      logger: (m) => {
        if (m.status === "recognizing text" && typeof m.progress === "number") {
          const pct = Math.min(98, 30 + Math.round(m.progress * 68));
          onProgress?.(pct, `Reconociendo texto (${Math.round(m.progress * 100)}%)...`);
        }
      }
    });
    const text = (result?.data?.text || "").trim();
    onProgress?.(100, text ? "Extracción completada (Tesseract.js)" : "Sin texto claro detectado");
    return { ok: true, text, enhancedDataUrl, engine: "tesseract.js", engineLabel: "Tesseract.js" };
  } catch (_) {
    return {
      ok: false,
      text: "",
      enhancedDataUrl,
      error: "OCR automático sin conexión externa: compará la vista realzada y escribí o pegá el texto manualmente."
    };
  }
}

/* ==========================================================================
   MODAL 2: SUBIDA AL DRIVE (FOTOS, CARTAS + OCR OPCIONAL, AUDIOS Y VIDEOS)
   ========================================================================== */
function updateAudioTargetOptions(memberId, presetTarget = "bio") {
  const select = document.getElementById("upload-audio-target");
  if (!select) return;
  const member = state.members.find((m) => m.id === memberId);
  const letters = member?.letters || [];
  let html = `<option value="bio">📜 Audio para la Biografía de ${escapeHTML(member?.name || "este familiar")}</option>`;
  letters.forEach((l) => {
    html += `<option value="letter:${escapeHTML(l.id)}">📜 Audio para el Recuerdo: ${escapeHTML(l.title)} (${escapeHTML(l.date)})</option>`;
  });
  select.innerHTML = html;
  if (presetTarget && select.querySelector(`option[value="${presetTarget}"]`)) {
    select.value = presetTarget;
  }
}

function setOcrStatusBadge(status, labelOverride = null) {
  state.ocrStatus = status;
  const badge = document.getElementById("ocr-status-badge");
  if (!badge) return;
  badge.className = "ocr-badge";
  if (status === "approved") {
    badge.classList.add("ocr-badge-approved");
    badge.textContent = labelOverride || "✅ Extracción Aprobada";
  } else if (status === "pending_review") {
    badge.classList.add("ocr-badge-pending");
    badge.textContent = labelOverride || "⏳ Pendiente de revisión";
  } else if (status === "image_only") {
    badge.classList.add("ocr-badge-manual");
    badge.textContent = labelOverride || "🖼️ Texto omitido (solo imagen)";
  } else {
    badge.classList.add("ocr-badge-manual");
    badge.textContent = labelOverride || "Listo para escanear";
  }
}

function stopAudioRecordingIfActive() {
  if (state.recordingTimer) {
    clearInterval(state.recordingTimer);
    state.recordingTimer = null;
  }
  if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
    try {
      state.mediaRecorder.stop();
    } catch (_) {}
  }
}

const MAX_AUDIO_DURATION_SECONDS = 600;

function checkAudioFileDuration(file) {
  return new Promise((resolve) => {
    if (!file) return resolve({ ok: true, duration: 0 });
    let url = "";
    try {
      url = URL.createObjectURL(file);
    } catch (_) {
      return resolve({ ok: true, duration: 0 });
    }
    const probe = new Audio();
    let done = false;
    const finish = (ok, duration = 0) => {
      if (done) return;
      done = true;
      try { URL.revokeObjectURL(url); } catch (_) {}
      resolve({ ok, duration });
    };
    const timer = setTimeout(() => finish(true, 0), 4000);
    probe.preload = "metadata";
    probe.onloadedmetadata = () => {
      clearTimeout(timer);
      const d = Number(probe.duration);
      if (Number.isFinite(d) && d > MAX_AUDIO_DURATION_SECONDS + 5) {
        finish(false, d);
      } else {
        finish(true, Number.isFinite(d) ? d : 0);
      }
    };
    probe.onerror = () => {
      clearTimeout(timer);
      finish(true, 0);
    };
    probe.src = url;
  });
}

function setupAudioRecorder() {
  const btnRecord = document.getElementById("btn-record-audio");
  const timerEl = document.getElementById("audio-record-timer");
  const previewEl = document.getElementById("audio-record-preview");
  if (!btnRecord) return;

  btnRecord.addEventListener("click", async () => {
    if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
      stopAudioRecordingIfActive();
      btnRecord.textContent = "🔴 Grabar Audio";
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("⚠️ Tu navegador no permite grabar micrófono aquí (usá HTTPS o subí un archivo .mp3/.m4a).");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const preferredMime = MediaRecorder.isTypeSupported("audio/webm")
        ? "audio/webm"
        : MediaRecorder.isTypeSupported("audio/mp4")
        ? "audio/mp4"
        : "";
      const recorder = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);

      state.mediaRecorder = recorder;
      state.recordingChunks = [];
      state.recordingSeconds = 0;

      timerEl?.classList.remove("hidden");
      if (timerEl) timerEl.innerHTML = `<span class="rec-dot"></span> 00:00 / 10:00`;
      btnRecord.textContent = "⏹ Detener Grabación";

      state.recordingTimer = setInterval(() => {
        state.recordingSeconds++;
        const m = String(Math.floor(state.recordingSeconds / 60)).padStart(2, "0");
        const s = String(state.recordingSeconds % 60).padStart(2, "0");
        if (timerEl) timerEl.innerHTML = `<span class="rec-dot"></span> ${m}:${s} / 10:00`;
        if (state.recordingSeconds >= MAX_AUDIO_DURATION_SECONDS) {
          stopAudioRecordingIfActive();
          btnRecord.textContent = "🔴 Grabar Audio";
          showToast("⏱️ Se alcanzó el límite máximo de 10 minutos de grabación.");
        }
      }, 1000);

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) state.recordingChunks.push(ev.data);
      };

      recorder.onstop = () => {
        clearInterval(state.recordingTimer);
        state.recordingTimer = null;
        stream.getTracks().forEach((t) => t.stop());

        const mime = recorder.mimeType || preferredMime || "audio/webm";
        const blob = new Blob(state.recordingChunks, { type: mime });
        const reader = new FileReader();
        reader.onload = (ev) => {
          state.pendingUploadDataUrl = ev.target.result;
          state.pendingUploadFile = null;
          state.pendingUploadFileName = mime.includes("mp4") ? "grabacion.m4a" : "grabacion.webm";
          if (previewEl) {
            previewEl.src = ev.target.result;
            previewEl.classList.remove("hidden");
          }
          const mediaType = document.getElementById("upload-type-select")?.value;
          if (mediaType === "letter") {
            const ocrToggleEl = document.getElementById("upload-ocr-toggle");
            if (ocrToggleEl) {
              ocrToggleEl.checked = true;
              document.getElementById("upload-ocr-workspace")?.classList.remove("hidden");
            }
            const cloudToggleEl = document.getElementById("upload-ocr-cloud-toggle");
            const canDirect = isCurrentUserOwner() ? Boolean(getMetadata().cloudOcrEnabled) : Boolean(getUserGeminiKey());
            if (cloudToggleEl && canDirect) cloudToggleEl.checked = true;
            syncOcrCloudControls();
            const reqAudioToggle = document.getElementById("upload-request-cloud-audio-toggle");
            const reqAudioWrap = document.getElementById("upload-request-cloud-audio-wrap");
            if (reqAudioToggle && reqAudioWrap && !reqAudioWrap.classList.contains("hidden")) {
              reqAudioToggle.checked = true;
            }
          }
          showToast("🎙️ Audio grabado y listo para guardar o transcribir");
        };
        reader.readAsDataURL(blob);
      };

      recorder.start();
    } catch (_) {
      showToast("⛔ No se pudo acceder al micrófono. Verificá los permisos o subí un archivo.");
    }
  });
}

function setupUploadModal() {
  const modal = document.getElementById("modal-upload");
  const form = document.getElementById("form-upload-media");
  const memberSelect = document.getElementById("upload-member-select");
  const typeSelect = document.getElementById("upload-type-select");
  const fileInput = document.getElementById("upload-file-input");
  const letterAudioInput = document.getElementById("upload-letter-audio-input");
  const ytToggle = document.getElementById("upload-youtube-toggle");
  const ytStatusText = document.getElementById("yt-toggle-status-text");
  const submitBtn = document.getElementById("btn-submit-upload");

  const ocrToggle = document.getElementById("upload-ocr-toggle");
  const ocrWorkspace = document.getElementById("upload-ocr-workspace");
  const btnRunOcr = document.getElementById("btn-run-ocr");
  const ocrReviewBox = document.getElementById("ocr-review-box");
  const ocrProgressWrap = document.getElementById("ocr-progress-bar-wrap");
  const ocrProgressBar = document.getElementById("ocr-progress-bar");
  const enhancedWrap = document.getElementById("ocr-enhanced-preview-wrap");
  const enhancedImg = document.getElementById("ocr-enhanced-preview");
  const descInput = document.getElementById("upload-desc-input");

  setupAudioRecorder();

  document.getElementById("btn-open-upload")?.addEventListener("click", () => {
    closeSidebarMenu();
    openUploadModal(state.selectedMemberId || "abuelo-pat", "photo");
  });

  document.getElementById("btn-upload-for-member")?.addEventListener("click", () => {
    openUploadModal(state.selectedMemberId || "abuelo-pat", "photo");
  });

  const closeUpload = () => {
    stopAudioRecordingIfActive();
    closeModalDialog(modal);
  };
  modal?.addEventListener("close", () => stopAudioRecordingIfActive());
  document.getElementById("btn-close-upload-modal")?.addEventListener("click", closeUpload);
  document.getElementById("btn-cancel-upload")?.addEventListener("click", closeUpload);

  typeSelect?.addEventListener("change", () => updateUploadModalFields());
  memberSelect?.addEventListener("change", () => {
    updateAudioTargetOptions(memberSelect.value);
  });

  ytToggle?.addEventListener("change", () => {
    if (ytToggle.checked) {
      ytStatusText.innerHTML = `<strong>Activado:</strong> Se sube al canal del propietario como <em>Oculto</em> con calidad adaptativa (240p/480p/720p).`;
      submitBtn.textContent = "🎬 Subir a Drive + YouTube";
    } else {
      ytStatusText.innerHTML = `<strong>Desactivado:</strong> Se guardará <em>únicamente en el Google Drive del propietario</em>.`;
      submitBtn.textContent = "☁️ Subir solo a Drive";
    }
  });

  ocrToggle?.addEventListener("change", () => {
    ocrWorkspace?.classList.toggle("hidden", !ocrToggle.checked);
    if (!ocrToggle.checked) {
      setOcrStatusBadge("manual");
    }
  });

  document.getElementById("btn-save-user-gemini-key")?.addEventListener("click", () => {
    const val = (document.getElementById("input-user-gemini-key")?.value || "").trim();
    if (!val) {
      showToast("⚠️ Pegá tu clave gratuita de Google AI Studio primero.");
      return;
    }
    setUserGeminiKey(val);
    syncOcrCloudControls();
    const upToggle = document.getElementById("upload-ocr-cloud-toggle");
    if (upToggle) upToggle.checked = true;
    showToast("🔑 Clave guardada solo en tu navegador (consumirá tu propia cuota gratuita)");
  });

  document.getElementById("btn-clear-user-gemini-key")?.addEventListener("click", () => {
    setUserGeminiKey("");
    syncOcrCloudControls();
    showToast("🗑️ Clave personal eliminada de este navegador");
  });

  btnRunOcr?.addEventListener("click", async () => {
    if (!state.pendingUploadDataUrl) {
      showToast("📄 Primero elegí una imagen, PDF, Word (.doc/.docx), Libre/OpenOffice (.odt) o .txt.");
      return;
    }

    const useCloud = Boolean(document.getElementById("upload-ocr-cloud-toggle")?.checked);
    btnRunOcr.disabled = true;
    ocrProgressWrap?.classList.remove("hidden");
    setOcrStatusBadge("pending_review", useCloud ? "☁️ Leyendo con Google Gemini..." : "⏳ Extrayendo texto...");

    const res = await runHybridOCR(
      state.pendingUploadDataUrl,
      (pct, statusText) => {
        if (ocrProgressBar) ocrProgressBar.style.width = `${pct}%`;
        setOcrStatusBadge("pending_review", statusText);
      },
      state.pendingUploadFileName,
      useCloud
    );

    btnRunOcr.disabled = false;
    ocrReviewBox?.classList.remove("hidden");

    if (res.enhancedDataUrl) {
      state.pendingEnhancedScanUrl = res.enhancedDataUrl;
      if (enhancedImg) enhancedImg.src = res.enhancedDataUrl;
      enhancedWrap?.classList.remove("hidden");
    } else {
      enhancedWrap?.classList.add("hidden");
    }

    if (res.text) {
      state.ocrRawText = res.text;
      descInput.value = cleanOcrText(res.text);
      setOcrStatusBadge("pending_review", `📝 ${res.engineLabel || "OCR"} · Revisá y aprobá`);
      showToast(`✨ Texto extraído (${res.engineLabel || "OCR"}). Corregilo si hace falta y aprobá.`);
    } else {
      setOcrStatusBadge("pending_review", "✍️ Revisión manual asistida");
      showToast(res.error || "No se detectó texto claro; podés escribirlo manualmente.");
    }
  });

  document.getElementById("btn-ocr-clean-lines")?.addEventListener("click", () => {
    descInput.value = cleanOcrText(descInput.value);
    showToast("🧹 Saltos de línea corregidos");
  });

  document.getElementById("btn-ocr-approve")?.addEventListener("click", () => {
    setOcrStatusBadge("approved");
    showToast("✅ Extracción OCR marcada como aprobada");
  });

  document.getElementById("btn-ocr-mark-pending")?.addEventListener("click", () => {
    setOcrStatusBadge("pending_review");
    showToast("⏳ Quedará marcada para revisar después");
  });

  document.getElementById("btn-ocr-skip-text")?.addEventListener("click", () => {
    descInput.value = "";
    setOcrStatusBadge("image_only");
    showToast("🖼️ Texto omitido: se subirá solo el archivo");
  });

function renderUploadQueueWidget() {
  const widget = document.getElementById("upload-queue-widget");
  if (!widget) return;
  if (!state.uploadQueue || state.uploadQueue.length === 0) {
    widget.classList.add("hidden");
    widget.replaceChildren();
    return;
  }
  widget.classList.remove("hidden");
  widget.innerHTML =
    `<div class="text-[11px] font-bold text-stone-800 flex items-center justify-between">
       <span>📤 Subida (${state.uploadQueue.length})</span>
     </div>` +
    state.uploadQueue
      .map((item) => {
        const icon = item.status === "done" ? "✅" : item.status === "error" ? "❌" : item.status === "uploading" ? "⏳" : "🕒";
        return `
          <div class="upload-queue-item">
            <div class="flex items-center justify-between gap-2">
              <span class="truncate font-semibold">${icon} ${escapeHTML(item.label)}</span>
              <span class="text-[11px] text-stone-600 shrink-0">${item.progress}%</span>
            </div>
            <div class="upload-queue-track">
              <div class="upload-queue-fill" style="width:${Math.max(0, Math.min(100, item.progress))}%"></div>
            </div>
            ${item.error ? `<div class="text-[10px] text-red-700 leading-tight">${escapeHTML(item.error)}</div>` : ""}
            ${
              item.status === "error"
                ? `<div class="flex gap-1 mt-0.5">
                     <button type="button" class="btn-secondary text-[10px] py-0.5 px-1.5" data-retry-upload="${escapeHTML(item.id)}">↻ Reintentar</button>
                     <button type="button" class="btn-ghost text-[10px] py-0.5 px-1.5" data-dismiss-upload="${escapeHTML(item.id)}">✕</button>
                   </div>`
                : ""
            }
          </div>
        `;
      })
      .join("");

  widget.querySelectorAll("[data-retry-upload]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = state.uploadQueue.find((it) => it.id === btn.dataset.retryUpload);
      if (!target) return;
      target.status = "queued";
      target.retries = 0;
      target.progress = 0;
      target.error = "";
      renderUploadQueueWidget();
      processUploadQueue();
    });
  });

  widget.querySelectorAll("[data-dismiss-upload]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.uploadQueue = state.uploadQueue.filter((it) => it.id !== btn.dataset.dismissUpload);
      renderUploadQueueWidget();
    });
  });
}

function sendUploadViaXhr(url, bodyOrFile, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url, true);
    xhr.withCredentials = true;
    if (typeof bodyOrFile === "string") {
      xhr.setRequestHeader("Content-Type", "application/json");
    } else if (bodyOrFile && bodyOrFile.type) {
      xhr.setRequestHeader("Content-Type", bodyOrFile.type);
    }
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && typeof onProgress === "function") {
        onProgress(Math.round((ev.loaded / ev.total) * 100));
      }
    };
    xhr.onload = () => {
      try {
        const parsed = JSON.parse(xhr.responseText || "{}");
        if (xhr.status >= 200 && xhr.status < 300 && parsed.ok) {
          resolve(parsed);
        } else {
          const err = new Error(parsed.error || `Error ${xhr.status}`);
          if (xhr.status === 0 || xhr.status === 502 || xhr.status === 503 || xhr.status === 504) {
            err.retryable = true;
          }
          reject(err);
        }
      } catch (_) {
        const err = new Error(`Respuesta inválida (${xhr.status})`);
        if (xhr.status === 0 || xhr.status === 502 || xhr.status === 503 || xhr.status === 504) {
          err.retryable = true;
        }
        reject(err);
      }
    };
    xhr.onerror = () => {
      const err = new Error("Error de red al subir el archivo.");
      err.retryable = true;
      reject(err);
    };
    xhr.onabort = () => reject(new Error("Subida cancelada."));
    xhr.send(bodyOrFile);
  });
}

async function processUploadQueue() {
  if (state.uploadQueueRunning) return;
  state.uploadQueueRunning = true;
  try {
    while (true) {
      const nextItem = state.uploadQueue.find((it) => it.status === "queued");
      if (!nextItem) break;
      nextItem.status = "uploading";
      nextItem.progress = 5;
      renderUploadQueueWidget();
      try {
        let json;
        if (nextItem.rawFile) {
          const qs = new URLSearchParams({
            treeId: state.currentTreeId || "default",
            memberId: nextItem.memberId,
            mediaType: nextItem.mediaType,
            title: nextItem.title,
            date: nextItem.date,
            description: nextItem.description,
            fileName: nextItem.rawFile.name || "",
            mimeType: nextItem.rawFile.type || "",
            youtubeUpload: nextItem.youtubeUpload ? "1" : "0",
            audioTarget: nextItem.audioTarget || "bio",
            paperType: nextItem.paperType || "aged-cream"
          });
          json = await sendUploadViaXhr(`/api/family/upload-file?${qs.toString()}`, nextItem.rawFile, (pct) => {
            nextItem.progress = pct;
            renderUploadQueueWidget();
          });
        } else {
          json = await sendUploadViaXhr(
            "/api/family/upload",
            JSON.stringify({ treeId: state.currentTreeId || "default", ...nextItem.jsonPayload }),
            (pct) => {
              nextItem.progress = pct;
              renderUploadQueueWidget();
            }
          );
        }
        nextItem.status = "done";
        nextItem.progress = 100;
        nextItem.error = "";
        if (json.member) {
          const idx = state.members.findIndex((m) => m.id === nextItem.memberId);
          if (idx !== -1) state.members[idx] = json.member;
        }
        if (Array.isArray(json.pendingApprovals)) state.pendingApprovals = json.pendingApprovals;
        if (json.historyLog) state.historyLog = json.historyLog;
        renderAll();
        if (state.selectedMemberId === nextItem.memberId) {
          openMemberDrawer(nextItem.memberId);
        }
        showToast(
          json.codecWarning
            ? `⚠️ '${nextItem.title}' guardado, pero ${json.codecWarning} (puede no verse en navegadores).`
            : json.status === "pending_approval"
              ? `⏳ '${nextItem.title}' subido: esperando aprobación del Propietario`
              : `✅ '${nextItem.title}' guardado correctamente`
        );
      } catch (err) {
        if (err && err.retryable && (nextItem.retries || 0) < 4) {
          nextItem.retries = (nextItem.retries || 0) + 1;
          nextItem.status = "queued";
          nextItem.progress = 0;
          nextItem.error = `Reconectando con el servidor (${nextItem.retries}/4)...`;
          renderUploadQueueWidget();
          await new Promise((r) => setTimeout(r, 3500));
          continue;
        }
        nextItem.status = "error";
        nextItem.error = err.message || "No se pudo subir";
        showToast(`⚠️ Error subiendo '${nextItem.title}': ${nextItem.error}`);
      }
      renderUploadQueueWidget();
    }
  } finally {
    state.uploadQueueRunning = false;
    setTimeout(() => {
      state.uploadQueue = state.uploadQueue.filter(
        (it) => it.status === "queued" || it.status === "uploading" || it.status === "error"
      );
      renderUploadQueueWidget();
    }, 3500);
  }
}

  fileInput?.addEventListener("change", async () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      state.pendingUploadFile = null;
      state.pendingUploadDataUrl = null;
      state.pendingUploadFileName = "";
      syncOcrCloudControls();
      return;
    }
    const maxFileBytes = typeSelect.value === "video" ? 100 * 1024 * 1024 : 25 * 1024 * 1024;
    if (file.size > maxFileBytes) {
      fileInput.value = "";
      state.pendingUploadFile = null;
      state.pendingUploadDataUrl = null;
      state.pendingUploadFileName = "";
      const maxMb = maxFileBytes / (1024 * 1024);
      showToast(`⚠️ El archivo supera el límite de ${maxMb} MB permitido.`);
      syncOcrCloudControls();
      return;
    }
    const isAudioFile =
      (file.type || "").toLowerCase().startsWith("audio/") ||
      /\.(mp3|wav|m4a|ogg|opus|webm|aac|flac)$/i.test(file.name || "");
    if (isAudioFile) {
      const durRes = await checkAudioFileDuration(file);
      if (!durRes.ok) {
        fileInput.value = "";
        state.pendingUploadFile = null;
        state.pendingUploadDataUrl = null;
        state.pendingUploadFileName = "";
        showToast("⚠️ El audio supera el límite máximo de 10 minutos.");
        syncOcrCloudControls();
        return;
      }
    }
    state.pendingUploadFile = file;
    state.pendingUploadFileName = file.name || "";
    if (typeSelect.value === "video") {
      state.pendingUploadDataUrl = null;
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      state.pendingUploadDataUrl = ev.target.result;
      if (typeSelect.value === "audio" || (typeSelect.value === "letter" && isAudioFile)) {
        const previewEl = document.getElementById("audio-record-preview");
        if (previewEl) {
          previewEl.src = ev.target.result;
          previewEl.classList.remove("hidden");
        }
      }
      if (typeSelect.value === "letter" && isAudioFile) {
        if (ocrToggle) {
          ocrToggle.checked = true;
          ocrWorkspace?.classList.remove("hidden");
        }
        const cloudToggleEl = document.getElementById("upload-ocr-cloud-toggle");
        const canDirect = isCurrentUserOwner() ? Boolean(getMetadata().cloudOcrEnabled) : Boolean(getUserGeminiKey());
        if (cloudToggleEl && canDirect) cloudToggleEl.checked = true;
        syncOcrCloudControls();
        const reqAudioToggle = document.getElementById("upload-request-cloud-audio-toggle");
        const reqAudioWrap = document.getElementById("upload-request-cloud-audio-wrap");
        if (reqAudioToggle && reqAudioWrap && !reqAudioWrap.classList.contains("hidden")) {
          reqAudioToggle.checked = true;
        }
      } else {
        syncOcrCloudControls();
      }
    };
    reader.readAsDataURL(file);
  });

  letterAudioInput?.addEventListener("change", async () => {
    const file = letterAudioInput.files && letterAudioInput.files[0];
    if (!file) {
      state.pendingUploadAudioDataUrl = null;
      return;
    }
    const durRes = await checkAudioFileDuration(file);
    if (!durRes.ok) {
      letterAudioInput.value = "";
      state.pendingUploadAudioDataUrl = null;
      showToast("⚠️ El audio supera el límite máximo de 10 minutos.");
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      state.pendingUploadAudioDataUrl = ev.target.result;
      showToast("🎙️ Audio adjuntado al recuerdo");
    };
    reader.readAsDataURL(file);
  });

  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!canCurrentUserEdit()) {
      showToast("⛔ No tienes permisos de edición para subir archivos.");
      return;
    }

    const mediaType = typeSelect.value;
    const extVideoInput = document.getElementById("upload-external-video-url");
    const externalVideoUrl = mediaType === "video" ? (extVideoInput?.value || "").trim() : "";
    const customChecks = [];
    if (mediaType === "audio" && !state.pendingUploadDataUrl && !state.pendingUploadFile) {
      customChecks.push({
        el: document.getElementById("file-drop-zone"),
        ok: false,
        msg: "Grabá un audio o elegí un archivo (.mp3, .wav, .m4a) antes de guardar."
      });
    }
    if (mediaType === "video" && !state.pendingUploadFile && !externalVideoUrl) {
      customChecks.push({
        el: extVideoInput || document.getElementById("file-drop-zone"),
        ok: false,
        msg: "Elegí un archivo de video o pegá un enlace de YouTube / Google Drive."
      });
    }
    if (!validateFormVisibly(form, customChecks)) return;

    const memberId = memberSelect.value;
    const title = document.getElementById("upload-title-input").value.trim();
    const date = document.getElementById("upload-date-input").value.trim();
    const description = descInput.value.trim();
    const paperType = document.getElementById("upload-paper-select").value;
    const externalDocUrl = (document.getElementById("upload-external-doc-url")?.value || "").trim();
    const youtubeUpload = ytToggle.checked;
    const audioTarget = document.getElementById("upload-audio-target")?.value || "bio";

    const useStreaming =
      Boolean(state.pendingUploadFile) &&
      !externalVideoUrl &&
      (mediaType === "video" ||
        (mediaType !== "letter" && !state.pendingUploadDataUrl) ||
        (mediaType === "photo" && !state.pendingEnhancedScanUrl));

    const queueItem = {
      id: `up-${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
      label: title || state.pendingUploadFileName || "Archivo",
      memberId,
      mediaType,
      title,
      date,
      description,
      youtubeUpload,
      audioTarget,
      paperType,
      status: "queued",
      progress: 0,
      error: "",
      rawFile: useStreaming ? state.pendingUploadFile : null,
      jsonPayload: useStreaming
        ? null
        : {
            memberId,
            mediaType,
            title,
            date,
            description,
            paperType,
            externalDocUrl: mediaType === "letter" ? externalDocUrl : "",
            externalVideoUrl,
            fileName: state.pendingUploadFileName,
            youtubeUpload,
            audioTarget,
            ocrEnabled: Boolean(ocrToggle?.checked),
            ocrStatus: mediaType === "letter" ? state.ocrStatus : undefined,
            ocrRawText: state.ocrRawText,
            enhancedDataUrl: state.pendingEnhancedScanUrl,
            dataUrl: state.pendingUploadDataUrl,
            audioDataUrl: state.pendingUploadAudioDataUrl,
            requestCloudTranscription: Boolean(
              mediaType === "letter" &&
              document.getElementById("upload-request-cloud-audio-toggle")?.checked &&
              !document.getElementById("upload-request-cloud-audio-wrap")?.classList.contains("hidden")
            )
          }
    };

    stopAudioRecordingIfActive();
    state.pendingUploadFile = null;
    state.pendingUploadDataUrl = null;
    state.pendingUploadFileName = "";
    state.pendingUploadAudioDataUrl = null;
    state.pendingEnhancedScanUrl = null;
    state.ocrRawText = "";
    if (extVideoInput) extVideoInput.value = "";
    closeModalDialog(modal);
    form.reset();

    state.uploadQueue.push(queueItem);
    renderUploadQueueWidget();
    showToast(`📤 '${title}' agregado a la cola de subida...`);
    processUploadQueue();
  });
}

function openUploadModal(defaultMemberId, defaultType = "photo", presetAudioTarget = "bio") {
  if (!canCurrentUserEdit()) {
    showToast("👁️ Estás en Modo Solo Lectura.");
    return;
  }
  clearFormValidation(document.getElementById("form-upload-media"));
  const meta = getMetadata();
  document.getElementById("upload-owner-label").textContent = meta.ownerEmail;

  const select = document.getElementById("upload-member-select");
  select.innerHTML = state.members
    .map((m) => `<option value="${escapeHTML(m.id)}" ${m.id === defaultMemberId ? "selected" : ""}>${escapeHTML(m.name)} (${escapeHTML(m.role)})</option>`)
    .join("");

  document.getElementById("upload-type-select").value = defaultType;
  updateAudioTargetOptions(select.value || defaultMemberId, presetAudioTarget);

  state.pendingUploadFile = null;
  state.pendingUploadDataUrl = null;
  state.pendingUploadFileName = "";
  state.pendingUploadAudioDataUrl = null;
  state.pendingEnhancedScanUrl = null;
  state.ocrRawText = "";
  const extVidEl = document.getElementById("upload-external-video-url");
  if (extVidEl) extVidEl.value = "";
  setOcrStatusBadge("manual");

  document.getElementById("upload-file-input").value = "";
  const extDocInput = document.getElementById("upload-external-doc-url");
  if (extDocInput) extDocInput.value = "";
  const letterAudioInput = document.getElementById("upload-letter-audio-input");
  if (letterAudioInput) letterAudioInput.value = "";
  const previewEl = document.getElementById("audio-record-preview");
  if (previewEl) {
    previewEl.src = "";
    previewEl.classList.add("hidden");
  }
  const timerEl = document.getElementById("audio-record-timer");
  if (timerEl) timerEl.classList.add("hidden");

  const ocrToggle = document.getElementById("upload-ocr-toggle");
  if (ocrToggle) ocrToggle.checked = false;
  document.getElementById("upload-ocr-workspace")?.classList.add("hidden");
  document.getElementById("ocr-review-box")?.classList.add("hidden");
  document.getElementById("ocr-progress-bar-wrap")?.classList.add("hidden");
  document.getElementById("ocr-enhanced-preview-wrap")?.classList.add("hidden");

  updateUploadModalFields();
  syncOcrCloudControls();
  resetDateFieldMode("btn-toggle-upload-date-mode", "upload-date-input", "upload-date-picker");
  openModalDialog("modal-upload");
}

function updateUploadModalFields() {
  const mediaType = document.getElementById("upload-type-select").value;
  const letterOpts = document.getElementById("upload-letter-options");
  const audioOpts = document.getElementById("upload-audio-options");
  const recorderWrap = document.getElementById("upload-recorder-wrap");
  const videoOpts = document.getElementById("upload-video-options");
  const descLabel = document.getElementById("upload-desc-label");
  const descInput = document.getElementById("upload-desc-input");
  const fileInput = document.getElementById("upload-file-input");
  const dropText = document.getElementById("file-drop-text");
  const submitBtn = document.getElementById("btn-submit-upload");
  const ytToggle = document.getElementById("upload-youtube-toggle");

  letterOpts?.classList.toggle("hidden", mediaType !== "letter");
  audioOpts?.classList.toggle("hidden", mediaType !== "audio");
  recorderWrap?.classList.toggle("hidden", mediaType !== "letter" && mediaType !== "audio");
  videoOpts?.classList.toggle("hidden", mediaType !== "video");

  if (mediaType === "letter") {
    if (fileInput) fileInput.accept = "image/*,audio/*,.pdf,.doc,.docx,.odt,.txt";
    if (dropText) {
      dropText.innerHTML = "📜 <strong>Elegir carta/documento (imagen, PDF, Word, ODT, .txt) o audio (máx. 10 min)</strong>";
    }
    descLabel.firstChild.textContent = "Texto del recuerdo / Transcripción editable (opcional):";
    if (descInput) descInput.required = false;
    submitBtn.textContent = "☁️ Guardar Recuerdo";
  } else if (mediaType === "audio") {
    if (fileInput) fileInput.accept = "audio/*";
    if (dropText) dropText.innerHTML = "🎙️ <strong>Elegir archivo de audio (.mp3, .wav, .m4a, .ogg · máx. 10 min) o grabar abajo</strong>";
    descLabel.firstChild.textContent = "Nota o descripción breve del audio (opcional):";
    if (descInput) descInput.required = false;
    submitBtn.textContent = "🎙️ Subir Audio al Drive";
  } else if (mediaType === "video") {
    if (fileInput) fileInput.accept = "video/*";
    if (dropText) dropText.innerHTML = "🎬 <strong>Elegir video familiar de tu dispositivo</strong>";
    descLabel.firstChild.textContent = "Descripción o historia de este video:";
    if (descInput) descInput.required = false;
    submitBtn.textContent = ytToggle.checked
      ? "🎬 Subir a Drive + YouTube"
      : "☁️ Subir solo a Drive";
  } else {
    if (fileInput) fileInput.accept = "image/*";
    if (dropText) dropText.innerHTML = "📷 <strong>Elegir fotografía de tu dispositivo</strong>";
    descLabel.firstChild.textContent = "Epígrafe o historia de la fotografía:";
    if (descInput) {
      descInput.required = true;
      descInput.dataset.label = "Epígrafe o historia de la fotografía";
    }
    submitBtn.textContent = "☁️ Subir Fotografía a Drive";
  }
}

/* ==========================================================================
   MODAL 6: REVISIÓN, CORRECCIÓN Y APROBACIÓN OCR SOBRE CARTAS EXISTENTES
   ========================================================================== */
function setupOcrReviewModal() {
  const modal = document.getElementById("modal-ocr-review");
  if (!modal) return;

  const btnClose = document.getElementById("btn-close-ocr-review");
  const btnRerun = document.getElementById("btn-modal-rerun-ocr");
  const btnClean = document.getElementById("btn-modal-ocr-clean");
  const btnPending = document.getElementById("btn-modal-ocr-save-pending");
  const btnApprove = document.getElementById("btn-modal-ocr-approve");
  const textarea = document.getElementById("ocr-review-textarea");
  const progressLabel = document.getElementById("ocr-modal-progress");

  btnClose?.addEventListener("click", () => closeModalDialog(modal));

  btnClean?.addEventListener("click", () => {
    textarea.value = cleanOcrText(textarea.value);
    showToast("🧹 Saltos de línea limpios");
  });

  btnRerun?.addEventListener("click", async () => {
    const member = state.members.find((m) => m.id === state.ocrReviewMemberId);
    const letter = member?.letters?.find((l) => l.id === state.ocrReviewLetterId);
    const imgSrc = letter?.scanImageUrl || letter?.enhancedScanUrl;
    const mediaSrc = imgSrc || letter?.customAudioUrl;
    if (!mediaSrc) {
      showToast("⚠️ Este recuerdo no tiene imagen escaneada ni audio adjunto para procesar.");
      return;
    }

    const useCloud = Boolean(document.getElementById("modal-ocr-cloud-toggle")?.checked);
    btnRerun.disabled = true;
    if (progressLabel) progressLabel.textContent = imgSrc ? "Cargando imagen..." : "Cargando audio...";
    try {
      const resp = await fetch(mediaSrc);
      const blob = await resp.blob();
      const dataUrl = await new Promise((resolve) => {
        const reader = new FileReader();
        reader.onload = (ev) => resolve(ev.target.result);
        reader.readAsDataURL(blob);
      });
      const fname = imgSrc ? "" : (mediaSrc.split("/").pop() || "audio.mp3");
      const res = await runHybridOCR(
        dataUrl,
        (_, msg) => {
          if (progressLabel) progressLabel.textContent = msg;
        },
        fname,
        useCloud
      );
      if (res.text) {
        textarea.value = cleanOcrText(res.text);
        if (progressLabel) progressLabel.textContent = `✨ ${res.engineLabel || "OCR"} · Listo para revisar y aprobar`;
      } else {
        if (progressLabel) progressLabel.textContent = res.error || "Sin texto detectado";
      }
    } catch (_) {
      if (progressLabel) progressLabel.textContent = "Error al procesar el recuerdo";
    } finally {
      btnRerun.disabled = false;
    }
  });

  document.getElementById("btn-modal-request-cloud-ocr")?.addEventListener("click", async () => {
    const json = await apiPost("/api/family/request-cloud-ocr", {
      memberId: state.ocrReviewMemberId,
      letterId: state.ocrReviewLetterId
    });
    if (!json.ok || !json.data) return;
    state.pendingApprovals = json.data.pendingApprovals || [];
    state.historyLog = json.data.historyLog || [];
    updateRoleUI();
    showToast("⚖️ Solicitud enviada al propietario para autorizar OCR en la nube");
  });

  const saveOcrDecision = async (ocrStatus) => {
    const memberId = state.ocrReviewMemberId;
    const letterId = state.ocrReviewLetterId;
    const text = textarea.value.trim();

    const json = await apiPost("/api/family/update-letter-ocr", {
      memberId,
      letterId,
      text,
      ocrStatus
    });
    if (!json.ok) return;

    if (json.member) {
      const idx = state.members.findIndex((m) => m.id === memberId);
      if (idx !== -1) state.members[idx] = json.member;
    }
    if (json.historyLog) state.historyLog = json.historyLog;

    closeModalDialog(modal);
    renderAll();
    openMemberDrawer(memberId);
    document.querySelector(`.drawer-tab[data-tab="letters"]`)?.click();
    showToast(
      ocrStatus === "approved"
        ? "✅ Transcripción OCR aprobada y guardada"
        : "📝 Borrador de transcripción guardado para revisar luego"
    );
  };

  btnPending?.addEventListener("click", () => saveOcrDecision("pending_review"));
  btnApprove?.addEventListener("click", () => saveOcrDecision("approved"));
}

function openOcrReviewModal(memberId, letterId) {
  const member = state.members.find((m) => m.id === memberId);
  const letter = member?.letters?.find((l) => l.id === letterId);
  if (!member || !letter) return;

  state.ocrReviewMemberId = memberId;
  state.ocrReviewLetterId = letterId;

  document.getElementById("ocr-review-letter-title").textContent = `${letter.title} (${letter.date}) · ${member.name}`;
  const pill = document.getElementById("ocr-review-status-pill");
  if (pill) {
    pill.className = "ocr-badge";
    if (letter.ocrStatus === "approved") {
      pill.classList.add("ocr-badge-approved");
      pill.textContent = "✅ OCR Aprobado";
    } else if (letter.ocrStatus === "pending_review") {
      pill.classList.add("ocr-badge-pending");
      pill.textContent = "⏳ Pendiente de revisión";
    } else {
      pill.classList.add("ocr-badge-manual");
      pill.textContent = "📝 Edición manual / OCR";
    }
  }

  const imgEl = document.getElementById("ocr-review-image");
  const audioEl = document.getElementById("ocr-review-audio-preview");
  const noImgEl = document.getElementById("ocr-review-no-image");
  const srcImg = letter.enhancedScanUrl || letter.scanImageUrl;
  const srcAudio = letter.customAudioUrl;
  if (srcImg) {
    imgEl.src = srcImg;
    imgEl.classList.remove("hidden");
  } else {
    imgEl.classList.add("hidden");
  }
  if (audioEl) {
    if (srcAudio) {
      audioEl.src = srcAudio;
      audioEl.classList.remove("hidden");
    } else {
      audioEl.src = "";
      audioEl.classList.add("hidden");
    }
  }
  noImgEl.classList.toggle("hidden", Boolean(srcImg || srcAudio));

  document.getElementById("ocr-review-textarea").value = (letter.paragraphs || []).join("\n\n");
  document.getElementById("ocr-modal-progress").textContent = "";
  syncOcrCloudControls();
  openModalDialog("modal-ocr-review");
}

/* ==========================================================================
   MODAL 7 & 8: COMENTARIOS Y SUGERENCIAS DE LECTORES (PUNTO 6)
   ========================================================================== */
function openSubmitCommentModal(presetMemberId = "", opts = {}) {
  if (isCurrentUserPin()) return;
  const modal = document.getElementById("modal-submit-comment");
  const form = document.getElementById("form-submit-comment");
  const select = document.getElementById("comment-member-select");
  if (!modal || !select) return;
  clearFormValidation(form);

  select.innerHTML =
    `<option value="">🌳 General del árbol familiar</option>` +
    state.members
      .map((m) => `<option value="${escapeHTML(m.id)}" ${m.id === presetMemberId ? "selected" : ""}>${escapeHTML(m.name)} (${escapeHTML(m.role)})</option>`)
      .join("");

  const authorInput = document.getElementById("comment-author-input");
  if (authorInput) {
    authorInput.value = state.currentDisplayName || state.currentUserEmail || "";
  }
  const verifiedBox = document.getElementById("comment-verified-identity");
  if (verifiedBox) {
    const email = state.currentUserEmail || "";
    const roleLbl = getUserRoleLabel(email);
    if (email.startsWith("codigo:")) {
      const codeVal = email.split("codigo:", 1)[1].trim().toUpperCase();
      verifiedBox.textContent = `🔐 Identidad registrada automáticamente: Código PIN ${codeVal} (${roleLbl})`;
    } else {
      verifiedBox.textContent = `🔐 Identidad registrada automáticamente: Cuenta Google ${email || "—"} (${roleLbl})`;
    }
  }
  const catSelect = document.getElementById("comment-category-select");
  if (catSelect && opts.category) catSelect.value = opts.category;
  const msgInput = document.getElementById("comment-message-input");
  if (msgInput) msgInput.value = opts.prefill || "";
  openModalDialog(modal);
}

function setupCommentsModals() {
  const submitModal = document.getElementById("modal-submit-comment");
  const inboxModal = document.getElementById("modal-comments-inbox");

  document.getElementById("btn-quick-comment")?.addEventListener("click", (e) => {
    e.stopPropagation();
    openSubmitCommentModal(state.selectedMemberId || "");
  });
  document.getElementById("btn-drawer-suggest-comment")?.addEventListener("click", () => {
    openSubmitCommentModal(state.selectedMemberId || "");
  });
  document.getElementById("btn-open-submit-comment")?.addEventListener("click", () => {
    closeSidebarMenu();
    openSubmitCommentModal(state.selectedMemberId || "");
  });

  document.getElementById("btn-close-submit-comment")?.addEventListener("click", () => closeModalDialog(submitModal));
  document.getElementById("btn-cancel-submit-comment")?.addEventListener("click", () => closeModalDialog(submitModal));

  const formComment = document.getElementById("form-submit-comment");
  formComment?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!validateFormVisibly(formComment)) return;
    const authorName = document.getElementById("comment-author-input").value.trim();
    const memberId = document.getElementById("comment-member-select").value;
    const category = document.getElementById("comment-category-select").value;
    const message = document.getElementById("comment-message-input").value.trim();

    const json = await apiPost("/api/family/comments", {
      authorName,
      memberId,
      category,
      message
    });
    if (!json.ok) return;
    if (json.readerComments) state.readerComments = json.readerComments;

    formComment.reset();
    closeModalDialog(submitModal);
    updateRoleUI();
    showToast("📨 Sugerencia enviada a los editores del árbol");
  });

  document.getElementById("btn-open-comments-inbox")?.addEventListener("click", () => {
    if (!canCurrentUserEdit()) {
      showToast("⛔ Solo Editores y Co-editores pueden ver la bandeja de sugerencias.");
      return;
    }
    closeSidebarMenu();
    renderCommentsInbox();
    openModalDialog(inboxModal);
  });
  document.getElementById("btn-close-comments-inbox")?.addEventListener("click", () => closeModalDialog(inboxModal));
}

function renderCommentsInbox() {
  const container = document.getElementById("comments-inbox-list");
  if (!container) return;
  const list = state.readerComments || [];
  if (list.length === 0) {
    container.innerHTML = `<div class="bio-story-card text-center text-xs">No hay comentarios ni sugerencias de lectores todavía.</div>`;
    return;
  }

  container.innerHTML = list
    .map((c) => {
      const hasMember = Boolean(c.memberId && state.members.some((m) => m.id === c.memberId));
      const navBtn = hasMember
        ? `<button class="btn-secondary text-[11px] py-1 px-2" data-goto-member="${escapeHTML(c.memberId)}">🎯 Ir al familiar</button>`
        : `<button class="btn-ghost text-[11px] py-1 px-2" data-goto-map="1">🗺️ Ver mapa</button>`;

      return `
      <div class="perm-item flex-col items-stretch gap-1.5 p-3">
        <div class="flex justify-between items-center gap-2 flex-wrap">
          <span class="role-badge">${escapeHTML(c.category)} · ${escapeHTML(c.memberName)}</span>
          <span class="text-[11px] text-stone-500">${escapeHTML(c.createdAt)}</span>
        </div>
        <div class="text-xs font-bold text-stone-800">De: ${escapeHTML(c.authorName)}</div>
        <div class="text-[11px] text-stone-600 bg-stone-100 px-2 py-1 rounded border border-stone-200">
          🔐 ${escapeHTML(c.sessionLabel || c.authorEmail || "")}${c.authorRole ? ` · <strong>${escapeHTML(c.authorRole)}</strong>` : ""}
        </div>
        <div class="text-xs text-stone-700 bg-white p-2 rounded border border-stone-200">${escapeHTML(c.message)}</div>
        <div class="flex justify-between items-center flex-wrap gap-2 mt-1">
          <div>${navBtn}</div>
          <div class="flex items-center gap-1.5">
            ${
              c.status === "resolved"
                ? `<span class="ocr-badge ocr-badge-approved">✅ Resuelto</span>`
                : `<button class="btn-secondary text-[11px] py-1 px-2" data-resolve-cmt="${escapeHTML(c.id)}">✅ Marcar resuelto</button>`
            }
            <button class="btn-ghost text-[11px] py-1 px-2" data-dismiss-cmt="${escapeHTML(c.id)}">🗑️ Descartar</button>
          </div>
        </div>
      </div>
    `;
    })
    .join("");

  const inboxModal = document.getElementById("modal-comments-inbox");

  container.querySelectorAll("[data-goto-member]").forEach((b) =>
    b.addEventListener("click", () => {
      const targetId = b.dataset.gotoMember;
      closeModalDialog(inboxModal);
      if (state.viewMode === "canvas") {
        flyToMember(targetId);
      } else if (state.viewMode === "focus") {
        state.focusMemberId = targetId;
        renderFocusView();
        openMemberDrawer(targetId);
      } else {
        openMemberDrawer(targetId);
      }
    })
  );

  container.querySelectorAll("[data-goto-map]").forEach((b) =>
    b.addEventListener("click", () => {
      closeModalDialog(inboxModal);
      if (state.viewMode !== "canvas") switchViewMode("canvas");
      fitTreeToScreen(true);
    })
  );

  const handleCommentAction = async (commentId, action) => {
    const json = await apiPost("/api/family/comments/resolve", { commentId, action });
    if (!json.ok) return;
    state.readerComments = json.readerComments || [];
    if (json.historyLog) state.historyLog = json.historyLog;
    updateRoleUI();
    renderCommentsInbox();
    showToast(action === "dismiss" ? "🗑️ Sugerencia descartada" : "✅ Sugerencia marcada como resuelta");
  };

  container.querySelectorAll("[data-resolve-cmt]").forEach((b) =>
    b.addEventListener("click", () => handleCommentAction(b.dataset.resolveCmt, "resolved"))
  );
  container.querySelectorAll("[data-dismiss-cmt]").forEach((b) =>
    b.addEventListener("click", () => handleCommentAction(b.dataset.dismissCmt, "dismiss"))
  );
}

/* ==========================================================================
   SELECTOR DE FECHAS CON CALENDARIO INTERACTIVO (PUNTO 1)
   ========================================================================== */
function formatIsoDateToReadable(iso) {
  if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

function resetDateFieldMode(btnId, textId, dateId) {
  const btn = document.getElementById(btnId);
  const textInput = document.getElementById(textId);
  const dateInput = document.getElementById(dateId);
  if (textInput) textInput.classList.remove("hidden");
  if (dateInput) {
    dateInput.classList.add("hidden");
    dateInput.value = "";
  }
  if (btn) btn.textContent = "📅 Calendario";
}

function setupDatePickers() {
  const todayIso = new Date().toISOString().slice(0, 10);
  const birthDateEl = document.getElementById("member-birth-date");
  if (birthDateEl) birthDateEl.max = todayIso;
  const deathDateEl = document.getElementById("member-death-date");
  if (deathDateEl) deathDateEl.max = todayIso;

  const bindToggle = (btnId, textId, dateId) => {
    const btn = document.getElementById(btnId);
    const textInput = document.getElementById(textId);
    const dateInput = document.getElementById(dateId);
    if (!btn || !textInput || !dateInput) return;

    btn.addEventListener("click", () => {
      const usingCalendar = dateInput.classList.contains("hidden");
      dateInput.classList.toggle("hidden", !usingCalendar);
      textInput.classList.toggle("hidden", usingCalendar);
      btn.textContent = usingCalendar ? "🔢 Solo año / texto" : "📅 Calendario";
    });

    dateInput.addEventListener("change", () => {
      if (dateInput.value) {
        textInput.value = formatIsoDateToReadable(dateInput.value);
      }
    });
  };

  bindToggle("btn-toggle-birth-mode", "member-birth-input", "member-birth-date");
  bindToggle("btn-toggle-death-mode", "member-death-input", "member-death-date");
  bindToggle("btn-toggle-upload-date-mode", "upload-date-input", "upload-date-picker");

  const aliveCheck = document.getElementById("member-alive-check");
  const deathText = document.getElementById("member-death-input");
  const deathDate = document.getElementById("member-death-date");
  aliveCheck?.addEventListener("change", () => {
    if (aliveCheck.checked) {
      if (deathText) deathText.value = "Presente";
      if (deathDate) deathDate.value = "";
    } else if (deathText && deathText.value === "Presente") {
      deathText.value = "";
    }
    refreshDerivedRoleInputPreview();
  });
  deathText?.addEventListener("input", refreshDerivedRoleInputPreview);
  deathText?.addEventListener("change", refreshDerivedRoleInputPreview);
  deathDate?.addEventListener("change", refreshDerivedRoleInputPreview);
}

/* ==========================================================================
   RETRATO CIRCULAR CON ENCUADRE FACIAL CENTRADO (PUNTO 5)
   ========================================================================== */
function renderAvatarToCanvas(canvas, offsetRatio = 1) {
  if (!canvas || !state.avatarCrop.img) return;
  const ctx = canvas.getContext("2d");
  const img = state.avatarCrop.img;
  const size = canvas.width;

  ctx.clearRect(0, 0, size, size);
  ctx.save();
  ctx.beginPath();
  ctx.arc(size / 2, size / 2, size / 2, 0, Math.PI * 2);
  ctx.clip();

  const scale = Math.max(size / img.width, size / img.height) * state.avatarCrop.zoom;
  const drawW = img.width * scale;
  const drawH = img.height * scale;
  const x = (size - drawW) / 2 + state.avatarCrop.offsetX * offsetRatio;
  const y = (size - drawH) / 2 + state.avatarCrop.offsetY * offsetRatio;
  ctx.drawImage(img, x, y, drawW, drawH);
  ctx.restore();
}

function drawAvatarCropCanvas() {
  renderAvatarToCanvas(document.getElementById("avatar-crop-canvas"), 1);
}

function getCroppedAvatarDataUrl() {
  if (!state.avatarCrop.img || !state.avatarCrop.modified) return null;
  const out = document.createElement("canvas");
  out.width = 240;
  out.height = 240;
  renderAvatarToCanvas(out, 240 / 140);
  return out.toDataURL("image/jpeg", 0.88);
}

function setupAvatarCropper() {
  const fileInput = document.getElementById("member-avatar-file");
  const controls = document.getElementById("avatar-crop-controls");
  const canvas = document.getElementById("avatar-crop-canvas");
  const zoomSlider = document.getElementById("avatar-crop-zoom");
  const btnCenter = document.getElementById("btn-avatar-center");
  const btnClear = document.getElementById("btn-avatar-clear");

  fileInput?.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
      const img = new Image();
      img.onload = () => {
        state.avatarCrop = {
          img,
          zoom: 1.15,
          offsetX: 0,
          offsetY: 0,
          dragging: false,
          startX: 0,
          startY: 0,
          modified: true
        };
        if (zoomSlider) zoomSlider.value = "1.15";
        controls?.classList.remove("hidden");
        drawAvatarCropCanvas();
      };
      img.src = ev.target.result;
    };
    reader.readAsDataURL(file);
  });

  zoomSlider?.addEventListener("input", () => {
    state.avatarCrop.zoom = parseFloat(zoomSlider.value) || 1;
    state.avatarCrop.modified = true;
    drawAvatarCropCanvas();
  });

  btnCenter?.addEventListener("click", () => {
    state.avatarCrop.offsetX = 0;
    state.avatarCrop.offsetY = 0;
    state.avatarCrop.zoom = 1.25;
    if (zoomSlider) zoomSlider.value = "1.25";
    state.avatarCrop.modified = true;
    drawAvatarCropCanvas();
  });

  btnClear?.addEventListener("click", () => {
    state.avatarCrop.img = null;
    state.avatarCrop.modified = false;
    if (fileInput) fileInput.value = "";
    controls?.classList.add("hidden");
  });

  canvas?.addEventListener("pointerdown", (e) => {
    canvas.setPointerCapture?.(e.pointerId);
    state.avatarCrop.dragging = true;
    state.avatarCrop.startX = e.clientX - state.avatarCrop.offsetX;
    state.avatarCrop.startY = e.clientY - state.avatarCrop.offsetY;
  });
  window.addEventListener("pointermove", (e) => {
    if (!state.avatarCrop.dragging) return;
    state.avatarCrop.offsetX = e.clientX - state.avatarCrop.startX;
    state.avatarCrop.offsetY = e.clientY - state.avatarCrop.startY;
    state.avatarCrop.modified = true;
    drawAvatarCropCanvas();
  });
  window.addEventListener("pointerup", () => {
    state.avatarCrop.dragging = false;
  });
}

/* ==========================================================================
   MODAL 3: AGREGAR O EDITAR FAMILIAR (CON SUBNIVELES HACIA AMBOS LADOS)
   ========================================================================== */
function loadLeafletAssets() {
  if (window.L) return Promise.resolve(true);
  if (state.leafletPromise) return state.leafletPromise;
  state.leafletPromise = new Promise((resolve, reject) => {
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css";
    link.integrity = "sha384-sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H";
    link.crossOrigin = "anonymous";
    document.head.appendChild(link);
    const script = document.createElement("script");
    script.src = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js";
    script.integrity = "sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH";
    script.crossOrigin = "anonymous";
    script.async = true;
    script.onload = () => resolve(true);
    script.onerror = () => {
      state.leafletPromise = null;
      reject(new Error("Sin conexión para cargar el mapa."));
    };
    document.head.appendChild(script);
  });
  return state.leafletPromise;
}

function initPlacePickerEvents() {
  const placeInput = document.getElementById("member-place-input");
  const btnSearch = document.getElementById("btn-place-search");
  const btnMap = document.getElementById("btn-place-map-toggle");
  const resultsEl = document.getElementById("place-search-results");
  const mapWrap = document.getElementById("place-map-wrap");

  const setMapMarker = (lat, lon) => {
    if (!state.placeMap || !window.L) return;
    if (!state.placeMarker) {
      state.placeMarker = window.L.marker([lat, lon]).addTo(state.placeMap);
    } else {
      state.placeMarker.setLatLng([lat, lon]);
    }
    state.placeMap.setView([lat, lon], 10);
  };

  const runPlaceSearch = async () => {
    const q = (placeInput?.value || "").trim();
    if (q.length < 2) {
      showToast("📍 Escribí al menos 2 letras de la localidad para buscar.");
      return;
    }
    if (resultsEl) {
      resultsEl.classList.remove("hidden");
      resultsEl.innerHTML = `<div class="place-result-item">⏳ Buscando localidades...</div>`;
    }
    try {
      const res = await fetch(`/api/geocode?q=${encodeURIComponent(q)}`, { credentials: "same-origin" });
      const json = await res.json();
      const items = json.ok && Array.isArray(json.results) ? json.results : [];
      if (!resultsEl) return;
      if (items.length === 0) {
        resultsEl.innerHTML = `<div class="place-result-item">Sin coincidencias. Podés escribirlo manualmente o usar el mapa.</div>`;
        return;
      }
      resultsEl.innerHTML = items
        .map(
          (it) =>
            `<button type="button" class="place-result-item" data-place-label="${escapeHTML(it.label)}" data-place-lat="${it.lat}" data-place-lon="${it.lon}">📍 ${escapeHTML(it.label)}</button>`
        )
        .join("");
      resultsEl.querySelectorAll("[data-place-label]").forEach((b) => {
        b.addEventListener("click", () => {
          if (placeInput) placeInput.value = b.dataset.placeLabel;
          resultsEl.classList.add("hidden");
          setMapMarker(parseFloat(b.dataset.placeLat), parseFloat(b.dataset.placeLon));
        });
      });
    } catch (_) {
      if (resultsEl) resultsEl.innerHTML = `<div class="place-result-item">⚠️ Sin conexión con el buscador de localidades.</div>`;
    }
  };

  btnSearch?.addEventListener("click", runPlaceSearch);
  let placeTimer = null;
  placeInput?.addEventListener("input", () => {
    clearTimeout(placeTimer);
    if ((placeInput.value || "").trim().length < 3) {
      resultsEl?.classList.add("hidden");
      return;
    }
    placeTimer = setTimeout(runPlaceSearch, 500);
  });

  btnMap?.addEventListener("click", async () => {
    if (!mapWrap) return;
    const opening = mapWrap.classList.contains("hidden");
    mapWrap.classList.toggle("hidden", !opening);
    if (!opening) return;
    try {
      await loadLeafletAssets();
      if (!state.placeMap && window.L) {
        state.placeMap = window.L.map("place-map-canvas").setView([-34.6037, -58.3816], 4);
        window.L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
          maxZoom: 19,
          attribution: "&copy; OpenStreetMap contributors"
        }).addTo(state.placeMap);
        state.placeMap.on("click", async (ev) => {
          const { lat, lng } = ev.latlng;
          setMapMarker(lat, lng);
          try {
            const res = await fetch(`/api/geocode?lat=${lat.toFixed(6)}&lon=${lng.toFixed(6)}`, {
              credentials: "same-origin"
            });
            const json = await res.json();
            if (json.ok && json.result?.label && placeInput) {
              placeInput.value = json.result.label;
              resultsEl?.classList.add("hidden");
              showToast(`📍 ${json.result.label}`);
            }
          } catch (_) {}
        });
      }
      setTimeout(() => state.placeMap?.invalidateSize(), 80);
    } catch (_) {
      showToast("⚠️ No se pudo cargar el mapa interactivo (sin conexión).");
    }
  });
}

function setupMemberModal() {
  initPlacePickerEvents();
  const modal = document.getElementById("modal-member");
  const form = document.getElementById("form-member");

  document.getElementById("btn-new-member")?.addEventListener("click", () => {
    closeSidebarMenu();
    openMemberModal({ mode: "create" });
  });

  document.getElementById("btn-edit-current-member")?.addEventListener("click", () => {
    const member = state.members.find((m) => m.id === state.selectedMemberId);
    if (member) openMemberModal({ mode: "edit", member });
  });

  document.getElementById("btn-add-parent-to-member")?.addEventListener("click", () => {
    const child = state.members.find((m) => m.id === state.selectedMemberId);
    if (!child) return;
    if ((child.parentIds || []).length >= 2) {
      openMemberModal({ mode: "edit", member: child, focusParents: true });
      showToast("✏️ Ya tiene 2 padres cargados: editá los padres actuales.");
      return;
    }
    const upperGen = Number(child.generation ?? 1) - 1;
    const existingParent = (child.parentIds || [])[0];
    openMemberModal({
      mode: "create",
      presetChild1: child.id,
      presetGen: upperGen,
      presetBranch: child.branch || "paterna",
      presetRole: "Padre / Madre",
      presetSpouse: existingParent || ""
    });
  });

  document.getElementById("btn-add-child-to-member")?.addEventListener("click", () => {
    const parent = state.members.find((m) => m.id === state.selectedMemberId);
    if (!parent) return;
    const lowerGen = Number(parent.generation ?? 2) + 1;
    const parentParts = getMemberPartnerships(parent);
    const defaultCoParent =
      parent.spouseId ||
      parentParts.find((p) => p.status === "current")?.partnerId ||
      parentParts[parentParts.length - 1]?.partnerId ||
      "";

    openMemberModal({
      mode: "create",
      presetParent1: parent.id,
      presetParent2: defaultCoParent,
      presetGen: lowerGen,
      presetBranch: parent.branch || "paterna",
      presetRole: "Hijo/a"
    });
  });

  document.getElementById("btn-add-spouse-to-member")?.addEventListener("click", () => {
    const partner = state.members.find((m) => m.id === state.selectedMemberId);
    if (!partner) return;
    const existingCount = getMemberPartnerships(partner).length;
    const nextOrder = existingCount + 1;
    const ordSuffix = nextOrder > 1 ? ` (${nextOrder}ª ♥)` : "";
    openMemberModal({
      mode: "create",
      presetSpouse: partner.id,
      presetSpouseOrder: nextOrder,
      presetSpouseStatus: "current",
      presetGen: Number(partner.generation ?? 2),
      presetBranch: "ninguna",
      presetRole: `Pareja de ${partner.name.split(" ")[0]}${ordSuffix}`
    });
  });

  document.getElementById("btn-add-sibling-to-member")?.addEventListener("click", () => {
    const sib = state.members.find((m) => m.id === state.selectedMemberId);
    if (!sib) return;
    const pIds = sib.parentIds || [];
    openMemberModal({
      mode: "create",
      presetSibling: sib.id,
      presetParent1: pIds[0] || "",
      presetParent2: pIds[1] || "",
      presetGen: Number(sib.generation ?? 2),
      presetBranch: sib.branch || "paterna",
      presetRole: "Hermano/a"
    });
  });

  document.getElementById("btn-add-partnership-row")?.addEventListener("click", () => {
    const currentId = document.getElementById("member-id-input")?.value || "";
    const container = document.getElementById("member-partnerships-list");
    const nextOrder = (container?.querySelectorAll(".partnership-row").length || 0) + 1;
    appendPartnershipRow({ partnerId: "", order: nextOrder, status: "current" }, currentId, true);
  });

  document.getElementById("btn-add-sibling-row")?.addEventListener("click", () => {
    const currentId = document.getElementById("member-id-input")?.value || "";
    appendSiblingRow("", currentId);
  });

  document.getElementById("btn-close-member-modal")?.addEventListener("click", () => closeModalDialog(modal));
  document.getElementById("btn-cancel-member")?.addEventListener("click", () => closeModalDialog(modal));

  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!canCurrentUserEdit()) return;

    const p1El = document.getElementById("member-parent1-select");
    const p2El = document.getElementById("member-parent2-select");
    const c1El = document.getElementById("member-child1-select");
    const c2El = document.getElementById("member-child2-select");
    const p1 = p1El.value;
    const p2 = p2El.value;
    const parentIds = [p1, p2].filter((v, idx, arr) => v && arr.indexOf(v) === idx);

    const c1 = c1El.value;
    const c2 = c2El.value;
    const childrenIds = [c1, c2].filter((v, idx, arr) => v && arr.indexOf(v) === idx);
    const siblingIds = collectSiblingsFromModal(document.getElementById("member-id-input").value.trim());

    const birthInput = document.getElementById("member-birth-input");
    const birthDateInput = document.getElementById("member-birth-date");
    const birthYear = birthInput.value.trim();
    const visibleBirthEl = birthDateInput && !birthDateInput.classList.contains("hidden") ? birthDateInput : birthInput;

    const existingId = document.getElementById("member-id-input").value.trim();
    const isEdit = Boolean(existingId);
    const existingMember = isEdit ? state.members.find((m) => m.id === existingId) : null;
    const partnerships = collectPartnershipsFromModal(existingMember);
    const partnerIdSet = new Set(partnerships.map((p) => p.partnerId));
    const hasDuplicateParent = Boolean(p1 && p2 && p1 === p2);
    const hasConflict =
      parentIds.some((id) => childrenIds.includes(id) || partnerIdSet.has(id) || siblingIds.includes(id)) ||
      childrenIds.some((id) => partnerIdSet.has(id) || siblingIds.includes(id)) ||
      siblingIds.some((id) => partnerIdSet.has(id));

    const valid = validateFormVisibly(form, [
      {
        el: visibleBirthEl,
        ok: !isFutureBirthDate(birthYear),
        msg: "La fecha de nacimiento no puede ser posterior a la fecha actual."
      },
      {
        el: p2El,
        ok: !hasDuplicateParent,
        msg: "Padre/Madre 1 y Padre/Madre 2 no pueden ser la misma persona."
      },
      {
        el: p1El,
        ok: !hasConflict,
        msg: "Hay un vínculo contradictorio entre padres, hijos, parejas y hermanos."
      }
    ]);
    if (!valid) return;

    const name = document.getElementById("member-name-input").value.trim();
    const nickname = document.getElementById("member-nickname-input").value.trim() || name.split(" ")[0];
    const deathYear = document.getElementById("member-death-input").value.trim() || "Presente";
    const rawRole = document.getElementById("member-role-input").value.trim();
    const role = buildDerivedRoleLabel(rawRole, partnerships, deathYear);
    const generation = parseInt(document.getElementById("member-gen-select").value, 10);
    const branch = document.getElementById("member-branch-select").value;
    const voiceRaw = document.getElementById("member-voice-select").value;
    const [espeakVoice, espeakSpeedStr, espeakPitchStr] = voiceRaw.split("|");

    const currentPartnership = partnerships.find((p) => p.status === "current");
    const spouseId = currentPartnership ? currentPartnership.partnerId : null;
    const primaryPartnerId = spouseId || partnerships[0]?.partnerId || null;

    const avatarColor = document.getElementById("member-color-select").value;
    const birthPlace = document.getElementById("member-place-input").value.trim() || "Argentina";
    const occupation = document.getElementById("member-job-input").value.trim() || "Integrante de la familia";
    const bio = document.getElementById("member-bio-input").value.trim();

    const words = name.split(/\s+/).filter(Boolean);
    const avatarInitials =
      words.length >= 2
        ? (words[0][0] + words[words.length - 1][0]).toUpperCase()
        : name.slice(0, 2).toUpperCase();

    const defaultCenterX =
      state.members.length > 0
        ? Math.round(state.members.reduce((acc, m) => acc + (m.x || 0), 0) / state.members.length)
        : 1400;
    let x = existingMember ? existingMember.x : defaultCenterX;
    let y = existingMember ? existingMember.y : getIdealYForGeneration(generation);

    if (!isEdit) {
      const isOccupied = (cx, cy) =>
        state.members.some((m) => Math.abs(m.x - cx) < 190 && Math.abs(m.y - cy) < 85);
      const findFreeX = (baseX, rowY, mode) => {
        if (!isOccupied(baseX, rowY)) return baseX;
        for (let step = 1; step <= 40; step++) {
          if (mode === "left") {
            const cand = baseX - step * 265;
            if (!isOccupied(cand, rowY)) return cand;
          } else if (mode === "right") {
            const cand = baseX + step * 265;
            if (!isOccupied(cand, rowY)) return cand;
          } else {
            const candR = baseX + step * 265;
            if (!isOccupied(candR, rowY)) return candR;
            const candL = baseX - step * 265;
            if (!isOccupied(candL, rowY)) return candL;
          }
        }
        return baseX;
      };

      let mode = branch === "paterna" ? "left" : branch === "materna" ? "right" : "center";
      if (primaryPartnerId) {
        const sp = state.members.find((m) => m.id === primaryPartnerId);
        if (sp) {
          const isPrev = partnerships[0]?.status === "previous" || partnerships[0]?.status === "deceased";
          const placeLeft = isPrev || branch === "paterna" || (branch === "ninguna" && sp.branch === "paterna");
          mode = placeLeft ? "left" : "right";
          x = placeLeft ? sp.x - 275 : sp.x + 275;
          y = sp.y;
        }
      } else if (childrenIds.length > 0) {
        const ch = state.members.find((m) => m.id === childrenIds[0]);
        if (ch) {
          y = ch.y - 270;
          x = branch === "paterna" ? ch.x - 140 : branch === "materna" ? ch.x + 140 : ch.x;
        }
      } else if (parentIds.length > 0) {
        const pObjs = parentIds.map((pid) => state.members.find((m) => m.id === pid)).filter(Boolean);
        if (pObjs.length >= 2) {
          x = Math.round((pObjs[0].x + pObjs[1].x) / 2);
          y = pObjs[0].y + 270;
        } else if (pObjs.length === 1) {
          x = branch === "paterna" ? pObjs[0].x - 120 : branch === "materna" ? pObjs[0].x + 120 : pObjs[0].x;
          y = pObjs[0].y + 270;
        }
      } else if (siblingIds.length > 0) {
        const sibObj = state.members.find((m) => m.id === siblingIds[0]);
        if (sibObj) {
          y = sibObj.y;
          x = branch === "paterna" ? sibObj.x - 295 : branch === "materna" ? sibObj.x + 295 : sibObj.x;
        }
      } else {
        const sameGen = state.members.filter((m) => Number(m.generation ?? 1) === generation);
        if (sameGen.length > 0) {
          if (branch === "paterna") {
            x = Math.min(...sameGen.map((m) => m.x)) - 295;
          } else if (branch === "materna") {
            x = Math.max(...sameGen.map((m) => m.x)) + 295;
          } else {
            const patXs = sameGen.filter((m) => m.branch === "paterna").map((m) => m.x);
            const matXs = sameGen.filter((m) => m.branch === "materna").map((m) => m.x);
            if (patXs.length > 0 && matXs.length > 0) {
              x = Math.round((Math.max(...patXs) + Math.min(...matXs)) / 2);
            } else {
              x = Math.round(sameGen.reduce((acc, m) => acc + m.x, 0) / sameGen.length);
            }
          }
        }
      }

      x = findFreeX(x, y, mode);
    }

    const avatarDataUrl = getCroppedAvatarDataUrl();

    const memberPayload = {
      id: existingId || `familiar-${Date.now()}`,
      name,
      nickname,
      role,
      generation,
      branch,
      birthYear,
      deathYear,
      birthPlace,
      occupation,
      x,
      y,
      spouseId,
      partnerships,
      parentIds,
      siblingIds,
      avatarColor,
      avatarInitials,
      avatarUrl: existingMember?.avatarUrl || null,
      bioAudioUrl: existingMember?.bioAudioUrl || null,
      bioAudioTitle: existingMember?.bioAudioTitle || null,
      bioAudioSizeKB: existingMember?.bioAudioSizeKB || null,
      voiceProfile: {
        pitch: 1.0,
        rate: 0.94,
        espeakVoice: espeakVoice || "es-419+m1",
        espeakSpeed: parseInt(espeakSpeedStr, 10) || 140,
        espeakPitch: parseInt(espeakPitchStr, 10) || 46,
        label: `Voz en español de ${name}`,
        sampleSource: "Síntesis de voz familiar en español"
      },
      bio,
      milestones: existingMember?.milestones || [{ year: birthYear, event: `Nace en ${birthPlace}.` }],
      letters: existingMember?.letters || [],
      photos: existingMember?.photos || [],
      videos: existingMember?.videos || []
    };

    const json = await apiPost("/api/family/member", {
      member: memberPayload,
      childrenIds,
      avatarDataUrl
    });
    if (!json.ok) return;

    if (json.members) state.members = json.members;
    if (json.historyLog) state.historyLog = json.historyLog;

    const shifted = ensurePositiveCanvasCoordinates();
    if (shifted && isCurrentUserOwner()) {
      await saveNodePositions();
    }

    closeModalDialog(modal);
    form.reset();
    renderAll();
    flyToMember(memberPayload.id);
    showToast(isEdit ? `✨ Datos de ${name} actualizados` : `🌳 ${name} agregado/a`);
  });
}

function refreshDerivedRoleInputPreview() {
  const roleInput = document.getElementById("member-role-input");
  if (!roleInput) return;
  const deathVal = document.getElementById("member-death-input")?.value.trim() || "Presente";
  const parts = collectPartnershipsFromModal(null);
  const updated = buildDerivedRoleLabel(roleInput.value, parts, deathVal);
  if (updated && updated !== roleInput.value) {
    roleInput.value = updated;
  }
}

function enforceSingleCurrentPartnershipRow(activeRow, notify = false) {
  const container = document.getElementById("member-partnerships-list");
  if (!container) return;
  let demoted = false;
  container.querySelectorAll(".partnership-row").forEach((r) => {
    if (r === activeRow) return;
    const sel = r.querySelector(".part-status-select");
    if (sel && sel.value === "current") {
      sel.value = "previous";
      demoted = true;
    }
  });
  if (demoted && notify) {
    showToast("♡ La nupcia anterior pasó automáticamente a Ex-pareja");
  }
  refreshDerivedRoleInputPreview();
}

function appendPartnershipRow(part = {}, excludeMemberId = "", notifyOnDemote = false) {
  const container = document.getElementById("member-partnerships-list");
  if (!container) return;

  const row = document.createElement("div");
  row.className = "partnership-row";

  const partnerOptions =
    `<option value="">— Seleccionar pareja —</option>` +
    state.members
      .filter((m) => !excludeMemberId || m.id !== excludeMemberId)
      .map(
        (m) =>
          `<option value="${escapeHTML(m.id)}" ${m.id === part.partnerId ? "selected" : ""}>${escapeHTML(m.name)} (${escapeHTML(m.role)})</option>`
      )
      .join("");

  const orderVal = Number(part.order || 1);
  const statusVal = part.status || "current";

  row.innerHTML = `
    <select class="part-partner-select" title="Familiar pareja">${partnerOptions}</select>
    <select class="part-order-select" title="Orden de nupcias">
      <option value="1" ${orderVal === 1 ? "selected" : ""}>1ª nupcias</option>
      <option value="2" ${orderVal === 2 ? "selected" : ""}>2ª nupcias</option>
      <option value="3" ${orderVal === 3 ? "selected" : ""}>3ª nupcias</option>
      <option value="4" ${orderVal === 4 ? "selected" : ""}>4ª nupcias</option>
    </select>
    <select class="part-status-select" title="Estado del vínculo">
      <option value="current" ${statusVal === "current" ? "selected" : ""}>♥ Pareja Actual</option>
      <option value="previous" ${statusVal === "previous" ? "selected" : ""}>♡ Ex-pareja</option>
      <option value="deceased" ${statusVal === "deceased" ? "selected" : ""}>† Pareja Fallecida</option>
    </select>
    <button type="button" class="partnership-remove-btn" title="Quitar vínculo">✕</button>
  `;

  row.querySelector(".part-status-select")?.addEventListener("change", (e) => {
    if (e.target.value === "current") {
      enforceSingleCurrentPartnershipRow(row, true);
    } else {
      refreshDerivedRoleInputPreview();
    }
  });

  row.querySelector(".partnership-remove-btn")?.addEventListener("click", () => {
    row.remove();
  });

  container.appendChild(row);
  if (statusVal === "current") {
    enforceSingleCurrentPartnershipRow(row, notifyOnDemote);
  }
}

function appendSiblingRow(siblingId = "", excludeMemberId = "") {
  const container = document.getElementById("member-siblings-list");
  if (!container) return;
  const row = document.createElement("div");
  row.className = "partnership-row";
  const options =
    `<option value="">— Seleccionar hermano/a —</option>` +
    state.members
      .filter((m) => !excludeMemberId || m.id !== excludeMemberId)
      .map(
        (m) =>
          `<option value="${escapeHTML(m.id)}" ${m.id === siblingId ? "selected" : ""}>${escapeHTML(m.name)} (${escapeHTML(m.role)})</option>`
      )
      .join("");
  row.innerHTML = `
    <select class="sib-member-select" style="grid-column:span 3;" title="Hermano/a directo">${options}</select>
    <button type="button" class="partnership-remove-btn" title="Quitar hermano">✕</button>
  `;
  row.querySelector(".partnership-remove-btn")?.addEventListener("click", () => row.remove());
  container.appendChild(row);
}

function collectSiblingsFromModal(excludeId = "") {
  const container = document.getElementById("member-siblings-list");
  if (!container) return [];
  const res = [];
  const seen = new Set();
  container.querySelectorAll(".sib-member-select").forEach((sel) => {
    const val = sel.value;
    if (!val || val === excludeId || seen.has(val)) return;
    seen.add(val);
    res.push(val);
  });
  return res;
}

function populateGenerationSelectOptions(targetGen = 3) {
  const sel = document.getElementById("member-gen-select");
  if (!sel) return;
  const gens = state.members.map((m) => Number(m.generation ?? 1)).filter((n) => Number.isFinite(n));
  const targetNum = Number.isFinite(Number(targetGen)) ? Number(targetGen) : 3;
  const minG = Math.min(-1, targetNum - 1, ...(gens.length ? [Math.min(...gens) - 1] : []));
  const maxG = Math.max(6, targetNum + 1, ...(gens.length ? [Math.max(...gens) + 1] : []));
  let html = "";
  for (let g = minG; g <= maxG; g++) {
    html += `<option value="${g}" ${g === targetNum ? "selected" : ""}>${escapeHTML(getGenerationLabel(g))}</option>`;
  }
  sel.innerHTML = html;
  sel.value = String(targetNum);
}

function collectPartnershipsFromModal(existingMember = null) {
  const container = document.getElementById("member-partnerships-list");
  if (!container) return [];

  const existingByPartner = Object.fromEntries(
    getMemberPartnerships(existingMember).map((p) => [p.partnerId, p])
  );
  const result = [];
  const seen = new Set();

  container.querySelectorAll(".partnership-row").forEach((row, idx) => {
    const partnerId = row.querySelector(".part-partner-select")?.value || "";
    if (!partnerId || seen.has(partnerId)) return;
    seen.add(partnerId);
    const order = parseInt(row.querySelector(".part-order-select")?.value || String(idx + 1), 10) || idx + 1;
    const status = row.querySelector(".part-status-select")?.value || "current";
    const period = existingByPartner[partnerId]?.period || "";
    result.push({ partnerId, order, status, period });
  });

  return result;
}

function openMemberModal(opts = {}) {
  if (!canCurrentUserEdit()) {
    showToast("👁️ Estás en Modo Solo Lectura.");
    return;
  }
  clearFormValidation(document.getElementById("form-member"));
  const modal = document.getElementById("modal-member");
  const titleEl = document.getElementById("modal-member-title");
  const member = opts.member || null;

  const optionsHTML =
    `<option value="">— Ninguno —</option>` +
    state.members
      .filter((m) => !member || m.id !== member.id)
      .map((m) => `<option value="${escapeHTML(m.id)}">${escapeHTML(m.name)} (${escapeHTML(m.role)})</option>`)
      .join("");

  const childOptionsHTML =
    `<option value="">— Ninguno —</option>` +
    state.members
      .filter((m) => !member || m.id !== member.id)
      .map((m) => {
        const pids = m.parentIds || [];
        const isFull = pids.length >= 2 && (!member || !pids.includes(member.id));
        const suffix = isFull ? " [2 padres completos]" : "";
        return `<option value="${escapeHTML(m.id)}" ${isFull ? "disabled" : ""}>${escapeHTML(m.name)} (${escapeHTML(m.role)})${suffix}</option>`;
      })
      .join("");

  const p1Select = document.getElementById("member-parent1-select");
  const p2Select = document.getElementById("member-parent2-select");
  const c1Select = document.getElementById("member-child1-select");
  const c2Select = document.getElementById("member-child2-select");
  const partnershipsListEl = document.getElementById("member-partnerships-list");
  const siblingsListEl = document.getElementById("member-siblings-list");

  p1Select.innerHTML = optionsHTML;
  p2Select.innerHTML = optionsHTML;
  c1Select.innerHTML = childOptionsHTML;
  c2Select.innerHTML = childOptionsHTML;
  if (partnershipsListEl) partnershipsListEl.replaceChildren();
  if (siblingsListEl) siblingsListEl.replaceChildren();

  // Reiniciar recortador circular de retrato (Punto 5) y selectores de fecha (Punto 1)
  state.avatarCrop = { img: null, zoom: 1, offsetX: 0, offsetY: 0, dragging: false, startX: 0, startY: 0, modified: false };
  const avatarFile = document.getElementById("member-avatar-file");
  if (avatarFile) avatarFile.value = "";
  document.getElementById("avatar-crop-controls")?.classList.add("hidden");
  document.getElementById("place-search-results")?.classList.add("hidden");
  document.getElementById("place-map-wrap")?.classList.add("hidden");
  resetDateFieldMode("btn-toggle-birth-mode", "member-birth-input", "member-birth-date");
  resetDateFieldMode("btn-toggle-death-mode", "member-death-input", "member-death-date");

  if (opts.mode === "edit" && member) {
    titleEl.textContent = `✏️ Editar a ${member.name}`;
    document.getElementById("member-id-input").value = member.id;
    document.getElementById("member-name-input").value = member.name || "";
    document.getElementById("member-nickname-input").value = member.nickname || "";
    document.getElementById("member-role-input").value = member.role || "";
    populateGenerationSelectOptions(member.generation ?? 3);
    document.getElementById("member-branch-select").value = member.branch || "ninguna";
    document.getElementById("member-color-select").value = member.avatarColor || "#8C5A3C";
    const voiceSel = document.getElementById("member-voice-select");
    if (voiceSel) {
      const savedVoice = String(member.voiceProfile?.espeakVoice || "").toLowerCase();
      voiceSel.value = savedVoice.includes("+f") ? "es-419+f4|142|64" : "es-419+m3|138|40";
    }
    document.getElementById("member-birth-input").value = member.birthYear || "";
    document.getElementById("member-death-input").value = member.deathYear || "Presente";
    const aliveCheck = document.getElementById("member-alive-check");
    if (aliveCheck) aliveCheck.checked = (member.deathYear || "Presente") === "Presente";
    document.getElementById("member-place-input").value = member.birthPlace || "";
    document.getElementById("member-job-input").value = member.occupation || "";
    document.getElementById("member-bio-input").value = member.bio || "";
    p1Select.value = (member.parentIds && member.parentIds[0]) || "";
    p2Select.value = (member.parentIds && member.parentIds[1]) || "";

    const currentChildren = state.members.filter((m) => (m.parentIds || []).includes(member.id));
    c1Select.value = currentChildren[0]?.id || "";
    c2Select.value = currentChildren[1]?.id || "";

    const existingParts = getMemberPartnerships(member);
    if (existingParts.length > 0) {
      existingParts.forEach((p) => appendPartnershipRow(p, member.id));
    } else {
      appendPartnershipRow({ partnerId: "", order: 1, status: "current" }, member.id);
    }

    const existingSibs = member.siblingIds || [];
    if (existingSibs.length > 0) {
      existingSibs.forEach((sid) => appendSiblingRow(sid, member.id));
    }
  } else {
    titleEl.textContent = "👤 Agregar Familiar";
    document.getElementById("form-member").reset();
    document.getElementById("member-id-input").value = "";
    document.getElementById("member-death-input").value = "Presente";
    populateGenerationSelectOptions(opts.presetGen !== undefined ? opts.presetGen : 3);
    if (opts.presetBranch) document.getElementById("member-branch-select").value = opts.presetBranch;
    if (opts.presetRole) document.getElementById("member-role-input").value = opts.presetRole;
    if (opts.presetParent1) p1Select.value = opts.presetParent1;
    if (opts.presetParent2) p2Select.value = opts.presetParent2;
    if (opts.presetChild1) c1Select.value = opts.presetChild1;
    if (opts.presetSibling) appendSiblingRow(opts.presetSibling, "");
    if (opts.presetSpouse) {
      appendPartnershipRow(
        {
          partnerId: opts.presetSpouse,
          order: opts.presetSpouseOrder || 1,
          status: opts.presetSpouseStatus || "current"
        },
        ""
      );
    } else {
      appendPartnershipRow({ partnerId: "", order: 1, status: "current" }, "");
    }
  }

  openModalDialog(modal);
  if (state.placeMap && !document.getElementById("place-map-wrap")?.classList.contains("hidden")) {
    setTimeout(() => state.placeMap?.invalidateSize(), 80);
  }
  if (opts.focusParents) {
    setTimeout(() => p1Select?.focus(), 60);
  }
}

function parseBulkCsvLine(line, delimiter) {
  const cells = [];
  let current = "";
  let inQuotes = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === delimiter && !inQuotes) {
      cells.push(current.trim());
      current = "";
    } else {
      current += ch;
    }
  }
  cells.push(current.trim());
  return cells;
}

function parseBulkCsvClient(rawText) {
  const headerTokens = new Set([
    "nombre", "nombres", "name", "first", "firstname", "first_name",
    "apellido", "apellidos", "lastname", "last", "last_name", "surname",
    "nacimiento", "fecha", "fecha_nacimiento", "fechadenacimiento", "anio", "año", "year", "birth", "birthyear", "birthdate"
  ]);
  const rows = [];
  const lines = String(rawText || "").split(/\r?\n/);
  lines.forEach((rawLine, idx) => {
    const trimmed = rawLine.trim();
    if (!trimmed) return;
    const tabCount = (trimmed.match(/\t/g) || []).length;
    const semiCount = (trimmed.match(/;/g) || []).length;
    const commaCount = (trimmed.match(/,/g) || []).length;
    const delimiter = tabCount > 0 && tabCount >= semiCount && tabCount >= commaCount ? "\t" : semiCount > commaCount ? ";" : ",";
    const cells = parseBulkCsvLine(trimmed, delimiter);
    if (!cells.some(Boolean)) return;

    if (rows.length === 0) {
      const lowered = cells.filter(Boolean).map((c) => c.toLowerCase().replace(/\s+/g, "_"));
      if (lowered.filter((tok) => headerTokens.has(tok)).length >= 2) return;
      if (lowered.length === 1 && ["nombre", "nombres", "name"].includes(lowered[0])) return;
    }

    const firstName = cells[0] || "";
    const lastName = cells[1] || "";
    const birthDate = cells[2] || "";
    const fullName = `${firstName} ${lastName}`.trim();
    let error = "";
    if (!fullName) {
      error = "Falta el nombre";
    } else if (birthDate && isFutureBirthDate(birthDate)) {
      error = "Fecha de nacimiento futura";
    }
    rows.push({
      lineNo: idx + 1,
      firstName,
      lastName,
      name: fullName,
      birthDate,
      error
    });
  });
  return rows;
}

function setupBulkImportModal() {
  const modal = document.getElementById("modal-bulk-import");
  const btnOpen = document.getElementById("btn-open-bulk-import");
  const btnClose = document.getElementById("btn-close-bulk-import");
  const btnCancel = document.getElementById("btn-cancel-bulk-import");
  const form = document.getElementById("form-bulk-import");
  const refSelect = document.getElementById("bulk-ref-member-select");
  const relSelect = document.getElementById("bulk-relation-select");
  const coParentWrap = document.getElementById("bulk-co-parent-wrap");
  const coParentSelect = document.getElementById("bulk-co-parent-select");
  const branchSelect = document.getElementById("bulk-branch-select");
  const hintEl = document.getElementById("bulk-relation-hint");
  const sheetBody = document.getElementById("bulk-sheet-body");
  const summaryEl = document.getElementById("bulk-sheet-summary");
  const btnAddRow = document.getElementById("btn-bulk-add-row");
  const btnClearRows = document.getElementById("btn-bulk-clear-rows");
  const csvFileBtn = document.getElementById("btn-load-bulk-csv-file");
  const csvFileInput = document.getElementById("bulk-csv-file-input");
  const submitBtn = document.getElementById("btn-submit-bulk-import");

  if (!modal || !form || !refSelect || !relSelect || !sheetBody || !submitBtn) return;

  const createSheetRow = (data = {}) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="bulk-col-idx"></td>
      <td><input type="text" class="bulk-cell-input" data-field="firstName" aria-label="Nombre" placeholder="Ej: Juan" autocomplete="off" /></td>
      <td><input type="text" class="bulk-cell-input" data-field="lastName" aria-label="Apellido" placeholder="Ej: Pérez" autocomplete="off" /></td>
      <td><input type="text" class="bulk-cell-input" data-field="birthDate" aria-label="Nacimiento" placeholder="1985 o 15/03/1985" autocomplete="off" /></td>
      <td class="bulk-col-act"><button type="button" class="bulk-row-del-btn" title="Eliminar fila" aria-label="Eliminar fila">✕</button></td>
    `;
    const firstInput = tr.querySelector('[data-field="firstName"]');
    const lastInput = tr.querySelector('[data-field="lastName"]');
    const birthInput = tr.querySelector('[data-field="birthDate"]');
    if (firstInput && data.firstName) firstInput.value = data.firstName;
    if (lastInput && data.lastName) lastInput.value = data.lastName;
    if (birthInput && data.birthDate) birthInput.value = data.birthDate;
    return tr;
  };

  const renumberSheetRows = () => {
    Array.from(sheetBody.querySelectorAll("tr")).forEach((tr, idx) => {
      const idxCell = tr.querySelector(".bulk-col-idx");
      if (idxCell) idxCell.textContent = String(idx + 1);
    });
  };

  const resetSheetRows = (initialCount = 3) => {
    sheetBody.replaceChildren();
    for (let i = 0; i < initialCount; i++) {
      sheetBody.appendChild(createSheetRow());
    }
    renumberSheetRows();
  };

  const isRowBlank = (tr) => {
    const f = tr.querySelector('[data-field="firstName"]')?.value.trim() || "";
    const l = tr.querySelector('[data-field="lastName"]')?.value.trim() || "";
    const b = tr.querySelector('[data-field="birthDate"]')?.value.trim() || "";
    return !f && !l && !b;
  };

  const collectSheetRows = () => {
    const rows = [];
    Array.from(sheetBody.querySelectorAll("tr")).forEach((tr, idx) => {
      const firstName = tr.querySelector('[data-field="firstName"]')?.value.trim() || "";
      const lastName = tr.querySelector('[data-field="lastName"]')?.value.trim() || "";
      const birthDate = tr.querySelector('[data-field="birthDate"]')?.value.trim() || "";
      if (!firstName && !lastName && !birthDate) {
        tr.classList.remove("bulk-sheet-row-err");
        tr.removeAttribute("title");
        return;
      }
      const fullName = `${firstName} ${lastName}`.trim();
      let error = "";
      if (!fullName) {
        error = "Falta el nombre";
      } else if (birthDate && isFutureBirthDate(birthDate)) {
        error = "Fecha de nacimiento futura";
      }
      tr.classList.toggle("bulk-sheet-row-err", Boolean(error));
      if (error) {
        tr.title = `Fila ${idx + 1}: ${error}`;
      } else {
        tr.removeAttribute("title");
      }
      rows.push({
        lineNo: idx + 1,
        firstName,
        lastName,
        name: fullName,
        birthDate,
        error
      });
    });
    return rows;
  };

  const updateCoParentOptions = () => {
    if (!coParentSelect || !coParentWrap) return;
    const isChildren = relSelect.value === "children";
    coParentWrap.classList.toggle("hidden", !isChildren);
    if (!isChildren) return;

    const refId = refSelect.value;
    const refMember = state.members.find((m) => m.id === refId);
    const partnerIds = new Set(refMember ? getMemberPartnerships(refMember).map((p) => p.partnerId) : []);
    const currentPartner = refMember
      ? getMemberPartnerships(refMember).find((p) => p.status === "current")?.partnerId || ""
      : "";
    const partners = state.members.filter((m) => m.id !== refId && partnerIds.has(m.id));
    const others = state.members.filter((m) => m.id !== refId && !partnerIds.has(m.id));

    let html = `<option value="">— Solo 1 progenitor —</option>`;
    if (partners.length > 0) {
      html += `<optgroup label="Parejas de ${escapeHTML(refMember?.name || "")}">` +
        partners.map((m) => `<option value="${escapeHTML(m.id)}">${escapeHTML(m.name)} (${escapeHTML(m.role)})</option>`).join("") +
        `</optgroup>`;
    }
    if (others.length > 0) {
      html += `<optgroup label="Otros integrantes">` +
        others.map((m) => `<option value="${escapeHTML(m.id)}">${escapeHTML(m.name)} (${escapeHTML(m.role)})</option>`).join("") +
        `</optgroup>`;
    }
    coParentSelect.innerHTML = html;
    coParentSelect.value = currentPartner || "";
  };

  const updateSheetState = () => {
    const refMember = state.members.find((m) => m.id === refSelect.value);
    const relation = relSelect.value;
    const rows = collectSheetRows();

    let levelWarning = "";
    if (refMember && hintEl) {
      const refGen = Number(refMember.generation ?? 1);
      const targetGen = relation === "children" ? refGen + 1 : relation === "parents" ? refGen - 1 : refGen;
      const targetLabel = getGenerationLabel(targetGen);
      if (relation === "children") {
        const coP = state.members.find((m) => m.id === coParentSelect?.value);
        hintEl.textContent = coP
          ? `Nivel destino: ${targetLabel} · Progenitores: ${refMember.name} y ${coP.name}`
          : `Nivel destino: ${targetLabel} · Progenitor: ${refMember.name}`;
      } else if (relation === "siblings") {
        const parentCount = (refMember.parentIds || []).length;
        hintEl.textContent = parentCount > 0
          ? `Nivel destino: ${targetLabel} · Heredarán los ${parentCount} progenitor(es) y se vincularán como hermanos.`
          : `Nivel destino: ${targetLabel} · Se vincularán como hermanos directos entre sí.`;
      } else if (relation === "parents") {
        const existingParents = (refMember.parentIds || []).length;
        const remaining = Math.max(0, 2 - existingParents);
        hintEl.textContent = `Nivel destino: ${targetLabel} · ${refMember.name} ya tiene ${existingParents}/2 padres (cupo restante: ${remaining}).`;
        if (rows.length > remaining) {
          levelWarning = `Solo podés agregar hasta ${remaining} padre(s)/madre(s) más para ${refMember.name}.`;
        }
      } else {
        hintEl.textContent = `Nivel destino: ${targetLabel} · Se vincularán como parejas de ${refMember.name}.`;
      }
    }

    const rowErrors = rows.filter((r) => r.error).length;
    const tooMany = rows.length > 100;
    const hasBlockingError = rowErrors > 0 || Boolean(levelWarning) || tooMany;

    if (summaryEl) {
      summaryEl.classList.remove("is-ok", "is-error");
      if (rows.length === 0) {
        summaryEl.textContent = levelWarning
          ? `⚠️ ${levelWarning}`
          : "Completá al menos una fila para cargar.";
      } else if (levelWarning) {
        summaryEl.classList.add("is-error");
        summaryEl.textContent = `⚠️ ${levelWarning}`;
      } else if (tooMany) {
        summaryEl.classList.add("is-error");
        summaryEl.textContent = `⚠️ Máximo 100 parientes por lote (detectados: ${rows.length}).`;
      } else if (rowErrors > 0) {
        summaryEl.classList.add("is-error");
        summaryEl.textContent = `⚠️ ${rows.length} fila(s) cargada(s) · ${rowErrors} con error (revisá las filas resaltadas)`;
      } else {
        summaryEl.classList.add("is-ok");
        summaryEl.textContent = `✅ ${rows.length} pariente${rows.length === 1 ? "" : "s"} listo${rows.length === 1 ? "" : "s"} para cargar`;
      }
    }

    submitBtn.disabled = rows.length === 0 || hasBlockingError || !refMember;
    submitBtn.textContent = rows.length === 0
      ? "📥 Cargar parientes"
      : hasBlockingError
      ? "📥 Corregí los errores"
      : `📥 Cargar ${rows.length} pariente${rows.length === 1 ? "" : "s"}`;
  };

  const fillRowsFromParsed = (parsedRows, startIdx = null) => {
    if (!Array.isArray(parsedRows) || parsedRows.length === 0) return;
    let existingRows = Array.from(sheetBody.querySelectorAll("tr"));
    let targetIdx = startIdx;
    if (targetIdx === null) {
      const hasContent = existingRows.some((tr) => !isRowBlank(tr));
      if (!hasContent) {
        sheetBody.replaceChildren();
        existingRows = [];
        targetIdx = 0;
      } else {
        let lastNonBlank = -1;
        existingRows.forEach((tr, i) => {
          if (!isRowBlank(tr)) lastNonBlank = i;
        });
        targetIdx = lastNonBlank + 1;
      }
    }

    parsedRows.forEach((data, offset) => {
      const idx = targetIdx + offset;
      let tr = sheetBody.children[idx];
      if (!tr) {
        tr = createSheetRow(data);
        sheetBody.appendChild(tr);
      } else {
        const f = tr.querySelector('[data-field="firstName"]');
        const l = tr.querySelector('[data-field="lastName"]');
        const b = tr.querySelector('[data-field="birthDate"]');
        if (f) f.value = data.firstName || "";
        if (l) l.value = data.lastName || "";
        if (b) b.value = data.birthDate || "";
      }
    });
    renumberSheetRows();
    updateSheetState();
  };

  const openModal = () => {
    if (!canCurrentUserEdit()) {
      showToast("👁️ Solo el Propietario y los Co-editores pueden realizar cargas masivas.");
      return;
    }
    if (state.members.length === 0) {
      showToast("Agregá al menos un integrante antes de usar Carga masiva.");
      return;
    }
    closeSidebarMenu();
    const sortedMembers = state.members.toSorted((a, b) => Number(a.generation ?? 1) - Number(b.generation ?? 1));
    refSelect.innerHTML = sortedMembers
      .map(
        (m) =>
          `<option value="${escapeHTML(m.id)}">${escapeHTML(m.name)} (${escapeHTML(m.role)} · ${escapeHTML(getGenerationLabel(m.generation ?? 1))})</option>`
      )
      .join("");
    if (state.selectedMemberId && state.members.some((m) => m.id === state.selectedMemberId)) {
      refSelect.value = state.selectedMemberId;
    }
    branchSelect.value = "auto";
    if (sheetBody.children.length === 0) {
      resetSheetRows(3);
    }
    updateCoParentOptions();
    updateSheetState();
    openModalDialog(modal);
    setTimeout(() => sheetBody.querySelector('[data-field="firstName"]')?.focus(), 60);
  };

  const closeModal = () => closeModalDialog(modal);

  btnOpen?.addEventListener("click", openModal);
  btnClose?.addEventListener("click", closeModal);
  btnCancel?.addEventListener("click", closeModal);
  refSelect.addEventListener("change", () => {
    updateCoParentOptions();
    updateSheetState();
  });
  relSelect.addEventListener("change", () => {
    updateCoParentOptions();
    updateSheetState();
  });
  coParentSelect?.addEventListener("change", updateSheetState);
  branchSelect?.addEventListener("change", updateSheetState);

  btnAddRow?.addEventListener("click", () => {
    const newRow = createSheetRow();
    sheetBody.appendChild(newRow);
    renumberSheetRows();
    updateSheetState();
    newRow.querySelector('[data-field="firstName"]')?.focus();
  });

  btnClearRows?.addEventListener("click", () => {
    resetSheetRows(3);
    updateSheetState();
    sheetBody.querySelector('[data-field="firstName"]')?.focus();
  });

  sheetBody.addEventListener("input", (e) => {
    if (e.target.closest(".bulk-cell-input")) {
      updateSheetState();
    }
  });

  sheetBody.addEventListener("keydown", (e) => {
    const input = e.target.closest(".bulk-cell-input");
    if (!input) return;
    const tr = input.closest("tr");
    const field = input.dataset.field;
    const rows = Array.from(sheetBody.querySelectorAll("tr"));
    const rowIdx = rows.indexOf(tr);

    if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      let nextTr = rows[rowIdx + 1];
      if (!nextTr) {
        nextTr = createSheetRow();
        sheetBody.appendChild(nextTr);
        renumberSheetRows();
      }
      nextTr.querySelector(`[data-field="${field}"]`)?.focus();
    } else if (e.key === "Tab" && !e.shiftKey && field === "birthDate" && rowIdx === rows.length - 1) {
      const newRow = createSheetRow();
      sheetBody.appendChild(newRow);
      renumberSheetRows();
    }
  });

  sheetBody.addEventListener("paste", (e) => {
    const input = e.target.closest(".bulk-cell-input");
    if (!input) return;
    const text = e.clipboardData?.getData("text/plain") || "";
    if (!text || (!text.includes("\n") && !text.includes("\t") && !text.includes(",") && !text.includes(";"))) {
      return;
    }
    const parsed = parseBulkCsvClient(text);
    if (parsed.length === 0) return;
    e.preventDefault();
    const tr = input.closest("tr");
    const rows = Array.from(sheetBody.querySelectorAll("tr"));
    const startIdx = Math.max(0, rows.indexOf(tr));
    fillRowsFromParsed(parsed, startIdx);
    showToast(`📋 Se pegaron ${parsed.length} fila(s) en la tabla.`);
  });

  sheetBody.addEventListener("click", (e) => {
    const delBtn = e.target.closest(".bulk-row-del-btn");
    if (!delBtn) return;
    const tr = delBtn.closest("tr");
    if (!tr) return;
    if (sheetBody.children.length > 1) {
      tr.remove();
      renumberSheetRows();
    } else {
      tr.querySelectorAll(".bulk-cell-input").forEach((inp) => {
        inp.value = "";
      });
    }
    updateSheetState();
  });

  csvFileBtn?.addEventListener("click", () => csvFileInput?.click());
  csvFileInput?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = parseBulkCsvClient(text);
      if (parsed.length === 0) {
        showToast("El archivo no contiene filas válidas.");
        return;
      }
      fillRowsFromParsed(parsed, null);
      showToast(`📄 ${parsed.length} fila(s) importadas desde ${file.name}.`);
    } catch {
      showToast("No se pudo leer el archivo CSV.");
    } finally {
      csvFileInput.value = "";
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!canCurrentUserEdit()) return;
    const rows = collectSheetRows();
    if (rows.length === 0 || rows.some((r) => r.error)) {
      updateSheetState();
      return;
    }
    submitBtn.disabled = true;
    const payload = {
      referenceMemberId: refSelect.value,
      relation: relSelect.value,
      coParentId: relSelect.value === "children" ? coParentSelect?.value || "" : "",
      branch: branchSelect?.value || "auto",
      entries: rows.map((r) => ({
        firstName: r.firstName,
        lastName: r.lastName,
        birthDate: r.birthDate
      }))
    };
    const json = await apiPost("/api/family/bulk-members", payload);
    if (!json.ok) {
      submitBtn.disabled = false;
      updateSheetState();
      return;
    }
    if (json.members) state.members = json.members;
    if (json.historyLog) state.historyLog = json.historyLog;
    resetSheetRows(3);
    closeModal();
    renderAll();
    fitTreeToScreen(true);
    showToast(`📥 Se cargaron ${json.count || rows.length} parientes correctamente.`);
  });
}

function showToast(msg) {
  const toast = document.getElementById("toast");
  if (!toast) return;
  toast.textContent = msg;
  toast.classList.remove("hidden");
  if (typeof toast.showPopover === "function") {
    try {
      if (toast.matches(":popover-open")) toast.hidePopover();
      toast.showPopover();
    } catch (_) {}
  }
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => {
    if (typeof toast.hidePopover === "function") {
      try {
        if (toast.matches(":popover-open")) toast.hidePopover();
      } catch (_) {}
    }
    toast.classList.add("hidden");
  }, 3200);
}
