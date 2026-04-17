"""
facturacion_unit.py
───────────────────
Componente de Factura Individual.
Soporta múltiples líneas, selección de concepto AFIP (Productos/Servicios),
condición de venta, fecha del comprobante con validación de días hacia atrás.

Uso:
    from facturacion_unit import FacturacionUnit
    comp = FacturacionUnit(page, log_fn, set_status_fn, get_state_fn, recargar_fn)
    comp.widget  → ft.Column para embeber
    comp.get_pdf_data() → datos para generar PDF de prueba
"""
import flet as ft
import threading
import os
import subprocess
import platform
from datetime import datetime, timedelta

from db_manager import get_contribuyente_by_id, save_factura
from ui_shared import (
    C_PANEL, C_CARD, C_ACCENT, C_ACCENT2,
    C_WARNING, C_ERROR, C_TEXT, C_MUTED, C_BORDER,
    card, section_title, generar_pdf_a4,
)

# Días máximos hacia atrás por tipo de concepto
MAX_DIAS_ATRAS = {1: 5, 2: 10, 3: 10}  # 1=Productos, 2=Servicios, 3=Mixto


class FacturacionUnit:
    def __init__(self, page: ft.Page, log_fn, set_status_fn, get_state_fn, recargar_fn):
        self.page        = page
        self.log         = log_fn
        self.set_status  = set_status_fn
        self.get_state   = get_state_fn   # → dict con contribuyente_id, tipo_cbte, etc.
        self._recargar   = recargar_fn

        self._lineas     = []
        self._lineas_col = ft.Column([], spacing=6)

        self._txt_neto  = ft.Text("$0.00", size=13, color=C_TEXT,    weight=ft.FontWeight.W_500)
        self._txt_iva   = ft.Text("$0.00", size=13, color=C_MUTED)
        self._txt_total = ft.Text("$0.00", size=17, color=C_ACCENT2, weight=ft.FontWeight.BOLD)

        # ── Receptor ──────────────────────────────────────────────────────
        self._tf_rec_cuit  = ft.TextField(
            label="CUIT Receptor", width=190, bgcolor=C_PANEL,
            border_color=C_BORDER, color=C_TEXT,
            hint_text="Vacío = Consumidor Final",
            label_style=ft.TextStyle(color=C_MUTED, size=11))
        self._tf_rec_razon = ft.TextField(
            label="Razón Social Receptor", expand=True,
            bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            hint_text="Consumidor Final",
            label_style=ft.TextStyle(color=C_MUTED, size=11))

        # ── Condiciones ───────────────────────────────────────────────────
        self._dd_concepto = ft.Dropdown(
            label="Producto o Servicio", width=200,
            options=[
                ft.dropdown.Option(key="1", text="Productos"),
                ft.dropdown.Option(key="2", text="Servicios"),
                ft.dropdown.Option(key="3", text="Productos y Servicios"),
            ],
            value="1", bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11),
            text_style=ft.TextStyle(color=C_TEXT, size=11))

        self._tf_cond_venta = ft.TextField(
            label="Condición de Venta", value="Contado", width=160,
            bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11))

        hoy = datetime.now().strftime("%d/%m/%Y")
        self._tf_fecha = ft.TextField(
            label="Fecha Comprobante", value=hoy, width=150,
            bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            hint_text="DD/MM/AAAA",
            label_style=ft.TextStyle(color=C_MUTED, size=11))
        self._txt_fecha_info = ft.Text("", size=10, color=C_MUTED)

        self._dd_concepto.on_change = self._on_concepto_change
        self._tf_fecha.on_change    = self._on_fecha_change

        # ── Botones ───────────────────────────────────────────────────────
        self._status_ring = ft.ProgressRing(width=18, height=18, stroke_width=2,
                                             visible=False, color=C_ACCENT)
        self._btn_emitir  = ft.Button("EMITIR FACTURA", icon=ft.Icons.SEND,
                                       bgcolor=C_ACCENT, color="white",
                                       style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
                                       on_click=self._emitir)
        btn_pdf = ft.OutlinedButton("Solo PDF", icon=ft.Icons.PICTURE_AS_PDF,
                                     style=ft.ButtonStyle(color=C_ACCENT2,
                                         side=ft.BorderSide(1, C_ACCENT2),
                                         shape=ft.RoundedRectangleBorder(radius=8)),
                                     on_click=self._solo_pdf)
        btn_add = ft.TextButton("+ Agregar línea", icon=ft.Icons.ADD,
                                 style=ft.ButtonStyle(color=C_ACCENT2),
                                 on_click=lambda e: self._agregar_linea())

        self._agregar_linea()  # primera línea

        self.widget = ft.Column([
            card(ft.Column([
                section_title("RECEPTOR", ft.Icons.PERSON),
                ft.Divider(height=1, color=C_BORDER),
                ft.Row([self._tf_rec_cuit, self._tf_rec_razon], spacing=8),
            ], spacing=8)),
            card(ft.Column([
                section_title("CONDICIONES", ft.Icons.SETTINGS),
                ft.Divider(height=1, color=C_BORDER),
                ft.Row([self._dd_concepto, self._tf_cond_venta,
                        self._tf_fecha, self._txt_fecha_info], spacing=8,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ], spacing=8)),
            card(ft.Column([
                section_title("DETALLE DE LA FACTURA", ft.Icons.LIST_ALT),
                ft.Divider(height=1, color=C_BORDER),
                self._lineas_col,
                btn_add,
                ft.Divider(height=1, color=C_BORDER),
                ft.Row([
                    ft.Column([ft.Text("Neto",  size=10, color=C_MUTED), self._txt_neto]),
                    ft.Column([ft.Text("IVA",   size=10, color=C_MUTED), self._txt_iva]),
                    ft.VerticalDivider(color=C_BORDER),
                    ft.Column([ft.Text("TOTAL", size=10, color=C_MUTED), self._txt_total],
                               horizontal_alignment=ft.CrossAxisAlignment.END, expand=True),
                ], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ], spacing=8)),
            ft.Row([
                ft.Row([self._status_ring, self._btn_emitir], spacing=6, expand=True),
                btn_pdf,
            ], spacing=8),
        ], spacing=10, expand=True)

        self._actualizar_info_fecha()

    # ── Líneas de detalle ─────────────────────────────────────────────────
    def _agregar_linea(self):
        state = self.get_state()
        iva_default = "21" if state.get("iva_incluido") else "0"

        tf_desc   = ft.TextField(label="Descripción", expand=True, bgcolor=C_PANEL,
                                  border_color=C_BORDER, color=C_TEXT,
                                  hint_text="Venta de mercaderías",
                                  label_style=ft.TextStyle(color=C_MUTED, size=10))
        tf_cant   = ft.TextField(label="Cant.", value="1", width=58, bgcolor=C_PANEL,
                                  border_color=C_BORDER, color=C_TEXT,
                                  label_style=ft.TextStyle(color=C_MUTED, size=10))
        tf_precio = ft.TextField(label="Precio", width=98, bgcolor=C_PANEL,
                                  border_color=C_BORDER, color=C_TEXT, hint_text="0.00",
                                  label_style=ft.TextStyle(color=C_MUTED, size=10))
        tf_iva    = ft.TextField(label="IVA %", value=iva_default, width=58, bgcolor=C_PANEL,
                                  border_color=C_BORDER, color=C_TEXT,
                                  label_style=ft.TextStyle(color=C_MUTED, size=10))

        linea = {"desc": tf_desc, "cant": tf_cant, "precio": tf_precio, "iva": tf_iva}
        self._lineas.append(linea)
        tf_cant.on_change   = lambda e: self._recalcular()
        tf_precio.on_change = lambda e: self._recalcular()
        tf_iva.on_change    = lambda e: self._recalcular()

        btn_del = ft.IconButton(ft.Icons.REMOVE_CIRCLE_OUTLINE, icon_color=C_ERROR,
                                 icon_size=16, tooltip="Eliminar línea",
                                 on_click=lambda e, li=linea: self._eliminar_linea(li))

        row = ft.Row([tf_desc, tf_cant, tf_precio, tf_iva, btn_del], spacing=6)
        linea["row"] = row
        self._lineas_col.controls.append(row)
        self.page.update()

    def _eliminar_linea(self, linea):
        if len(self._lineas) <= 1: return
        self._lineas.remove(linea)
        self._lineas_col.controls.remove(linea["row"])
        self._recalcular()

    def _recalcular(self):
        neto = iva = 0.0
        for li in self._lineas:
            try:
                pu  = float(li["precio"].value or 0)
                qt  = float(li["cant"].value or 1)
                ivp = float(li["iva"].value or 0)
                subt = round(pu * qt, 2)
                neto += subt
                iva  += round(subt * ivp / 100, 2)
            except Exception: pass
        iva   = round(iva, 2)
        total = round(neto + iva, 2)
        self._txt_neto.value  = f"${neto:,.2f}"
        self._txt_iva.value   = f"${iva:,.2f}"
        self._txt_total.value = f"${total:,.2f}"
        st = self.get_state()
        st.update({"importe_neto": neto, "importe_iva": iva, "importe_total": total})
        self.page.update()

    # ── Fecha y concepto ──────────────────────────────────────────────────
    def _on_concepto_change(self, e):
        self._actualizar_info_fecha()

    def _on_fecha_change(self, e):
        self._actualizar_info_fecha()

    def _actualizar_info_fecha(self):
        concepto = int(self._dd_concepto.value or 1)
        max_dias = MAX_DIAS_ATRAS.get(concepto, 5)
        hoy      = datetime.now().date()
        min_fecha = hoy - timedelta(days=max_dias)
        self._txt_fecha_info.value = (
            f"Máx. {max_dias} días atrás (min: {min_fecha.strftime('%d/%m/%Y')})")
        self.page.update()

    def _validar_fecha(self) -> tuple:
        """Retorna (fecha_str_AFIP, fecha_str_pdf, ok, mensaje)"""
        concepto  = int(self._dd_concepto.value or 1)
        max_dias  = MAX_DIAS_ATRAS.get(concepto, 5)
        raw       = self._tf_fecha.value.strip()
        try:
            dt = datetime.strptime(raw, "%d/%m/%Y").date()
        except ValueError:
            return "", "", False, f"Fecha inválida '{raw}'. Usar DD/MM/AAAA"
        hoy = datetime.now().date()
        if dt > hoy:
            return "", "", False, "La fecha no puede ser futura"
        delta = (hoy - dt).days
        if delta > max_dias:
            return "", "", False, (
                f"Para {'Productos' if concepto==1 else 'Servicios'} máximo "
                f"{max_dias} días atrás. Fecha elegida tiene {delta} días de antigüedad.")
        return dt.strftime("%Y%m%d"), dt.strftime("%d/%m/%Y"), True, ""

    def _build_items(self):
        items = []
        for li in self._lineas:
            try:
                desc    = (li["desc"].value or "Venta").strip()
                cant    = float(li["cant"].value or 1)
                precio  = float(li["precio"].value or 0)
                iva_pct = float(li["iva"].value or 0)
                if precio <= 0: continue
                subt = round(cant * precio, 2)
                items.append({"descripcion": desc, "cantidad": cant,
                               "precio_unit": precio, "subtotal": subt,
                               "alicuota_iva": f"{iva_pct:.0f}%"})
            except Exception: pass
        return items

    # ── Emitir ────────────────────────────────────────────────────────────
    def _emitir(self, e):
        state = self.get_state()
        if not state.get("contribuyente_id"):
            self.log("Seleccione un contribuyente primero", "warn"); return
        if not state.get("tipo_cbte"):
            self.log("Seleccione tipo de comprobante", "warn"); return
        if state.get("importe_neto", 0) <= 0:
            self.log("⛔ Importe neto es 0.", "warn"); return

        fecha_afip, fecha_pdf, fecha_ok, fecha_msg = self._validar_fecha()
        if not fecha_ok:
            self.log(f"⛔ {fecha_msg}", "warn"); return

        items = self._build_items()
        if not items:
            self.log("⛔ No hay líneas de detalle válidas.", "warn"); return

        concepto_afip = int(self._dd_concepto.value or 1)
        cond_venta    = self._tf_cond_venta.value.strip() or "Contado"

        self._btn_emitir.disabled = True; self._status_ring.visible = True
        self.set_status("Autenticando con AFIP…")

        st = dict(state)

        def _task():
            try:
                from wsaa_client import WSAAClient
                from wsfe_client import WSFEClient
                import configwsfe as cfg

                cuit_e_local = row_e[1] if row_e else ""
                wsaa = WSAAClient(cuit=cuit_e_local); r = wsaa.login()
                if not r["success"]:
                    self.log(f"Error WSAA: {r['message']}", "error"); return

                wsfe    = WSFEClient(r["token"], r["sign"])
                row_e   = get_contribuyente_by_id(st["contribuyente_id"])
                cuit_e  = row_e[1] if row_e else ""
                razon_e = row_e[2] if row_e else ""
                dom_e   = row_e[7] if row_e and len(row_e) > 7 else ""
                ib_e    = row_e[8] if row_e and len(row_e) > 8 else ""

                pv        = st.get("punto_venta", 1)
                tipo_cbte = st["tipo_cbte"]

                self.set_status("Consultando último comprobante AFIP…")
                ultimo = wsfe.get_ultimo_comprobante(pv, tipo_cbte)
                if not ultimo["success"]:
                    self.log(f"Error FECompUltimoAutorizado: {ultimo['message']}", "error"); return
                siguiente = ultimo["ultimo_nro"] + 1
                self.log(f"Último AFIP: {ultimo['ultimo_nro']} → N° {siguiente}", "info")

                iva_p = cfg.IVA_0_PORCIENTO if tipo_cbte == 11 else (
                    cfg.IVA_21_PORCIENTO if st.get("iva_incluido") else cfg.IVA_0_PORCIENTO)

                self.set_status(f"Enviando factura N° {siguiente} a AFIP…")
                res = wsfe.emitir_factura({
                    "punto_venta":    pv,
                    "tipo_cbte":      tipo_cbte,
                    "concepto":       concepto_afip,
                    "tipo_doc":       cfg.DOC_TIPO_CONSUMIDOR_FINAL,
                    "nro_doc":        0,
                    "importe_neto":   st.get("importe_neto", 0),
                    "iva_porcentaje": iva_p,
                    "cbte_desde":     siguiente,
                    "fecha_cbte":     fecha_afip,
                })
                if not res["success"]:
                    self.log(f"AFIP rechazó: {res['message']}", "error"); return

                self.log(f"✓ Factura {res['numero']} autorizada — CAE {res['cae']}", "ok")
                self.set_status("Generando PDF…")
                pdf_path = generar_pdf_a4({
                    "tipo_letra":    st["tipo_letra"],
                    "tipo_nombre":   st["tipo_nombre"],
                    "tipo_cbte":     tipo_cbte,
                    "punto_venta":   pv,
                    "numero":        res["numero"],
                    "fecha":         fecha_pdf,
                    "fecha_cbte":    fecha_pdf,
                    "cuit_emisor":   cuit_e,
                    "razon_emisor":  razon_e,
                    "domicilio_emisor": dom_e,
                    "numero_ib":     ib_e,
                    "condicion_emisor": row_e[3] if row_e else "",
                    "cuit_receptor": self._tf_rec_cuit.value.strip(),
                    "razon_receptor":self._tf_rec_razon.value.strip() or "Consumidor Final",
                    "importe_neto":  st.get("importe_neto", 0),
                    "importe_iva":   st.get("importe_iva", 0),
                    "importe_total": st.get("importe_total", 0),
                    "cae":           res["cae"],
                    "vencimiento_cae":res["vencimiento_cae"],
                    "concepto_afip": concepto_afip,
                    "condicion_venta": cond_venta,
                    "items":         items,
                })
                save_factura({
                    "contribuyente_id": st["contribuyente_id"],
                    "tipo_cbte":  tipo_cbte, "punto_venta": pv,
                    "numero":     res["numero"],
                    "fecha":      datetime.now().strftime("%Y-%m-%d"),
                    "fecha_cbte": fecha_pdf,
                    "cuit_receptor":  self._tf_rec_cuit.value.strip(),
                    "razon_receptor": self._tf_rec_razon.value.strip() or "Consumidor Final",
                    "importe_neto":   st.get("importe_neto", 0),
                    "importe_iva":    st.get("importe_iva", 0),
                    "importe_total":  st.get("importe_total", 0),
                    "cae":            res["cae"],
                    "vencimiento_cae":res["vencimiento_cae"],
                    "estado":         "AUTORIZADA",
                    "pdf_path":       pdf_path,
                    "autorizar":      0,
                    "concepto_afip":  concepto_afip,
                    "condicion_venta":cond_venta,
                })
                self._recargar()
            except Exception as ex:
                self.log(f"Excepción: {ex}", "error")
                import traceback; traceback.print_exc()
            finally:
                self._btn_emitir.disabled = False
                self._status_ring.visible = False
                self.set_status("", False); self.page.update()

        threading.Thread(target=_task, daemon=True).start()

    # ── Solo PDF ──────────────────────────────────────────────────────────
    def _solo_pdf(self, e):
        state = self.get_state()
        row_e = get_contribuyente_by_id(state.get("contribuyente_id") or 0)
        items = self._build_items()
        if not items:
            items = [{"descripcion":"Venta","cantidad":1,"precio_unit":0,
                       "subtotal":0,"alicuota_iva":"0%"}]
        _, fecha_pdf, ok, _ = self._validar_fecha()
        if not ok: fecha_pdf = datetime.now().strftime("%d/%m/%Y")

        path = generar_pdf_a4({
            "tipo_letra":    state["tipo_letra"],
            "tipo_nombre":   state["tipo_nombre"],
            "tipo_cbte":     state["tipo_cbte"],
            "punto_venta":   state.get("punto_venta", 1),
            "numero":        99999999,
            "fecha":         fecha_pdf,
            "fecha_cbte":    fecha_pdf,
            "cuit_emisor":   row_e[1] if row_e else "",
            "razon_emisor":  row_e[2] if row_e else "",
            "domicilio_emisor": row_e[7] if row_e and len(row_e)>7 else "",
            "numero_ib":     row_e[8] if row_e and len(row_e)>8 else "",
            "condicion_emisor": row_e[3] if row_e else "",
            "cuit_receptor": self._tf_rec_cuit.value.strip(),
            "razon_receptor":self._tf_rec_razon.value.strip() or "Consumidor Final",
            "importe_neto":  state.get("importe_neto", 0),
            "importe_iva":   state.get("importe_iva", 0),
            "importe_total": state.get("importe_total", 0),
            "cae": "",
            "concepto_afip": int(self._dd_concepto.value or 1),
            "condicion_venta": self._tf_cond_venta.value.strip() or "Contado",
            "items":         items,
        })
        self.log(f"PDF de prueba: {path}", "ok")
        try:
            if platform.system() == "Windows": os.startfile(path)
            elif platform.system() == "Darwin": subprocess.run(["open", path])
            else: subprocess.run(["xdg-open", path])
        except Exception: pass
