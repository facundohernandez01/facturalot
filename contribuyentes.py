"""
contribuyentes.py
─────────────────
Componente ABM de contribuyentes.
Incluye: búsqueda, detalle, alta (CUIT, razón, condición IVA, PV, domicilio, IIBB),
edición, desactivación y gestión de certificados.

Índices retornados por get_contribuyentes():
  r[0]=id  r[1]=cuit  r[2]=razon  r[3]=condicion  r[4]=pv
  r[5]=cert_path  r[6]=key_path  r[7]=domicilio  r[8]=numero_ib
"""
import flet as ft
from db_manager import (
    get_contribuyentes, get_contribuyente_by_id,
    save_contribuyente, update_contribuyente, desactivar_contribuyente,
)
from ui_shared import (
    C_BG, C_PANEL, C_CARD, C_ACCENT, C_ACCENT2,
    C_SUCCESS, C_WARNING, C_ERROR, C_TEXT, C_MUTED, C_BORDER,
    card, section_title, label_value,
)


class Contribuyentes:
    """
    Uso:
        comp = Contribuyentes(page, log_fn, on_seleccionado)
        # on_seleccionado(cid: int) se llama cuando el usuario elige uno
        panel.widget  → ft.Widget para embeber
        panel.reload()→ recargar lista
    """
    def __init__(self, page: ft.Page, log_fn, on_seleccionado):
        self.page   = page
        self.log    = log_fn
        self._on_sel = on_seleccionado
        self._todos  = get_contribuyentes()
        self._state_cid = None

        self._tf_buscar = ft.TextField(
            label="Buscar por razón social o CUIT…",
            prefix_icon=ft.Icons.SEARCH,
            bgcolor=C_PANEL, border_color=C_BORDER, focused_border_color=C_ACCENT,
            color=C_TEXT, label_style=ft.TextStyle(color=C_MUTED, size=11),
            cursor_color=C_ACCENT)
        self._tf_buscar.on_change = lambda e: self._render_lista(self._tf_buscar.value or "")
        self._tf_buscar.on_focus  = lambda e: self._render_lista(self._tf_buscar.value or "")

        self._c_lista     = ft.Column([], spacing=2, scroll=ft.ScrollMode.AUTO)
        self._c_lista_box = ft.Container(
            content=self._c_lista, bgcolor=C_PANEL, border_radius=6,
            border=ft.Border.all(1, C_BORDER), padding=4, height=130, visible=False)
        self._c_detail = ft.Column([], spacing=4)

        # ── Formulario alta ────────────────────────────────────────────────
        tf = lambda lbl, w: ft.TextField(
            label=lbl, width=w, bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11))

        self._tf_nc   = tf("CUIT", 160)
        self._tf_nr   = tf("Razón Social", 240)
        self._tf_ndom = tf("Domicilio", 300)
        self._tf_nib  = tf("N° Ing. Brutos", 150)
        self._tf_npv  = ft.TextField(label="Punto de Venta", value="1", width=110,
                                      bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
                                      label_style=ft.TextStyle(color=C_MUTED, size=11))
        self._dd_nc   = ft.Dropdown(
            label="Condición IVA", width=200,
            options=[ft.dropdown.Option(x) for x in
                     ["Monotributista","Responsable Inscripto","Exento","Consumidor Final"]],
            value="Monotributista", bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11),
            text_style=ft.TextStyle(color=C_TEXT, size=11))

        self.widget = card(ft.Column([
            section_title("CONTRIBUYENTE EMISOR", ft.Icons.BUSINESS),
            ft.Divider(height=1, color=C_BORDER),
            self._tf_buscar,
            self._c_lista_box,
            ft.Container(content=self._c_detail, padding=ft.Padding.only(top=4)),
            ft.ExpansionTile(
                title=ft.Text("+ Agregar nuevo contribuyente", size=11, color=C_ACCENT),
                collapsed_text_color=C_ACCENT, text_color=C_ACCENT,
                icon_color=C_MUTED, bgcolor=C_CARD,
                controls=[ft.Column([
                    ft.Row([self._tf_nc, self._tf_npv, self._dd_nc], spacing=6),
                    self._tf_nr,
                    ft.Row([self._tf_ndom, self._tf_nib], spacing=6),
                    ft.Row([
                        ft.Button("Guardar", icon=ft.Icons.SAVE,
                                  bgcolor=C_ACCENT, color="white", on_click=self._guardar_nuevo,
                                  style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6))),
                        ft.OutlinedButton("Guardar y gestionar certificado",
                                          icon=ft.Icons.SECURITY,
                                          style=ft.ButtonStyle(color=C_ACCENT2,
                                              side=ft.BorderSide(1, C_ACCENT2),
                                              shape=ft.RoundedRectangleBorder(radius=6)),
                                          on_click=self._guardar_y_cert),
                    ], spacing=8),
                ], spacing=6)]),
        ], spacing=10))

    # ── API pública ────────────────────────────────────────────────────────
    def reload(self):
        self._todos = get_contribuyentes()

    def get_current_cid(self):
        return self._state_cid

    # ── Internos ───────────────────────────────────────────────────────────
    def _render_lista(self, query=""):
        q = query.strip().lower()
        self._c_lista.controls.clear()
        filtrados = ([r for r in self._todos if q in r[2].lower() or q in r[1].lower()]
                     if q else self._todos)
        for r in filtrados[:20]:
            def _sel(ev, row=r):
                self._state_cid = row[0]
                self._tf_buscar.value   = f"{row[2]}  —  {row[1]}"
                self._c_lista_box.visible = False
                self._show_detail(row)
                self.log(f"Contribuyente: {row[2]} ({row[1]})")
                self._on_sel(row[0])
                self.page.update()
            self._c_lista.controls.append(
                ft.Container(
                    content=ft.Row([
                        ft.Icon(ft.Icons.PERSON_OUTLINE, color=C_MUTED, size=14),
                        ft.Column([
                            ft.Text(r[2], size=11, color=C_TEXT, weight=ft.FontWeight.W_500),
                            ft.Text(r[1], size=10, color=C_MUTED),
                        ], spacing=1),
                    ], spacing=8),
                    padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                    border_radius=4, on_click=_sel,
                    on_hover=lambda ev: setattr(ev.control, "bgcolor",
                        C_CARD if ev.data == "true" else "transparent")))
        self._c_lista_box.visible = bool(self._c_lista.controls)
        self.page.update()

    def _show_detail(self, row):
        has_cert = bool(row[5])
        self._c_detail.controls = [
            label_value("CUIT",           row[1]),
            label_value("Razón Social",   row[2]),
            label_value("Condición IVA",  row[3]),
            label_value("Punto de Venta", row[4]),
            label_value("Domicilio",      row[7] if len(row) > 7 else ""),
            label_value("IIBB",           row[8] if len(row) > 8 else ""),
            label_value("Certificado",
                "✅ Configurado" if has_cert else "⚠️ Sin certificado",
                C_SUCCESS if has_cert else C_WARNING),
            ft.Row([
                ft.OutlinedButton("✏️ Editar",
                    style=ft.ButtonStyle(color=C_ACCENT, side=ft.BorderSide(1, C_ACCENT),
                                         shape=ft.RoundedRectangleBorder(radius=6)),
                    on_click=lambda _, r=row: self._open_editor(r)),
                ft.OutlinedButton("🔐 Gestionar Certificado",
                    style=ft.ButtonStyle(color=C_ACCENT2, side=ft.BorderSide(1, C_ACCENT2),
                                         shape=ft.RoundedRectangleBorder(radius=6)),
                    on_click=lambda _, r=row: self._open_cert(r[1], r[2])),
            ], spacing=8),
        ]

    def _guardar_nuevo(self, e):
        cuit  = self._tf_nc.value.strip().replace("-", "")
        razon = self._tf_nr.value.strip()
        if not cuit or not razon:
            self.log("CUIT y Razón Social son obligatorios", "warn"); return
        save_contribuyente(cuit, razon, self._dd_nc.value,
                           int(self._tf_npv.value or 1),
                           domicilio=self._tf_ndom.value.strip(),
                           numero_ib=self._tf_nib.value.strip())
        self.reload()
        self.log(f"Contribuyente guardado: {razon} ({cuit})", "ok")
        self._tf_nc.value = ""; self._tf_nr.value = ""
        self._tf_ndom.value = ""; self._tf_nib.value = ""
        self.page.update()

    def _guardar_y_cert(self, e):
        cuit  = self._tf_nc.value.strip().replace("-", "")
        razon = self._tf_nr.value.strip()
        if not cuit or not razon:
            self.log("CUIT y Razón Social son obligatorios", "warn"); return
        save_contribuyente(cuit, razon, self._dd_nc.value,
                           int(self._tf_npv.value or 1),
                           domicilio=self._tf_ndom.value.strip(),
                           numero_ib=self._tf_nib.value.strip())
        self.reload()
        self.log(f"Contribuyente guardado. Abriendo cert…", "ok")
        self._tf_nc.value = ""; self._tf_nr.value = ""
        self._tf_ndom.value = ""; self._tf_nib.value = ""
        self._open_cert(cuit, razon); self.page.update()

    def _open_cert(self, cuit, razon):
        from afip_gui_flet import build_cert_manager
        content = build_cert_manager(self.page, cuit=cuit, razon=razon)
        def _close(e=None): dlg.open=False; self.page.update(); self.reload()
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Row([
                ft.Icon(ft.Icons.SECURITY, color=C_ACCENT, size=20),
                ft.Text(f"Certificado — {razon}", size=14, weight=ft.FontWeight.BOLD),
                ft.Container(expand=True),
                ft.IconButton(ft.Icons.CLOSE, icon_color=C_MUTED, icon_size=18, on_click=_close),
            ]),
            content=ft.Container(content=content, width=600, height=560),
            actions=[], bgcolor=C_CARD)
        self.page.overlay.append(dlg); dlg.open=True; self.page.update()

    def _open_editor(self, row):
        tf = lambda lbl, val, w: ft.TextField(
            label=lbl, value=val, width=w, bgcolor=C_PANEL,
            border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11))

        tf_ec   = tf("CUIT",          row[1], 160)
        tf_er   = tf("Razón Social",  row[2], 260)
        tf_edom = tf("Domicilio",     row[7] if len(row)>7 else "", 300)
        tf_eib  = tf("N° Ing. Brutos",row[8] if len(row)>8 else "", 150)
        tf_epv  = tf("Punto de Venta",str(row[4]), 110)
        dd_ec   = ft.Dropdown(label="Condición IVA", value=row[3], width=200,
            options=[ft.dropdown.Option(x) for x in
                     ["Monotributista","Responsable Inscripto","Exento","Consumidor Final"]],
            bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11),
            text_style=ft.TextStyle(color=C_TEXT, size=11))

        def _close(e=None): dlg.open=False; self.page.update()

        def _save(e):
            cuit=tf_ec.value.strip().replace("-",""); razon=tf_er.value.strip()
            if not cuit or not razon: return
            update_contribuyente(row[0], cuit, razon, dd_ec.value,
                                 int(tf_epv.value or 1),
                                 domicilio=tf_edom.value.strip(),
                                 numero_ib=tf_eib.value.strip())
            self.reload()
            self.log(f"Contribuyente actualizado: {razon} ({cuit})", "ok")
            _close()
            if self._state_cid == row[0]:
                self._tf_buscar.value = f"{razon}  —  {cuit}"
                r_u = get_contribuyente_by_id(row[0])
                if r_u: self._show_detail(r_u)
            self.page.update()

        def _deact(e):
            desactivar_contribuyente(row[0])
            self.reload()
            self.log(f"Contribuyente eliminado (id={row[0]})", "warn")
            if self._state_cid == row[0]:
                self._state_cid = None
                self._tf_buscar.value = ""; self._c_detail.controls = []
            _close(); self.page.update()

        dlg = ft.AlertDialog(
            modal=True, bgcolor=C_CARD,
            title=ft.Text(f"Editar: {row[2]}", size=14, weight=ft.FontWeight.BOLD, color=C_TEXT),
            content=ft.Column([
                ft.Row([tf_ec, tf_epv, dd_ec], spacing=6),
                tf_er,
                ft.Row([tf_edom, tf_eib], spacing=6),
            ], spacing=10, tight=True),
            actions=[
                ft.TextButton("Guardar",  on_click=_save,  style=ft.ButtonStyle(color=C_ACCENT)),
                ft.TextButton("Eliminar", on_click=_deact, style=ft.ButtonStyle(color=C_ERROR)),
                ft.TextButton("Cancelar", on_click=_close, style=ft.ButtonStyle(color=C_MUTED)),
            ])
        self.page.overlay.append(dlg); dlg.open=True; self.page.update()
