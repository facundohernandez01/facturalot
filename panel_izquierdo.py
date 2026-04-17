"""
panel_izquierdo.py
──────────────────
Orquestador del panel izquierdo.
Instancia Contribuyentes, FacturacionUnit y FacturacionLote.
"""
import flet as ft
from ui_shared import (
    C_BG, C_PANEL, C_ACCENT, C_ACCENT2, C_TEXT, C_MUTED, C_BORDER,
    card, section_title,
)
from contribuyentes import Contribuyentes
from facturacion_unit import FacturacionUnit
from facturacion_lote import FacturacionLote


class PanelIzquierdo:
    def __init__(self, page: ft.Page, log_fn, set_status_fn,
                 tipos_list: list,
                 on_contribuyente_seleccionado,
                 recargar_tabla_fn):
        self.page       = page
        self.log        = log_fn
        self.set_status = set_status_fn
        self.tipos      = tipos_list

        self.state = {
            "contribuyente_id": None,
            "punto_venta":      1,
            "tipo_cbte":        11,
            "tipo_letra":       "C",
            "tipo_nombre":      "Factura C",
            "iva_incluido":     False,
            "importe_neto":     0,
            "importe_iva":      0,
            "importe_total":    0,
        }

        def on_cid(cid):
            self.state["contribuyente_id"] = cid
            for r in self._contrib._todos:
                if r[0] == cid:
                    self.state["punto_venta"] = r[4]; break
            on_contribuyente_seleccionado(cid)

        self._contrib = Contribuyentes(page, log_fn, on_cid)

        self._unit = FacturacionUnit(
            page, log_fn, set_status_fn,
            lambda: self.state,
            recargar_tabla_fn)

        self._lote = FacturacionLote(
            page, log_fn, set_status_fn,
            lambda: self.state,
            recargar_tabla_fn)

        s_tipo = self._build_tipo_comprobante()
        s_tabs = self._build_tabs()

        self.widget = ft.Container(
            content=ft.Column([
                ft.Container(content=ft.Row([
                    ft.Icon(ft.Icons.RECEIPT_LONG, color=C_ACCENT2, size=22),
                    ft.Text("Nueva Factura", size=16,
                            weight=ft.FontWeight.BOLD, color=C_TEXT),
                ], spacing=8), padding=ft.Padding.only(bottom=4)),
                self._contrib.widget,
                ft.Divider(height=1, color=C_BORDER),
                s_tipo,
                ft.Divider(height=1, color=C_BORDER),
                s_tabs,
            ], spacing=10, scroll=ft.ScrollMode.AUTO, expand=True),
            width=540, padding=ft.Padding.all(16), bgcolor=C_BG)

    def _build_tipo_comprobante(self):
        self._tipo_desc = ft.Text("Factura C — Sin IVA discriminado", size=11, color=C_MUTED)

        self._dd_tipo = ft.Dropdown(
            label="Tipo de Comprobante", hint_text="Seleccionar tipo…",
            options=[ft.dropdown.Option(key=str(r[0]), text=f"{r[0]:02d}  {r[1]}")
                     for r in self.tipos],
            value="11",
            bgcolor=C_PANEL, border_color=C_BORDER, focused_border_color=C_ACCENT,
            color=C_TEXT, label_style=ft.TextStyle(color=C_MUTED, size=11),
            text_style=ft.TextStyle(color=C_TEXT, size=12))
        self._dd_tipo.on_select = self._on_tipo_change

        self.state.update({"tipo_cbte": 11, "tipo_letra": "C",
                           "tipo_nombre": "Factura C", "iva_incluido": False})

        # Guardar referencias directas al Text y Container del badge.
        # Mutar .value y .bgcolor directamente es lo que Flet 0.84 detecta
        # correctamente en page.update() — NO reemplazar nodos.
        self._badge_txt = ft.Text("C", size=28, weight=ft.FontWeight.BOLD, color="white")
        self._badge_ctr = ft.Container(
            content=self._badge_txt,
            bgcolor=C_ACCENT, border_radius=8, width=52, height=52,
            alignment=ft.alignment.Alignment(0, 0))

        return card(ft.Column([
            section_title("TIPO DE COMPROBANTE", ft.Icons.DESCRIPTION),
            ft.Divider(height=1, color=C_BORDER),
            ft.Row([
                self._badge_ctr,
                ft.Column([self._dd_tipo, self._tipo_desc], spacing=4, expand=True),
            ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ], spacing=10))

    def _on_tipo_change(self, e):
        try:
            codigo = int(self._dd_tipo.value or 11)
        except (ValueError, TypeError):
            return
        for r in self.tipos:
            if r[0] == codigo:
                self.state.update({"tipo_cbte": codigo, "tipo_letra": r[2],
                                    "tipo_nombre": r[1], "iva_incluido": bool(r[3])})
                nueva_letra = r[2]
                nuevo_color = ("#1565C0" if nueva_letra == "A" else
                               "#2E7D32" if nueva_letra == "B" else
                               "#6A1B9A" if nueva_letra == "C" else "#E65100")
                # Mutar propiedades existentes — NO reemplazar nodos.
                # page.update() serializa las propiedades cambiadas de todo el árbol.
                self._badge_txt.value    = nueva_letra
                self._badge_ctr.bgcolor  = nuevo_color
                self._tipo_desc.value    = (
                    f"{r[1]}  —  "
                    f"{'IVA discriminado' if r[3] else 'Sin IVA discriminado'}")
                self.log(f"Tipo: {r[1]} (código {codigo})")
                if nueva_letra == "A":
                    self.log("⚠ Factura A requiere IVA discriminado.", "warn")
                break
        self.page.update()

    def _build_tabs(self):
        cont_ind  = ft.Container(content=self._unit.widget,
                                  padding=ft.Padding.only(top=10), visible=True, expand=True)
        cont_lote = ft.Container(content=self._lote.widget,
                                  padding=ft.Padding.only(top=10), visible=False, expand=True)

        _ta = ft.ButtonStyle(bgcolor=C_ACCENT, color="white",
                             shape=ft.RoundedRectangleBorder(radius=0),
                             padding=ft.Padding.symmetric(horizontal=16, vertical=10))
        _ti = ft.ButtonStyle(bgcolor=C_PANEL, color=C_MUTED,
                             shape=ft.RoundedRectangleBorder(radius=0),
                             padding=ft.Padding.symmetric(horizontal=16, vertical=10))
        btn_i = ft.Button("🧾 Factura Individual",   style=_ta)
        btn_l = ft.Button("📦 Facturación por Lote", style=_ti)

        def _si(e=None):
            cont_ind.visible = True; cont_lote.visible = False
            btn_i.style = _ta; btn_l.style = _ti; self.page.update()
        def _sl(e=None):
            cont_ind.visible = False; cont_lote.visible = True
            btn_i.style = _ti; btn_l.style = _ta; self.page.update()

        btn_i.on_click = _si; btn_l.on_click = _sl

        tab_bar = ft.Container(
            content=ft.Row([btn_i, btn_l], spacing=0),
            border=ft.Border.all(1, C_BORDER), border_radius=6,
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS)

        return ft.Column([tab_bar, cont_ind, cont_lote], expand=True, spacing=0)
