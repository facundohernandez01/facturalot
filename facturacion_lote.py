"""
facturacion_lote.py
───────────────────
Componente de Facturación por Lote.
- Modo genérico: 1 fila Excel = 1 factura
- Modo multi-concepto: columna id_factura agrupa filas en una sola factura
Incluye: concepto AFIP (Productos/Servicios), condición de venta, fecha del comprobante.
"""
import flet as ft
import threading
import os
from datetime import datetime, timedelta
from collections import OrderedDict

from db_manager import get_contribuyente_by_id, save_factura
from ui_shared import (
    C_PANEL, C_CARD, C_ACCENT, C_ACCENT2,
    C_SUCCESS, C_WARNING, C_ERROR, C_TEXT, C_MUTED, C_BORDER,
    card, section_title, generar_pdf_a4, leer_excel_facturas, parse_numero,
)

MAX_DIAS_ATRAS = {1: 5, 2: 10, 3: 10}


class FacturacionLote:
    def __init__(self, page: ft.Page, log_fn, set_status_fn, get_state_fn, recargar_fn):
        self.page       = page
        self.log        = log_fn
        self.set_status = set_status_fn
        self.get_state  = get_state_fn
        self._recargar  = recargar_fn

        self._excel_rows = []

        # ── Controles ─────────────────────────────────────────────────────
        self._sw_multi = ft.Switch(label="Múltiples conceptos por factura",
                                    value=False, active_color=C_ACCENT)
        self._sw_multi.on_change = self._on_modo_change

        self._dd_concepto = ft.Dropdown(
            label="Producto o Servicio", width=200,
            options=[ft.dropdown.Option(key="1", text="Productos"),
                     ft.dropdown.Option(key="2", text="Servicios"),
                     ft.dropdown.Option(key="3", text="Productos y Servicios")],
            value="1", bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11),
            text_style=ft.TextStyle(color=C_TEXT, size=11))
        self._dd_concepto.on_change = self._on_concepto_change

        self._tf_cond_venta = ft.TextField(
            label="Condición de Venta", value="Contado", width=150,
            bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
            label_style=ft.TextStyle(color=C_MUTED, size=11))

        hoy = datetime.now().strftime("%d/%m/%Y")
        self._tf_fecha = ft.TextField(
            label="Fecha Comprobante", value=hoy, width=140,
            bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT, hint_text="DD/MM/AAAA",
            label_style=ft.TextStyle(color=C_MUTED, size=11))
        self._tf_fecha.on_change = lambda e: self._actualizar_info_fecha()
        self._txt_fecha_info = ft.Text("", size=10, color=C_MUTED)

        self._excel_preview  = ft.Column([], spacing=4, scroll=ft.ScrollMode.AUTO)
        self._preview_box    = ft.Container(
            content=self._excel_preview, bgcolor="#0A1520", border_radius=8,
            padding=10, height=140, border=ft.Border.all(1, C_BORDER))
        self._txt_archivo    = ft.Text("Ningún archivo cargado", size=11, color=C_MUTED)
        self._prog           = ft.ProgressBar(value=0, bgcolor=C_BORDER, color=C_ACCENT,
                                               visible=False, expand=True)
        self._txt_prog       = ft.Text("", size=10, color=C_MUTED)
        self._ayuda_col      = ft.Column([], spacing=2)

        self._btn_procesar = ft.Button(
            "Generar PDFs y guardar como PENDIENTE",
            icon=ft.Icons.BATCH_PREDICTION,
            bgcolor="#5C4200", color=C_WARNING, disabled=True,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
            on_click=self._procesar)

        self._actualizar_ayuda()
        self._actualizar_info_fecha()

        self.widget = ft.Column([
            card(ft.Column([
                section_title("IMPORTACIÓN DESDE EXCEL", ft.Icons.UPLOAD_FILE),
                ft.Divider(height=1, color=C_BORDER),
                self._sw_multi,
                ft.Container(content=self._ayuda_col, bgcolor="#0F1E30",
                              border_radius=6, padding=10,
                              border=ft.Border.all(1, C_BORDER)),
                ft.Row([
                    ft.Button("Seleccionar Excel", icon=ft.Icons.FILE_OPEN,
                              bgcolor=C_PANEL, color=C_ACCENT2, on_click=self._seleccionar,
                              style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=6))),
                    ft.Icon(ft.Icons.INSERT_DRIVE_FILE, color=C_MUTED, size=16),
                    self._txt_archivo,
                ], spacing=8),
                self._preview_box,
            ], spacing=8)),
            card(ft.Column([
                section_title("CONDICIONES Y PROCESAMIENTO", ft.Icons.BOLT),
                ft.Divider(height=1, color=C_BORDER),
                ft.Row([self._dd_concepto, self._tf_cond_venta,
                        self._tf_fecha, self._txt_fecha_info],
                       spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Text("Genera PDFs y los guarda como PENDIENTE.\n"
                        "Luego marcá con ✓ en la tabla y presioná 'Autorizar seleccionadas'.",
                        size=10, color=C_WARNING, italic=True),
                ft.Row([self._prog, self._txt_prog], spacing=8),
                self._btn_procesar,
            ], spacing=8)),
        ], spacing=10, expand=True)

    # ── Info fecha ────────────────────────────────────────────────────────
    def _on_concepto_change(self, e):
        self._actualizar_info_fecha()

    def _actualizar_info_fecha(self):
        concepto  = int(self._dd_concepto.value or 1)
        max_dias  = MAX_DIAS_ATRAS.get(concepto, 5)
        hoy       = datetime.now().date()
        min_f     = hoy - timedelta(days=max_dias)
        self._txt_fecha_info.value = f"Máx. {max_dias} días atrás (min: {min_f.strftime('%d/%m/%Y')})"
        self.page.update()

    def _validar_fecha(self):
        concepto = int(self._dd_concepto.value or 1)
        max_dias = MAX_DIAS_ATRAS.get(concepto, 5)
        raw      = self._tf_fecha.value.strip()
        try:
            dt = datetime.strptime(raw, "%d/%m/%Y").date()
        except ValueError:
            return "", "", False, f"Fecha inválida '{raw}'. Usar DD/MM/AAAA"
        hoy = datetime.now().date()
        if dt > hoy:
            return "", "", False, "La fecha no puede ser futura"
        delta = (hoy - dt).days
        if delta > max_dias:
            tipo_txt = "Productos" if concepto == 1 else "Servicios"
            return "", "", False, (
                f"Para {tipo_txt} máximo {max_dias} días atrás. "
                f"Fecha tiene {delta} días de antigüedad.")
        return dt.strftime("%Y%m%d"), dt.strftime("%d/%m/%Y"), True, ""

    # ── Ayuda columnas ────────────────────────────────────────────────────
    def _on_modo_change(self, e):
        self._actualizar_ayuda(); self.page.update()

    def _actualizar_ayuda(self):
        self._ayuda_col.controls.clear()
        if self._sw_multi.value:
            items = [
                ("📋 Modo múltiples conceptos:", C_TEXT, True),
                ("  id_factura  (mismo ID = misma factura)", C_MUTED, False),
                ("  descripcion  •  cantidad  •  precio_unit", C_MUTED, False),
                ("  Opcional: impuesto  •  razon_receptor  •  cuit_receptor", C_MUTED, False),
                ("Filas con el mismo id_factura → una sola factura multi-ítem", C_ACCENT2, False),
            ]
        else:
            items = [
                ("📋 Modo genérico (1 fila = 1 factura):", C_TEXT, True),
                ("  razon_receptor  •  cuit_receptor  •  descripcion", C_MUTED, False),
                ("  cantidad  •  precio_unit", C_MUTED, False),
                ("  Alternativas: precio / importe / monto", C_MUTED, False),
                ("  Opcional: impuesto (otros tributos)", C_MUTED, False),
            ]
        items.append(("Factura C ≤ $10M: receptor automático = Consumidor Final", C_SUCCESS, False))
        for txt, color, bold in items:
            self._ayuda_col.controls.append(
                ft.Text(txt, size=10, color=color,
                        weight=ft.FontWeight.BOLD if bold else ft.FontWeight.NORMAL,
                        font_family="Mono" if any(c in txt for c in ["•","id_","precio_"]) else None))

    # ── Seleccionar Excel ─────────────────────────────────────────────────
    def _seleccionar(self, e):
        import tkinter as tk
        from tkinter import filedialog

        def _dlg():
            root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
            path = filedialog.askopenfilename(
                title="Seleccionar Excel",
                filetypes=[("Excel", "*.xlsx *.xls"), ("Todos", "*.*")])
            root.destroy()
            if not path: return

            self.set_status("Cargando Excel…")
            rows = leer_excel_facturas(path)
            self._txt_archivo.value = os.path.basename(path)

            if rows and "error" in rows[0]:
                self.log(f"Error Excel: {rows[0]['error']}", "error")
                self.set_status("", False); self.page.update(); return

            self._excel_rows = rows
            self._excel_preview.controls = []
            if rows:
                hdrs = list(rows[0].keys())
                self._excel_preview.controls.append(
                    ft.Row([ft.Text(h[:13], size=9, color=C_ACCENT) for h in hdrs[:7]]))
                for row in rows[:5]:
                    self._excel_preview.controls.append(
                        ft.Row([ft.Text(str(v or "")[:13], size=9, color=C_MUTED, width=95)
                                for v in list(row.values())[:7]]))
                if len(rows) > 5:
                    self._excel_preview.controls.append(
                        ft.Text(f"… y {len(rows)-5} filas más", size=9, color=C_MUTED))

            self._btn_procesar.disabled = False
            self.log(f"Excel cargado: {len(rows)} filas", "ok")
            self.set_status("", False); self.page.update()

        threading.Thread(target=_dlg, daemon=True).start()

    # ── Procesar ──────────────────────────────────────────────────────────
    def _procesar(self, e):
        if not self._excel_rows:
            self.log("Sin datos Excel", "warn"); return
        state = self.get_state()
        if not state.get("contribuyente_id"):
            self.log("Seleccione contribuyente antes de procesar", "warn"); return

        fecha_afip, fecha_pdf, ok, msg = self._validar_fecha()
        if not ok:
            self.log(f"⛔ {msg}", "warn"); return

        self._btn_procesar.disabled = True
        self._prog.visible = True; self._prog.value = 0
        self.set_status("Generando PDFs y guardando registros…"); self.page.update()

        row_e       = get_contribuyente_by_id(state["contribuyente_id"])
        cuit_e      = row_e[1] if row_e else ""; razon_e = row_e[2] if row_e else ""
        dom_e       = row_e[7] if row_e and len(row_e) > 7 else ""
        ib_e        = row_e[8] if row_e and len(row_e) > 8 else ""
        modo_multi  = self._sw_multi.value
        concepto_af = int(self._dd_concepto.value or 1)
        cond_venta  = self._tf_cond_venta.value.strip() or "Contado"

        ctx = {"cuit_e": cuit_e, "razon_e": razon_e, "dom_e": dom_e, "ib_e": ib_e,
               "fecha_afip": fecha_afip, "fecha_pdf": fecha_pdf,
               "concepto_af": concepto_af, "cond_venta": cond_venta,
               "state": dict(state)}

        def _run():
            if modo_multi:
                self._generico_multi(self._excel_rows, ctx)
            else:
                self._generico_simple(self._excel_rows, ctx)
            self._btn_procesar.disabled = False
            self.set_status("", False); self._recargar(); self.page.update()

        threading.Thread(target=_run, daemon=True).start()

    # ── Lote simple (1 fila = 1 factura) ─────────────────────────────────
    def _generico_simple(self, rows, ctx):
        total = len(rows); ok = err = omit = 0
        st = ctx["state"]
        for i, row in enumerate(rows):
            fila = i + 2
            try:
                pr_raw = row.get("precio_unit", row.get("precio",
                         row.get("importe", row.get("monto", None))))
                pu = parse_numero(pr_raw); qt = parse_numero(row.get("cantidad", 1)) or 1.0
                if pu <= 0:
                    self.log(f"Fila {fila}: precio=0, omitida", "warn"); omit += 1
                else:
                    neto     = round(pu * qt, 2)
                    iva      = round(neto * 0.21, 2) if st.get("iva_incluido") else 0.0
                    imp_raw  = row.get("impuesto", row.get("tributo", row.get("imp", None)))
                    impuesto = parse_numero(imp_raw)
                    total_i  = round(neto + iva + impuesto, 2)
                    desc     = str(row.get("descripcion", row.get("concepto","Venta")) or "Venta").strip()
                    recep, cuit_r = self._resolver_receptor(row, neto, st)

                    pdf_path = generar_pdf_a4({
                        "tipo_letra":   st["tipo_letra"], "tipo_nombre":  st["tipo_nombre"],
                        "tipo_cbte":    st["tipo_cbte"],  "punto_venta":  st.get("punto_venta", 1),
                        "numero": 0, "fecha": ctx["fecha_pdf"], "fecha_cbte": ctx["fecha_pdf"],
                        "cuit_emisor":  ctx["cuit_e"], "razon_emisor": ctx["razon_e"],
                        "domicilio_emisor": ctx["dom_e"], "numero_ib": ctx["ib_e"],
                        "cuit_receptor": cuit_r, "razon_receptor": recep,
                        "importe_neto": neto, "importe_iva": iva,
                        "importe_tributos": impuesto, "importe_total": total_i, "cae": "",
                        "concepto_afip": ctx["concepto_af"], "condicion_venta": ctx["cond_venta"],
                        "items": [{"descripcion": desc, "cantidad": qt, "precio_unit": pu,
                                   "subtotal": neto,
                                   "alicuota_iva": "21%" if st.get("iva_incluido") else "0%"}],
                    })
                    save_factura({
                        "contribuyente_id": st["contribuyente_id"],
                        "tipo_cbte": st["tipo_cbte"], "punto_venta": st.get("punto_venta", 1),
                        "numero": 0, "fecha": datetime.now().strftime("%Y-%m-%d"),
                        "fecha_cbte": ctx["fecha_pdf"],
                        "cuit_receptor": cuit_r, "razon_receptor": recep,
                        "importe_neto": neto, "importe_iva": iva,
                        "importe_tributos": impuesto, "importe_total": total_i,
                        "cae": "", "vencimiento_cae": "", "estado": "PENDIENTE",
                        "pdf_path": pdf_path, "autorizar": 0,
                        "concepto_afip": ctx["concepto_af"], "condicion_venta": ctx["cond_venta"],
                    })
                    self.log(f"Fila {fila}: OK — {recep} ${total_i:,.2f}", "ok"); ok += 1
            except Exception as ex:
                self.log(f"Fila {fila}: ERROR — {ex}", "error"); err += 1
            self._prog.value = (i+1)/total
            self._txt_prog.value = f"{i+1}/{total} — OK:{ok} Err:{err} Omit:{omit}"
            self.page.update()
        self.log(f"Lote genérico: {ok} OK, {err} errores, {omit} omitidas",
                 "ok" if err==0 and omit==0 else "warn")

    # ── Lote multi-concepto ───────────────────────────────────────────────
    def _generico_multi(self, rows, ctx):
        grupos = OrderedDict()
        for row in rows:
            k = str(row.get("id_factura", row.get("id", "")) or "").strip()
            if not k: self.log(f"Fila sin id_factura — omitida", "warn"); continue
            grupos.setdefault(k, []).append(row)

        total = len(grupos); ok = err = 0
        st    = ctx["state"]
        for g_idx, (fid_key, grupo) in enumerate(grupos.items()):
            label = f"Grupo id={fid_key}"
            try:
                items = []; neto_g = iva_g = imp_g = 0.0
                primera = grupo[0]
                for row in grupo:
                    pr_raw = row.get("precio_unit", row.get("precio",
                             row.get("importe", row.get("monto", None))))
                    pu = parse_numero(pr_raw); qt = parse_numero(row.get("cantidad",1)) or 1.0
                    if pu <= 0: self.log(f"{label}: precio=0, omitida", "warn"); continue
                    desc = str(row.get("descripcion", row.get("concepto","Servicio")) or "Servicio").strip()
                    subt = round(pu * qt, 2)
                    neto_g += subt
                    iva_lin = round(subt * 0.21, 2) if st.get("iva_incluido") else 0.0
                    iva_g  += iva_lin
                    imp_g  += parse_numero(row.get("impuesto", row.get("tributo", row.get("imp", None))))
                    items.append({"descripcion": desc, "cantidad": qt, "precio_unit": pu,
                                   "subtotal": subt,
                                   "alicuota_iva": "21%" if st.get("iva_incluido") else "0%"})
                if not items:
                    self.log(f"{label}: sin ítems, omitido", "warn"); continue

                neto_g = round(neto_g, 2); iva_g = round(iva_g, 2); imp_g = round(imp_g, 2)
                total_g = round(neto_g + iva_g + imp_g, 2)
                recep, cuit_r = self._resolver_receptor(primera, neto_g, st)

                pdf_path = generar_pdf_a4({
                    "tipo_letra":  st["tipo_letra"],  "tipo_nombre": st["tipo_nombre"],
                    "tipo_cbte":   st["tipo_cbte"],   "punto_venta": st.get("punto_venta", 1),
                    "numero": 0, "fecha": ctx["fecha_pdf"], "fecha_cbte": ctx["fecha_pdf"],
                    "cuit_emisor": ctx["cuit_e"], "razon_emisor": ctx["razon_e"],
                    "domicilio_emisor": ctx["dom_e"], "numero_ib": ctx["ib_e"],
                    "cuit_receptor": cuit_r, "razon_receptor": recep,
                    "importe_neto": neto_g, "importe_iva": iva_g,
                    "importe_tributos": imp_g, "importe_total": total_g, "cae": "",
                    "concepto_afip": ctx["concepto_af"], "condicion_venta": ctx["cond_venta"],
                    "items": items,
                })
                save_factura({
                    "contribuyente_id": st["contribuyente_id"],
                    "tipo_cbte": st["tipo_cbte"], "punto_venta": st.get("punto_venta", 1),
                    "numero": 0, "fecha": datetime.now().strftime("%Y-%m-%d"),
                    "fecha_cbte": ctx["fecha_pdf"],
                    "cuit_receptor": cuit_r, "razon_receptor": recep,
                    "importe_neto": neto_g, "importe_iva": iva_g,
                    "importe_tributos": imp_g, "importe_total": total_g,
                    "cae": "", "vencimiento_cae": "", "estado": "PENDIENTE",
                    "pdf_path": pdf_path, "autorizar": 0,
                    "concepto_afip": ctx["concepto_af"], "condicion_venta": ctx["cond_venta"],
                })
                self.log(f"{label}: OK — {recep} ${total_g:,.2f} ({len(items)} ítems)", "ok"); ok += 1
            except Exception as ex:
                self.log(f"{label}: ERROR — {ex}", "error"); err += 1
            self._prog.value = (g_idx+1)/total
            self._txt_prog.value = f"{g_idx+1}/{total} grupos — OK:{ok} Err:{err}"
            self.page.update()
        self.log(f"Lote multi-concepto: {ok} OK, {err} errores",
                 "ok" if err==0 else "warn")

    # ── Helper receptor ───────────────────────────────────────────────────
    def _resolver_receptor(self, row, neto, st):
        if st.get("tipo_cbte") == 11 and neto <= 10_000_000:
            return "Consumidor Final", ""
        recep  = str(row.get("razon_receptor", row.get("razon_social","Consumidor Final")) or "Consumidor Final").strip()
        cuit_r = str(row.get("cuit_receptor", row.get("cuit", "")) or "").strip()
        if recep.lower() in ("consumidor final","cf","0","99",""):
            return "Consumidor Final", ""
        return recep, cuit_r
