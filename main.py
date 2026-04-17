"""
main.py
───────
Punto de entrada de la aplicación de Facturación Electrónica AFIP/ARCA.

Componentes:
  - PanelIzquierdo   (panel_izquierdo.py)  contribuyentes + facturación
  - FacturasEmitidas (facturas_emitidas.py) tabla + autorizar
  - LogActividades   (log_actividades.py)  log + archivo txt

Ejecutar:
    flet run main.py
    python main.py
"""
import flet as ft
import os
from db_manager import init_db, DB_PATH, get_tipos_comprobante
from ui_shared import C_BG, C_PANEL, C_CARD, C_ACCENT, C_ACCENT2, C_ERROR, C_BORDER, C_TEXT, C_MUTED
from log_actividades import LogActividades
from facturas_emitidas import FacturasEmitidas
from panel_izquierdo import PanelIzquierdo
from nota_credito import abrir_dialogo_nc

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def main(page: ft.Page):
    os.chdir(BASE_DIR)
    init_db()

    page.title         = "Facturación Electrónica AFIP/ARCA"
    page.window.width  = 1200
    page.window.height = 860
    page.theme_mode    = ft.ThemeMode.DARK
    page.bgcolor       = C_BG
    page.padding       = 0
    page.fonts         = {"Mono": "Courier New"}

    tipos = get_tipos_comprobante()

    # ── Instanciar componentes ─────────────────────────────────────────────
    log_comp = LogActividades(page)

    facturas_comp = FacturasEmitidas(
        page=page,
        log_fn=log_comp.log,
        tipos_list=tipos)
    facturas_comp.set_status_fn(log_comp.set_status)

    panel_comp = PanelIzquierdo(
        page=page,
        log_fn=log_comp.log,
        set_status_fn=log_comp.set_status,
        tipos_list=tipos,
        on_contribuyente_seleccionado=lambda cid: facturas_comp.recargar(cid),
        recargar_tabla_fn=facturas_comp.recargar)

    def _abrir_nc():
        cid = panel_comp.state.get("contribuyente_id")
        if not cid:
            log_comp.log("Seleccioná un contribuyente antes de emitir NC", "warn"); return
        abrir_dialogo_nc(page, log_comp.log, log_comp.set_status,
                         cid, tipos,
                         on_emitida=facturas_comp.recargar)

    facturas_comp.set_nc_handler(_abrir_nc)

        # ── Top bar ────────────────────────────────────────────────────────────
    """     top_bar = ft.Container(
            content=ft.Row([
                ft.Icon(ft.Icons.RECEIPT, color=C_ACCENT, size=26),
                ft.Text("Facturación Electrónica", size=18,
                        weight=ft.FontWeight.BOLD, color=C_TEXT),
                ft.Text("AFIP / ARCA", size=13, color=C_MUTED),
                ft.Container(expand=True),
                ft.Container(
                    content=ft.Text("PROD", size=10, weight=ft.FontWeight.BOLD, color="white"),
                    bgcolor=C_ERROR, border_radius=4,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=2)),
            ], spacing=10),
            bgcolor=C_PANEL,
            padding=ft.Padding.symmetric(horizontal=20, vertical=14),
            border=ft.Border.only(bottom=ft.BorderSide(1, C_BORDER)))
    """
    # ── Panel derecho: tabla + log ─────────────────────────────────────────
    right_panel = ft.Container(
        content=ft.Column([
            # Cabecera con título + botón autorizar + recargar
            ft.Container(content=ft.Row([
                ft.Icon(ft.Icons.TABLE_CHART, color=C_ACCENT2, size=16),
                ft.Text("Facturas Emitidas", size=12,
                        weight=ft.FontWeight.BOLD, color=C_TEXT),
                ft.Container(expand=True),
                facturas_comp.btn_nc,
                facturas_comp.btn_autorizar,
                ft.IconButton(ft.Icons.REFRESH, icon_color=C_MUTED, tooltip="Recargar",
                              on_click=lambda _: facturas_comp.recargar()),
            ]), padding=ft.Padding.only(bottom=1)),

            # Tabla — altura fija (no expande ni empuja el log)
            ft.Container(
                content=facturas_comp.widget,
                bgcolor=C_CARD, border_radius=10,
                padding=6,
                border=ft.Border.all(1, C_BORDER),
                expand=False),   # ← NO expand

            # Log — altura fija también
            ft.Container(
                content=log_comp.widget,
                bgcolor=C_CARD, border_radius=10,
                padding=12,
                border=ft.Border.all(1, C_BORDER),
                expand=False),   # ← NO expand
        ],
        spacing=12,
        expand=True),
        expand=True, padding=ft.Padding.all(16), bgcolor=C_BG)

    # ── Layout principal ───────────────────────────────────────────────────
    page.add(ft.Column([
        # top_bar,
        ft.Row([
            panel_comp.widget,
            ft.VerticalDivider(width=1, color=C_BORDER),
            right_panel,
        ], expand=True, spacing=0),
    ], spacing=0, expand=True))

    log_comp.log("Sistema inicializado — DB: " + os.path.basename(DB_PATH), "ok")
    log_comp.log("Seleccioná un contribuyente para ver sus comprobantes", "info")


ft.run(main)
