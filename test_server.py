#!/usr/bin/env python3
"""
Pruebas automatizadas de integridad para el Árbol Genealógico (n-nupcias, layout, bajas y persistencia atómica).
Ejecutar con: python3 -m unittest test_server.py
"""

import base64
import copy
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

import server


class FamilyTreeServerTests(unittest.TestCase):
    def setUp(self):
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

        # Sofía (hija de Valeria y Jorge) queda centrada bajo el punto medio de ambos
        expected_mid = round((by_id["ex-tio-mat"]["x"] + by_id["tio-mat"]["x"]) / 2)
        self.assertEqual(by_id["primo-2"]["x"], expected_mid)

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
                    # 0. Verificar que GET /api/family sin sesión oculta accessCodes
                    with urllib.request.urlopen(f"{base_url}/api/family", timeout=5) as resp:
                        pub_data = json.loads(resp.read().decode())
                    self.assertNotIn("accessCodes", pub_data.get("metadata", {}))

                    # 0b. Verificar que userEmail vacío no otorga rol Propietario (403)
                    req_empty_auth = urllib.request.Request(
                        f"{base_url}/api/family/delete-member",
                        data=json.dumps({"userEmail": "", "memberId": "abuelo-pat"}).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_empty:
                        urllib.request.urlopen(req_empty_auth, timeout=5)
                    self.assertEqual(ctx_empty.exception.code, 403)

                    # 0c. Verificar sanitización de prefijo y base64 inválido en save_data_url_file
                    bad_url, bad_kb = server.save_data_url_file("data:image/jpeg;base64,!!!NOTBASE64!!!", "drive_fotos")
                    self.assertIsNone(bad_url)
                    self.assertEqual(bad_kb, 0)
                    safe_url, _ = server.save_data_url_file(
                        "data:image/png;base64,iVBORw0KGgo=", "drive_fotos", "../../evil"
                    )
                    self.assertTrue(safe_url.startswith("./uploads/drive_fotos/evil-"))

                    # 1. Preprocesado OCR
                    img = Image.new("RGB", (400, 120), "#f3e8d2")
                    ImageDraw.Draw(img).text((20, 40), "Carta 1965", fill="#251e19")
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG")
                    img_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

                    req_ocr = urllib.request.Request(
                        f"{base_url}/api/ocr",
                        data=json.dumps({"dataUrl": img_b64}).encode(),
                        headers={"Content-Type": "application/json"},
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
                            "userEmail": "martin.alvarez@gmail.com",
                            "memberId": "abuelo-pat",
                            "mediaType": "audio",
                            "audioTarget": "bio",
                            "title": "Relato oral",
                            "date": "2026",
                            "dataUrl": audio_b64,
                        }).encode(),
                        headers={"Content-Type": "application/json"},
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
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_cmt, timeout=5) as resp:
                        cmt_res = json.loads(resp.read().decode())
                    self.assertTrue(cmt_res["ok"])
                    cmt_id = cmt_res["comment"]["id"]

                    req_block = urllib.request.Request(
                        f"{base_url}/api/family/comments/resolve",
                        data=json.dumps({
                            "userEmail": "lucia.alvarez@gmail.com",
                            "commentId": cmt_id,
                            "action": "resolved",
                        }).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(req_block, timeout=5)
                    self.assertEqual(ctx.exception.code, 403)

                    # 4. Acceso por código PIN sin cuenta de Google
                    req_pin = urllib.request.Request(
                        f"{base_url}/api/family/auth-code",
                        data=json.dumps({"code": "FAMILIA-2026", "name": "Tía Marta"}).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_pin, timeout=5) as resp:
                        pin_res = json.loads(resp.read().decode())
                    self.assertTrue(pin_res["ok"])
                    self.assertEqual(pin_res["role"], "Lector")

                    # 5. Co-editor no puede crear código Co-editor (se degrada a Lector) ni editar coEditors (403)
                    req_code_co = urllib.request.Request(
                        f"{base_url}/api/family/access-codes",
                        data=json.dumps({
                            "userEmail": "elena.conti@gmail.com",
                            "action": "create",
                            "code": "PRUEBA-99",
                            "label": "Test",
                            "role": "Co-editor",
                        }).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_code_co, timeout=5) as resp:
                        code_res = json.loads(resp.read().decode())
                    created = [c for c in code_res["accessCodes"] if c["code"] == "PRUEBA-99"][0]
                    self.assertEqual(created["role"], "Lector")

                    req_perm_co = urllib.request.Request(
                        f"{base_url}/api/family/permissions",
                        data=json.dumps({
                            "requesterEmail": "elena.conti@gmail.com",
                            "coEditors": ["otro@gmail.com"],
                        }).encode(),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with self.assertRaises(urllib.error.HTTPError) as ctx_perm:
                        urllib.request.urlopen(req_perm_co, timeout=5)
                    self.assertEqual(ctx_perm.exception.code, 403)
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

                def post_json(path, payload):
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    # Punto 9: Editar información de foto + Descarga original (Google 200 + log; PIN 403)
                    pub_before = json.loads(urllib.request.urlopen(f"{base_url}/api/family", timeout=5).read().decode())
                    member0 = next(m for m in pub_before["members"] if m.get("photos"))
                    photo0 = member0["photos"][0]

                    upd_res = post_json(
                        "/api/family/update-photo",
                        {
                            "userEmail": "elena.conti@gmail.com",
                            "memberId": member0["id"],
                            "photoId": photo0["id"],
                            "title": "Título actualizado",
                            "year": "1968",
                            "caption": "Nuevo epígrafe verificado",
                        },
                    )
                    self.assertTrue(upd_res["ok"])
                    self.assertEqual(upd_res["photo"]["title"], "Título actualizado")
                    self.assertEqual(upd_res["historyLog"][0]["category"], "media_edited")

                    # Descarga bloqueada para usuario con Código/PIN
                    with self.assertRaises(urllib.error.HTTPError) as ctx_pin_dl:
                        urllib.request.urlopen(
                            f"{base_url}/api/family/photo-download?memberId={member0['id']}&photoId={photo0['id']}&userEmail=codigo:FAMILIA-2026",
                            timeout=5,
                        )
                    self.assertEqual(ctx_pin_dl.exception.code, 403)
                    ctx_pin_dl.exception.close()

                    # Descarga permitida para cuenta Google y registrada en el historial
                    with urllib.request.urlopen(
                        f"{base_url}/api/family/photo-download?memberId={member0['id']}&photoId={photo0['id']}&userEmail=lucia.alvarez@gmail.com",
                        timeout=5,
                    ) as dl_resp:
                        self.assertEqual(dl_resp.status, 200)
                        self.assertIn("attachment", dl_resp.headers.get("Content-Disposition", ""))
                        self.assertGreater(len(dl_resp.read()), 50)

                    after_dl = json.loads(urllib.request.urlopen(f"{base_url}/api/family", timeout=5).read().decode())
                    self.assertEqual(after_dl["historyLog"][0]["category"], "photo_downloaded")

                    # Punto 10: Subida de carta con documento externo (Google Docs) y validación de esquema URL
                    gdoc_res = post_json(
                        "/api/family/upload",
                        {
                            "userEmail": "martin.alvarez@gmail.com",
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "title": "Memoria en Google Docs",
                            "date": "2026",
                            "externalDocUrl": "https://docs.google.com/document/d/abc123/edit",
                            "description": "Resumen del documento compartido.",
                        },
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
                                "userEmail": "martin.alvarez@gmail.com",
                                "memberId": "abuelo-pat",
                                "mediaType": "letter",
                                "title": "Enlace inválido",
                                "date": "2026",
                                "externalDocUrl": "javascript:alert(1)",
                            },
                        )
                    self.assertEqual(ctx_bad_url.exception.code, 400)
                    ctx_bad_url.exception.close()

                    # Punto 12: Co-editor deja registro al resolver/descartar sugerencias; Propietario NO en sugerencias ni aprobaciones
                    c1 = post_json(
                        "/api/family/comments",
                        {"authorName": "Lucía", "memberId": "abuelo-pat", "category": "Sugerencia", "message": "Dato 1"},
                    )["comment"]["id"]
                    c2 = post_json(
                        "/api/family/comments",
                        {"authorName": "Lucía", "memberId": "abuelo-pat", "category": "Sugerencia", "message": "Dato 2"},
                    )["comment"]["id"]

                    # Co-editor resuelve c1 -> DEBE quedar en historyLog
                    res_co = post_json(
                        "/api/family/comments/resolve",
                        {"userEmail": "elena.conti@gmail.com", "commentId": c1, "action": "resolved"},
                    )
                    self.assertEqual(res_co["historyLog"][0]["category"], "comment_resolved")
                    self.assertEqual(res_co["historyLog"][0]["actorRole"], "Co-editor")
                    hist_len_after_co = len(res_co["historyLog"])

                    # Propietario descarta c2 -> NO debe agregar entrada al historyLog
                    res_owner = post_json(
                        "/api/family/comments/resolve",
                        {"userEmail": "martin.alvarez@gmail.com", "commentId": c2, "action": "dismiss"},
                    )
                    self.assertEqual(len(res_owner["historyLog"]), hist_len_after_co)

                    # Co-editor solicita baja y Propietario la rechaza -> decisión del Propietario NO se registra
                    del_req = post_json(
                        "/api/family/delete-member",
                        {"userEmail": "elena.conti@gmail.com", "memberId": "primo-1", "reason": "Prueba"},
                    )
                    req_id = del_req["data"]["pendingApprovals"][0]["id"]
                    hist_before_owner_decision = len(del_req["data"]["historyLog"])
                    owner_dec = post_json(
                        "/api/family/resolve-approval",
                        {"userEmail": "martin.alvarez@gmail.com", "requestId": req_id, "decision": "reject"},
                    )
                    self.assertEqual(len(owner_dec["data"]["historyLog"]), hist_before_owner_decision)

                    # Punto 14: Bloqueo de fecha de nacimiento posterior a la actual
                    for bad_birth in ("2099", "01/01/2099", "2099-05-01"):
                        with self.assertRaises(urllib.error.HTTPError) as ctx_fut:
                            post_json(
                                "/api/family/member",
                                {
                                    "userEmail": "martin.alvarez@gmail.com",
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
                            )
                        self.assertEqual(ctx_fut.exception.code, 400)
                        ctx_fut.exception.close()

                    # Fecha pasada válida se guarda correctamente
                    ok_member = post_json(
                        "/api/family/member",
                        {
                            "userEmail": "martin.alvarez@gmail.com",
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

                def post_json(path, payload, extra_headers=None):
                    hdrs = {"Content-Type": "application/json"}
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
                    # 1. GET /api/family expone cloudOcrEnabled=True pero JAMÁS la clave real
                    raw_fam = urllib.request.urlopen(f"{base_url}/api/family", timeout=5).read().decode()
                    self.assertNotIn("OWNER-SERVER-SECRET", raw_fam)
                    self.assertTrue(json.loads(raw_fam)["metadata"]["cloudOcrEnabled"])

                    # 2. Co-editor local usa Ollama Gemma 3 sin consumir nube
                    loc_res = post_json(
                        "/api/ocr",
                        {"userEmail": "elena.conti@gmail.com", "dataUrl": img_b64, "useCloud": False},
                    )
                    self.assertTrue(loc_res["ok"])
                    self.assertEqual(loc_res["ocrEngine"], "ollama:gemma3:4b")
                    self.assertEqual(len(gemini_calls), 0)

                    # 3. Co-editor intentando usar Gemini del servidor sin clave BYOK -> 403
                    with self.assertRaises(urllib.error.HTTPError) as ctx_co:
                        post_json(
                            "/api/ocr",
                            {"userEmail": "elena.conti@gmail.com", "dataUrl": img_b64, "useCloud": True},
                        )
                    self.assertEqual(ctx_co.exception.code, 403)
                    ctx_co.exception.close()
                    self.assertEqual(len(gemini_calls), 0)

                    # 4. Lector incluso con clave BYOK -> 403
                    with self.assertRaises(urllib.error.HTTPError) as ctx_vw:
                        post_json(
                            "/api/ocr",
                            {"userEmail": "lucia.alvarez@gmail.com", "dataUrl": img_b64, "useCloud": True},
                            extra_headers={"X-User-Gemini-Key": "VIEWER-KEY"},
                        )
                    self.assertEqual(ctx_vw.exception.code, 403)
                    ctx_vw.exception.close()

                    # 5. Co-editor con su propia clave BYOK -> 200 usando SOLO su clave (jamás la del servidor)
                    byok_res = post_json(
                        "/api/ocr",
                        {"userEmail": "elena.conti@gmail.com", "dataUrl": img_b64, "useCloud": True},
                        extra_headers={"X-User-Gemini-Key": "COEDITOR-BYOK-KEY"},
                    )
                    self.assertTrue(byok_res["ok"])
                    self.assertEqual(byok_res["ocrEngine"], "gemini:byok")
                    self.assertEqual(gemini_calls[-1], ("COEDITOR-BYOK-KEY", "gemini:byok"))

                    # 6. Propietario usando Gemini del servidor -> 200 con clave del servidor
                    own_res = post_json(
                        "/api/ocr",
                        {"userEmail": "martin.alvarez@gmail.com", "dataUrl": img_b64, "useCloud": True},
                    )
                    self.assertTrue(own_res["ok"])
                    self.assertEqual(own_res["ocrEngine"], "gemini:owner")
                    self.assertEqual(gemini_calls[-1], ("OWNER-SERVER-SECRET", "gemini:owner"))

                    # 7. Flujo de autorización: Co-editor sube carta y pide OCR Nube -> Propietario aprueba
                    up_res = post_json(
                        "/api/family/upload",
                        {
                            "userEmail": "elena.conti@gmail.com",
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "title": "Carta manuscrita 1952",
                            "date": "1952",
                            "dataUrl": img_b64,
                            "ocrStatus": "image_only",
                        },
                    )
                    letter_id = up_res["member"]["letters"][-1]["id"]

                    req_res = post_json(
                        "/api/family/request-cloud-ocr",
                        {"userEmail": "elena.conti@gmail.com", "memberId": "abuelo-pat", "letterId": letter_id},
                    )
                    self.assertEqual(req_res["status"], "pending_approval")
                    req_id = req_res["data"]["pendingApprovals"][0]["id"]
                    self.assertEqual(req_res["data"]["pendingApprovals"][0]["type"], "cloud_ocr")
                    hist_len_before_owner = len(req_res["data"]["historyLog"])

                    # Propietario autoriza -> se ejecuta Gemini y actualiza la carta sin loguear decisión del Propietario
                    app_res = post_json(
                        "/api/family/resolve-approval",
                        {"userEmail": "martin.alvarez@gmail.com", "requestId": req_id, "decision": "approve"},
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
            ), mock.patch.object(server, "PUBLIC_DIR", tmp_path):
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.FamilyTreeHandler)
                port = httpd.server_address[1]
                th = threading.Thread(target=httpd.serve_forever, daemon=True)
                th.start()
                base_url = f"http://127.0.0.1:{port}"

                def post_json(path, payload):
                    req = urllib.request.Request(
                        f"{base_url}{path}",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    # === PUNTO 18: Subir carta con imagen y audio de bio ===
                    up_ltr = post_json(
                        "/api/family/upload",
                        {
                            "userEmail": "martin.alvarez@gmail.com",
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "title": "Carta para borrar",
                            "date": "1960",
                            "dataUrl": img_b64,
                            "description": "Texto de prueba",
                        },
                    )
                    ltr_obj = up_ltr["member"]["letters"][-1]
                    ltr_id = ltr_obj["id"]
                    scan_rel = ltr_obj["scanImageUrl"].lstrip("./")
                    self.assertTrue((tmp_path / scan_rel).is_file())

                    # Lector no puede borrar (403)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_vw:
                        post_json(
                            "/api/family/delete-media",
                            {"userEmail": "lucia.alvarez@gmail.com", "memberId": "abuelo-pat", "mediaType": "letter", "mediaId": ltr_id},
                        )
                    self.assertEqual(ctx_vw.exception.code, 403)
                    ctx_vw.exception.close()

                    # Co-editor propone borrar carta -> queda pendiente en pendingApprovals y archivo intacto
                    co_del = post_json(
                        "/api/family/delete-media",
                        {
                            "userEmail": "elena.conti@gmail.com",
                            "memberId": "abuelo-pat",
                            "mediaType": "letter",
                            "mediaId": ltr_id,
                            "reason": "Escaneo borroso",
                        },
                    )
                    self.assertEqual(co_del["status"], "pending_approval")
                    req_id = co_del["data"]["pendingApprovals"][0]["id"]
                    self.assertEqual(co_del["data"]["pendingApprovals"][0]["type"], "delete_media")
                    self.assertTrue((tmp_path / scan_rel).is_file())

                    # Propietario aprueba -> se quita la carta y el archivo pasa a _papelera/ (sin log de decisión del Propietario)
                    hist_before = len(co_del["data"]["historyLog"])
                    ok_app = post_json(
                        "/api/family/resolve-approval",
                        {"userEmail": "martin.alvarez@gmail.com", "requestId": req_id, "decision": "approve"},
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
                            "userEmail": "martin.alvarez@gmail.com",
                            "memberId": "abuelo-pat",
                            "mediaType": "audio",
                            "audioTarget": "bio",
                            "title": "Audio Bio Test",
                            "date": "2026",
                            "dataUrl": audio_b64,
                        },
                    )
                    del_aud = post_json(
                        "/api/family/delete-media",
                        {"userEmail": "martin.alvarez@gmail.com", "memberId": "abuelo-pat", "mediaType": "bio_audio", "mediaId": "bio"},
                    )
                    self.assertEqual(del_aud["status"], "deleted")
                    abuelo_after = next(m for m in del_aud["data"]["members"] if m["id"] == "abuelo-pat")
                    self.assertIsNone(abuelo_after.get("bioAudioUrl"))

                    # === PUNTO 20: Crear segundo árbol, vincular y verificar lectura cruzada Solo Lectura ===
                    new_tree = post_json(
                        "/api/trees",
                        {
                            "ownerEmail": "carolina.mendoza@gmail.com",
                            "name": "Familia Mendoza",
                            "founderName": "Carolina Mendoza",
                            "founderBirthYear": "1978",
                            "founderRole": "Fundadora",
                        },
                    )
                    self.assertTrue(new_tree["ok"])
                    mendoza_id = new_tree["tree"]["id"]

                    # Antes de vincular, Lucía (lectora de default) NO puede acceder al árbol Mendoza (403)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_denied:
                        urllib.request.urlopen(
                            f"{base_url}/api/family?treeId={mendoza_id}&userEmail=lucia.alvarez@gmail.com",
                            timeout=5,
                        )
                    self.assertEqual(ctx_denied.exception.code, 403)
                    ctx_denied.exception.close()

                    # Vincular un miembro de default con Familia Mendoza
                    lnk_res = post_json(
                        "/api/family/link-tree",
                        {
                            "treeId": "default",
                            "userEmail": "martin.alvarez@gmail.com",
                            "memberId": "tio-mat",
                            "targetTreeId": mendoza_id,
                            "relationNote": "Familia de Carolina",
                        },
                    )
                    self.assertTrue(lnk_res["ok"])
                    self.assertEqual(lnk_res["member"]["linkedTrees"][0]["treeId"], mendoza_id)

                    # Tras vincular, Lucía tiene lectura cruzada automática en modo Solo Lectura en Familia Mendoza
                    with urllib.request.urlopen(
                        f"{base_url}/api/family?treeId={mendoza_id}&userEmail=lucia.alvarez@gmail.com",
                        timeout=5,
                    ) as resp_cross:
                        cross_data = json.loads(resp_cross.read().decode())
                    self.assertTrue(cross_data["metadata"]["crossTreeReadOnly"])
                    self.assertEqual(cross_data["metadata"]["familyName"], "Familia Mendoza")
                    self.assertNotIn("accessCodes", cross_data["metadata"])

                    # Martín (propietario de default, pero NO de Mendoza) NO puede editar en Mendoza (403)
                    with self.assertRaises(urllib.error.HTTPError) as ctx_ro_edit:
                        post_json(
                            "/api/family/tidy",
                            {"treeId": mendoza_id, "userEmail": "martin.alvarez@gmail.com"},
                        )
                    self.assertEqual(ctx_ro_edit.exception.code, 403)
                    ctx_ro_edit.exception.close()

                    # Path traversal en treeId rechazado con 400
                    with self.assertRaises(urllib.error.HTTPError) as ctx_bad_tid:
                        urllib.request.urlopen(f"{base_url}/api/family?treeId=../etc", timeout=5)
                    self.assertEqual(ctx_bad_tid.exception.code, 400)
                    ctx_bad_tid.exception.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()


if __name__ == "__main__":
    unittest.main()
