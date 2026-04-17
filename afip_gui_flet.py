
import flet as ft
from flet import Colors
import os

from afip_cert_manager import AFIPCertManager, DEFAULT_STORAGE_DIR
from wsaa_client import WSAAClient
from wsfe_client import WSFEClient
import configwsfe as config

# ── BD compartida ─────────────────────────────────────────────────────────────
from db_manager import (
    init_db, get_contribuyentes, update_cert_paths,
)

# ── Pre-selección desde variable de entorno ───────────────────────────────────
PRESELECT_CUIT  = os.environ.get("AFIP_PRESELECT_CUIT", "").strip()
PRESELECT_RAZON = os.environ.get("AFIP_PRESELECT_RAZON", "").strip()


class MockDB:
    """Adaptador mínimo para AFIPCertManager (que espera un objeto con get/set_config_value)."""
    def __init__(self):
        self.data = {}

    def set_config_value(self, key, value):
        self.data[key] = value

    def get_config_value(self, key):
        return self.data.get(key)


def build_cert_manager(page: ft.Page, cuit: str = "", razon: str = ""):
    init_db()

    # Asegurar que el CWD sea el directorio de este archivo.
    # flet run puede cambiar el CWD, lo que hace que configwsfe calcule
    # rutas incorrectas para wsaa.crt / wsaa.key.
    _module_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(_module_dir)

    db = MockDB()

    # Prefill: DEBE definirse antes de cualquier uso.
    cuit_prefill  = cuit  or PRESELECT_CUIT
    razon_prefill = razon or PRESELECT_RAZON

    # _get_manager usa cuit_field (definido más abajo) con fallback a cuit_prefill.
    # Se llama siempre DESPUÉS de que cuit_field existe.
    def _get_manager():
        try:
            cuit_val = (cuit_field.value or "").strip().replace("-", "")
        except Exception:
            cuit_val = ""
        if not cuit_val:
            cuit_val = cuit_prefill or ""
        return AFIPCertManager(db, cuit=cuit_val or None)

    manager = AFIPCertManager(db, cuit=cuit_prefill.replace("-","") if cuit_prefill else None)

    # ── Dropdown de contribuyentes ─────────────────────────────────────────
    _contribs = get_contribuyentes()

    def _build_contrib_options():
        opts = [ft.dropdown.Option(key="", text="— Seleccionar contribuyente —")]
        for r in get_contribuyentes():
            opts.append(ft.dropdown.Option(key=r[1], text=f"{r[2]}  —  {r[1]}"))
        return opts

    dd_contribuyente = ft.Dropdown(
        label="Contribuyente",
        hint_text="Seleccioná a quién pertenece este certificado",
        options=_build_contrib_options(),
        value=cuit_prefill if cuit_prefill else "",
        width=360,
    )

    cuit_field = ft.TextField(
        label="CUIT (sin guiones)",
        hint_text="Ej: 20341165537",
        value=cuit_prefill,
        width=200,
    )
    org_name_field = ft.TextField(
        label="Razón Social",
        hint_text="Ej: Mi Empresa SRL",
        value=razon_prefill,
        width=350,
    )

    def _on_contrib_change(e):
        """Sincroniza los campos CUIT / Razón y actualiza el manager al elegir del dropdown."""
        nonlocal manager
        cuit_sel = dd_contribuyente.value or ""
        for r in get_contribuyentes():
            if r[1] == cuit_sel:
                cuit_field.value      = r[1]
                org_name_field.value  = r[2]
                manager = _get_manager()
                actualizar_estado()
                return
        cuit_field.value     = ""
        org_name_field.value = ""
        manager = _get_manager()
        page.update()

    dd_contribuyente.on_change = _on_contrib_change

    # Poblar razón social si hay preselección
    if cuit_prefill and not razon_prefill:
        for r in _contribs:
            if r[1] == cuit_prefill:
                org_name_field.value = r[2]
                break

    # ── Status ────────────────────────────────────────────────────────────
    status_text     = ft.Text("Estado: Sin certificados", size=12, color=Colors.GREY_400)
    cert_info_column = ft.Column([], spacing=5, visible=False)

    log_container = ft.Container(
        content=ft.Column([], scroll=ft.ScrollMode.AUTO, spacing=5),
        bgcolor=Colors.with_opacity(0.1, Colors.BLUE_GREY_800),
        border_radius=8, padding=10, height=150,
    )

    def log_message(msg, color=Colors.BLUE_200):
        log_container.content.controls.append(ft.Text(msg, size=11, color=color))
        if len(log_container.content.controls) > 20:
            log_container.content.controls.pop(0)
        page.update()

    def show_dialog(title, message, is_error=False):
        page.dialog = ft.AlertDialog(
            title=ft.Text(title+cuit_prefill), content=ft.Text(message),
            actions=[ft.TextButton("OK", on_click=lambda e: _close_dialog())])
        page.dialog.open = True; page.update()

    def _close_dialog():
        page.dialog.open = False; page.update()

    def actualizar_estado():
        info = _get_manager().verificar_conexion()
        if info["ready"]:
            status_text.value = "✅ Certificados configurados correctamente"
            status_text.color = Colors.GREEN_400
            cert_info_column.visible = True
            cert_info_column.controls.clear()
            if "cert_subject" in info:
                cert_info_column.controls.extend([
                    ft.Text(f"📋 Subject: {info['cert_subject']}", size=10, color=Colors.GREY_400),
                    ft.Text(f"🏢 Issuer: {info['cert_issuer']}",   size=10, color=Colors.GREY_400),
                    ft.Text(f"📅 Válido desde: {info['cert_valid_from']}", size=10, color=Colors.GREY_400),
                    ft.Text(f"📅 Válido hasta: {info['cert_valid_until']}", size=10, color=Colors.GREY_400),
                ])
                cert_info_column.controls.append(
                    ft.Text("✅ Certificado vigente" if info.get("cert_is_valid")
                            else "⚠️ Certificado vencido o no válido",
                            size=11,
                            color=Colors.GREEN_400 if info.get("cert_is_valid") else Colors.RED_400,
                            weight=ft.FontWeight.BOLD))
        else:
            status_text.value = "⚠️ Faltan certificados"
            status_text.color = Colors.ORANGE_400
            cert_info_column.visible = False
            if not info["key_exists"]:
                log_message("❌ Falta archivo: wsaa.key", Colors.RED_300)
            if not info["cert_exists"]:
                log_message("❌ Falta archivo: wsaa.crt", Colors.RED_300)
        page.update()

    # ── Generar KEY + CSR ─────────────────────────────────────────────────
    def generar_csr(e):
        nonlocal manager
        cuit = cuit_field.value.strip().replace("-", "")
        org  = org_name_field.value.strip()
        if not cuit:
            show_dialog("Error", "Debe ingresar un CUIT", True); return
        try:
            manager = _get_manager()
            log_message(f"🔐 Generando clave y CSR en certificados/{cuit}/")
            res = manager.generate_key_and_csr(
                cuit=cuit, alias="wsaa",
                org_name=org or f"Empresa CUIT {cuit}")
            if res['success']:
                log_message(f"✅ KEY: {res['key_path']}", Colors.GREEN_300)
                log_message(f"✅ CSR: {res['csr_path']}", Colors.GREEN_300)
                update_cert_paths(cuit, "", res.get("key_path", ""))
                show_dialog("Éxito",
                            f"Archivos en: certificados/{cuit}/\n\n"
                            "1. Abrir el archivo .csr\n"
                            "2. Subir su contenido a AFIP/ARCA\n"
                            "3. Descargar el .crt y volver aquí a importarlo")
                actualizar_estado()
            else:
                log_message(f"❌ Error: {res['message']}", Colors.RED_300)
                show_dialog("Error", res['message'], True)
        except Exception as err:
            log_message(f"❌ Excepción: {str(err)}", Colors.RED_300)
            show_dialog("Error al generar CSR", str(err), True)

    # ── Importar CRT ──────────────────────────────────────────────────────
    # Usa tkinter.filedialog en un thread separado para no bloquear Flet.
    # Completamente independiente del FilePicker de Flet.
    def importar_crt(e):
        import threading
        import tkinter as tk
        from tkinter import filedialog

        def _abrir_dialogo():
            root = tk.Tk()
            root.withdraw()          # ocultar ventana raíz de tkinter
            root.attributes("-topmost", True)  # dialog al frente
            file_path = filedialog.askopenfilename(
                title="Seleccionar certificado .CRT",
                filetypes=[
                    ("Certificados", "*.crt *.cer *.pem"),
                    ("Todos los archivos", "*.*"),
                ],
            )
            root.destroy()

            if not file_path:
                return  # usuario canceló

            nonlocal manager
            cuit = cuit_field.value.strip().replace("-", "")
            if not cuit:
                show_dialog("Error", "Debe ingresar un CUIT antes de importar", True)
                return
            try:
                manager = _get_manager()   # usar directorio del CUIT actual
                log_message(f"📥 Importando certificado para CUIT {cuit}…")
                log_message(f"   Destino: certificados/{cuit}/wsaa.crt")
                with open(file_path, "rb") as f:
                    crt_bytes = f.read()
                res = manager.import_cert_and_store(cuit, crt_bytes)
                if res["success"]:
                    log_message(f"✅ Certificado guardado: {res['cert_path']}", Colors.GREEN_300)
                    # Guardar ambas rutas (key ya debería existir del CSR)
                    key_path = manager.key_path("wsaa")
                    update_cert_paths(cuit, res.get("cert_path", ""), key_path)
                    log_message("✅ Rutas guardadas en BD", Colors.GREEN_300)
                    show_dialog("Certificado importado", res["message"])
                    actualizar_estado()
                else:
                    log_message(f"❌ Error: {res['message']}", Colors.RED_300)
                    show_dialog("Error", res["message"], True)
            except Exception as err:
                log_message(f"❌ Error al importar: {str(err)}", Colors.RED_300)
                show_dialog("Error al importar CRT", str(err), True)

        threading.Thread(target=_abrir_dialogo, daemon=True).start()
    # ── Generar P12 ───────────────────────────────────────────────────────
    def generar_p12(e):
        try:
            log_message("📦 Generando archivo PKCS12 (.p12)…")
            res = manager.create_p12(alias="wsaa")
            if res['success']:
                log_message(f"✅ P12 generado: {res['p12_path']}", Colors.GREEN_300)
                show_dialog("P12 generado", res['message'])
            else:
                log_message(f"❌ Error: {res['message']}", Colors.RED_300)
                show_dialog("Error", res['message'], True)
        except Exception as err:
            log_message(f"❌ Error al generar P12: {str(err)}", Colors.RED_300)
            show_dialog("Error al generar P12", str(err), True)

    # ── Verificar conexión AFIP ───────────────────────────────────────────
    def verificar_afip(e):
        """Verifica la conexión con AFIP usando los certificados - Versión con máxima depuración"""
        print("=" * 80)
        print("🔍 INICIANDO VERIFICACIÓN COMPLETA DE CONEXIÓN AFIP/ARCA")
        print("=" * 80)

        try:
            log_message("🔍 Verificando conexión con AFIP/ARCA...", Colors.BLUE_200)

            # 1. Verificar archivos de certificados
            info = manager.verificar_conexion()
            print(f"📋 Info de verificar_conexion: {info}")

            if not info["ready"]:
                print("❌ Certificados no están listos")
                log_message("❌ Faltan certificados. Configure primero.", Colors.RED_300)
                show_dialog("Error", "Debe generar e importar los certificados primero", True)
                return

            print("✅ Certificados encontrados y válidos")
            log_message("📡 Iniciando autenticación con WSAA...", Colors.BLUE_200)

            # 2. Autenticación WSAA
            wsaa = WSAAClient()
            print("   WSAAClient creado correctamente")

            result = wsaa.login()
            print(f"   Resultado de wsaa.login(): success={result.get('success')}, mensaje={result.get('message')}")

            if result['success']:
                print("✅ Autenticación WSAA exitosa")
                log_message("✅ Autenticación exitosa con WSAA", Colors.GREEN_300)
                log_message(f"🎫 Token obtenido (expira: {result.get('expiration', 'N/A')})", Colors.GREEN_300)

                # 3. Probar WSFE
                log_message("🧪 Probando WSFE (consultando últimos comprobantes)...", Colors.BLUE_200)
                wsfe = WSFEClient(result['token'], result['sign'])
                print("   WSFEClient creado")

                comprobantes_info = []
                tipos_cbte = [
                    (config.TIPO_CBTE_FACTURA_B, "Factura B"),
                    (config.TIPO_CBTE_FACTURA_A, "Factura A"),
                    (11, "Factura C"),
                ]

                for tipo_cbte, nombre_cbte in tipos_cbte:
                    print(f"   Consultando {nombre_cbte} (tipo {tipo_cbte})...")
                    ultimo = wsfe.get_ultimo_comprobante(
                        punto_venta=config.PUNTO_VENTA, tipo_cbte=tipo_cbte)

                    if ultimo['success']:
                        n = ultimo['ultimo_nro']
                        print(f"   ✅ {nombre_cbte}: Último={n}, Próximo={n+1}")
                        log_message(f"✅ {nombre_cbte}: Último={n}, Próximo={n+1}", Colors.GREEN_300)
                        comprobantes_info.append(f"{nombre_cbte}: Último={n} | Próximo={n+1}")
                    else:
                        print(f"   ⚠️ {nombre_cbte}: {ultimo.get('message','Error')}")
                        log_message(f"⚠️ {nombre_cbte}: {ultimo.get('message','Error')}", Colors.ORANGE_300)

                if comprobantes_info:
                    mensaje = (
                        f"✅ Conexión Exitosa con AFIP/ARCA\n\n"
                        f"Modo: {config.get_modo_texto()}\n"
                        f"CUIT: {config.CUIT}\n"
                        f"Punto de Venta: {config.PUNTO_VENTA}\n\n"
                        + "\n\n".join(comprobantes_info) +
                        f"\n\nToken válido hasta: {result.get('expiration','N/A')}"
                    )
                    show_dialog("✅ Verificación Completa", mensaje)
                else:
                    show_dialog("Advertencia", "WSAA OK pero no se pudieron consultar comprobantes", True)

            else:
                # Error en WSAA (aquí aparece "Firma inválida o algoritmo no soportado")
                error_msg = result.get('message', 'Error desconocido')
                print(f"❌ Error en WSAA: {error_msg}")

                # Extraer CN del certificado para diagnóstico
                cn_actual = "desconocido"
                if info.get("cert_subject"):
                    for parte in info['cert_subject'].split(','):
                        if 'CN=' in parte:
                            cn_actual = parte.split('CN=')[1].strip()
                            break

                log_message(f"❌ Error de autenticación: {error_msg}", Colors.RED_300)

                if "firma inválida" in error_msg.lower() or "algoritmo no soportado" in error_msg.lower():
                    show_dialog("❌ Error de Firma WSAA",
                                f"Error: {error_msg}\n\n"
                                f"CN del certificado: {cn_actual}\n"
                                f"CUIT: {config.CUIT}\n\n"
                                "Este error suele resolverse regenerando el certificado o usando DetachedSignature en la firma.",
                                True)
                else:
                    show_dialog("Error de Autenticación", f"{error_msg}\n\nCN: {cn_actual}", True)

        except Exception as err:
            print(f"💥 EXCEPCIÓN en verificar_afip: {type(err).__name__}: {err}")
            import traceback
            traceback.print_exc()
            log_message(f"❌ Excepción: {str(err)}", Colors.RED_300)
            show_dialog("Error", f"Error al verificar conexión:\n{str(err)}", True)

        finally:
            print("=" * 80)
            print("FIN DE VERIFICACIÓN AFIP")
            print("=" * 80)
    # ── Abrir carpeta de certificados ─────────────────────────────────────
    def abrir_carpeta(e):
        import platform, subprocess
        try:
            if platform.system() == 'Windows':
                os.startfile(manager.storage_dir)
            elif platform.system() == 'Darwin':
                subprocess.run(['open', manager.storage_dir])
            else:
                subprocess.run(['xdg-open', manager.storage_dir])
        except Exception as err:
            show_dialog("Error", f"No se pudo abrir la carpeta:\n{str(err)}", True)

    # ── Layout ────────────────────────────────────────────────────────────
    layout = ft.Column([

                        # Info carpeta
            ft.Container(
                content=ft.Column([
                    ft.Row(
                        [
                            ft.Text(
                                "📁 Certificados guardados en:",
                                size=11,
                                color=Colors.GREY_500,
                            ),
                            ft.Text(
                                DEFAULT_STORAGE_DIR,
                                size=10,
                                color=Colors.BLUE_200,
                                selectable=True,
                                expand=True,  # evita que rompa el layout
                            ),
                            ft.IconButton(
                                icon=ft.Icons.FOLDER_OPEN,
                                tooltip="Abrir carpeta",
                                on_click=abrir_carpeta,
                                icon_size=16,
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.START,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                ]),
                bgcolor=Colors.with_opacity(0.05, Colors.BLUE_GREY_900),
                padding=10,
                border_radius=5,
            ),

            # ── Selector de contribuyente ─────────────────────────────────
            
            ft.Row(
                [
                    # IZQUIERDA
                    ft.Column(
                        [
                        ft.Container(
                            content=ft.Column(
                                [
                                    ft.Text(size=11, color=Colors.GREY_400, italic=True),
                                    dd_contribuyente,
                                ],
                                spacing=4,
                            ),
                            bgcolor=Colors.with_opacity(0.05, Colors.BLUE_GREY_900),
                            padding=5,
                            border_radius=5,
                        ),                            
                        ],
                        expand=2,  # más ancho
                    ),
                    ft.Row(
                        [
                            # IZQUIERDA
                            ft.Column(
                                [
                                    status_text,
                                    cert_info_column,
                                ],
                                expand=2,
                            ),

                            # DERECHA
                            ft.Container(
                                content=ft.Column(
                                [
                                ft.Text("📋 Log de actividad:", size=12, weight=ft.FontWeight.BOLD),
                                    log_container,
                                ],
                                spacing=4,
                            ),
                            ),
                        ],
                        spacing=4,
                    ),
                ],
                spacing=4,
                alignment=ft.MainAxisAlignment.START,
            ),

            ft.Divider(),

            ft.Row(
                [
                    ft.Column([
                        ft.Text("1️⃣ Generar Certificado:", size=14, weight=ft.FontWeight.BOLD),
                        ft.Button(
                            "Generar KEY + CSR",
                            icon=ft.Icons.KEY,
                            bgcolor=Colors.BLUE_700,
                            color="white",
                            on_click=generar_csr,
                            expand=True,
                        ),
                    ], expand=True),
                    ft.VerticalDivider(width=1, color=Colors.GREY_400),
                    ft.Column([
                        ft.Text("2️⃣ Importar Certificado de AFIP:", size=14, weight=ft.FontWeight.BOLD),
                        ft.Button(
                            "Importar certificado .CRT",
                            icon=ft.Icons.UPLOAD_FILE,
                            bgcolor=Colors.GREEN_700,
                            color="white",
                            on_click=importar_crt,
                            expand=True,
                        ),
                    ], expand=True),
                ],
                spacing=20,
                height=70,  # 👈 clave
            ),
            
            

            ft.Divider(),

            ft.Text("3️⃣ Verificar y utilizar:", size=14, weight=ft.FontWeight.BOLD),
            ft.Row([
                ft.Button(
                    "🧪 Verificar conexión",
                    bgcolor=Colors.PURPLE_700, color="white",
                    on_click=verificar_afip, expand=True),
                
            ]),

            
        ],
        spacing=4, scroll=ft.ScrollMode.AUTO)
        
    actualizar_estado()
    if cuit_prefill:
        log_message(
            f"✨ Abierto para CUIT {cuit_prefill} — {razon_prefill}",
            Colors.GREEN_300)
    else:
        log_message("✨ Sistema iniciado correctamente", Colors.GREEN_300)

    return layout


def main(page: ft.Page):
    page.title        = "AFIP Cert Manager Pro"
    page.window.width = 640
    page.theme_mode   = "dark"
    page.padding      = 20
    page.add(build_cert_manager(page))

if __name__ == "__main__":
    ft.app(target=main)