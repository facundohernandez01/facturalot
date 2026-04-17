"""
facturas_emitidas.py
────────────────────
Componente tabla de facturas emitidas.

Novedades:
  - Botón "Seleccionar todo" marca todas las PENDIENTE de la página actual
  - Al autorizar, el PDF se regenera con el número real de AFIP, domicilio,
    IIBB, condicion_venta, concepto_afip y fecha_cbte almacenados
  - PDF PENDIENTE usa número 0 (texto "PENDIENTE" en nombre de archivo)

API:
    comp = FacturasEmitidas(page, log_fn, tipos_list)
    comp.widget          → ft.Column
    comp.btn_autorizar   → ft.Button para el header
    comp.recargar(cid)   → recarga filtrando por contribuyente
    comp.set_status_fn(fn)
"""
import flet as ft
import os
import platform
import subprocess
import threading
from datetime import datetime

from db_manager import (
    get_facturas_recientes, set_autorizar_factura,
    get_facturas_para_autorizar, update_factura_autorizada, update_factura_rechazada,
    get_contribuyente_by_id, delete_factura,
)
from ui_shared import (
    C_CARD, C_PANEL, C_ACCENT, C_ACCENT2, C_SUCCESS, C_WARNING,
    C_ERROR, C_MUTED, C_TEXT, C_BORDER, estado_chip, generar_pdf_a4,
)

PAGE_SIZE = 25


