#!/usr/bin/env python3
"""
Pruebas automatizadas de integridad para el Árbol Genealógico (n-nupcias, layout, bajas y persistencia atómica).
Ejecutar con: python3 -m unittest test_server.py
"""

import base64
import copy
import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

import server


def _auth_cookie(email, name=""):
    return f"__session={server.make_session_token(email, display_name=name)}"


class FamilyTreeServerTests(unittest.TestCase):
    def setUp(self):
        server.PIN_ATTEMPTS.clear()
        with open(server.DATA_FILE, "r", encoding="utf-8") as f:
            self.base_data = json.load(f)

    def test_preloaded_nupcias_examples_exist(self):
        members = self.base_data["members"]
        by_id = {m["id"]: m for m in members}

        # Caso 1: Pareja fallecida (Raúl Ferreyra † y Marta Álvarez) vinculados a Lucas Álvarez
        self.assertIn("pareja-tia-pat-1", by_id)
        self.assertIsNone(by_id["tia-pat"]["spouseId"])
        self.assertEqual(by_id["tia-pat"]["partnerships"][0]["status"], "deceased")
        self.assertEqual(by_id["primo-1"]["parentIds"], ["tia-pat", "pareja-tia-pat-1"])

        # Caso 2: Segundas nupcias (Jorge Conti con ex-pareja Valeria Ríos 1ª ♡ y actual Carolina Mendoza 2ª ♥)
        self.assertIn("ex-tio-mat", by_id)
        self.assertIn("pareja-tio-mat-2", by_id)
        self.assertEqual(by_id["tio-mat"]["spouseId"], "pareja-tio-mat-2")
        self.assertEqual(len(by_id["tio-mat"]["partnerships"]), 2)
        self.assertEqual(by_id["primo-2"]["parentIds"], ["tio-mat", "ex-tio-mat"])

    def test_sync_member_bidirectional_nupcias(self):
        members = [
            {"id": "m1", "name": "Ana", "generation": 2, "branch": "paterna", "partnerships": []},
            {"id": "m2", "name": "Bruno", "generation": 2, "branch": "paterna", "partnerships": []},
            {"id": "m3", "name": "Carlos", "generation": 2, "branch": "paterna", "partnerships": []},
            {"id": "h1", "name": "Hijo", "generation": 3, "branch": "paterna", "parentIds": []},
        ]
        updated_ana = {
            "id": "m1",
            "name": "Ana",
            "generation": 2,
            "branch": "paterna",
            "partnerships": [
                {"partnerId": "m2", "order": 1, "status": "previous", "period": "2000-2008"},
                {"partnerId": "m3", "order": 2, "status": "current", "period": "2012-Presente"},
            ],
        }
        replaced = server.sync_member_into_tree(members, updated_ana, children_ids=["h1"])
        self.assertTrue(replaced)

        by_id = {m["id"]: m for m in members}
        # Ana tiene como spouseId únicamente a la pareja actual (m3)
        self.assertEqual(by_id["m1"]["spouseId"], "m3")
        # Bruno (ex-pareja) recibe vínculo recíproco previous y spouseId = None
        self.assertIsNone(by_id["m2"]["spouseId"])
        self.assertEqual(by_id["m2"]["partnerships"][0]["partnerId"], "m1")
        self.assertEqual(by_id["m2"]["partnerships"][0]["status"], "previous")
        # Carlos (pareja actual) recibe vínculo recíproco current y spouseId = m1
        self.assertEqual(by_id["m3"]["spouseId"], "m1")
        self.assertEqual(by_id["m3"]["partnerships"][0]["order"], 2)
        # Hijo recibe a Ana en parentIds
        self.assertIn("m1", by_id["h1"]["parentIds"])

    def test_remove_member_cleans_all_references(self):
        data = copy.deepcopy(self.base_data)
        data["pendingApprovals"] = [{"id": "req-1", "targetMemberId": "ex-tio-mat"}]

        removed = server.remove_member_from_tree(data, "ex-tio-mat")
        self.assertIsNotNone(removed)

        by_id = {m["id"]: m for m in data["members"]}
        self.assertNotIn("ex-tio-mat", by_id)
        # Jorge ya no debe tener a ex-tio-mat en partnerships
        jorge_partners = [p["partnerId"] for p in by_id["tio-mat"]["partnerships"]]
        self.assertNotIn("ex-tio-mat", jorge_partners)
        # Sofía ya no debe tener a ex-tio-mat en parentIds
        self.assertNotIn("ex-tio-mat", by_id["primo-2"]["parentIds"])
        # Las aprobaciones pendientes de ese miembro se limpian
        self.assertEqual(len(data["pendingApprovals"]), 0)

    def test_tidy_layout_orders_nupcias_and_centers_children(self):
        members = copy.deepcopy(self.base_data["members"])
        server.tidy_family_layout(members)
        by_id = {m["id"]: m for m in members}

        # Ex-pareja (Valeria) queda a la izquierda de Jorge, y pareja actual (Carolina) a la derecha
        self.assertLess(by_id["ex-tio-mat"]["x"], by_id["tio-mat"]["x"])
        self.assertLess(by_id["tio-mat"]["x"], by_id["pareja-tio-mat-2"]["x"])
        self.assertEqual(by_id["tio-mat"]["x"] - by_id["ex-tio-mat"]["x"], 295)
        self.assertEqual(by_id["pareja-tio-mat-2"]["x"] - by_id["tio-mat"]["x"], 295)

        # Hijos de familias descentradas alinean el 1er hijo bajo el padre/madre más cercano al centro
        self.assertEqual(by_id["primo-2"]["x"], by_id["ex-tio-mat"]["x"])
        self.assertEqual(by_id["primo-1"]["x"], by_id["tia-pat"]["x"])

    def test_atomic_save_and_corrupt_state_recovery(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_state = Path(tmpdir) / "familia_estado.json"
            with mock.patch.object(server, "STATE_FILE", tmp_state):
                sample = copy.deepcopy(self.base_data)
                server.save_family_data(sample)
                self.assertTrue(tmp_state.exists())
                loaded = server.load_family_data()
                self.assertEqual(len(loaded["members"]), len(sample["members"]))

                # Si el archivo de estado se corrompe, load_family_data recupera el base sin crashear
                tmp_state.write_text("{corrupt-json", encoding="utf-8")
                recovered = server.load_family_data()
                self.assertEqual(len(recovered["members"]), len(self.base_data["members"]))

    def test_ocr_audio_comments_and_invite_code_endpoints(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "_ocr_via_ollama", return_value={"ok": False, "error": "offline"}):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                try:
                    owner_hdr = {"Cookie": _auth_cookie("martin.alvarez@gmail.com")}
                    co_hdr = {"Cookie": _auth_cookie("elena.conti@gmail.com")}
                    viewer_hdr = {"Cookie": _auth_cookie("lucia.alvarez@gmail.com")}

                    # 0. Verificar que GET /api/family sin sesión devuelve 401 y con sesión Lector oculta accessCodes
                    with self.assertRaises(urllib.error.HTTPError) as ctx_anon:
                        urllib.request.urlopen(f"{base_url}/api/family", timeout=5)
                    self.assertEqual(ctx_anon.exception.code, 401)
                    ctx_anon.exception.close()

                    req_pub = urllib.request.Request(f"{base_url}/api/family", headers=viewer_hdr)
                    with urllib.request.urlopen(req_pub, timeout=5) as resp:
                        pub_data = json.loads(resp.read().decode())
                    self.assertNotIn("accessCodes", pub_data.get("metadata", {}))

                    # 0b. Cookie de Lectora intentando suplantar userEmail en el body -> 403
                    req_empty_auth = urllib.request.Request(
                        f"{base_url}/api/family/delete-member",
                        data=json.dumps({"userEmail": "martin.alvarez@gmail.com", "memberId": "abuelo-pat"}).encode(),
                        headers={"Content-Type": "application/json", **viewer_hdr},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_empty:
                        urllib.request.urlopen(req_empty_auth, timeout=5)
                    self.assertEqual(ctx_empty.exception.code, 403)
                    ctx_empty.exception.close()

                    # 0c. Verificar sanitización de prefijo, base64 inválido y bloqueo de MIME .bin en save_data_url_file
                    bad_url, bad_kb = server.save_data_url_file("data:image/jpeg;base64,!!!NOTBASE64!!!", "drive_fotos")
                    self.assertIsNone(bad_url)
                    self.assertEqual(bad_kb, 0)
                    bin_url, bin_kb = server.save_data_url_file(
                        "data:application/x-msdownload;base64,TVqQAAMAAAA=", "drive_fotos", "virus", "bad.exe"
                    )
                    self.assertIsNone(bin_url)
                    self.assertEqual(bin_kb, 0)
                    safe_url, _ = server.save_data_url_file(
                        "data:image/png;base64,iVBORw0KGgo=", "drive_fotos", "../../evil"
                    )
                    self.assertTrue(safe_url.startswith("./uploads/drive_fotos/evil-"))

                    # 1. Preprocesado OCR (con sesión de editor)
                    img = Image.new("RGB", (400, 120), "#f3e8d2")
                    ImageDraw.Draw(img).text((20, 40), "Carta 1965", fill="#251e19")
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG")
                    img_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

                    req_ocr = urllib.request.Request(
                        f"{base_url}/api/ocr",
                        data=json.dumps({"dataUrl": img_b64}).encode(),
                        headers={"Content-Type": "application/json", **owner_hdr},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_ocr, timeout=5) as resp:
                        ocr_res = json.loads(resp.read().decode())
                    self.assertTrue(ocr_res["ok"])
                    self.assertTrue(ocr_res["enhancedDataUrl"].startswith("data:image/jpeg;base64,"))

                    # 2. Subida de Audio para Biografía (codec WebM/iOS)
                    audio_b64 = "data:audio/webm;codecs=opus;base64," + base64.b64encode(b"RIFFaudio").decode()
                    req_aud = urllib.request.Request(
                        f"{base_url}/api/family/upload",
                        data=json.dumps({
                            "memberId": "abuelo-pat",
                            "mediaType": "audio",
                            "audioTarget": "bio",
                            "title": "Relato oral",
                            "date": "2026",
                            "dataUrl": audio_b64,
                        }).encode(),
                        headers={"Content-Type": "application/json", **owner_hdr},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_aud, timeout=5) as resp:
                        aud_res = json.loads(resp.read().decode())
                    self.assertTrue(aud_res["ok"])
                    self.assertTrue(aud_res["member"]["bioAudioUrl"].endswith(".webm"))

                    # 3. Comentario de lector y bloqueo 403 si un lector intenta resolverlo
                    req_cmt = urllib.request.Request(
                        f"{base_url}/api/family/comments",
                        data=json.dumps({
                            "authorName": "Lucía",
                            "memberId": "abuelo-pat",
                            "category": "Corrección de fecha o dato",
                            "message": "Nació en junio, no en mayo.",
                        }).encode(),
                        headers={"Content-Type": "application/json", **viewer_hdr},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_cmt, timeout=5) as resp:
                        cmt_res = json.loads(resp.read().decode())
                    self.assertTrue(cmt_res["ok"])
                    cmt_id = cmt_res["comment"]["id"]

                    req_block = urllib.request.Request(
                        f"{base_url}/api/family/comments/resolve",
                        data=json.dumps({
                            "commentId": cmt_id,
                            "action": "resolved",
                        }).encode(),
                        headers={"Content-Type": "application/json", **viewer_hdr},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req_block, timeout=5)
                    self.assertEqual(ctx.exception.code, 403)
                    ctx.exception.close()

                    # 4. Propietario crea código temporal y se autentica por PIN (recibe cookie __session y expiresAt)
                    req_mk_pin = urllib.request.Request(
                        f"{base_url}/api/family/access-codes",
                        data=json.dumps({
                            "action": "create",
                            "code": "FAMILIA-TEMP",
                            "label": "Tía Marta",
                            "role": "Lector",
                            "days": 15,
                        }).encode(),
                        headers={"Content-Type": "application/json", **owner_hdr},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_mk_pin, timeout=5) as resp:
                        mk_res = json.loads(resp.read().decode())
                    self.assertTrue(mk_res["ok"])

                    req_pin = urllib.request.Request(
                        f"{base_url}/api/family/auth-code",
                        data=json.dumps({"code": "FAMILIA-TEMP", "name": "Tía Marta"}).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_pin, timeout=5) as resp:
                        pin_res = json.loads(resp.read().decode())
                        self.assertIn("__session=", resp.headers.get("Set-Cookie", ""))
                    self.assertTrue(pin_res["ok"])
                    self.assertEqual(pin_res["role"], "Lector")
                    self.assertTrue(bool(pin_res.get("expiresAt")))

                    # 5. Co-editor no puede crear código Co-editor (se degrada a Lector) ni editar coEditors (403)
                    req_code_co = urllib.request.Request(
                        f"{base_url}/api/family/access-codes",
                        data=json.dumps({
                            "action": "create",
                            "code": "PRUEBA-99",
                            "label": "Test",
                            "role": "Co-editor",
                        }).encode(),
                        headers={"Content-Type": "application/json", **co_hdr},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_code_co, timeout=5) as resp:
                        code_res = json.loads(resp.read().decode())
                    created = [c for c in code_res["accessCodes"] if c["code"] == "PRUEBA-99"][0]
                    self.assertEqual(created["role"], "Lector")

                    req_perm_co = urllib.request.Request(
                        f"{base_url}/api/family/permissions",
                        data=json.dumps({
                            "coEditors": ["otro@gmail.com"],
                        }).encode(),
                        headers={"Content-Type": "application/json", **co_hdr},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_perm:
                        urllib.request.urlopen(req_perm_co, timeout=5)
                    self.assertEqual(ctx_perm.exception.code, 403)
                    ctx_perm.exception.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_auto_demote_previous_nupcia_to_ex(self):
        """Punto 13: Agregar una (n+1) nupcia actual degrada automáticamente la anterior a Ex-pareja en ambos lados."""
        members = [
            {
                "id": "a",
                "name": "Ana",
                "generation": 2,
                "branch": "paterna",
                "spouseId": "b",
                "partnerships": [{"partnerId": "b", "order": 1, "status": "current", "period": ""}],
            },
            {
                "id": "b",
                "name": "Bruno",
                "generation": 2,
                "branch": "paterna",
                "spouseId": "a",
                "partnerships": [{"partnerId": "a", "order": 1, "status": "current", "period": ""}],
            },
            {
                "id": "c",
                "name": "Carlos",
                "generation": 2,
                "branch": "paterna",
                "spouseId": "d",
                "partnerships": [{"partnerId": "d", "order": 1, "status": "current", "period": ""}],
            },
            {
                "id": "d",
                "name": "Diana",
                "generation": 2,
                "branch": "paterna",
                "spouseId": "c",
                "partnerships": [{"partnerId": "c", "order": 1, "status": "current", "period": ""}],
            },
        ]
        # Ana agrega una 2ª nupcia 'current' con Carlos sin cambiar manualmente a Bruno
        updated_a = copy.deepcopy(members[0])
        updated_a["partnerships"].append({"partnerId": "c", "order": 2, "status": "current", "period": ""})
        server.sync_member_into_tree(members, updated_a)

        by_id = {m["id"]: m for m in members}
        # Ana solo queda 'current' con Carlos; Bruno pasa a 'previous'
        self.assertEqual(by_id["a"]["spouseId"], "c")
        a_map = {p["partnerId"]: p["status"] for p in by_id["a"]["partnerships"]}
        self.assertEqual(a_map, {"b": "previous", "c": "current"})
        # Bruno pasa a 'previous' con Ana
        self.assertIsNone(by_id["b"]["spouseId"])
        self.assertEqual(by_id["b"]["partnerships"][0]["status"], "previous")
        # Carlos queda 'current' con Ana y su vínculo previo con Diana pasa a 'previous' en ambos
        self.assertEqual(by_id["c"]["spouseId"], "a")
        c_map = {p["partnerId"]: p["status"] for p in by_id["c"]["partnerships"]}
        self.assertEqual(c_map, {"d": "previous", "a": "current"})
        self.assertIsNone(by_id["d"]["spouseId"])
        self.assertEqual(by_id["d"]["partnerships"][0]["status"], "previous")

    def test_extract_document_text_docx_odt_txt(self):
        """Punto 10: Extracción nativa de texto desde DOCX, ODT y TXT sin librerías externas."""
        # DOCX en memoria
        docx_buf = io.BytesIO()
        with zipfile.ZipFile(docx_buf, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t>Querida familia 1962</w:t></w:r></w:p>"
                "<w:p><w:r><w:t>Saludos desde Italia.</w:t></w:r></w:p></w:body></w:document>",
            )
        docx_url = "data:application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64," + base64.b64encode(
            docx_buf.getvalue()
        ).decode()
        res_docx = server.extract_document_text(docx_url, "carta.docx")
        self.assertTrue(res_docx["ok"])
        self.assertEqual(res_docx["docFormat"], "docx")
        self.assertIn("Querida familia 1962", res_docx["serverText"])
        self.assertIn("Saludos desde Italia.", res_docx["serverText"])

        # ODT en memoria
        odt_buf = io.BytesIO()
        with zipfile.ZipFile(odt_buf, "w") as zf:
            zf.writestr(
                "content.xml",
                '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                "<office:body><office:text><text:p>Acta LibreOffice 1954</text:p></office:text></office:body>"
                "</office:document-content>",
            )
        odt_url = "data:application/vnd.oasis.opendocument.text;base64," + base64.b64encode(odt_buf.getvalue()).decode()
        res_odt = server.extract_document_text(odt_url, "acta.odt")
        self.assertTrue(res_odt["ok"])
        self.assertEqual(res_odt["docFormat"], "odt")
        self.assertIn("Acta LibreOffice 1954", res_odt["serverText"])

        # TXT en memoria
        txt_url = "data:text/plain;base64," + base64.b64encode("Recuerdo en texto plano".encode("utf-8")).decode()
        res_txt = server.extract_document_text(txt_url, "nota.txt")
        self.assertTrue(res_txt["ok"])
        self.assertEqual(res_txt["serverText"], "Recuerdo en texto plano")

    def test_pendientes_9_10_12_14_endpoints(self):
        """Pruebas HTTP end-to-end para Puntos 9, 10, 12 y 14."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "_ocr_via_ollama", return_value={"ok": False, "error": "offline"}):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def post_json(path, payload, cookie_email="martin.alvarez@gmail.com"):
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "Cookie": _auth_cookie(cookie_email),
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                def get_json(path, cookie_email="lucia.alvarez@gmail.com"):
                    req = urllib.request.Request(f"{base_url}{path}", headers={"Cookie": _auth_cookie(cookie_email)})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    # Punto 9: Editar información de foto + Descarga original (Google 200 + log; PIN 403)
                    pub_before = get_json("/api/family")
                    member0 = next(m for m in pub_before["members"] if m.get("photos"))
                    photo0 = member0["photos"][0]

                    upd_res = post_json(
                        "/api/family/update-photo",
                        {
                            "memberId": member0["id"],
                            "photoId": photo0["id"],
                            "title": "Título actualizado",
                            "year": "1968",
                            "caption": "Nuevo epígrafe verificado",
                        },
                        cookie_email="elena.conti@gmail.com",
                    )
                    self.assertTrue(upd_res["ok"])
                    self.assertEqual(upd_res["photo"]["title"], "Título actualizado")
                    self.assertEqual(upd_res["historyLog"][0]["category"], "media_edited")

                    # Descarga bloqueada para usuario con Código/PIN
                    post_json(
                        "/api/family/access-codes",
                        {"action": "create", "code": "PIN-L9", "label": "Test L9", "role": "Lector", "days": 7},
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_pin_dl:
                        req_pin_dl = urllib.request.Request(
                            f"{base_url}/api/family/photo-download?memberId={member0['id']}&photoId={photo0['id']}",
                            headers={"Cookie": _auth_cookie("codigo:PIN-L9")},
                        )
                        urllib.request.urlopen(req_pin_dl, timeout=5)
                    self.assertEqual(ctx_pin_dl.exception.code, 403)
                    ctx_pin_dl.exception.close()

                    # Descarga permitida para cuenta Google y registrada en el historial
                    req_g_dl = urllib.request.Request(
                        f"{base_url}/api/family/photo-download?memberId={member0['id']}&photoId={photo0['id']}",
                        headers={"Cookie": _auth_cookie("lucia.alvarez@gmail.com")},
                    )
                    with urllib.request.urlopen(req_g_dl, timeout=5) as dl_resp:
                        self.assertEqual(dl_resp.status, 200)
                        self.assertIn("attachment", dl_resp.headers.get("Content-Disposition", ""))
                        self.assertGreater(len(dl_resp.read()), 50)

                    after_dl = get_json("/api/family")
                    self.assertEqual(after_dl["historyLog"][0]["category"], "photo_downloaded")

                    # Punto 10: Subida de carta con documento externo (Google Docs) y validación de esquema URL
                    gdoc_res = post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "title": "Memoria en Google Docs",
                            "date": "2026",
                            "externalDocUrl": "https://docs.google.com/document/d/abc123/edit",
                            "description": "Resumen del documento compartido.",
                        },
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertTrue(gdoc_res["ok"])
                    self.assertEqual(
                        gdoc_res["member"]["letters"][-1]["externalDocUrl"],
                        "https://docs.google.com/document/d/abc123/edit",
                    )

                    with self.assertRaises(urllib.error.HTTPError) as ctx_bad_url:
                        post_json(
                            "/api/family/upload",
                            {
                                "memberId": "abuelo-pat",
                                "mediaType": "letter",
                                "title": "Enlace inválido",
                                "date": "2026",
                                "externalDocUrl": "javascript:alert(1)",
                            },
                            cookie_email="martin.alvarez@gmail.com",
                        )
                    self.assertEqual(ctx_bad_url.exception.code, 400)
                    ctx_bad_url.exception.close()

                    # Punto 12: Co-editor deja registro al resolver/descartar sugerencias; Propietario NO en sugerencias ni aprobaciones
                    c1 = post_json(
                        "/api/family/comments",
                        {"authorName": "Lucía", "memberId": "abuelo-pat", "category": "Sugerencia", "message": "Dato 1"},
                        cookie_email="lucia.alvarez@gmail.com",
                    )["comment"]["id"]
                    c2 = post_json(
                        "/api/family/comments",
                        {"authorName": "Lucía", "memberId": "abuelo-pat", "category": "Sugerencia", "message": "Dato 2"},
                        cookie_email="lucia.alvarez@gmail.com",
                    )["comment"]["id"]

                    # Co-editor resuelve c1 -> DEBE quedar en historyLog
                    res_co = post_json(
                        "/api/family/comments/resolve",
                        {"commentId": c1, "action": "resolved"},
                        cookie_email="elena.conti@gmail.com",
                    )
                    self.assertEqual(res_co["historyLog"][0]["category"], "comment_resolved")
                    self.assertEqual(res_co["historyLog"][0]["actorRole"], "Co-editor")
                    hist_len_after_co = len(res_co["historyLog"])

                    # Propietario descarta c2 -> NO debe agregar entrada al historyLog
                    res_owner = post_json(
                        "/api/family/comments/resolve",
                        {"commentId": c2, "action": "dismiss"},
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertEqual(len(res_owner["historyLog"]), hist_len_after_co)

                    # Co-editor solicita baja y Propietario la rechaza -> decisión del Propietario NO se registra
                    del_req = post_json(
                        "/api/family/delete-member",
                        {"memberId": "primo-1", "reason": "Prueba"},
                        cookie_email="elena.conti@gmail.com",
                    )
                    req_id = del_req["data"]["pendingApprovals"][0]["id"]
                    hist_before_owner_decision = len(del_req["data"]["historyLog"])
                    owner_dec = post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_id, "decision": "reject"},
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertEqual(len(owner_dec["data"]["historyLog"]), hist_before_owner_decision)

                    # Punto 14: Bloqueo de fecha de nacimiento posterior a la actual
                    for bad_birth in ("2099", "01/01/2099", "2099-05-01"):
                        with self.assertRaises(urllib.error.HTTPError) as ctx_fut:
                            post_json(
                                "/api/family/member",
                                {
                                    "member": {
                                        "id": "futuro-1",
                                        "name": "Viajero Futuro",
                                        "role": "Descendiente",
                                        "generation": 4,
                                        "branch": "paterna",
                                        "birthYear": bad_birth,
                                        "deathYear": "Presente",
                                    },
                                },
                                cookie_email="martin.alvarez@gmail.com",
                            )
                        self.assertEqual(ctx_fut.exception.code, 400)
                        ctx_fut.exception.close()

                    # Fecha pasada válida se guarda correctamente
                    ok_member = post_json(
                        "/api/family/member",
                        {
                            "member": {
                                "id": "valido-1990",
                                "name": "Familiar Válido",
                                "role": "Primo",
                                "generation": 3,
                                "branch": "paterna",
                                "birthYear": "14/05/1990",
                                "deathYear": "Presente",
                            },
                        },
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertTrue(ok_member["ok"])
                    # Y la alta hecha por el Propietario SÍ queda visible en el historial (no es decisión/sugerencia)
                    self.assertEqual(ok_member["historyLog"][0]["category"], "member_added")
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_handwriting_ocr_roles_byok_and_cloud_approval(self):
        """OCR manuscrito gratuito (Gemma 3 local + Gemini Propietario + BYOK Co-editor + Validación)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            img = Image.new("RGB", (320, 120), "#f3e8d2")
            ImageDraw.Draw(img).text((16, 40), "Hola familia", fill="#251e19")
            buf = io.BytesIO()
            img.save(buf, format="JPEG")
            img_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

            gemini_calls = []

            def fake_gemini(b64_jpg, api_key, engine_tag="gemini:owner"):
                gemini_calls.append((api_key, engine_tag))
                return {"ok": True, "text": f"Carta leída con {engine_tag}", "engine": engine_tag}

            def fake_ollama(b64_jpg, model=None):
                return {"ok": True, "text": "Carta leída en local con Gemma 3", "engine": "ollama:gemma3:4b"}

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path), mock.patch.dict(
                server.os.environ, {"GEMINI_API_KEY": "OWNER-SERVER-SECRET"}
            ), mock.patch.object(server, "_ocr_via_gemini", side_effect=fake_gemini), mock.patch.object(
                server, "_ocr_via_ollama", side_effect=fake_ollama
            ):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def post_json(path, payload, cookie_email="martin.alvarez@gmail.com", extra_headers=None):
                    hdrs = {
                        "Content-Type": "application/json",
                        "Cookie": _auth_cookie(cookie_email),
                    }
                    if extra_headers:
                        hdrs.update(extra_headers)
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    # 1. GET /api/family con sesión expone cloudOcrEnabled=True pero JAMÁS la clave real
                    req_fam = urllib.request.Request(
                        f"{base_url}/api/family",
                        headers={"Cookie": _auth_cookie("martin.alvarez@gmail.com")},
                    )
                    raw_fam = urllib.request.urlopen(req_fam, timeout=5).read().decode()
                    self.assertNotIn("OWNER-SERVER-SECRET", raw_fam)
                    self.assertTrue(json.loads(raw_fam)["metadata"]["cloudOcrEnabled"])

                    # 2. Co-editor local usa Ollama Gemma 3 sin consumir nube
                    loc_res = post_json(
                        "/api/ocr",
                        {"dataUrl": img_b64, "useCloud": False},
                        cookie_email="elena.conti@gmail.com",
                    )
                    self.assertTrue(loc_res["ok"])
                    self.assertEqual(loc_res["ocrEngine"], "ollama:gemma3:4b")
                    self.assertEqual(len(gemini_calls), 0)

                    # 3. Co-editor intentando usar Gemini del servidor sin clave BYOK -> 403
                    with self.assertRaises(urllib.error.HTTPError) as ctx_co:
                        post_json(
                            "/api/ocr",
                            {"dataUrl": img_b64, "useCloud": True},
                            cookie_email="elena.conti@gmail.com",
                        )
                    self.assertEqual(ctx_co.exception.code, 403)
                    ctx_co.exception.close()
                    self.assertEqual(len(gemini_calls), 0)

                    # 4. Lector incluso con clave BYOK -> 403
                    with self.assertRaises(urllib.error.HTTPError) as ctx_vw:
                        post_json(
                            "/api/ocr",
                            {"dataUrl": img_b64, "useCloud": True},
                            cookie_email="lucia.alvarez@gmail.com",
                            extra_headers={"X-User-Gemini-Key": "VIEWER-KEY"},
                        )
                    self.assertEqual(ctx_vw.exception.code, 403)
                    ctx_vw.exception.close()

                    # 5. Co-editor con su propia clave BYOK -> 200 usando SOLO su clave (jamás la del servidor)
                    byok_res = post_json(
                        "/api/ocr",
                        {"dataUrl": img_b64, "useCloud": True},
                        cookie_email="elena.conti@gmail.com",
                        extra_headers={"X-User-Gemini-Key": "COEDITOR-BYOK-KEY"},
                    )
                    self.assertTrue(byok_res["ok"])
                    self.assertEqual(byok_res["ocrEngine"], "gemini:byok")
                    self.assertEqual(gemini_calls[-1], ("COEDITOR-BYOK-KEY", "gemini:byok"))

                    # 6. Propietario usando Gemini del servidor -> 200 con clave del servidor
                    own_res = post_json(
                        "/api/ocr",
                        {"dataUrl": img_b64, "useCloud": True},
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertTrue(own_res["ok"])
                    self.assertEqual(own_res["ocrEngine"], "gemini:owner")
                    self.assertEqual(gemini_calls[-1], ("OWNER-SERVER-SECRET", "gemini:owner"))

                    # 7. Flujo de autorización: Co-editor sube carta y pide OCR Nube -> Propietario aprueba
                    up_res = post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "title": "Carta manuscrita 1952",
                            "date": "1952",
                            "dataUrl": img_b64,
                            "ocrStatus": "image_only",
                        },
                        cookie_email="elena.conti@gmail.com",
                    )
                    letter_id = up_res["member"]["letters"][-1]["id"]

                    req_res = post_json(
                        "/api/family/request-cloud-ocr",
                        {"memberId": "abuelo-pat", "letterId": letter_id},
                        cookie_email="elena.conti@gmail.com",
                    )
                    self.assertEqual(req_res["status"], "pending_approval")
                    req_id = req_res["data"]["pendingApprovals"][0]["id"]
                    self.assertEqual(req_res["data"]["pendingApprovals"][0]["type"], "cloud_ocr")
                    hist_len_before_owner = len(req_res["data"]["historyLog"])

                    # Propietario autoriza -> se ejecuta Gemini y actualiza la carta sin loguear decisión del Propietario
                    app_res = post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_id, "decision": "approve"},
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertTrue(app_res["ok"])
                    self.assertEqual(len(app_res["data"]["pendingApprovals"]), 0)
                    self.assertEqual(len(app_res["data"]["historyLog"]), hist_len_before_owner)
                    abuelo = next(m for m in app_res["data"]["members"] if m["id"] == "abuelo-pat")
                    updated_ltr = next(l for l in abuelo["letters"] if l["id"] == letter_id)
                    self.assertEqual(updated_ltr["ocrStatus"], "pending_review")
                    self.assertIn("Carta leída con gemini:owner", updated_ltr["paragraphs"][0])

                    # Verificar que la clave BYOK nunca se persistió en familia_estado.json
                    state_text = tmp_state.read_text(encoding="utf-8")
                    self.assertNotIn("COEDITOR-BYOK-KEY", state_text)
                    self.assertNotIn("OWNER-SERVER-SECRET", state_text)
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_delete_media_papelera_and_multi_tree_cross_readonly(self):
        """Puntos 18 y 20: Borrado multimedia a _papelera/ con validación + multi-árbol con lectura cruzada Solo Lectura."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            img = Image.new("RGB", (200, 100), "#f3e8d2")
            buf = io.BytesIO()
            img.save(buf, format="JPEG")
            img_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
            audio_b64 = "data:audio/webm;base64," + base64.b64encode(b"WEBMaudio").decode()

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path), mock.patch.dict(
                server.os.environ, {"ADMIN_EMAILS": "carolina.mendoza@gmail.com"}
            ):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def post_json(path, payload, cookie_email="martin.alvarez@gmail.com"):
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={
                            "Content-Type": "application/json",
                            "Cookie": _auth_cookie(cookie_email),
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    # === PUNTO 18: Subir carta con imagen y audio de bio ===
                    up_ltr = post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "title": "Carta para borrar",
                            "date": "1960",
                            "dataUrl": img_b64,
                            "description": "Texto de prueba",
                        },
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    ltr_obj = up_ltr["member"]["letters"][-1]
                    ltr_id = ltr_obj["id"]
                    scan_rel = ltr_obj["scanImageUrl"].lstrip("./")
                    self.assertTrue((tmp_path / scan_rel).is_file())

                    # Lector no puede borrar (403)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_vw:
                        post_json(
                            "/api/family/delete-media",
                            {"memberId": "abuelo-pat", "mediaType": "letter", "mediaId": ltr_id},
                            cookie_email="lucia.alvarez@gmail.com",
                        )
                    self.assertEqual(ctx_vw.exception.code, 403)
                    ctx_vw.exception.close()

                    # Co-editor propone borrar carta -> queda pendiente en pendingApprovals y archivo intacto
                    co_del = post_json(
                        "/api/family/delete-media",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "mediaId": ltr_id,
                            "reason": "Escaneo borroso",
                        },
                        cookie_email="elena.conti@gmail.com",
                    )
                    self.assertEqual(co_del["status"], "pending_approval")
                    req_id = co_del["data"]["pendingApprovals"][0]["id"]
                    self.assertEqual(co_del["data"]["pendingApprovals"][0]["type"], "delete_media")
                    self.assertTrue((tmp_path / scan_rel).is_file())

                    # Propietario aprueba -> se quita la carta y el archivo pasa a _papelera/ (sin log de decisión del Propietario)
                    hist_before = len(co_del["data"]["historyLog"])
                    ok_app = post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_id, "decision": "approve"},
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertTrue(ok_app["ok"])
                    self.assertEqual(len(ok_app["data"]["historyLog"]), hist_before)
                    self.assertFalse((tmp_path / scan_rel).exists())
                    trash_files = list((tmp_uploads / "_papelera").glob("*"))
                    self.assertGreaterEqual(len(trash_files), 1)

                    # Propietario borra audio de biografía directamente -> enviado a _papelera/
                    post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "audio",
                            "audioTarget": "bio",
                            "title": "Audio Bio Test",
                            "date": "2026",
                            "dataUrl": audio_b64,
                        },
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    del_aud = post_json(
                        "/api/family/delete-media",
                        {"memberId": "abuelo-pat", "mediaType": "bio_audio", "mediaId": "bio"},
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertEqual(del_aud["status"], "deleted")
                    abuelo_after = next(m for m in del_aud["data"]["members"] if m["id"] == "abuelo-pat")
                    self.assertIsNone(abuelo_after.get("bioAudioUrl"))

                    # === PUNTO 20 + Hallazgo #2: Crear segundo árbol y verificar lectura cruzada solo si destino vinculó ===
                    # Un invitado con PIN NO puede crear árboles (403 + enlace a GitHub)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_no_tree:
                        post_json(
                            "/api/trees",
                            {"name": "Árbol Spam"},
                            cookie_email="codigo:pin-lector",
                        )
                    self.assertEqual(ctx_no_tree.exception.code, 403)
                    ctx_no_tree.exception.close()

                    # Usuario Google en ADMIN_EMAILS puede crear árbol directamente
                    new_tree = post_json(
                        "/api/trees",
                        {
                            "name": "Familia Mendoza",
                            "founderName": "Carolina Mendoza",
                            "founderBirthYear": "1978",
                            "founderRole": "Fundadora",
                        },
                        cookie_email="carolina.mendoza@gmail.com",
                    )
                    self.assertTrue(new_tree["ok"])
                    mendoza_id = new_tree["tree"]["id"]

                    # Antes de vincular, Lucía (lectora de default) NO ve Mendoza en /api/trees y recibe 403 en /api/family
                    req_trees_lu = urllib.request.Request(
                        f"{base_url}/api/trees",
                        headers={"Cookie": _auth_cookie("lucia.alvarez@gmail.com")},
                    )
                    trees_lu = json.loads(urllib.request.urlopen(req_trees_lu, timeout=5).read().decode())
                    self.assertFalse(any(t["id"] == mendoza_id for t in trees_lu["trees"]))

                    with self.assertRaises(urllib.error.HTTPError) as ctx_denied:
                        req_den = urllib.request.Request(
                            f"{base_url}/api/family?treeId={mendoza_id}",
                            headers={"Cookie": _auth_cookie("lucia.alvarez@gmail.com")},
                        )
                        urllib.request.urlopen(req_den, timeout=5)
                    self.assertEqual(ctx_denied.exception.code, 403)
                    ctx_denied.exception.close()

                    # Enlace unilateral desde default hacia Mendoza NO otorga acceso cruzado a Mendoza
                    lnk_res = post_json(
                        "/api/family/link-tree",
                        {
                            "treeId": "default",
                            "memberId": "tio-mat",
                            "targetTreeId": mendoza_id,
                            "relationNote": "Familia de Carolina",
                        },
                        cookie_email="martin.alvarez@gmail.com",
                    )
                    self.assertTrue(lnk_res["ok"])
                    self.assertEqual(lnk_res["member"]["linkedTrees"][0]["treeId"], mendoza_id)

                    with self.assertRaises(urllib.error.HTTPError) as ctx_unilat:
                        req_uni = urllib.request.Request(
                            f"{base_url}/api/family?treeId={mendoza_id}",
                            headers={"Cookie": _auth_cookie("lucia.alvarez@gmail.com")},
                        )
                        urllib.request.urlopen(req_uni, timeout=5)
                    self.assertEqual(ctx_unilat.exception.code, 403)
                    ctx_unilat.exception.close()

                    # Cuando la dueña de Mendoza vincula su árbol hacia default, Lucía obtiene lectura cruzada Solo Lectura
                    mendoza_founder_id = f"fundador-{mendoza_id}"
                    post_json(
                        "/api/family/link-tree",
                        {
                            "treeId": mendoza_id,
                            "memberId": mendoza_founder_id,
                            "targetTreeId": "default",
                            "relationNote": "Familia Álvarez – Conti",
                        },
                        cookie_email="carolina.mendoza@gmail.com",
                    )

                    req_cross = urllib.request.Request(
                        f"{base_url}/api/family?treeId={mendoza_id}",
                        headers={"Cookie": _auth_cookie("lucia.alvarez@gmail.com")},
                    )
                    with urllib.request.urlopen(req_cross, timeout=5) as resp_cross:
                        cross_data = json.loads(resp_cross.read().decode())
                    self.assertTrue(cross_data["metadata"]["crossTreeReadOnly"])
                    self.assertEqual(cross_data["metadata"]["familyName"], "Familia Mendoza")
                    self.assertNotIn("accessCodes", cross_data["metadata"])

                    # Martín (propietario de default, pero NO de Mendoza) NO puede editar en Mendoza (403)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_ro_edit:
                        post_json(
                            "/api/family/tidy",
                            {"treeId": mendoza_id},
                            cookie_email="martin.alvarez@gmail.com",
                        )
                    self.assertEqual(ctx_ro_edit.exception.code, 403)
                    ctx_ro_edit.exception.close()

                    # Path traversal en treeId rechazado con 400
                    with self.assertRaises(urllib.error.HTTPError) as ctx_bad_tid:
                        req_bad_tid = urllib.request.Request(
                            f"{base_url}/api/family?treeId=../etc",
                            headers={"Cookie": _auth_cookie("martin.alvarez@gmail.com")},
                        )
                        urllib.request.urlopen(req_bad_tid, timeout=5)
                    self.assertEqual(ctx_bad_tid.exception.code, 400)
                    ctx_bad_tid.exception.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_security_hardening_audit_fixes(self):
        """Auditoría Ponytail + S1/S2: uploads cerrados, CSRF, anti-borrado de medios, TTS, SVG XSS, ZIP bomb, PIN 30d/rate-limit y Ollama fail-fast."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"
            (tmp_uploads / "drive_cartas").mkdir(parents=True, exist_ok=True)
            (tmp_uploads / "drive_cartas" / "nota.txt").write_text("secreto familiar", encoding="utf-8")
            (tmp_uploads / "_papelera").mkdir(parents=True, exist_ok=True)
            (tmp_uploads / "_papelera" / "borrado.txt").write_text("basura privada", encoding="utf-8")

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"
                owner_hdr = {"Cookie": _auth_cookie("martin.alvarez@gmail.com")}

                try:
                    # 1. Cookie adulterada -> 401; sin sesión en comments/uploads/tts -> 401
                    for ep in ("/api/family/comments", "/uploads/drive_cartas/nota.txt", "/api/tts?text=hola"):
                        with self.assertRaises(urllib.error.HTTPError) as ctx_u:
                            urllib.request.urlopen(f"{base_url}{ep}", timeout=5)
                        self.assertEqual(ctx_u.exception.code, 401)
                        ctx_u.exception.close()

                    with self.assertRaises(urllib.error.HTTPError) as ctx_tamper:
                        req_t = urllib.request.Request(
                            f"{base_url}/api/family",
                            headers={"Cookie": "__session=ZmFrZQ." + ("0" * 64)},
                        )
                        urllib.request.urlopen(req_t, timeout=5)
                    self.assertEqual(ctx_tamper.exception.code, 401)
                    ctx_tamper.exception.close()

                    # 2. Listado de directorios y _papelera/ bloqueados con 404 incluso con sesión
                    for blocked in ("/uploads/drive_cartas/", "/uploads/_papelera/borrado.txt"):
                        with self.assertRaises(urllib.error.HTTPError) as ctx_404:
                            req_b = urllib.request.Request(f"{base_url}{blocked}", headers=owner_hdr)
                            urllib.request.urlopen(req_b, timeout=5)
                        self.assertEqual(ctx_404.exception.code, 404)
                        ctx_404.exception.close()

                    # Archivo válido en uploads con sesión -> 200 y cabeceras de seguridad
                    req_ok_up = urllib.request.Request(f"{base_url}/uploads/drive_cartas/nota.txt", headers=owner_hdr)
                    with urllib.request.urlopen(req_ok_up, timeout=5) as r_up:
                        self.assertEqual(r_up.status, 200)
                        self.assertEqual(r_up.read().decode(), "secreto familiar")
                        self.assertEqual(r_up.headers.get("X-Content-Type-Options"), "nosniff")
                        self.assertEqual(r_up.headers.get("X-Frame-Options"), "DENY")

                    # 3. Sin código fijo EDITOR-2026 en codes iniciales
                    req_codes = urllib.request.Request(f"{base_url}/api/family/access-codes", headers=owner_hdr)
                    codes_res = json.loads(urllib.request.urlopen(req_codes, timeout=5).read().decode())
                    self.assertFalse(any(c.get("code") == "EDITOR-2026" for c in codes_res["accessCodes"]))

                    # 4. TTS con speed inválido devuelve 400 JSON sin cortar la conexión
                    with self.assertRaises(urllib.error.HTTPError) as ctx_tts:
                        req_tts = urllib.request.Request(f"{base_url}/api/tts?text=hola&speed=abc", headers=owner_hdr)
                        urllib.request.urlopen(req_tts, timeout=5)
                    self.assertEqual(ctx_tts.exception.code, 400)
                    ctx_tts.exception.close()

                    # 5. CSRF Origin check rechaza origen externo (403) y acepta Host coincidente
                    with self.assertRaises(urllib.error.HTTPError) as ctx_csrf:
                        req_csrf = urllib.request.Request(
                            f"{base_url}/api/family/tidy",
                            data=b"{}",
                            headers={"Content-Type": "application/json", "Origin": "https://evil.example", **owner_hdr},
                            method="POST",
                        )
                        urllib.request.urlopen(req_csrf, timeout=5)
                    self.assertEqual(ctx_csrf.exception.code, 403)
                    ctx_csrf.exception.close()

                    # 6. Editar miembro enviando photos=[] / letters=[] NO borra medios existentes; + SVG XSS escape
                    req_fam = urllib.request.Request(f"{base_url}/api/family", headers=owner_hdr)
                    fam_data = json.loads(urllib.request.urlopen(req_fam, timeout=5).read().decode())
                    target_m = copy.deepcopy(next(m for m in fam_data["members"] if m.get("photos")))
                    orig_photos_len = len(target_m["photos"])
                    target_m["name"] = 'Héctor <script>alert(1)</script> Álvarez'
                    target_m["photos"] = []
                    target_m["letters"] = []
                    req_save_m = urllib.request.Request(
                        f"{base_url}/api/family/member",
                        data=json.dumps({"member": target_m}).encode(),
                        headers={"Content-Type": "application/json", **owner_hdr},
                        method="POST",
                    )
                    save_m_res = json.loads(urllib.request.urlopen(req_save_m, timeout=5).read().decode())
                    self.assertEqual(len(save_m_res["member"]["photos"]), orig_photos_len)

                    photo_demo = next(p for p in save_m_res["member"]["photos"] if not p.get("imageUrl"))
                    req_svg = urllib.request.Request(
                        f"{base_url}/api/family/photo-download?memberId={target_m['id']}&photoId={photo_demo['id']}",
                        headers=owner_hdr,
                    )
                    svg_text = urllib.request.urlopen(req_svg, timeout=5).read().decode()
                    self.assertNotIn("<script>", svg_text)
                    self.assertIn("&lt;script&gt;", svg_text)

                    # 7. ZIP bomb en DOCX rechazado
                    fake_big_zip = io.BytesIO()
                    with zipfile.ZipFile(fake_big_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                        zf.writestr("word/document.xml", b"A" * (11 * 1024 * 1024))
                    bomb_du = "data:application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64," + base64.b64encode(
                        fake_big_zip.getvalue()
                    ).decode()
                    bomb_res = server.extract_document_text(bomb_du, "bomb.docx")
                    self.assertFalse(bomb_res["ok"])

                    # 8. Vencimiento PIN máx 30 días + rechazo tras vencer + rate limit (6º intento -> 429)
                    req_pin_90 = urllib.request.Request(
                        f"{base_url}/api/family/access-codes",
                        data=json.dumps({"action": "create", "code": "PIN-VENCE", "label": "Exp", "days": 90}).encode(),
                        headers={"Content-Type": "application/json", **owner_hdr},
                        method="POST",
                    )
                    p90_res = json.loads(urllib.request.urlopen(req_pin_90, timeout=5).read().decode())
                    p90_obj = next(c for c in p90_res["accessCodes"] if c["code"] == "PIN-VENCE")
                    self.assertEqual(p90_obj["durationDays"], 30)

                    # Forzar vencimiento en archivo de estado y comprobar rechazo tanto en login como con cookie vieja
                    st = json.loads(tmp_state.read_text(encoding="utf-8"))
                    for c in st["metadata"]["accessCodes"]:
                        if c["code"] == "PIN-VENCE":
                            c["expiresAt"] = "2020-01-01 00:00"
                    tmp_state.write_text(json.dumps(st), encoding="utf-8")

                    with self.assertRaises(urllib.error.HTTPError) as ctx_exp_login:
                        req_el = urllib.request.Request(
                            f"{base_url}/api/family/auth-code",
                            data=json.dumps({"code": "PIN-VENCE"}).encode(),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        urllib.request.urlopen(req_el, timeout=5)
                    self.assertEqual(ctx_exp_login.exception.code, 401)
                    ctx_exp_login.exception.close()

                    with self.assertRaises(urllib.error.HTTPError) as ctx_exp_ck:
                        req_ec = urllib.request.Request(
                            f"{base_url}/api/family",
                            headers={"Cookie": _auth_cookie("codigo:pin-vence")},
                        )
                        urllib.request.urlopen(req_ec, timeout=5)
                    self.assertEqual(ctx_exp_ck.exception.code, 403)
                    ctx_exp_ck.exception.close()

                    # Rate limit: ya hubo 1 fallo arriba ("PIN-VENCE"), tras 4 más el 6º devuelve 429
                    for idx in range(4):
                        with self.assertRaises(urllib.error.HTTPError) as ctx_rl:
                            req_rl = urllib.request.Request(
                                f"{base_url}/api/family/auth-code",
                                data=json.dumps({"code": f"MALO-{idx}"}).encode(),
                                headers={"Content-Type": "application/json"},
                                method="POST",
                            )
                            urllib.request.urlopen(req_rl, timeout=5)
                        self.assertEqual(ctx_rl.exception.code, 401)
                        ctx_rl.exception.close()

                    with self.assertRaises(urllib.error.HTTPError) as ctx_429:
                        req_rl6 = urllib.request.Request(
                            f"{base_url}/api/family/auth-code",
                            data=json.dumps({"code": "MALO-FINAL"}).encode(),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        urllib.request.urlopen(req_rl6, timeout=5)
                    self.assertEqual(ctx_429.exception.code, 429)
                    ctx_429.exception.close()

                    # 9. Ollama fail-fast cuando servidor remoto no responde
                    with mock.patch.object(server, "_is_ollama_reachable", return_value=False):
                        res_ff = server._ocr_via_ollama("AA==")
                        self.assertFalse(res_ff["ok"])
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_ponytail_audit_security_and_edge_cases(self):
        """Auditoría Ponytail: escalada PIN bloqueada, XSS permisos, get_user_role, /uploads por árbol + Range 206, link_tree privacidad y NaN."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            # get_user_role devuelve "No autorizado" para desconocidos
            self.assertEqual(server.get_user_role(self.base_data, "intruso@gmail.com"), "No autorizado")

            # Código antiguo sin expiresAt queda vencido/migrado una vez sin renovarse +30d en memoria
            old_data = copy.deepcopy(self.base_data)
            old_data["metadata"]["accessCodes"] = [
                {"code": "VIEJO-1", "label": "Viejo", "role": "Lector", "createdAt": "01/01/2020 10:00"}
            ]
            server.ensure_data_defaults(old_data)
            self.assertFalse(server.is_access_code_active(old_data["metadata"]["accessCodes"][0]))
            self.assertEqual(server.code_remaining_seconds({"code": "SIN-EXP"}), 0)

            img = Image.new("RGB", (80, 60), "#e8d8be")
            buf = io.BytesIO()
            img.save(buf, format="JPEG")
            img_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path), mock.patch.dict(
                server.os.environ, {"ADMIN_EMAILS": "carolina.mendoza@gmail.com"}
            ):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def post_json(path, payload, cookie_hdr=None):
                    hdrs = {"Content-Type": "application/json"}
                    if cookie_hdr:
                        hdrs["Cookie"] = cookie_hdr
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    # 1. Co-editor intentando crear código PIN con rol "Propietario" queda degradado a "Lector"
                    pin_esc = post_json(
                        "/api/family/access-codes",
                        {"action": "create", "code": "ESCALA-1", "label": "Intento", "role": "Propietario", "days": 5},
                        cookie_hdr=_auth_cookie("elena.conti@gmail.com"),
                    )
                    created_esc = next(c for c in pin_esc["accessCodes"] if c["code"] == "ESCALA-1")
                    self.assertEqual(created_esc["role"], "Lector")

                    # 2. XSS / correo inválido rechazado en /api/family/permissions
                    with self.assertRaises(urllib.error.HTTPError) as ctx_xss:
                        post_json(
                            "/api/family/permissions",
                            {"allowedEmails": ["<img src=x onerror=alert(1)>@gmail.com"]},
                            cookie_hdr=_auth_cookie("elena.conti@gmail.com"),
                        )
                    self.assertEqual(ctx_xss.exception.code, 400)
                    ctx_xss.exception.close()

                    # 3. Aislamiento de /uploads/ entre árboles y PIN revocado + Range 206
                    tree2 = post_json(
                        "/api/trees",
                        {"name": "Familia Secreta", "founderName": "Carolina Mendoza", "founderBirthYear": "1978"},
                        cookie_hdr=_auth_cookie("carolina.mendoza@gmail.com"),
                    )
                    t2_id = tree2["tree"]["id"]
                    t2_founder = tree2["data"]["members"][0]["id"]
                    up_t2 = post_json(
                        "/api/family/upload",
                        {
                            "treeId": t2_id,
                            "memberId": t2_founder,
                            "mediaType": "photo",
                            "title": "Foto Privada",
                            "date": "1999",
                            "dataUrl": img_b64,
                        },
                        cookie_hdr=_auth_cookie("carolina.mendoza@gmail.com"),
                    )
                    photo_url_path = up_t2["member"]["photos"][-1]["imageUrl"].lstrip("./")

                    # Usuario de default NO puede leer foto del árbol privado de Carolina (403)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_iso:
                        req_iso = urllib.request.Request(
                            f"{base_url}/{photo_url_path}",
                            headers={"Cookie": _auth_cookie("lucia.alvarez@gmail.com")},
                        )
                        urllib.request.urlopen(req_iso, timeout=5)
                    self.assertEqual(ctx_iso.exception.code, 403)
                    ctx_iso.exception.close()

                    # Dueña sí puede leerla con soporte Range 206 Partial Content
                    req_rng = urllib.request.Request(
                        f"{base_url}/{photo_url_path}",
                        headers={"Cookie": _auth_cookie("carolina.mendoza@gmail.com"), "Range": "bytes=0-5"},
                    )
                    with urllib.request.urlopen(req_rng, timeout=5) as r_rng:
                        self.assertEqual(r_rng.status, 206)
                        self.assertEqual(r_rng.headers.get("Accept-Ranges"), "bytes")
                        self.assertTrue((r_rng.headers.get("Content-Range") or "").startswith("bytes 0-5/"))
                        self.assertEqual(len(r_rng.read()), 6)

                    # PIN revocado (borrado) recibe 403 en /uploads/ y /api/tts incluso con cookie vigente
                    pin_cookie = _auth_cookie("codigo:escala-1", name="Invitado")
                    post_json(
                        "/api/family/access-codes",
                        {"action": "delete", "code": "ESCALA-1"},
                        cookie_hdr=_auth_cookie("martin.alvarez@gmail.com"),
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_rev_tts:
                        req_rev = urllib.request.Request(f"{base_url}/api/tts?text=hola", headers={"Cookie": pin_cookie})
                        urllib.request.urlopen(req_rev, timeout=5)
                    self.assertEqual(ctx_rev_tts.exception.code, 403)
                    ctx_rev_tts.exception.close()

                    # 4. Enlace unilateral hacia árbol privado no filtra su familyName
                    lnk_priv = post_json(
                        "/api/family/link-tree",
                        {"treeId": "default", "memberId": "tio-mat", "targetTreeId": t2_id},
                        cookie_hdr=_auth_cookie("martin.alvarez@gmail.com"),
                    )
                    self.assertEqual(lnk_priv["member"]["linkedTrees"][0]["treeName"], t2_id)

                    # 5. Solicitud delete_media pendiente NO impide solicitar delete_member para el mismo familiar
                    up_def = post_json(
                        "/api/family/upload",
                        {"memberId": "abuelo-pat", "mediaType": "photo", "title": "Borrar", "date": "1965", "dataUrl": img_b64},
                        cookie_hdr=_auth_cookie("elena.conti@gmail.com"),
                    )
                    ph_id = up_def["member"]["photos"][-1]["id"]
                    post_json(
                        "/api/family/delete-media",
                        {"memberId": "abuelo-pat", "mediaType": "photo", "mediaId": ph_id, "reason": "Duplicada"},
                        cookie_hdr=_auth_cookie("elena.conti@gmail.com"),
                    )
                    del_mem_res = post_json(
                        "/api/family/delete-member",
                        {"memberId": "abuelo-pat", "reason": "Baja de prueba"},
                        cookie_hdr=_auth_cookie("elena.conti@gmail.com"),
                    )
                    req_types = {r["type"] for r in del_mem_res["data"]["pendingApprovals"]}
                    self.assertIn("delete_media", req_types)
                    self.assertIn("delete_member", req_types)

                    # 6. _post_positions rechaza coordenadas no numéricas (400)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_nan:
                        post_json(
                            "/api/family/positions",
                            {"positions": {"abuelo-pat": {"x": "NaN", "y": 100}}},
                            cookie_hdr=_auth_cookie("martin.alvarez@gmail.com"),
                        )
                    self.assertEqual(ctx_nan.exception.code, 400)
                    ctx_nan.exception.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_pendientes_22_to_32_features(self):
        """Pendientes 22-32: siblingIds, layout Co-editor independiente, videos Drive->YT, roles derivados, tope 2 padres/anticiclos, niveles, refCode, sugerencias y temas privados."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"
            mp4_b64 = "data:video/mp4;base64," + base64.b64encode(b"\x00\x00\x00\x18ftypmp42").decode()

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def get_json(path, cookie_hdr=None):
                    hdrs = {"Cookie": cookie_hdr} if cookie_hdr else {}
                    req = urllib.request.Request(f"{base_url}{path}", headers=hdrs)
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                def post_json(path, payload, cookie_hdr=None):
                    hdrs = {"Content-Type": "application/json"}
                    if cookie_hdr:
                        hdrs["Cookie"] = cookie_hdr
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                owner_ck = _auth_cookie("martin.alvarez@gmail.com")
                co_ck = _auth_cookie("elena.conti@gmail.com")
                viewer_ck = _auth_cookie("lucia.alvarez@gmail.com")

                try:
                    # === P23: Hermanos directos sin padres (siblingIds recíproco y limpieza) ===
                    sib_res = post_json(
                        "/api/family/member",
                        {
                            "member": {
                                "id": "hermano-tata",
                                "name": "Ernesto Álvarez",
                                "role": "Tío abuelo",
                                "generation": 1,
                                "branch": "paterna",
                                "birthYear": "1936",
                                "deathYear": "Presente",
                                "parentIds": [],
                                "siblingIds": ["abuelo-pat"],
                            }
                        },
                        cookie_hdr=owner_ck,
                    )
                    by_id_s = {m["id"]: m for m in sib_res["members"]}
                    self.assertIn("hermano-tata", by_id_s["abuelo-pat"].get("siblingIds", []))
                    self.assertIn("abuelo-pat", by_id_s["hermano-tata"].get("siblingIds", []))

                    # === P24: Layout independiente por Co-editor y estructura global exclusiva del Propietario ===
                    post_json(
                        "/api/family/positions",
                        {"positions": {"abuelo-pat": {"x": 999, "y": 555}}},
                        cookie_hdr=co_ck,
                    )
                    co_view = get_json("/api/family", cookie_hdr=co_ck)
                    owner_view = get_json("/api/family", cookie_hdr=owner_ck)
                    self.assertNotIn("userLayouts", co_view)
                    self.assertNotIn("userLayouts", owner_view)
                    self.assertTrue(co_view["metadata"]["hasPersonalLayout"])
                    self.assertFalse(owner_view["metadata"]["hasPersonalLayout"])
                    co_abuelo = next(m for m in co_view["members"] if m["id"] == "abuelo-pat")
                    owner_abuelo = next(m for m in owner_view["members"] if m["id"] == "abuelo-pat")
                    self.assertEqual(co_abuelo["x"], 999)
                    self.assertNotEqual(owner_abuelo["x"], 999)

                    # Co-editor hace tidy personal y luego restablece al orden del Propietario
                    tidy_co = post_json("/api/family/tidy", {}, cookie_hdr=co_ck)
                    self.assertEqual(tidy_co["scope"], "personal")
                    reset_co = post_json("/api/family/positions", {"resetPersonalLayout": True}, cookie_hdr=co_ck)
                    self.assertFalse(reset_co["data"]["metadata"]["hasPersonalLayout"])
                    co_after_reset = next(m for m in reset_co["data"]["members"] if m["id"] == "abuelo-pat")
                    self.assertEqual(co_after_reset["x"], owner_abuelo["x"])

                    # === P26 & P30: Video Solo Drive de Co-editor -> aprobación/rechazo + migración Drive->YT + refCode ===
                    up_vid_rej = post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "video",
                            "title": "Video Rechazado",
                            "date": "1995",
                            "youtubeUpload": False,
                            "dataUrl": mp4_b64,
                        },
                        cookie_hdr=co_ck,
                    )
                    self.assertEqual(up_vid_rej["status"], "pending_approval")
                    vid_rej = up_vid_rej["member"]["videos"][-1]
                    self.assertEqual(vid_rej["approvalStatus"], "pending")
                    self.assertRegex(vid_rej["refCode"], r"^ha-nivel1-video-\d{4}$")
                    req_vid_1 = up_vid_rej["pendingApprovals"][0]["id"]
                    self.assertEqual(up_vid_rej["pendingApprovals"][0]["type"], "approve_drive_video")
                    self.assertTrue(up_vid_rej["pendingApprovals"][0]["previewUrl"])

                    # Lector NO ve videos pendientes de aprobación
                    reader_fam = get_json("/api/family", cookie_hdr=viewer_ck)
                    reader_abuelo = next(m for m in reader_fam["members"] if m["id"] == "abuelo-pat")
                    self.assertFalse(any(v["id"] == vid_rej["id"] for v in reader_abuelo["videos"]))

                    # Propietario rechaza -> archivo enviado a _papelera/
                    vid_rel = vid_rej["videoUrl"].lstrip("./")
                    self.assertTrue((tmp_path / vid_rel).is_file())
                    post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_vid_1, "decision": "reject"},
                        cookie_hdr=owner_ck,
                    )
                    self.assertFalse((tmp_path / vid_rel).exists())

                    # Subir segundo video Solo Drive, aprobarlo y luego migrarlo a YouTube Oculto
                    up_vid_ok = post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "video",
                            "title": "Video Migrar YT",
                            "date": "1996",
                            "youtubeUpload": False,
                            "dataUrl": mp4_b64,
                        },
                        cookie_hdr=co_ck,
                    )
                    vid_ok_id = up_vid_ok["member"]["videos"][-1]["id"]
                    vid_ok_rel = up_vid_ok["member"]["videos"][-1]["videoUrl"].lstrip("./")
                    req_vid_2 = up_vid_ok["pendingApprovals"][0]["id"]
                    app_vid = post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_vid_2, "decision": "approve"},
                        cookie_hdr=owner_ck,
                    )
                    abuelo_app = next(m for m in app_vid["data"]["members"] if m["id"] == "abuelo-pat")
                    self.assertEqual(
                        next(v for v in abuelo_app["videos"] if v["id"] == vid_ok_id)["approvalStatus"],
                        "approved",
                    )

                    mig_res = post_json(
                        "/api/family/migrate-video-youtube",
                        {"memberId": "abuelo-pat", "videoId": vid_ok_id, "youtubeUrlOrId": "https://youtu.be/dQw4w9WgXcQ"},
                        cookie_hdr=co_ck,
                    )
                    self.assertFalse((tmp_path / vid_ok_rel).exists())
                    abuelo_mig = next(m for m in mig_res["data"]["members"] if m["id"] == "abuelo-pat")
                    mig_vid = next(v for v in abuelo_mig["videos"] if v["id"] == vid_ok_id)
                    self.assertTrue(mig_vid["uploadedToYoutube"])
                    self.assertEqual(mig_vid["youtubeUnlistedId"], "dQw4w9WgXcQ")
                    self.assertIsNone(mig_vid["videoUrl"])

                    # === P27 & P28: Actualización automática de rol derivado + tope de 2 padres / anticiclos ===
                    # Tío Jorge tiene pareja actual Carolina (pareja-tio-mat-2, role "Pareja de Jorge (2ª ♥)")
                    # Al cambiarla a previous (Ex-pareja), su rol derivado se actualiza automáticamente y primo-2 conserva sus 2 padres
                    fam_now = get_json("/api/family", cookie_hdr=owner_ck)
                    jorge = next(m for m in fam_now["members"] if m["id"] == "tio-mat")
                    jorge["partnerships"][1]["status"] = "previous"
                    up_jorge = post_json("/api/family/member", {"member": jorge}, cookie_hdr=owner_ck)
                    carolina_after = next(m for m in up_jorge["members"] if m["id"] == "pareja-tio-mat-2")
                    primo2_after = next(m for m in up_jorge["members"] if m["id"] == "primo-2")
                    self.assertTrue(carolina_after["role"].startswith("Ex-pareja de Jorge"))
                    self.assertEqual(primo2_after["parentIds"], ["tio-mat", "ex-tio-mat"])

                    # Intentar agregar un 3º padre a primo-2 (ya tiene tio-mat y ex-tio-mat) -> 400
                    with self.assertRaises(urllib.error.HTTPError) as ctx_3p:
                        post_json(
                            "/api/family/member",
                            {
                                "member": {
                                    "id": "tercer-padre",
                                    "name": "Tercer Padre",
                                    "role": "Padre",
                                    "generation": 2,
                                    "branch": "materna",
                                    "birthYear": "1960",
                                },
                                "childrenIds": ["primo-2"],
                            },
                            cookie_hdr=owner_ck,
                        )
                    self.assertEqual(ctx_3p.exception.code, 400)
                    ctx_3p.exception.close()

                    # Intentar ciclo ancestral (hijo abuelo-pat como padre de su propio ancestro) -> 400
                    with self.assertRaises(urllib.error.HTTPError) as ctx_cyc:
                        post_json(
                            "/api/family/member",
                            {
                                "member": {
                                    "id": "abuelo-pat",
                                    "name": "Héctor Álvarez",
                                    "role": "Abuelo Paterno",
                                    "generation": 1,
                                    "branch": "paterna",
                                    "birthYear": "1934",
                                    "deathYear": "2018",
                                    "parentIds": ["hermano-1"],
                                }
                            },
                            cookie_hdr=owner_ck,
                        )
                    self.assertEqual(ctx_cyc.exception.code, 400)
                    ctx_cyc.exception.close()

                    # === P29: Niveles negativos válidos (-2) y generation no entera rechazada (400) ===
                    anc_res = post_json(
                        "/api/family/member",
                        {
                            "member": {
                                "id": "ancestro-neg",
                                "name": "Don Mateo",
                                "role": "Tatara-tatarabuelo",
                                "generation": -2,
                                "branch": "paterna",
                                "birthYear": "1840",
                                "deathYear": "1910",
                            }
                        },
                        cookie_hdr=owner_ck,
                    )
                    self.assertEqual(anc_res["member"]["generation"], -2)
                    self.assertIn("Tatara-tatarabuelos", anc_res["historyLog"][0]["summary"])

                    with self.assertRaises(urllib.error.HTTPError) as ctx_badgen:
                        post_json(
                            "/api/family/member",
                            {"member": {"id": "bad-gen", "name": "Bad", "role": "X", "generation": "abc", "birthYear": "1980"}},
                            cookie_hdr=owner_ck,
                        )
                    self.assertEqual(ctx_badgen.exception.code, 400)
                    ctx_badgen.exception.close()

                    # === P31: Sugerencia solo para cuentas Google (PIN bloqueado con 403) ===
                    post_json(
                        "/api/family/access-codes",
                        {"action": "create", "code": "TIA-MARTA", "label": "Tía Marta", "role": "Lector", "days": 7},
                        cookie_hdr=owner_ck,
                    )
                    pin_ck_p31 = _auth_cookie("codigo:tia-marta", name="Marta")
                    with self.assertRaises(urllib.error.HTTPError) as ctx_pin_cmt:
                        post_json(
                            "/api/family/comments",
                            {"authorName": "Marta", "memberId": "abuelo-pat", "category": "Sugerencia", "message": "Dato"},
                            cookie_hdr=pin_ck_p31,
                        )
                    self.assertEqual(ctx_pin_cmt.exception.code, 403)
                    ctx_pin_cmt.exception.close()
                    with self.assertRaises(urllib.error.HTTPError) as ctx_pin_get_cmt:
                        get_json("/api/family/comments", cookie_hdr=pin_ck_p31)
                    self.assertEqual(ctx_pin_get_cmt.exception.code, 403)
                    ctx_pin_get_cmt.exception.close()

                    google_cmt = post_json(
                        "/api/family/comments",
                        {"authorName": "Lucía", "memberId": "abuelo-pat", "category": "Sugerencia", "message": "Dato Google"},
                        cookie_hdr=_auth_cookie("lucia.alvarez@gmail.com", name="Lucía"),
                    )
                    self.assertEqual(google_cmt["comment"]["authMethod"], "google")
                    self.assertEqual(google_cmt["comment"]["sessionIdentity"], "lucia.alvarez@gmail.com")

                    # === P32: Temas del lienzo privados por usuario ===
                    post_json(
                        "/api/session/theme",
                        {"mode": "custom", "customColor": "#1a2b3c"},
                        cookie_hdr=co_ck,
                    )
                    me_co = get_json("/api/session/me", cookie_hdr=co_ck)
                    me_owner = get_json("/api/session/me", cookie_hdr=owner_ck)
                    self.assertEqual(me_co["theme"], {"mode": "custom", "customColor": "#1a2b3c"})
                    self.assertEqual(me_owner["theme"], {"mode": "system", "customColor": "#f4efe6"})

                    post_json("/api/session/theme", {"mode": "dark"}, cookie_hdr=owner_ck)
                    self.assertEqual(get_json("/api/session/me", cookie_hdr=owner_ck)["theme"]["mode"], "dark")
                    post_json("/api/session/theme", {"mode": "system"}, cookie_hdr=owner_ck)
                    self.assertEqual(get_json("/api/session/me", cookie_hdr=owner_ck)["theme"]["mode"], "system")

                    with self.assertRaises(urllib.error.HTTPError) as ctx_bad_color:
                        post_json(
                            "/api/session/theme",
                            {"mode": "custom", "customColor": "red;evil"},
                            cookie_hdr=co_ck,
                        )
                    self.assertEqual(ctx_bad_color.exception.code, 400)
                    ctx_bad_color.exception.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_ponytail_audit_fixes_and_unit_edges(self):
        """Auditoría Ponytail (#1-#13): unit edges (remove siblingIds/userLayouts, deceased role), Co-editor coords, relaciones con hijos, papelera en reemplazos, upload cache/aislamiento, theme revocado, mediaType inválido y theme en login."""
        # 1. Pruebas unitarias directas: remove_member_from_tree y sync_derived_member_roles (#10)
        sample_data = {
            "members": [
                {
                    "id": "herm-a",
                    "name": "Rosa Álvarez",
                    "role": "Tía",
                    "deathYear": "Presente",
                    "siblingIds": ["herm-b"],
                    "partnerships": [{"partnerId": "pareja-x", "order": 1, "status": "deceased"}],
                    "parentIds": [],
                },
                {
                    "id": "herm-b",
                    "name": "Luis Álvarez",
                    "role": "Padre",
                    "deathYear": "2010",
                    "siblingIds": ["herm-a"],
                    "partnerships": [{"partnerId": "pareja-x", "order": 1, "status": "deceased"}],
                    "parentIds": [],
                },
                {
                    "id": "pareja-x",
                    "name": "Carlos Ruiz",
                    "role": "Pareja",
                    "deathYear": "2015",
                    "siblingIds": [],
                    "partnerships": [],
                    "parentIds": [],
                },
            ],
            "userLayouts": {
                "elena.conti@gmail.com": {
                    "herm-a": {"x": 111, "y": 222},
                    "herm-b": {"x": 333, "y": 444},
                }
            },
        }
        sample_data["members"][0]["role"] = "Pareja de Carlos"
        sample_data["members"][1]["role"] = "Pareja de Carlos"
        server.sync_derived_member_roles(sample_data["members"])
        self.assertEqual(sample_data["members"][0]["role"], "Viudo/a de Carlos")
        self.assertEqual(sample_data["members"][1]["role"], "Cónyuge (†) de Carlos")

        removed = server.remove_member_from_tree(sample_data, "herm-b")
        self.assertIsNotNone(removed)
        self.assertNotIn("herm-b", sample_data["members"][0].get("siblingIds", []))
        self.assertNotIn("herm-b", sample_data["userLayouts"]["elena.conti@gmail.com"])
        self.assertIn("herm-a", sample_data["userLayouts"]["elena.conti@gmail.com"])

        # 2. Pruebas HTTP end-to-end para #1, #3, #4, #5, #6, #8, #11
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"
            (tmp_uploads / "drive_cartas").mkdir(parents=True, exist_ok=True)
            (tmp_uploads / "drive_cartas" / "huerfano.txt").write_text("archivo suelto", encoding="utf-8")

            png_b64 = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\npng1").decode()
            png_b64_2 = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\npng2").decode()
            wav_b64 = "data:audio/wav;base64," + base64.b64encode(b"RIFF\x00\x00\x00\x00WAVEfmt ").decode()
            wav_b64_2 = "data:audio/wav;base64," + base64.b64encode(b"RIFF\x00\x00\x00\x00WAVEdata").decode()
            mp4_b64 = "data:video/mp4;base64," + base64.b64encode(b"\x00\x00\x00\x18ftypmp42").decode()

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def get_json(path, cookie_hdr=None):
                    hdrs = {"Cookie": cookie_hdr} if cookie_hdr else {}
                    req = urllib.request.Request(f"{base_url}{path}", headers=hdrs)
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                def post_json(path, payload, cookie_hdr=None):
                    hdrs = {"Content-Type": "application/json"}
                    if cookie_hdr:
                        hdrs["Cookie"] = cookie_hdr
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                owner_ck = _auth_cookie("martin.alvarez@gmail.com")
                co_ck = _auth_cookie("elena.conti@gmail.com")
                viewer_ck = _auth_cookie("lucia.alvarez@gmail.com")

                try:
                    # #1 y #5: Co-editor guarda layout personal (x=888, y=444), luego edita bio/foto/OCR
                    owner_before = get_json("/api/family", cookie_hdr=owner_ck)
                    abuelo_owner = copy.deepcopy(next(m for m in owner_before["members"] if m["id"] == "abuelo-pat"))
                    orig_x, orig_y = abuelo_owner["x"], abuelo_owner["y"]

                    post_json(
                        "/api/family/positions",
                        {"positions": {"abuelo-pat": {"x": 888, "y": 444}}},
                        cookie_hdr=co_ck,
                    )

                    co_edit = copy.deepcopy(abuelo_owner)
                    co_edit["x"] = 888
                    co_edit["y"] = 444
                    co_edit["bio"] = "Biografía editada por Co-editor."
                    edit_res = post_json("/api/family/member", {"member": co_edit}, cookie_hdr=co_ck)
                    self.assertEqual(edit_res["member"]["x"], 888)
                    self.assertEqual(edit_res["member"]["y"], 444)

                    owner_after = get_json("/api/family", cookie_hdr=owner_ck)
                    abuelo_owner_after = next(m for m in owner_after["members"] if m["id"] == "abuelo-pat")
                    self.assertEqual(abuelo_owner_after["x"], orig_x)
                    self.assertEqual(abuelo_owner_after["y"], orig_y)
                    self.assertEqual(abuelo_owner_after["bio"], "Biografía editada por Co-editor.")

                    up_ph = post_json(
                        "/api/family/upload",
                        {"memberId": "abuelo-pat", "mediaType": "photo", "title": "Foto Co", "date": "1970", "dataUrl": png_b64},
                        cookie_hdr=co_ck,
                    )
                    self.assertEqual(up_ph["member"]["x"], 888)
                    ph_id = up_ph["member"]["photos"][-1]["id"]
                    upd_ph = post_json(
                        "/api/family/update-photo",
                        {"memberId": "abuelo-pat", "photoId": ph_id, "title": "Foto Co 2", "year": "1971"},
                        cookie_hdr=co_ck,
                    )
                    self.assertEqual(upd_ph["member"]["x"], 888)

                    # #3: No se puede vincular a un hijo existente como pareja o hermano
                    son_id = next(m["id"] for m in owner_before["members"] if "abuelo-pat" in (m.get("parentIds") or []))
                    bad_rel_partner = copy.deepcopy(abuelo_owner_after)
                    bad_rel_partner["partnerships"] = [{"partnerId": son_id, "order": 1, "status": "current"}]
                    with self.assertRaises(urllib.error.HTTPError) as ctx_p:
                        post_json("/api/family/member", {"member": bad_rel_partner}, cookie_hdr=owner_ck)
                    self.assertEqual(ctx_p.exception.code, 400)
                    ctx_p.exception.close()

                    bad_rel_sib = copy.deepcopy(abuelo_owner_after)
                    bad_rel_sib["siblingIds"] = [son_id]
                    with self.assertRaises(urllib.error.HTTPError) as ctx_s:
                        post_json("/api/family/member", {"member": bad_rel_sib}, cookie_hdr=owner_ck)
                    self.assertEqual(ctx_s.exception.code, 400)
                    ctx_s.exception.close()

                    # #4: Reemplazar avatar y bioAudio mueve archivo previo a _papelera/
                    av1_res = post_json(
                        "/api/family/member",
                        {"member": abuelo_owner_after, "avatarDataUrl": png_b64},
                        cookie_hdr=owner_ck,
                    )
                    av1_url = av1_res["member"]["avatarUrl"]
                    av2_res = post_json(
                        "/api/family/member",
                        {"member": av1_res["member"], "avatarDataUrl": png_b64_2},
                        cookie_hdr=owner_ck,
                    )
                    av2_url = av2_res["member"]["avatarUrl"]
                    self.assertNotEqual(av1_url, av2_url)
                    self.assertFalse((tmp_uploads / av1_url.split("/uploads/", 1)[1]).exists())
                    self.assertTrue((tmp_uploads / "_papelera").exists())
                    self.assertTrue(any((tmp_uploads / "_papelera").rglob("*.png")))

                    au1_res = post_json(
                        "/api/family/upload",
                        {"memberId": "abuelo-pat", "mediaType": "audio", "audioTarget": "bio", "title": "Voz 1", "dataUrl": wav_b64},
                        cookie_hdr=owner_ck,
                    )
                    au1_url = au1_res["member"]["bioAudioUrl"]
                    au2_res = post_json(
                        "/api/family/upload",
                        {"memberId": "abuelo-pat", "mediaType": "audio", "audioTarget": "bio", "title": "Voz 2", "dataUrl": wav_b64_2},
                        cookie_hdr=owner_ck,
                    )
                    self.assertNotEqual(au1_url, au2_res["member"]["bioAudioUrl"])
                    self.assertFalse((tmp_uploads / au1_url.split("/uploads/", 1)[1]).exists())
                    self.assertTrue(any((tmp_uploads / "_papelera").rglob("*.wav")))

                    # #4: Usuario exclusivo de otro árbol NO puede leer archivo huérfano en /uploads/, y Lector NO ve video pendiente
                    req_other_t = post_json(
                        "/api/trees",
                        {"name": "Otro Árbol", "founderName": "Carolina Mendoza", "founderBirthYear": "1975"},
                        cookie_hdr=co_ck,
                    )
                    app_other_t = post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_other_t["request"]["id"], "decision": "approve"},
                        cookie_hdr=owner_ck,
                    )
                    t_other_id = app_other_t["createdTree"]["id"]
                    post_json(
                        "/api/family/permissions",
                        {"treeId": t_other_id, "action": "add_viewer", "email": "otro.exclusivo@gmail.com"},
                        cookie_hdr=co_ck,
                    )
                    other_ck = _auth_cookie("otro.exclusivo@gmail.com")
                    with self.assertRaises(urllib.error.HTTPError) as ctx_iso:
                        urllib.request.urlopen(
                            urllib.request.Request(f"{base_url}/uploads/drive_cartas/huerfano.txt", headers={"Cookie": other_ck}),
                            timeout=5,
                        )
                    self.assertEqual(ctx_iso.exception.code, 403)
                    ctx_iso.exception.close()

                    pend_vid = post_json(
                        "/api/family/upload",
                        {"memberId": "abuelo-pat", "mediaType": "video", "title": "Priv", "youtubeUpload": False, "dataUrl": mp4_b64},
                        cookie_hdr=co_ck,
                    )
                    pend_vid_url = "/" + pend_vid["member"]["videos"][-1]["videoUrl"].lstrip("./")
                    with self.assertRaises(urllib.error.HTTPError) as ctx_vread:
                        urllib.request.urlopen(
                            urllib.request.Request(f"{base_url}{pend_vid_url}", headers={"Cookie": viewer_ck}),
                            timeout=5,
                        )
                    self.assertEqual(ctx_vread.exception.code, 403)
                    ctx_vread.exception.close()

                    # #6 y #11: theme devuelto en login y PIN revocado rechazado (403) en /api/session/theme
                    demo_res = post_json("/api/session/demo", {"email": "elena.conti@gmail.com"})
                    self.assertIn("theme", demo_res)
                    post_json(
                        "/api/family/access-codes",
                        {"action": "create", "code": "PIN-TEMP", "label": "Temp", "role": "Lector", "days": 1},
                        cookie_hdr=owner_ck,
                    )
                    pin_login = post_json("/api/family/auth-code", {"code": "PIN-TEMP", "name": "Inv"})
                    self.assertIn("theme", pin_login)
                    pin_ck = _auth_cookie("codigo:pin-temp", name="Inv")
                    post_json(
                        "/api/family/access-codes",
                        {"action": "delete", "code": "PIN-TEMP"},
                        cookie_hdr=owner_ck,
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_th:
                        post_json("/api/session/theme", {"mode": "dark"}, cookie_hdr=pin_ck)
                    self.assertEqual(ctx_th.exception.code, 403)
                    ctx_th.exception.close()

                    # #8: mediaType inválido -> 400 y enhancedDataUrl no deja archivo ocr-* huérfano si falla dataUrl de carta
                    with self.assertRaises(urllib.error.HTTPError) as ctx_mt:
                        post_json(
                            "/api/family/upload",
                            {"memberId": "abuelo-pat", "mediaType": "raro", "dataUrl": png_b64},
                            cookie_hdr=owner_ck,
                        )
                    self.assertEqual(ctx_mt.exception.code, 400)
                    ctx_mt.exception.close()

                    with self.assertRaises(urllib.error.HTTPError) as ctx_bad_ltr:
                        post_json(
                            "/api/family/upload",
                            {
                                "memberId": "abuelo-pat",
                                "mediaType": "letter",
                                "dataUrl": "data:text/html;base64,PGI+",
                                "enhancedDataUrl": png_b64,
                            },
                            cookie_hdr=owner_ck,
                        )
                    self.assertEqual(ctx_bad_ltr.exception.code, 400)
                    ctx_bad_ltr.exception.close()
                    self.assertEqual(list((tmp_uploads / "drive_cartas").glob("ocr-*")), [])
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_clean_start_and_google_signin_oauth(self):
        """Despliegue A3: arranque limpio sin datos demo (CLEAN_START=1) y Google Sign-In real (/api/session/google)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                # 1. CLEAN_START=1 sin INITIAL_OWNER_EMAIL válido falla explícitamente
                with mock.patch.dict(os.environ, {"CLEAN_START": "1", "INITIAL_OWNER_EMAIL": ""}, clear=False):
                    with self.assertRaises(ValueError):
                        server.load_family_data("default")

                clean_env = {
                    "CLEAN_START": "1",
                    "INITIAL_OWNER_EMAIL": "dueno.real@gmail.com",
                    "INITIAL_FAMILY_NAME": "Familia Real",
                    "INITIAL_FOUNDER_NAME": "Ana Real",
                    "ALLOW_DEMO_LOGIN": "0",
                    "GOOGLE_CLIENT_ID": "",
                }
                with mock.patch.dict(os.environ, clean_env, clear=False):
                    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                    port = httpd.server_address[1]
                    th = threading.Thread(target=httpd.serve_forever, daemon=True)
                    th.start()
                    base_url = f"http://127.0.0.1:{port}"

                    def get_json(path, cookie_hdr=None):
                        hdrs = {"Cookie": cookie_hdr} if cookie_hdr else {}
                        req = urllib.request.Request(f"{base_url}{path}", headers=hdrs)
                        with urllib.request.urlopen(req, timeout=5) as resp:
                            return json.loads(resp.read().decode("utf-8"))

                    def post_json_raw(path, payload, cookie_hdr=None):
                        hdrs = {"Content-Type": "application/json"}
                        if cookie_hdr:
                            hdrs["Cookie"] = cookie_hdr
                        req = urllib.request.Request(
                            f"{base_url}{path}",
                            data=json.dumps(payload).encode("utf-8"),
                            headers=hdrs,
                            method="POST",
                        )
                        with urllib.request.urlopen(req, timeout=5) as resp:
                            return resp.headers, json.loads(resp.read().decode("utf-8"))

                    try:
                        # Sin GOOGLE_CLIENT_ID -> 503
                        with self.assertRaises(urllib.error.HTTPError) as ctx_503:
                            post_json_raw("/api/session/google", {"credential": "tok"})
                        self.assertEqual(ctx_503.exception.code, 503)
                        ctx_503.exception.close()

                        # Selector demo deshabilitado -> 403
                        with self.assertRaises(urllib.error.HTTPError) as ctx_demo:
                            post_json_raw("/api/session/demo", {"email": "dueno.real@gmail.com"})
                        self.assertEqual(ctx_demo.exception.code, 403)
                        ctx_demo.exception.close()

                        # Ahora con GOOGLE_CLIENT_ID configurado
                        with mock.patch.dict(
                            os.environ,
                            {"GOOGLE_CLIENT_ID": "test-client-id.apps.googleusercontent.com"},
                            clear=False,
                        ):
                            me_anon = get_json("/api/session/me")
                            self.assertFalse(me_anon["demoLoginEnabled"])
                            self.assertEqual(me_anon["demoUsers"], [])
                            self.assertEqual(me_anon["googleClientId"], "test-client-id.apps.googleusercontent.com")
                            self.assertEqual(me_anon["familyName"], "Familia Real")

                            # Validación directa de verify_google_id_token: aud incorrecto o correo no verificado -> ValueError
                            class _FakeResp:
                                def __init__(self, obj):
                                    self._raw = json.dumps(obj).encode("utf-8")

                                def read(self):
                                    return self._raw

                                def __enter__(self):
                                    return self

                                def __exit__(self, *a):
                                    return False

                            with mock.patch.object(
                                urllib.request,
                                "urlopen",
                                return_value=_FakeResp(
                                    {
                                        "aud": "otro-client.apps.googleusercontent.com",
                                        "iss": "https://accounts.google.com",
                                        "email": "dueno.real@gmail.com",
                                        "email_verified": "true",
                                        "exp": str(int(time.time()) + 3600),
                                    }
                                ),
                            ):
                                with self.assertRaises(ValueError):
                                    server.verify_google_id_token("bad-aud")

                            with mock.patch.object(
                                urllib.request,
                                "urlopen",
                                return_value=_FakeResp(
                                    {
                                        "aud": "test-client-id.apps.googleusercontent.com",
                                        "iss": "https://accounts.google.com",
                                        "email": "dueno.real@gmail.com",
                                        "email_verified": "false",
                                        "exp": str(int(time.time()) + 3600),
                                    }
                                ),
                            ):
                                with self.assertRaises(ValueError):
                                    server.verify_google_id_token("unverified-email")

                            # Token válido pero correo fuera de la Lista Blanca -> 403
                            with mock.patch.object(
                                server,
                                "verify_google_id_token",
                                return_value={"email": "intruso@gmail.com", "name": "Intruso"},
                            ):
                                with self.assertRaises(urllib.error.HTTPError) as ctx_403:
                                    post_json_raw("/api/session/google", {"credential": "ok-tok"})
                                self.assertEqual(ctx_403.exception.code, 403)
                                ctx_403.exception.close()

                            # Token válido del primer propietario -> 200, cookie __session y árbol limpio
                            with mock.patch.object(
                                server,
                                "verify_google_id_token",
                                return_value={"email": "dueno.real@gmail.com", "name": "Ana Real"},
                            ):
                                hdrs, g_res = post_json_raw("/api/session/google", {"credential": "ok-owner"})
                            self.assertTrue(g_res["ok"])
                            self.assertEqual(g_res["userEmail"], "dueno.real@gmail.com")
                            self.assertEqual(g_res["role"], "Propietario")
                            cookie_val = hdrs.get("Set-Cookie", "").split(";", 1)[0]
                            self.assertTrue(cookie_val.startswith("__session="))

                            fam = get_json("/api/family", cookie_hdr=cookie_val)
                            self.assertEqual(fam["metadata"]["ownerEmail"], "dueno.real@gmail.com")
                            self.assertEqual(fam["metadata"]["familyName"], "Familia Real")
                            self.assertEqual(len(fam["members"]), 1)
                            self.assertEqual(fam["members"][0]["id"], "fundador-default")
                            self.assertEqual(fam["members"][0]["name"], "Ana Real")
                    finally:
                        httpd.shutdown()
                        httpd.server_close()

    def test_production_feedback_features(self):
        """Nuevos pendientes de prueba en producción: streaming 100MB, enlaces YT/Drive, branch opcional, /api/geocode, HEAD/Connection:close y aprobación de árboles con enlace GitHub."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def get_json(path, cookie_hdr=None):
                    hdrs = {"Cookie": cookie_hdr} if cookie_hdr else {}
                    req = urllib.request.Request(f"{base_url}{path}", headers=hdrs)
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                def post_json(path, payload, cookie_hdr=None):
                    hdrs = {"Content-Type": "application/json"}
                    if cookie_hdr:
                        hdrs["Cookie"] = cookie_hdr
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                owner_ck = _auth_cookie("martin.alvarez@gmail.com")
                co_ck = _auth_cookie("elena.conti@gmail.com")

                try:
                    # 1. HEAD / devuelve 200 y Connection: close (evita 502 por keep-alive detrás de Funnel)
                    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
                    req_head = urllib.request.Request(f"{base_url}/", method="HEAD")
                    with urllib.request.urlopen(req_head, timeout=5) as r_head:
                        self.assertEqual(r_head.status, 200)
                        self.assertEqual((r_head.headers.get("Connection") or "").lower(), "close")

                    # 2. Streaming binario POST /api/family/upload-file (100 MB video support)
                    mp4_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
                    req_up_bin = urllib.request.Request(
                        f"{base_url}/api/family/upload-file?treeId=default&memberId=abuelo-pat&mediaType=video&title=VideoStream&date=2026&fileName=clip.mp4&mimeType=video/mp4&youtubeUpload=0",
                        data=mp4_bytes,
                        headers={"Content-Type": "video/mp4", "Cookie": owner_ck},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_up_bin, timeout=5) as r_bin:
                        bin_res = json.loads(r_bin.read().decode("utf-8"))
                    self.assertTrue(bin_res["ok"])
                    vid_url = "/" + bin_res["member"]["videos"][-1]["videoUrl"].lstrip("./")
                    with urllib.request.urlopen(
                        urllib.request.Request(f"{base_url}{vid_url}", headers={"Cookie": owner_ck}),
                        timeout=5,
                    ) as r_dl:
                        self.assertEqual(r_dl.read(), mp4_bytes)

                    # 3. Enlaces directos de Google Drive y YouTube en video
                    gd_res = post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "video",
                            "title": "Video Drive",
                            "date": "1990",
                            "externalVideoUrl": "https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUv/view?usp=sharing",
                        },
                        cookie_hdr=owner_ck,
                    )
                    gd_v = gd_res["member"]["videos"][-1]
                    self.assertEqual(gd_v["videoProvider"], "gdrive")
                    self.assertEqual(gd_v["driveVideoId"], "1AbCdEfGhIjKlMnOpQrStUv")
                    self.assertIn("/preview", gd_v["drivePreviewUrl"])

                    yt_res = post_json(
                        "/api/family/upload",
                        {
                            "memberId": "abuelo-pat",
                            "mediaType": "video",
                            "title": "Video YT",
                            "date": "1992",
                            "externalVideoUrl": "https://youtu.be/dQw4w9WgXcQ",
                        },
                        cookie_hdr=owner_ck,
                    )
                    yt_v = yt_res["member"]["videos"][-1]
                    self.assertEqual(yt_v["videoProvider"], "youtube")
                    self.assertEqual(yt_v["youtubeUnlistedId"], "dQw4w9WgXcQ")

                    # 4. Rama familiar opcional ("ninguna")
                    sp_res = post_json(
                        "/api/family/member",
                        {
                            "member": {
                                "id": "pareja-sin-rama",
                                "name": "Laura Gómez",
                                "role": "Pareja de Roberto",
                                "generation": 2,
                                "branch": "ninguna",
                                "birthYear": "1968",
                                "deathYear": "Presente",
                            }
                        },
                        cookie_hdr=owner_ck,
                    )
                    self.assertEqual(sp_res["member"]["branch"], "ninguna")

                    # 5. Geocodificación /api/geocode (buscador y mapa inverso)
                    with mock.patch.object(
                        server,
                        "nominatim_geocode_query",
                        return_value={"results": [{"label": "San Antonio de Areco, Buenos Aires, Argentina", "lat": -34.25, "lon": -59.47}]},
                    ):
                        geo_q = get_json("/api/geocode?q=Areco", cookie_hdr=owner_ck)
                        self.assertEqual(geo_q["results"][0]["label"], "San Antonio de Areco, Buenos Aires, Argentina")

                    with mock.patch.object(
                        server,
                        "nominatim_geocode_query",
                        return_value={"result": {"label": "Lucca, Toscana, Italia", "lat": 43.84, "lon": 10.50}},
                    ):
                        geo_rev = get_json("/api/geocode?lat=43.84&lon=10.50", cookie_hdr=owner_ck)
                        self.assertEqual(geo_rev["result"]["label"], "Lucca, Toscana, Italia")

                    # 6. Flujo de creación de árbol: PIN rechazado (403 + githubRepoUrl), Co-editor solicita -> rechazo con link GitHub -> nueva solicitud aprobada
                    post_json(
                        "/api/family/access-codes",
                        {"action": "create", "code": "INV-PIN", "label": "Invitado", "role": "Co-editor", "days": 7},
                        cookie_hdr=owner_ck,
                    )
                    pin_ck = _auth_cookie("codigo:inv-pin", name="Inv")
                    with self.assertRaises(urllib.error.HTTPError) as ctx_pin_t:
                        post_json("/api/trees", {"name": "Árbol PIN"}, cookie_hdr=pin_ck)
                    self.assertEqual(ctx_pin_t.exception.code, 403)
                    pin_err = json.loads(ctx_pin_t.exception.read().decode("utf-8"))
                    self.assertIn("github.com/vaniawer/veta-arbol-familiar", pin_err.get("githubRepoUrl", ""))
                    ctx_pin_t.exception.close()

                    req_rej = post_json(
                        "/api/trees",
                        {"name": "Familia Rechazada", "founderName": "Elena Conti", "founderBirthYear": "1970"},
                        cookie_hdr=co_ck,
                    )
                    self.assertEqual(req_rej["status"], "pending_approval")
                    post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_rej["request"]["id"], "decision": "reject"},
                        cookie_hdr=owner_ck,
                    )
                    co_trees = get_json("/api/trees", cookie_hdr=co_ck)
                    self.assertFalse(co_trees["canCreateDirectly"])
                    self.assertTrue(co_trees["isGoogleAccount"])
                    self.assertEqual(co_trees["rejectedTreeRequests"][0]["treeName"], "Familia Rechazada")
                    self.assertIn("veta-arbol-familiar", co_trees["rejectedTreeRequests"][0]["githubRepoUrl"])

                    req_ok = post_json(
                        "/api/trees",
                        {"name": "Familia Aprobada", "founderName": "Elena Conti", "founderBirthYear": "1970"},
                        cookie_hdr=co_ck,
                    )
                    app_ok = post_json(
                        "/api/family/resolve-approval",
                        {"requestId": req_ok["request"]["id"], "decision": "approve"},
                        cookie_hdr=owner_ck,
                    )
                    self.assertEqual(app_ok["createdTree"]["name"], "Familia Aprobada")
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_arreglos_menores_osm_codec_pin_isolation_and_contact(self):
        """Arreglos menores: Referrer-Policy para OSM, aviso de códec, PIN solo Lector aislado a 1 árbol sin comentarios y contacto."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_uploads = tmp_path / "uploads"

            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_uploads
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def get_json(path, cookie_hdr=None):
                    hdrs = {"Cookie": cookie_hdr} if cookie_hdr else {}
                    req = urllib.request.Request(f"{base_url}{path}", headers=hdrs)
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                def post_json(path, payload, cookie_hdr=None):
                    hdrs = {"Content-Type": "application/json"}
                    if cookie_hdr:
                        hdrs["Cookie"] = cookie_hdr
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                owner_ck = _auth_cookie("martin.alvarez@gmail.com")
                try:
                    # 1. Referrer-Policy compatible con tiles de OpenStreetMap + projectContactUrl
                    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
                    req_idx = urllib.request.Request(f"{base_url}/", method="HEAD")
                    with urllib.request.urlopen(req_idx, timeout=5) as r_idx:
                        self.assertEqual((r_idx.headers.get("Referrer-Policy") or "").lower(), "strict-origin-when-cross-origin")

                    me_def = get_json("/api/session/me")
                    self.assertIn("github.com/vaniawer/veta-arbol-familiar/issues", me_def.get("projectContactUrl", ""))
                    with mock.patch.dict(os.environ, {"PROJECT_CONTACT_URL": "contacto@ejemplo.org"}):
                        me_mail = get_json("/api/session/me")
                        self.assertEqual(me_mail.get("projectContactUrl"), "mailto:contacto@ejemplo.org")

                    # 2. Detección de códec incompatible con ffprobe mockeado (sin transcodificación)
                    with mock.patch.object(server, "probe_video_codec", return_value=("mpeg4", True)):
                        mp4_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
                        req_vid = urllib.request.Request(
                            f"{base_url}/api/family/upload-file?treeId=default&memberId=abuelo-pat&mediaType=video&title=DivXClip&date=2026&fileName=divx.mp4&mimeType=video/mp4&youtubeUpload=0",
                            data=mp4_bytes,
                            headers={"Content-Type": "video/mp4", "Cookie": owner_ck},
                            method="POST",
                        )
                        with urllib.request.urlopen(req_vid, timeout=5) as r_vid:
                            vid_res = json.loads(r_vid.read().decode("utf-8"))
                        self.assertTrue(vid_res.get("codecIncompatible"))
                        self.assertEqual(vid_res.get("videoCodec"), "mpeg4")
                        self.assertIn("mpeg4", vid_res.get("codecWarning", ""))

                    # 3. PIN nunca puede ser Co-editor (ni al crearse ni heredado en JSON)
                    mk_code = post_json(
                        "/api/family/access-codes",
                        {"action": "create", "code": "SOLO-LECTOR", "label": "Invitado", "role": "Co-editor", "days": 7},
                        cookie_hdr=owner_ck,
                    )
                    created = [c for c in mk_code["accessCodes"] if c["code"] == "SOLO-LECTOR"][0]
                    self.assertEqual(created["role"], "Lector")

                    st = json.loads(tmp_state.read_text(encoding="utf-8"))
                    st["metadata"]["accessCodes"].append(
                        {
                            "code": "LEGADO-CO",
                            "label": "Legado",
                            "role": "Co-editor",
                            "expiresAt": server.compute_code_expiry_str(7),
                        }
                    )
                    tmp_state.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")

                    # 4. Aislamiento estricto de árbol para PIN y bloqueo de comentarios
                    sec = post_json(
                        "/api/trees",
                        {"name": "Familia Secundaria", "founderName": "Ana", "founderBirthYear": "1955"},
                        cookie_hdr=owner_ck,
                    )
                    sec_id = sec["tree"]["id"]
                    post_json(
                        "/api/family/link-tree",
                        {"memberId": "abuelo-pat", "targetTreeId": sec_id, "relationNote": "Vínculo"},
                        cookie_hdr=owner_ck,
                    )
                    post_json(
                        "/api/family/access-codes",
                        {"treeId": sec_id, "action": "create", "code": "SOLO-LECTOR", "label": "Mismo PIN", "days": 7},
                        cookie_hdr=owner_ck,
                    )

                    req_auth = urllib.request.Request(
                        f"{base_url}/api/family/auth-code",
                        data=json.dumps({"treeId": "default", "code": "LEGADO-CO", "name": "Inv"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_auth, timeout=5) as r_auth:
                        auth_res = json.loads(r_auth.read().decode("utf-8"))
                        pin_cookie = (r_auth.headers.get("Set-Cookie") or "").split(";", 1)[0]
                    self.assertEqual(auth_res["role"], "Lector")
                    self.assertEqual(auth_res["treeId"], "default")

                    trees_pin = get_json("/api/trees", cookie_hdr=pin_cookie)
                    self.assertEqual([t["id"] for t in trees_pin["trees"]], ["default"])

                    with self.assertRaises(urllib.error.HTTPError) as ctx_sec:
                        get_json(f"/api/family?treeId={sec_id}", cookie_hdr=pin_cookie)
                    self.assertEqual(ctx_sec.exception.code, 403)
                    ctx_sec.exception.close()

                    with self.assertRaises(urllib.error.HTTPError) as ctx_edit:
                        post_json(
                            "/api/family/member",
                            {"member": {"id": "no-pin", "name": "No", "role": "X", "generation": 1, "birthYear": "1980"}},
                            cookie_hdr=pin_cookie,
                        )
                    self.assertEqual(ctx_edit.exception.code, 403)
                    ctx_edit.exception.close()

                    with self.assertRaises(urllib.error.HTTPError) as ctx_cmt:
                        post_json(
                            "/api/family/comments",
                            {"authorName": "Inv", "memberId": "abuelo-pat", "category": "Sugerencia", "message": "Hola"},
                            cookie_hdr=pin_cookie,
                        )
                    self.assertEqual(ctx_cmt.exception.code, 403)
                    ctx_cmt.exception.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_tts_edge_neural_cache_and_espeak_fallback(self):
        """TTS: edge-tts neural (Masculina/Femenina) con caché RAM y fallback afinado a espeak-ng."""
        server._TTS_CACHE.clear()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_path / "uploads"
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"
                owner_ck = _auth_cookie("martin.alvarez@gmail.com")
                try:
                    # 1. edge-tts activo: Femenina -> es-AR-ElenaNeural + caché RAM en 2ª llamada
                    edge_calls = []

                    def fake_edge_run(cmd, **kwargs):
                        edge_calls.append(cmd)
                        out_idx = cmd.index("--write-media") + 1
                        Path(cmd[out_idx]).write_bytes(b"ID3FAKE_MP3")
                        return mock.Mock(returncode=0, stdout=b"", stderr=b"")

                    with mock.patch.object(server, "_find_edge_tts_bin", return_value="/usr/local/bin/edge-tts"), mock.patch.object(
                        server.subprocess, "run", side_effect=fake_edge_run
                    ):
                        req_f1 = urllib.request.Request(
                            f"{base_url}/api/tts?text=Hola&voice=es-419%2Bf2",
                            headers={"Cookie": owner_ck},
                        )
                        with urllib.request.urlopen(req_f1, timeout=5) as r1:
                            self.assertEqual(r1.status, 200)
                            self.assertEqual(r1.headers.get("Content-Type"), "audio/mpeg")
                            self.assertEqual(r1.read(), b"ID3FAKE_MP3")
                        self.assertEqual(len(edge_calls), 1)
                        self.assertIn("es-AR-ElenaNeural", edge_calls[0])

                        # Segunda llamada idéntica responde desde _TTS_CACHE sin volver a ejecutar subproceso
                        with urllib.request.urlopen(req_f1, timeout=5) as r2:
                            self.assertEqual(r2.read(), b"ID3FAKE_MP3")
                        self.assertEqual(len(edge_calls), 1)

                        req_m1 = urllib.request.Request(
                            f"{base_url}/api/tts?text=Hola&voice=es-419%2Bm1",
                            headers={"Cookie": owner_ck},
                        )
                        with urllib.request.urlopen(req_m1, timeout=5) as rm:
                            self.assertEqual(rm.headers.get("Content-Type"), "audio/mpeg")
                        self.assertIn("es-AR-TomasNeural", edge_calls[1])

                    # 2. Fallback a espeak-ng afinado (Femenina f4 pitch 64 / Masculina m3 pitch 40)
                    server._TTS_CACHE.clear()
                    espeak_calls = []

                    def fake_espeak_run(cmd, **kwargs):
                        espeak_calls.append(cmd)
                        return mock.Mock(returncode=0, stdout=b"RIFFFAKE_WAV", stderr=b"")

                    with mock.patch.object(server, "_find_edge_tts_bin", return_value=None), mock.patch.object(
                        server.subprocess, "run", side_effect=fake_espeak_run
                    ):
                        req_ef = urllib.request.Request(
                            f"{base_url}/api/tts?text=Carta&voice=es-419%2Bf1",
                            headers={"Cookie": owner_ck},
                        )
                        with urllib.request.urlopen(req_ef, timeout=5) as ref:
                            self.assertEqual(ref.headers.get("Content-Type"), "audio/wav")
                            self.assertEqual(ref.read(), b"RIFFFAKE_WAV")
                        self.assertEqual(espeak_calls[0][:7], ["espeak-ng", "-v", "es-419+f4", "-s", "142", "-p", "64"])

                        req_em = urllib.request.Request(
                            f"{base_url}/api/tts?text=Carta&voice=es-419%2Bm1",
                            headers={"Cookie": owner_ck},
                        )
                        with urllib.request.urlopen(req_em, timeout=5) as rem:
                            self.assertEqual(rem.headers.get("Content-Type"), "audio/wav")
                        self.assertEqual(espeak_calls[1][:7], ["espeak-ng", "-v", "es-419+m3", "-s", "138", "-p", "40"])
                finally:
                    server._TTS_CACHE.clear()
                    httpd.shutdown()
                    httpd.server_close()

    def test_startup_cleanup_and_systemd_notify(self):
        """Limpieza de temporales al arranque (.tmp y .uploading-*) y notificación UNIX a systemd."""
        import socket as _sock

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            tmp_state.write_text("{}", encoding="utf-8")
            stale_tmp = tmp_path / "familia_estado.json.tmp"
            stale_tmp.write_text("parcial", encoding="utf-8")

            up_dir = tmp_path / "uploads" / "drive_videos"
            up_dir.mkdir(parents=True)
            stale_up = up_dir / ".uploading-video-123.mp4"
            stale_up.write_bytes(b"parcial")
            good_up = up_dir / "ok.mp4"
            good_up.write_bytes(b"completo")

            server._TTS_CACHE[("hola", "m")] = ("audio/mpeg", b"123")
            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_path / "uploads"
            ):
                server.cleanup_stale_temp_files()

            self.assertFalse(stale_tmp.exists())
            self.assertFalse(stale_up.exists())
            self.assertTrue(tmp_state.exists())
            self.assertTrue(good_up.exists())
            self.assertEqual(len(server._TTS_CACHE), 0)

            sock_path = str(tmp_path / "notify.sock")
            with _sock.socket(_sock.AF_UNIX, _sock.SOCK_DGRAM) as srv_sock:
                srv_sock.bind(sock_path)
                srv_sock.settimeout(2.0)
                with mock.patch.dict(os.environ, {"NOTIFY_SOCKET": sock_path}):
                    self.assertTrue(server.sd_notify("READY=1"))
                    self.assertTrue(server.sd_notify("WATCHDOG=1"))
                self.assertEqual(srv_sock.recv(64), b"READY=1")
                self.assertEqual(srv_sock.recv(64), b"WATCHDOG=1")

    def test_branch_directional_layout_and_owner_contacts(self):
        """Directiva por rama (paterna izq, ambas centro, materna der) + margen izquierdo + contactos .env."""
        members = [
            {"id": "tia-mat", "name": "Tía Mat", "generation": 1, "branch": "materna", "x": 100, "y": 110, "siblingIds": ["madre"], "parentIds": []},
            {"id": "madre", "name": "Madre", "generation": 1, "branch": "materna", "x": 300, "y": 110, "spouseId": "padre", "siblingIds": ["tia-mat"], "parentIds": []},
            {"id": "padre", "name": "Padre", "generation": 1, "branch": "paterna", "x": 400, "y": 110, "spouseId": "madre", "siblingIds": ["tio-pat"], "parentIds": []},
            {"id": "tio-pat", "name": "Tío Pat", "generation": 1, "branch": "paterna", "x": 900, "y": 110, "siblingIds": ["padre"], "parentIds": []},
            {"id": "hijo-1", "name": "Hijo 1", "generation": 2, "branch": "ambas", "x": 200, "y": 380, "parentIds": ["padre", "madre"], "siblingIds": ["hijo-2"]},
            {"id": "hijo-2", "name": "Hijo 2", "generation": 2, "branch": "ambas", "x": 500, "y": 380, "parentIds": ["padre", "madre"], "siblingIds": ["hijo-1"]},
        ]
        server.tidy_family_layout(members)
        by_id = {m["id"]: m for m in members}
        self.assertLess(by_id["tio-pat"]["x"], by_id["padre"]["x"])
        self.assertLess(by_id["padre"]["x"], by_id["madre"]["x"])
        self.assertLess(by_id["madre"]["x"], by_id["tia-mat"]["x"])
        expected_mid = (by_id["padre"]["x"] + by_id["madre"]["x"]) / 2
        children_mid = (by_id["hijo-1"]["x"] + by_id["hijo-2"]["x"]) / 2
        self.assertAlmostEqual(children_mid, expected_mid, delta=5)

        server.normalize_canvas_left_margin([{"id": "a", "x": -120}, {"id": "b", "x": 180}], min_x=100)
        shifted = [{"id": "a", "x": -120}, {"id": "b", "x": 180}]
        server.normalize_canvas_left_margin(shifted, min_x=100)
        self.assertEqual(shifted[0]["x"], 100)
        self.assertEqual(shifted[1]["x"], 400)

        with mock.patch.dict(
            os.environ,
            {"OWNER_CONTACT_EMAIL": "test@example.org", "OWNER_TELEGRAM_HANDLE": "@demo_user"},
            clear=False,
        ):
            contacts = server.get_owner_contacts()
            self.assertEqual(contacts[0]["href"], "mailto:test@example.org")
            self.assertEqual(contacts[1]["href"], "https://t.me/demo_user")

    def test_recuerdos_audio_transcription_limit_and_approval(self):
        """Recuerdos en audio: transcripción Gemini editable, límite 10 min, solicitud de Co-editor y fallback oculto."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_path / "uploads"
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path), mock.patch.dict(
                os.environ, {"GEMINI_API_KEY": "SERVER-KEY-TEST"}, clear=False
            ):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"
                owner_ck = _auth_cookie("martin.alvarez@gmail.com")
                co_ck = _auth_cookie("elena.conti@gmail.com")

                def post_json(path, payload, cookie_hdr=None):
                    hdrs = {"Content-Type": "application/json"}
                    if cookie_hdr:
                        hdrs["Cookie"] = cookie_hdr
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=hdrs,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                class _FakeResp:
                    def __init__(self, payload):
                        self._b = json.dumps(payload).encode("utf-8")
                    def __enter__(self):
                        return self
                    def __exit__(self, *args):
                        return False
                    def read(self):
                        return self._b

                captured_gemini = []
                real_urlopen = urllib.request.urlopen

                def fake_urlopen(req, timeout=60):
                    url_str = req.full_url if hasattr(req, "full_url") else str(req)
                    if url_str.startswith(base_url):
                        return real_urlopen(req, timeout=timeout)
                    captured_gemini.append(json.loads(req.data.decode("utf-8")))
                    return _FakeResp({"candidates": [{"content": {"parts": [{"text": "Relato del abuelo.\n\nSegundo párrafo."}]}}]})

                audio_b64 = "data:audio/ogg;base64," + base64.b64encode(b"OggS\x00\x02dummy").decode("ascii")
                try:
                    # 1. Propietario transcribe nota de voz OGG vía /api/ocr (<= 10 min)
                    with mock.patch.object(server, "probe_audio_duration", return_value=45.0), mock.patch.object(
                        server.urllib.request, "urlopen", side_effect=fake_urlopen
                    ):
                        ocr_res = post_json(
                            "/api/ocr",
                            {"dataUrl": audio_b64, "filename": "nota.ogg", "useCloud": True},
                            cookie_hdr=owner_ck,
                        )
                    self.assertTrue(ocr_res["ok"])
                    self.assertTrue(ocr_res["isAudio"])
                    self.assertIn("Relato del abuelo.", ocr_res["serverText"])
                    inline = captured_gemini[0]["contents"][0]["parts"][1]["inline_data"]
                    self.assertEqual(inline["mime_type"], "audio/ogg")

                    # 2. Límite estricto de 10 minutos (650s rechazado en /api/ocr y en /api/family/upload)
                    with mock.patch.object(server, "probe_audio_duration", return_value=650.0):
                        with self.assertRaises(urllib.error.HTTPError) as ctx_dur_ocr:
                            post_json(
                                "/api/ocr",
                                {"dataUrl": audio_b64, "filename": "largo.ogg", "useCloud": True},
                                cookie_hdr=owner_ck,
                            )
                        self.assertEqual(ctx_dur_ocr.exception.code, 400)
                        ctx_dur_ocr.exception.close()

                        with self.assertRaises(urllib.error.HTTPError) as ctx_dur_up:
                            post_json(
                                "/api/family/upload",
                                {
                                    "memberId": "abuelo-pat",
                                    "mediaType": "letter",
                                    "title": "Audio Largo",
                                    "date": "2026",
                                    "fileName": "largo.ogg",
                                    "dataUrl": audio_b64,
                                },
                                cookie_hdr=owner_ck,
                            )
                        self.assertEqual(ctx_dur_up.exception.code, 400)
                        ctx_dur_up.exception.close()

                    # 3. Co-editor sin clave sube Recuerdo en audio y solicita transcripción al Propietario
                    with mock.patch.object(server, "probe_audio_duration", return_value=30.0):
                        up_co = post_json(
                            "/api/family/upload",
                            {
                                "memberId": "abuelo-pat",
                                "mediaType": "letter",
                                "title": "Voz del Abuelo",
                                "date": "1998",
                                "description": "",
                                "fileName": "voz.ogg",
                                "dataUrl": audio_b64,
                                "requestCloudTranscription": True,
                            },
                            cookie_hdr=co_ck,
                        )
                    self.assertEqual(up_co["status"], "pending_approval")
                    new_ltr = up_co["member"]["letters"][-1]
                    self.assertTrue(bool(new_ltr.get("customAudioUrl")))
                    self.assertIsNone(new_ltr.get("scanImageUrl"))
                    req_audio = next(r for r in up_co["pendingApprovals"] if r.get("targetLetterId") == new_ltr["id"])
                    self.assertEqual(req_audio.get("mediaKind"), "audio")

                    with mock.patch.object(server, "probe_audio_duration", return_value=30.0), mock.patch.object(
                        server.urllib.request, "urlopen", side_effect=fake_urlopen
                    ):
                        app_res = post_json(
                            "/api/family/resolve-approval",
                            {"requestId": req_audio["id"], "decision": "approve"},
                            cookie_hdr=owner_ck,
                        )
                    self.assertTrue(app_res["ok"])
                    m_after = next(m for m in app_res["data"]["members"] if m["id"] == "abuelo-pat")
                    l_after = next(l for l in m_after["letters"] if l["id"] == new_ltr["id"])
                    self.assertEqual(l_after["ocrStatus"], "pending_review")
                    self.assertEqual(l_after["paragraphs"], ["Relato del abuelo.", "Segundo párrafo."])

                    # 4. Fallback local oculto: inactivo por defecto, activo solo con LOCAL_STT_FALLBACK=1
                    with mock.patch.object(server, "probe_audio_duration", return_value=20.0):
                        res_no_fb = server.transcribe_audio_via_gemini(b"OggS", "audio/ogg", None, ext=".ogg")
                        self.assertFalse(res_no_fb["ok"])
                        with mock.patch.dict(os.environ, {"LOCAL_STT_FALLBACK": "1"}), mock.patch.object(
                            server, "_transcribe_audio_local_fallback", return_value={"ok": True, "text": "Texto local", "engine": "local:stt"}
                        ):
                            res_fb = server.transcribe_audio_via_gemini(b"OggS", "audio/ogg", None, ext=".ogg")
                            self.assertTrue(res_fb["ok"])
                            self.assertEqual(res_fb["text"], "Texto local")
                finally:
                    httpd.shutdown()

    def test_modern_web_security_headers_and_logout_clear_site_data(self):
        """Verifica cabeceras de seguridad Modern Web Guidance en GET / y Clear-Site-Data en logout."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            state_file = tmp_path / "familia_estado.json"
            uploads_dir = tmp_path / "uploads"
            uploads_dir.mkdir(parents=True, exist_ok=True)
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump(self.base_data, f, ensure_ascii=False)

            with mock.patch.object(server, "STATE_FILE", state_file), mock.patch.object(
                server, "UPLOADS_DIR", uploads_dir
            ):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                        hdrs = {k.lower(): v for k, v in resp.headers.items()}
                    self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
                    self.assertEqual(hdrs.get("x-frame-options"), "DENY")
                    self.assertEqual(hdrs.get("cross-origin-opener-policy"), "same-origin-allow-popups")
                    self.assertIn("microphone=(self)", hdrs.get("permissions-policy", ""))
                    self.assertIn("frame-ancestors 'none'", hdrs.get("content-security-policy", ""))
                    self.assertIn("object-src 'none'", hdrs.get("content-security-policy", ""))
                    self.assertIn("script-src 'self'", hdrs.get("content-security-policy-report-only", ""))

                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/session/logout",
                        data=b"{}",
                        method="POST",
                        headers={"Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=5) as logout_resp:
                        lhdrs = {k.lower(): v for k, v in logout_resp.headers.items()}
                    self.assertEqual(lhdrs.get("clear-site-data"), '"cookies", "storage"')
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_tidy_layout_wide_paternal_maternal_siblings_and_left_margin(self):
        """Ordenamiento amplio: 5 hermanos paternos < padre < madre < 4 hermanos maternos, sin solapes y margen izq >= 1200."""
        members = [
            {"id": "abuelo-pat", "name": "Abuelo Pat", "generation": 1, "branch": "paterna", "x": 100, "y": 110, "spouseId": "abuela-pat", "parentIds": []},
            {"id": "abuela-pat", "name": "Abuela Pat", "generation": 1, "branch": "paterna", "x": 395, "y": 110, "spouseId": "abuelo-pat", "parentIds": []},
            {"id": "abuelo-mat", "name": "Abuelo Mat", "generation": 1, "branch": "materna", "x": 800, "y": 110, "spouseId": "abuela-mat", "parentIds": []},
            {"id": "abuela-mat", "name": "Abuela Mat", "generation": 1, "branch": "materna", "x": 1095, "y": 110, "spouseId": "abuelo-mat", "parentIds": []},
            {"id": "padre", "name": "Padre", "generation": 2, "branch": "paterna", "birthYear": "1960", "x": 300, "y": 380, "spouseId": "madre", "parentIds": ["abuelo-pat", "abuela-pat"]},
            {"id": "madre", "name": "Madre", "generation": 2, "branch": "materna", "birthYear": "1962", "x": 595, "y": 380, "spouseId": "padre", "parentIds": ["abuelo-mat", "abuela-mat"]},
        ]
        # 5 hermanos paternos desordenados a la DERECHA inicialmente
        pat_sibs = []
        for i in range(5):
            sid = f"tio-pat-{i}"
            pat_sibs.append(sid)
            members.append({
                "id": sid, "name": f"Tio Pat {i}", "generation": 2, "branch": "paterna",
                "birthYear": str(1955 + i), "x": 1400 + i * 100, "y": 380,
                "parentIds": ["abuelo-pat", "abuela-pat"],
            })
        # 4 hermanos maternos desordenados a la IZQUIERDA inicialmente
        mat_sibs = []
        for i in range(4):
            sid = f"tio-mat-{i}"
            mat_sibs.append(sid)
            members.append({
                "id": sid, "name": f"Tio Mat {i}", "generation": 2, "branch": "materna",
                "birthYear": str(1963 + i), "x": 50 + i * 30, "y": 380,
                "parentIds": ["abuelo-mat", "abuela-mat"],
            })
        # Hijos de padre y madre
        members.append({"id": "hijo-a", "name": "Hijo A", "generation": 3, "branch": "ambas", "birthYear": "1990", "x": 100, "y": 650, "parentIds": ["padre", "madre"]})
        members.append({"id": "hijo-b", "name": "Hijo B", "generation": 3, "branch": "ambas", "birthYear": "1993", "x": 900, "y": 650, "parentIds": ["padre", "madre"]})

        server.tidy_family_layout(members)
        by_id = {m["id"]: m for m in members}

        # Todos los hermanos paternos estrictamente a la izquierda del padre
        for sid in pat_sibs:
            self.assertLess(by_id[sid]["x"], by_id["padre"]["x"])
        # Padre a la izquierda de madre a distancia dinámica de pareja (2 hijos -> 295 + 28 = 323)
        self.assertEqual(by_id["madre"]["x"] - by_id["padre"]["x"], 323)
        # Todos los hermanos maternos estrictamente a la derecha de la madre
        for sid in mat_sibs:
            self.assertGreater(by_id[sid]["x"], by_id["madre"]["x"])
        # Hijos centrados bajo la pareja puente
        expected_mid = (by_id["padre"]["x"] + by_id["madre"]["x"]) / 2
        self.assertAlmostEqual((by_id["hijo-a"]["x"] + by_id["hijo-b"]["x"]) / 2, expected_mid, delta=5)
        # Sin solapes en cada generación
        for g in (1, 2, 3):
            xs = sorted(m["x"] for m in members if m["generation"] == g)
            for idx in range(len(xs) - 1):
                self.assertGreaterEqual(xs[idx + 1] - xs[idx], 295)
        # Margen izquierdo amplio
        self.assertGreaterEqual(min(m["x"] for m in members), 1200)

        # Caso sin padres: hermano paterno con x < padre.x conserva tio-pat < padre < madre
        unparented = [
            {"id": "tio-pat", "name": "Tio Pat", "generation": 1, "branch": "paterna", "x": 10, "y": 110, "siblingIds": ["padre"], "parentIds": []},
            {"id": "padre", "name": "Padre", "generation": 1, "branch": "paterna", "x": 400, "y": 110, "spouseId": "madre", "siblingIds": ["tio-pat"], "parentIds": []},
            {"id": "madre", "name": "Madre", "generation": 1, "branch": "materna", "x": 695, "y": 110, "spouseId": "padre", "parentIds": []},
        ]
        server.tidy_family_layout(unparented)
        uby = {m["id"]: m for m in unparented}
        self.assertLess(uby["tio-pat"]["x"], uby["padre"]["x"])
        self.assertLess(uby["padre"]["x"], uby["madre"]["x"])

    def test_tidy_layout_aligns_first_child_with_inner_parent_and_stacks_outward(self):
        """Referencia antes/después: 1er hijo alineado bajo padre/madre más cercano al centro y demás hacia afuera."""
        members = [
            {"id": "rogelio", "name": "Rogelio", "generation": 1, "branch": "paterna", "x": 100, "y": 110, "siblingIds": ["delma", "walter"], "parentIds": []},
            {"id": "delma", "name": "Delma", "generation": 1, "branch": "paterna", "x": 395, "y": 110, "siblingIds": ["rogelio", "walter"], "parentIds": []},
            {"id": "walter", "name": "Walter", "generation": 1, "branch": "paterna", "x": 690, "y": 110, "spouseId": "silvia", "siblingIds": ["rogelio", "delma"], "parentIds": []},
            {"id": "silvia", "name": "Silvia", "generation": 1, "branch": "materna", "x": 985, "y": 110, "spouseId": "walter", "siblingIds": ["jose"], "parentIds": []},
            {"id": "jose", "name": "José", "generation": 1, "branch": "materna", "x": 1280, "y": 110, "siblingIds": ["silvia"], "parentIds": []},
            {"id": "natalia", "name": "Natalia", "generation": 2, "branch": "ninguna", "birthYear": "19/12/1985", "x": 300, "y": 380, "spouseId": "ivan", "parentIds": []},
            {"id": "ivan", "name": "Iván", "generation": 2, "branch": "ambas", "birthYear": "13/03/1986", "x": 595, "y": 380, "spouseId": "natalia", "parentIds": ["walter", "silvia"]},
            {"id": "erica", "name": "Erica", "generation": 2, "branch": "ambas", "birthYear": "04/06/1988", "x": 950, "y": 380, "parentIds": ["walter", "silvia"]},
        ]
        # 3 hijos de Natalia ♥ Iván (familia izquierda)
        for i, yr in enumerate(("2015", "2017", "2019"), start=1):
            members.append({
                "id": f"n{i}", "name": f"Hijo Iván {i}", "generation": 3, "branch": "ambas",
                "birthYear": yr, "x": 100 * i, "y": 650, "parentIds": ["natalia", "ivan"],
            })
        # 6 hijos de Erica (familia derecha, incluyendo dos en 2021 con distinta fecha mes/día)
        erica_dates = ("2014", "2016", "2018", "15/02/2021", "2021-11-20", "2024")
        for i, yr in enumerate(erica_dates, start=1):
            members.append({
                "id": f"e{i}", "name": f"Hijo Erica {i}", "generation": 3, "branch": "ambas",
                "birthYear": yr, "x": 200 * (7 - i), "y": 650, "parentIds": ["erica"],
            })

        server.tidy_family_layout(members)
        by_id = {m["id"]: m for m in members}

        # Incluso si Natalia nació antes que Iván, Iván (mayor) queda a la izquierda de Erica (menor)
        self.assertLess(by_id["natalia"]["x"], by_id["ivan"]["x"])
        self.assertLess(by_id["ivan"]["x"], by_id["erica"]["x"])

        # Los progenitores reales (Walter ♥ Silvia) quedan centrados sobre sus hijos (Iván y Erica)
        self.assertAlmostEqual(
            (by_id["walter"]["x"] + by_id["silvia"]["x"]) / 2,
            (by_id["ivan"]["x"] + by_id["erica"]["x"]) / 2,
            delta=1,
        )

        # Erica a la derecha: orden mayor->menor (izq->der), e1 alineado bajo Erica y e2..e6 hacia la derecha
        self.assertEqual(by_id["e1"]["x"], by_id["erica"]["x"])
        for i in range(1, 6):
            self.assertLess(by_id[f"e{i}"]["x"], by_id[f"e{i + 1}"]["x"])

        # Natalia ♥ Iván a la izquierda: orden mayor->menor (izq->der), n3 (menor) alineado bajo Iván y mayores hacia la izquierda
        self.assertEqual(by_id["n3"]["x"], by_id["ivan"]["x"])
        self.assertLess(by_id["n1"]["x"], by_id["n2"]["x"])
        self.assertLess(by_id["n2"]["x"], by_id["n3"]["x"])

        # Separación dinámica entre padres según cantidad de hijos en común
        self.assertEqual(by_id["silvia"]["x"] - by_id["walter"]["x"], 323)   # 2 hijos
        self.assertEqual(by_id["ivan"]["x"] - by_id["natalia"]["x"], 351)    # 3 hijos

        # Tope de separación (+140 px -> 435 px) para parejas con 6+ hijos
        big_family = [
            {"id": "p1", "name": "P1", "generation": 1, "branch": "paterna", "x": 100, "y": 110, "spouseId": "p2", "parentIds": []},
            {"id": "p2", "name": "P2", "generation": 1, "branch": "materna", "x": 395, "y": 110, "spouseId": "p1", "parentIds": []},
        ]
        for idx in range(7):
            big_family.append({"id": f"c{idx}", "name": f"C{idx}", "generation": 2, "branch": "ambas", "x": 0, "y": 380, "parentIds": ["p1", "p2"]})
        server.tidy_family_layout(big_family)
        bby = {m["id"]: m for m in big_family}
        self.assertEqual(bby["p2"]["x"] - bby["p1"]["x"], 435)

        # Sin solapes en cada nivel y margen izquierdo amplio
        for g in (1, 2, 3):
            xs = sorted(m["x"] for m in members if m["generation"] == g)
            for idx in range(len(xs) - 1):
                self.assertGreaterEqual(xs[idx + 1] - xs[idx], 295)
        self.assertGreaterEqual(min(m["x"] for m in members), 1200)

    def test_bulk_members_import_endpoint(self):
        """Carga masiva CSV/JSON: children, siblings, límite de 2 padres, 403 lector y atomicidad ante fecha futura."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            tmp_state = tmp_path / "familia_estado.json"
            with mock.patch.object(server, "STATE_FILE", tmp_state), mock.patch.object(
                server, "UPLOADS_DIR", tmp_path / "uploads"
            ):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"
                owner_ck = _auth_cookie("martin.alvarez@gmail.com")
                reader_ck = _auth_cookie("laura.alvarez@gmail.com")
                pin_ck = _auth_cookie("codigo:FAM-DEMO-2026")

                def post_json(path, payload, cookie_hdr=""):
                    headers = {"Content-Type": "application/json"}
                    if cookie_hdr:
                        headers["Cookie"] = cookie_hdr
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers=headers,
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    # 1. Bloqueo 403 para Lector y PIN
                    for ck in (reader_ck, pin_ck):
                        with self.assertRaises(urllib.error.HTTPError) as ctx:
                            post_json(
                                "/api/family/bulk-members",
                                {"referenceMemberId": "padre", "relation": "children", "csvText": "Ana,Test,1999"},
                                cookie_hdr=ck,
                            )
                        self.assertEqual(ctx.exception.code, 403)

                    # 2. Carga masiva de hijos usando csvText con encabezado, ';' y comillas
                    res_ch = post_json(
                        "/api/family/bulk-members",
                        {
                            "referenceMemberId": "padre",
                            "relation": "children",
                            "coParentId": "madre",
                            "csvText": 'Nombre;Apellido;Nacimiento\n"Juan, Jr.";Álvarez;1996\nLucía;Álvarez;1998\n',
                        },
                        cookie_hdr=owner_ck,
                    )
                    self.assertTrue(res_ch["ok"])
                    self.assertEqual(res_ch["count"], 2)
                    by_id = {m["id"]: m for m in res_ch["members"]}
                    for cid in res_ch["createdIds"]:
                        self.assertEqual(set(by_id[cid]["parentIds"]), {"padre", "madre"})
                        self.assertEqual(by_id[cid]["generation"], 3)
                        self.assertEqual(by_id[cid]["branch"], "ambas")
                    self.assertEqual(by_id[res_ch["createdIds"][0]]["name"], "Juan, Jr. Álvarez")

                    # 3. Carga masiva de hermanos paternos: heredan padres, se vinculan mutuamente y quedan a la izquierda
                    padre_x_before = by_id["padre"]["x"]
                    res_sib = post_json(
                        "/api/family/bulk-members",
                        {
                            "referenceMemberId": "padre",
                            "relation": "siblings",
                            "entries": [
                                {"firstName": "Raúl", "lastName": "Álvarez", "birthDate": "1964"},
                                {"firstName": "Elena", "lastName": "Álvarez", "birthDate": "1966"},
                            ],
                        },
                        cookie_hdr=owner_ck,
                    )
                    self.assertTrue(res_sib["ok"])
                    sby = {m["id"]: m for m in res_sib["members"]}
                    s1, s2 = res_sib["createdIds"]
                    self.assertEqual(set(sby[s1]["parentIds"]), {"abuelo-pat", "abuela-pat"})
                    self.assertIn(s1, sby["padre"]["siblingIds"])
                    self.assertIn(s2, sby["padre"]["siblingIds"])
                    self.assertIn(s2, sby[s1]["siblingIds"])
                    self.assertLess(sby[s1]["x"], padre_x_before)
                    self.assertLess(sby[s2]["x"], padre_x_before)

                    # 4. Atomicidad ante fecha futura (no debe agregar ninguno del lote)
                    count_before = len(res_sib["members"])
                    with self.assertRaises(urllib.error.HTTPError) as ctx_fut:
                        post_json(
                            "/api/family/bulk-members",
                            {
                                "referenceMemberId": "padre",
                                "relation": "children",
                                "entries": [
                                    {"firstName": "Valido", "lastName": "Álvarez", "birthDate": "1999"},
                                    {"firstName": "Futuro", "lastName": "Álvarez", "birthDate": "2099"},
                                ],
                            },
                            cookie_hdr=owner_ck,
                        )
                    self.assertEqual(ctx_fut.exception.code, 400)
                    data_after_err = server.load_family_data()
                    self.assertEqual(len(data_after_err["members"]), count_before)

                    # 5. Carga masiva desordenada en lado izquierdo: ordena mayor->menor y alinea el menor bajo padre interno
                    post_json(
                        "/api/family/member",
                        {
                            "member": {
                                "id": "izq-p1", "name": "Izq P1", "role": "Tío", "generation": 2,
                                "branch": "paterna", "birthYear": "1968", "deathYear": "Presente",
                                "x": -1200, "y": 380, "parentIds": [], "partnerships": [],
                            }
                        },
                        cookie_hdr=owner_ck,
                    )
                    res_izq = post_json(
                        "/api/family/bulk-members",
                        {
                            "referenceMemberId": "izq-p1",
                            "relation": "children",
                            "csvText": "Menor,Izq,2019\nMayor,Izq,2015\nMedio,Izq,2017\n",
                        },
                        cookie_hdr=owner_ck,
                    )
                    self.assertTrue(res_izq["ok"])
                    iby = {m["id"]: m for m in res_izq["members"]}
                    c_mayor, c_medio, c_menor = res_izq["createdIds"]
                    self.assertEqual(iby[c_mayor]["birthYear"], "2015")
                    self.assertEqual(iby[c_medio]["birthYear"], "2017")
                    self.assertEqual(iby[c_menor]["birthYear"], "2019")
                    self.assertLess(iby[c_mayor]["x"], iby[c_medio]["x"])
                    self.assertLess(iby[c_medio]["x"], iby[c_menor]["x"])
                    self.assertEqual(iby[c_menor]["x"], iby["izq-p1"]["x"])

                    # 5b. Regresión: carga masiva de hijos en lado izquierdo con fila ya ocupada preserva orden mayor -> menor
                    res_occ = post_json(
                        "/api/family/bulk-members",
                        {
                            "referenceMemberId": "abuelo-pat",
                            "relation": "children",
                            "coParentId": "abuela-pat",
                            "entries": [
                                {"firstName": "MenorOcc", "lastName": "Álvarez", "birthDate": "2012"},
                                {"firstName": "MayorOcc", "lastName": "Álvarez", "birthDate": "2004"},
                            ],
                        },
                        cookie_hdr=owner_ck,
                    )
                    self.assertTrue(res_occ["ok"])
                    oby = {m["id"]: m for m in res_occ["members"]}
                    o_mayor, o_menor = res_occ["createdIds"]
                    self.assertEqual(oby[o_mayor]["birthYear"], "2004")
                    self.assertEqual(oby[o_menor]["birthYear"], "2012")
                    self.assertLess(oby[o_mayor]["x"], oby[o_menor]["x"])

                    # 6. Límite estricto de 2 padres en bulk parents
                    res_p = post_json(
                        "/api/family/bulk-members",
                        {
                            "referenceMemberId": "abuelo-pat",
                            "relation": "parents",
                            "entries": [
                                {"firstName": "Bisabuelo", "lastName": "Uno", "birthDate": "1905"},
                                {"firstName": "Bisabuela", "lastName": "Dos", "birthDate": "1908"},
                            ],
                        },
                        cookie_hdr=owner_ck,
                    )
                    self.assertTrue(res_p["ok"])
                    with self.assertRaises(urllib.error.HTTPError) as ctx_p3:
                        post_json(
                            "/api/family/bulk-members",
                            {
                                "referenceMemberId": "abuelo-pat",
                                "relation": "parents",
                                "entries": [{"firstName": "Tercero", "lastName": "Inválido", "birthDate": "1909"}],
                            },
                            cookie_hdr=owner_ck,
                        )
                    self.assertEqual(ctx_p3.exception.code, 400)
                finally:
                    httpd.shutdown()
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