class FacturasEmitidas:
    def __init__(self, page: ft.Page, log_fn, tipos_list: list):
        self.page   = page
        self.log    = log_fn
        self._tipos = {t[0]: (t[1], t[2]) for t in tipos_list}   # cod → (nombre, letra)
        self._st    = {"cid": None, "busqueda": "", "pagina": 0,
                       "total": 0, "set_status": lambda *a: None,
                       "estado": ""}   # "" = todos
        # filas actuales (para seleccionar todo)
        self._filas_actuales = []

        # ── Filtros de estado ─────────────────────────────────────────────
        def _mk_filtro(lbl, val, color):
            btn = ft.TextButton(lbl, style=ft.ButtonStyle(color=color))
            btn.on_click = lambda e, v=val, b=btn: self._set_estado(v)
            return btn

        self._btn_f_todos  = _mk_filtro("Todos",      "",           C_MUTED)
        self._btn_f_pend   = _mk_filtro("Pendiente",  "PENDIENTE",  C_WARNING)
        self._btn_f_aut    = _mk_filtro("Autorizada", "AUTORIZADA", C_SUCCESS)
        self._btn_f_rech   = _mk_filtro("Rechazada",  "RECHAZADA",  C_ERROR)
        self._filtro_row   = ft.Row([
            self._btn_f_todos, self._btn_f_pend,
            self._btn_f_aut,   self._btn_f_rech,
        ], spacing=0)

        # ── Buscador ───────────────────────────────────────────────────────
        self._tf_buscar = ft.TextField(
            hint_text="Buscar por N° comprobante, fecha o estado…",
            prefix_icon=ft.Icons.SEARCH,
            bgcolor="#132338", border_color=C_BORDER, focused_border_color=C_ACCENT,
            color=C_TEXT, hint_style=ft.TextStyle(color=C_MUTED, size=10),
            text_size=11, height=36, expand=True,
            on_change=self._on_buscar)

        self._txt_info = ft.Text("", size=10, color=C_MUTED)

        # ── Paginación ─────────────────────────────────────────────────────
        self._btn_prev = ft.IconButton(ft.Icons.CHEVRON_LEFT, icon_color=C_MUTED,
                                       icon_size=16, tooltip="Anterior",
                                       disabled=True, on_click=self._on_prev)
        self._btn_next = ft.IconButton(ft.Icons.CHEVRON_RIGHT, icon_color=C_MUTED,
                                       icon_size=16, tooltip="Siguiente",
                                       disabled=True, on_click=self._on_next)
        self._txt_pag  = ft.Text("", size=10, color=C_MUTED)

        # ── Seleccionar todo ───────────────────────────────────────────────
        self._btn_sel_todo = ft.TextButton(
            "Seleccionar todo", icon=ft.Icons.CHECK_BOX,
            style=ft.ButtonStyle(color=C_ACCENT2),
            on_click=self._seleccionar_todo)
        self._btn_desel_todo = ft.TextButton(
            "Deseleccionar", icon=ft.Icons.CHECK_BOX_OUTLINE_BLANK,
            style=ft.ButtonStyle(color=C_MUTED),
            on_click=self._deseleccionar_todo)

        # ── Tabla ──────────────────────────────────────────────────────────
        self._tabla = ft.DataTable(
            columns=[
                ft.DataColumn(ft.Text("✓",           size=10, color=C_ACCENT2)),
                ft.DataColumn(ft.Text("N° Cbte",     size=10, color=C_MUTED)),
                ft.DataColumn(ft.Text("Receptor",    size=10, color=C_MUTED)),
                ft.DataColumn(ft.Text("Total",       size=10, color=C_MUTED)),
                ft.DataColumn(ft.Text("Estado",      size=10, color=C_MUTED)),
                ft.DataColumn(ft.Text("Fecha",       size=10, color=C_MUTED)),
                ft.DataColumn(ft.Text("PDF",         size=10, color=C_MUTED)),
                ft.DataColumn(ft.Text("🗑",          size=10, color=C_MUTED)),
            ],
            rows=[],
            bgcolor=C_CARD, border_radius=8, column_spacing=8,
            data_row_min_height=30, heading_row_color=C_PANEL, divider_thickness=0.5)

        _tabla_scroll = ft.Container(
            content=ft.Column([self._tabla], scroll=ft.ScrollMode.AUTO, spacing=0),
            height=320, expand=False)

        # ── Botones del header ────────────────────────────────────────────
        self.btn_autorizar = ft.Button(
            "Autorizar seleccionadas en AFIP", icon=ft.Icons.CLOUD_UPLOAD,
            bgcolor="#1A3A1A", color=C_SUCCESS,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
            on_click=self._autorizar_seleccionadas)

        # Botón NC — se conecta desde main.py inyectando la función
        self.btn_nc = ft.OutlinedButton(
            "NC / ND", icon=ft.Icons.UNDO,
            style=ft.ButtonStyle(color=C_ACCENT2, side=ft.BorderSide(1, C_ACCENT2),
                                  shape=ft.RoundedRectangleBorder(radius=8)),
            tooltip="Emitir Nota de Crédito o Débito",
            on_click=self._on_nc_click)
        self._nc_handler = None   # inyectado desde fuera

        self._btn_del_sel = ft.TextButton(
            "Eliminar seleccionadas", icon=ft.Icons.DELETE_SWEEP,
            style=ft.ButtonStyle(color=C_ERROR),
            on_click=self._eliminar_seleccionadas)

        # ── Widget ────────────────────────────────────────────────────────
        self.widget = ft.Column([
            self._filtro_row,
            ft.Row([self._tf_buscar, self._txt_info], spacing=8),
            ft.Row([self._btn_sel_todo, self._btn_desel_todo,
                    ft.Container(expand=True), self._btn_del_sel], spacing=4),
            _tabla_scroll,
            ft.Row([self._btn_prev, self._txt_pag, self._btn_next],
                   spacing=4, alignment=ft.MainAxisAlignment.END),
        ], spacing=6, tight=True)

    def set_nc_handler(self, fn):
        """Inyecta el handler para abrir el diálogo NC."""
        self._nc_handler = fn

    def _on_nc_click(self, e):
        if self._nc_handler:
            self._nc_handler()
        else:
            self.log("NC no disponible: falta contribuyente", "warn")

    def _set_estado(self, val: str):
        self._st["estado"] = val
        self._st["pagina"] = 0
        # Resaltar botón activo
        for btn, bval in [(self._btn_f_todos,""), (self._btn_f_pend,"PENDIENTE"),
                          (self._btn_f_aut,"AUTORIZADA"), (self._btn_f_rech,"RECHAZADA")]:
            btn.style = ft.ButtonStyle(
                color=C_ACCENT if bval == val else C_MUTED,
                bgcolor="#1A2E47" if bval == val else None)
        self._cargar()

    def _eliminar_seleccionadas(self, e):
        """Elimina todas las PENDIENTE/RECHAZADA marcadas en la página actual."""
        eliminadas = 0
        for r in self._filas_actuales:
            if r[5] in ("PENDIENTE", "RECHAZADA") and bool(r[8]):
                delete_factura(r[0]); eliminadas += 1
        if eliminadas:
            self.log(f"{eliminadas} factura(s) eliminada(s)", "warn")
            self._cargar()
        else:
            self.log("Ninguna factura PENDIENTE/RECHAZADA marcada para eliminar", "warn")

    # ── API pública ────────────────────────────────────────────────────────
    def recargar(self, contribuyente_id: int = None):
        if contribuyente_id is not None:
            self._st["cid"]    = contribuyente_id
            self._st["pagina"] = 0
        self._cargar()

    def set_status_fn(self, fn):
        self._st["set_status"] = fn

    # ── Carga síncrona ────────────────────────────────────────────────────
    # SQLite es local y rápido — no necesita thread.
    # Thread separado en Flet 0.84 causa que page.update() no propague.
    def _cargar(self):
        if not self._st["cid"]:
            self._tabla.rows = []
            self._filas_actuales = []
            self._txt_info.value = "Seleccioná un contribuyente para ver sus comprobantes"
            self._txt_pag.value  = ""
            self._btn_prev.disabled = self._btn_next.disabled = True
            self.page.update(); return

        todas = get_facturas_recientes(
            contribuyente_id=self._st["cid"],
            busqueda=self._st["busqueda"],
            estado=self._st.get("estado", ""))

        self._st["total"] = len(todas)
        total_pags = max(1, (len(todas) + PAGE_SIZE - 1) // PAGE_SIZE)
        self._st["pagina"] = min(self._st["pagina"], total_pags - 1)
        inicio = self._st["pagina"] * PAGE_SIZE
        filas  = todas[inicio: inicio + PAGE_SIZE]
        self._filas_actuales = filas

        self._tabla.rows = []
        for r in filas:
            # r=(id,razon_social,tipo_nombre,numero,importe_total,estado,fecha,cae,
            #    autorizar,punto_venta,tipo_cbte,pdf_path,cuit_receptor,razon_receptor)
            fid     = r[0]
            es_pend = (r[5] == "PENDIENTE")
            es_rech = (r[5] == "RECHAZADA")
            t_inf   = self._tipos.get(r[10], ("?", "?"))
            if es_pend and (r[3] is None or r[3] == 0):
                nro_fmt = f"{r[9] or 1:04d}{t_inf[1]}  PENDIENTE"
            else:
                nro_fmt = f"{r[9] or 1:04d}{t_inf[1]}{r[3] or 0:08d}"
            receptor = (r[13] or "Consumidor Final")[:26]
            pdf_path = r[11] or ""

            self._tabla.rows.append(ft.DataRow(cells=[
                ft.DataCell(ft.Checkbox(
                    value=bool(r[8]), disabled=not es_pend, active_color=C_ACCENT2,
                    on_change=lambda e, f=fid: set_autorizar_factura(
                        f, 1 if e.control.value else 0))),
                ft.DataCell(ft.Text(nro_fmt, size=10,
                                    color=C_WARNING if es_pend and r[3] in (None, 0)
                                    else C_ACCENT2, font_family="Mono")),
                ft.DataCell(ft.Text(receptor, size=10, color=C_MUTED)),
                ft.DataCell(ft.Text(f"${r[4]:,.2f}" if r[4] else "—",
                                    size=10, color=C_ACCENT2)),
                ft.DataCell(estado_chip(r[5] or "PENDIENTE")),
                ft.DataCell(ft.Text(str(r[6] or "—"), size=10, color=C_MUTED)),
                ft.DataCell(ft.IconButton(
                    icon=ft.Icons.PICTURE_AS_PDF,
                    icon_color=C_ACCENT2 if pdf_path else C_MUTED,
                    icon_size=16, tooltip="Abrir PDF",
                    disabled=not bool(pdf_path),
                    on_click=lambda e, p=pdf_path: self._abrir_pdf(p))),
                ft.DataCell(ft.IconButton(
                    icon=ft.Icons.DELETE_OUTLINE,
                    icon_color=C_ERROR if (es_pend or es_rech) else C_MUTED,
                    icon_size=16, tooltip="Eliminar",
                    disabled=not (es_pend or es_rech),
                    on_click=lambda e, f=fid: self._confirmar_eliminar(f))),
            ]))

        n = len(todas)
        self._txt_info.value = f"{n} comprobante{'s' if n != 1 else ''}"
        self._txt_pag.value  = f"Pág {self._st['pagina']+1} / {total_pags}"
        self._btn_prev.disabled = (self._st["pagina"] == 0)
        self._btn_next.disabled = (self._st["pagina"] >= total_pags - 1)
        self.page.update()

    # ── Seleccionar todo / deseleccionar ───────────────────────────────────
    def _seleccionar_todo(self, e):
        """Marca como autorizar=1 todas las PENDIENTE de la página actual."""
        marcadas = 0
        for r in self._filas_actuales:
            if r[5] == "PENDIENTE":
                set_autorizar_factura(r[0], 1)
                marcadas += 1
        self.log(f"Seleccionadas {marcadas} facturas PENDIENTE para autorizar", "ok")
        self._cargar()

    def _deseleccionar_todo(self, e):
        """Desmarca todas las PENDIENTE de la página actual."""
        for r in self._filas_actuales:
            if r[5] == "PENDIENTE":
                set_autorizar_factura(r[0], 0)
        self.log("Facturas deseleccionadas", "info")
        self._cargar()

    # ── Eliminar factura ──────────────────────────────────────────────────
    def _confirmar_eliminar(self, fid: int):
        def _ok(e):
            dlg.open = False; self.page.update()
            delete_factura(fid)
            self.log(f"Factura id={fid} eliminada", "warn")
            self._cargar()
        def _cancel(e):
            dlg.open = False; self.page.update()
        dlg = ft.AlertDialog(
            modal=True,
            title=ft.Text("Eliminar factura", color="#E8EDF4",
                          weight=ft.FontWeight.BOLD, size=14),
            content=ft.Text(f"¿Eliminar la factura id={fid}? Esta acción no se puede deshacer.",
                            size=12, color="#7B97B5"),
            actions=[
                ft.TextButton("Eliminar", on_click=_ok,
                              style=ft.ButtonStyle(color="#F44336")),
                ft.TextButton("Cancelar", on_click=_cancel,
                              style=ft.ButtonStyle(color="#7B97B5")),
            ],
            bgcolor="#1A2E47")
        self.page.overlay.append(dlg); dlg.open=True; self.page.update()

    # ── PDF local ──────────────────────────────────────────────────────────
    def _abrir_pdf(self, path: str):
        if not path or not os.path.exists(path):
            self.log("PDF no encontrado: " + (path or "—"), "warn"); return
        try:
            if platform.system() == "Windows": os.startfile(path)
            elif platform.system() == "Darwin": subprocess.run(["open", path])
            else: subprocess.run(["xdg-open", path])
        except Exception as ex:
            self.log(f"Error abriendo PDF: {ex}", "error")

    # ── Eventos paginación ─────────────────────────────────────────────────
    def _on_buscar(self, e):
        self._st["busqueda"] = self._tf_buscar.value or ""
        self._st["pagina"]   = 0
        self._cargar()

    def _on_prev(self, e):
        self._st["pagina"] = max(0, self._st["pagina"] - 1)
        self._cargar()

    def _on_next(self, e):
        total_pags = max(1, (self._st["total"] + PAGE_SIZE - 1) // PAGE_SIZE)
        self._st["pagina"] = min(self._st["pagina"] + 1, total_pags - 1)
        self._cargar()

    # ── Autorizar seleccionadas ────────────────────────────────────────────
    def _autorizar_seleccionadas(self, e):
        pendientes = get_facturas_para_autorizar()
        if not pendientes:
            self.log("No hay facturas marcadas para autorizar", "warn"); return
        self.btn_autorizar.disabled = True
        self._st["set_status"](f"Autorizando {len(pendientes)} facturas…")

        def _auto():
            ok = err = 0
            por_contrib: dict = {}
            for p in pendientes:
                por_contrib.setdefault(p[1], []).append(p)

            for cid, facturas in por_contrib.items():
                try:
                    from wsaa_client import WSAAClient
                    from wsfe_client import WSFEClient
                    import configwsfe as cfg

                    self.log(f"Autenticando contribuyente id={cid}…")
                    # Usar certificados del contribuyente específico
                    cuit_contrib = facturas[0][10] if facturas and len(facturas[0]) > 10 else ""
                    wsaa = WSAAClient(cuit=cuit_contrib); r = wsaa.login()
                    if not r["success"]:
                        for f in facturas:
                            update_factura_rechazada(f[0], r["message"]); err += 1
                        continue

                    wsfe = WSFEClient(r["token"], r["sign"])
                    for p in facturas:
                        fid = p[0]
                        try:
                            pv_p   = p[3]; tipo_p = p[2]
                            self._st["set_status"](f"id={fid}: consultando N° siguiente…")
                            ult = wsfe.get_ultimo_comprobante(pv_p, tipo_p)
                            if not ult["success"]:
                                raise Exception(f"FECompUltimoAutorizado: {ult['message']}")
                            sig = ult["ultimo_nro"] + 1
                            self.log(
                                f"id={fid} PV={pv_p} tipo={tipo_p}: "
                                f"último={ult['ultimo_nro']} → N°{sig}", "info")

                            cuit_rec  = (p[7] or "").strip().replace("-", "")
                            razon_rec = (p[8] or "").strip().lower()
                            es_cf     = (cuit_rec == "" and
                                         razon_rec in ("consumidor final","cf",""))
                            doc_tipo  = cfg.DOC_TIPO_CONSUMIDOR_FINAL if es_cf else cfg.DOC_TIPO_CUIT
                            doc_nro   = 0 if es_cf else int(cuit_rec or "0")

                            imp_trib    = p[12] if len(p) > 12 else 0.0
                            concepto_af = p[18] if len(p) > 18 else 1
                            # Factura C → nunca discrimina IVA
                            iva_cod = cfg.IVA_0_PORCIENTO if tipo_p == 11 else (
                                cfg.IVA_21_PORCIENTO if p[5] > 0 else cfg.IVA_0_PORCIENTO)

                            self.log(
                                f"id={fid} neto={p[4]} iva={p[5]} trib={imp_trib} "
                                f"total={p[6]} receptor={'CF' if es_cf else cuit_rec}", "info")

                            self._st["set_status"](f"id={fid}: enviando N°{sig} a AFIP…")
                            res = wsfe.emitir_factura({
                                "punto_venta":      pv_p,
                                "tipo_cbte":        tipo_p,
                                "concepto":         concepto_af,
                                "tipo_doc":         doc_tipo,
                                "nro_doc":          doc_nro,
                                "importe_neto":     p[4],
                                "iva_porcentaje":   iva_cod,
                                "importe_tributos": imp_trib,
                                "cbte_desde":       sig,
                            })

                            if res["success"]:
                                dbg  = res.get("debug", {})
                                t_inf = self._tipos.get(tipo_p, ("", "C"))

                                # Datos del contribuyente (columnas extendidas)
                                dom_e   = p[15] if len(p) > 15 else ""
                                ib_e    = p[16] if len(p) > 16 else ""
                                cond_iv = p[17] if len(p) > 17 else "Monotributista"
                                cond_v  = p[19] if len(p) > 19 else "Contado"
                                fch_c   = p[20] if len(p) > 20 else ""

                                # ── PDF con número real de AFIP ────────────
                                fecha_pdf = (fch_c or datetime.now().strftime("%d/%m/%Y"))
                                pdf_d = {
                                    "tipo_cbte":       tipo_p,
                                    "tipo_letra":      t_inf[1],
                                    "tipo_nombre":     t_inf[0],
                                    "punto_venta":     pv_p,
                                    "numero":          res["numero"],   # ← número REAL
                                    "fecha":           fecha_pdf,
                                    "fecha_cbte":      fecha_pdf,
                                    "cuit_emisor":     p[10],
                                    "razon_emisor":    p[11],
                                    "domicilio_emisor":dom_e,
                                    "numero_ib":       ib_e,
                                    "condicion_emisor":cond_iv,
                                    "cuit_receptor":   p[7] or "",
                                    "razon_receptor":  p[8] or "Consumidor Final",
                                    "importe_neto":    dbg.get("neto",  p[4]),
                                    "importe_iva":     dbg.get("iva",   p[5]),
                                    "importe_total":   dbg.get("total", p[6]),
                                    "cae":             res["cae"],
                                    "vencimiento_cae": res["vencimiento_cae"],
                                    "concepto_afip":   concepto_af,
                                    "condicion_venta": cond_v,
                                }
                                new_pdf = generar_pdf_a4(pdf_d)
                                update_factura_autorizada(
                                    fid, res["numero"], res["cae"],
                                    res["vencimiento_cae"], new_pdf)
                                self.log(
                                    f"id={fid} ✓ N°{res['numero']} CAE={res['cae']}", "ok")
                                ok += 1
                            else:
                                dbg = res.get("debug", {})
                                update_factura_rechazada(fid, res["message"])
                                self.log(f"id={fid} ❌ {res['message']}", "error")
                                if dbg: self.log(f"   debug: {dbg}", "error")
                                err += 1
                        except Exception as ex:
                            import traceback
                            update_factura_rechazada(fid, str(ex))
                            self.log(f"id={fid} EXCEPCIÓN: {ex}", "error")
                            self.log(traceback.format_exc(), "error"); err += 1
                except Exception as ex:
                    self.log(f"Error contrib id={cid}: {ex}", "error")
                    for f in facturas: err += 1

            self.log(f"Autorización: {ok} OK, {err} errores",
                     "ok" if err == 0 else "warn")
            self.btn_autorizar.disabled = False
            self._st["set_status"]("", False)
            self.recargar(); self.page.update()

        threading.Thread(target=_auto, daemon=True).start()
