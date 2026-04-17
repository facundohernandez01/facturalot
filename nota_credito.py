"""
nota_credito.py
───────────────
Componente dialog para emitir Notas de Crédito (NC) o Débito (ND)
sobre facturas autorizadas previamente.

Uso desde main.py o facturas_emitidas.py:
    from nota_credito import abrir_dialogo_nc
    abrir_dialogo_nc(page, log_fn, set_status_fn, contribuyente_id,
                     tipos_list, on_emitida)

Lógica:
  - Lista las facturas AUTORIZADAS del contribuyente
  - El usuario elige tipo de NC/ND (A, B, C según la factura original)
  - Emite contra AFIP y guarda en BD
"""
import flet as ft
import threading
from datetime import datetime

from db_manager import get_facturas_autorizadas, get_contribuyente_by_id, save_factura
from ui_shared import (
    C_CARD, C_PANEL, C_ACCENT, C_ACCENT2, C_SUCCESS, C_WARNING,
    C_ERROR, C_TEXT, C_MUTED, C_BORDER,
    card, section_title, generar_pdf_a4,
)

# Mapa: tipo de factura → tipo de NC correspondiente
_NC_TIPO = {1: 3, 6: 8, 11: 13, 2: 3, 7: 8, 12: 13}   # Factura → NC misma letra
_ND_TIPO = {1: 2, 6: 7, 11: 12}                          # Factura → ND misma letra
_LETRA   = {3: "A", 8: "B", 13: "C", 2: "A", 7: "B", 12: "C"}


def abrir_dialogo_nc(page: ft.Page, log_fn, set_status_fn,
                     contribuyente_id: int, tipos_list: list, on_emitida=None):
    """Abre el dialog de Nota de Crédito/Débito."""

    tipos_dict = {t[0]: (t[1], t[2]) for t in tipos_list}
    facturas   = get_facturas_autorizadas(contribuyente_id)

    # ── Controles del diálogo ─────────────────────────────────────────────
    txt_estado = ft.Text("", size=11, color=C_MUTED)
    status_ring = ft.ProgressRing(width=16, height=16, stroke_width=2,
                                   visible=False, color=C_ACCENT)

    dd_tipo_nc = ft.Dropdown(
        label="Tipo de nota",
        options=[ft.dropdown.Option(key="nc", text="Nota de Crédito"),
                 ft.dropdown.Option(key="nd", text="Nota de Débito")],
        value="nc", width=200,
        bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT,
        label_style=ft.TextStyle(color=C_MUTED, size=11),
        text_style=ft.TextStyle(color=C_TEXT, size=11))

    tf_motivo = ft.TextField(
        label="Motivo / Descripción", expand=True, bgcolor=C_PANEL,
        border_color=C_BORDER, color=C_TEXT,
        hint_text="Anulación de factura N° …",
        label_style=ft.TextStyle(color=C_MUTED, size=11))

    tf_importe = ft.TextField(
        label="Importe (dejar vacío = importe original)", width=220,
        bgcolor=C_PANEL, border_color=C_BORDER, color=C_TEXT, hint_text="0.00",
        label_style=ft.TextStyle(color=C_MUTED, size=11))

    # ── Tabla de facturas seleccionables ──────────────────────────────────
    _sel = {"fid": None, "row_original": None}

    tabla_fc = ft.DataTable(
        columns=[
            ft.DataColumn(ft.Text("",         size=10, color=C_ACCENT2)),
            ft.DataColumn(ft.Text("N° Cbte",  size=10, color=C_MUTED)),
            ft.DataColumn(ft.Text("Receptor", size=10, color=C_MUTED)),
            ft.DataColumn(ft.Text("Total",    size=10, color=C_MUTED)),
            ft.DataColumn(ft.Text("Fecha",    size=10, color=C_MUTED)),
            ft.DataColumn(ft.Text("Tipo",     size=10, color=C_MUTED)),
        ],
        rows=[],
        bgcolor=C_CARD, border_radius=6, column_spacing=10,
        data_row_min_height=28, heading_row_color=C_PANEL, divider_thickness=0.3)

    def _build_rows(seleccionado_fid=None):
        tabla_fc.rows.clear()
        for fc in facturas:
            # fc=(id,numero,punto_venta,tipo_cbte,tipo_nombre,tipo_letra,
            #     razon_receptor,cuit_receptor,importe_total,fecha,cae)
            fid  = fc[0]
            pv   = fc[2]; tipo_cbte = fc[3]; letra = fc[5]
            nro  = f"{pv:04d}{letra}{fc[1] or 0:08d}"
            sel  = (fid == seleccionado_fid)
            tabla_fc.rows.append(ft.DataRow(
                selected=sel,
                on_select_change=lambda e, f=fc: _seleccionar(f),
                cells=[
                    ft.DataCell(ft.Icon(
                        ft.Icons.RADIO_BUTTON_ON if sel else ft.Icons.RADIO_BUTTON_OFF,
                        color=C_ACCENT2 if sel else C_MUTED, size=14)),
                    ft.DataCell(ft.Text(nro, size=10, color=C_ACCENT2, font_family="Mono")),
                    ft.DataCell(ft.Text((fc[6] or "CF")[:22], size=10, color=C_MUTED)),
                    ft.DataCell(ft.Text(f"${fc[8]:,.2f}" if fc[8] else "—",
                                        size=10, color=C_ACCENT2)),
                    ft.DataCell(ft.Text(str(fc[9] or "—"), size=10, color=C_MUTED)),
                    ft.DataCell(ft.Text(fc[4] or "—", size=10, color=C_MUTED)),
                ]))

    def _seleccionar(fc):
        _sel["fid"]          = fc[0]
        _sel["row_original"] = fc
        # Sugerir motivo e importe
        pv   = fc[2]; letra = fc[5]; nro = fc[1] or 0
        nro_fmt = f"{pv:04d}{letra}{nro:08d}"
        tf_motivo.value  = f"Anulación de {fc[4]} N° {nro_fmt}"
        tf_importe.value = str(fc[8]) if fc[8] else ""
        txt_estado.value = f"Seleccionada: {nro_fmt} — {fc[6] or 'Consumidor Final'}"
        _build_rows(fc[0])
        page.update()

    _build_rows()

    # ── Botón emitir NC ───────────────────────────────────────────────────
    btn_emitir_nc = ft.Button(
        "Emitir Nota de Crédito/Débito", icon=ft.Icons.SEND,
        bgcolor=C_ACCENT, color="white",
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)))

    def _emitir(e):
        if not _sel["fid"]:
            txt_estado.value = "⛔ Seleccioná una factura primero"
            page.update(); return
        fc      = _sel["row_original"]
        tipo_nc = _NC_TIPO.get(fc[3]) if dd_tipo_nc.value == "nc" else _ND_TIPO.get(fc[3])
        if not tipo_nc:
            txt_estado.value = f"⛔ No hay NC/ND disponible para tipo {fc[3]}"
            page.update(); return

        motivo = tf_motivo.value.strip() or "Nota de crédito"
        try:
            imp = float(tf_importe.value or fc[8] or 0)
        except ValueError:
            txt_estado.value = "⛔ Importe inválido"; page.update(); return

        btn_emitir_nc.disabled = True; status_ring.visible = True
        txt_estado.value = "Conectando con AFIP…"; page.update()
        set_status_fn("Emitiendo nota de crédito/débito…")

        def _task():
            try:
                from wsaa_client import WSAAClient
                from wsfe_client import WSFEClient
                import configwsfe as cfg

                row_e_nc = get_contribuyente_by_id(contribuyente_id)
                cuit_nc  = row_e_nc[1] if row_e_nc else ""
                wsaa = WSAAClient(cuit=cuit_nc); r = wsaa.login()
                if not r["success"]:
                    log_fn(f"Error WSAA: {r['message']}", "error")
                    txt_estado.value = f"Error: {r['message']}"; page.update(); return

                row_e   = row_e_nc   # ya cargado arriba
                cuit_e  = row_e[1] if row_e else ""
                razon_e = row_e[2] if row_e else ""
                dom_e   = row_e[7] if row_e and len(row_e) > 7 else ""
                ib_e    = row_e[8] if row_e and len(row_e) > 8 else ""
                pv      = row_e[4] if row_e else 1

                wsfe = WSFEClient(r["token"], r["sign"])

                txt_estado.value = "Consultando último N°…"; page.update()
                ult = wsfe.get_ultimo_comprobante(pv, tipo_nc)
                if not ult["success"]:
                    log_fn(f"FECompUltimoAutorizado: {ult['message']}", "error")
                    txt_estado.value = f"Error: {ult['message']}"; page.update(); return
                sig = ult["ultimo_nro"] + 1

                # Factura C (tipo 13 NC-C) → IVA 0
                iva_cod = cfg.IVA_0_PORCIENTO if tipo_nc in (13, 12) else (
                    cfg.IVA_21_PORCIENTO if imp > 0 else cfg.IVA_0_PORCIENTO)

                txt_estado.value = f"Enviando N°{sig} a AFIP…"; page.update()
                res = wsfe.emitir_factura({
                    "punto_venta":    pv,
                    "tipo_cbte":      tipo_nc,
                    "concepto":       cfg.CONCEPTO_PRODUCTOS,
                    "tipo_doc":       cfg.DOC_TIPO_CONSUMIDOR_FINAL if not fc[7] else cfg.DOC_TIPO_CUIT,
                    "nro_doc":        0 if not fc[7] else int((fc[7] or "0").replace("-","")),
                    "importe_neto":   round(imp, 2),
                    "iva_porcentaje": iva_cod,
                    "cbte_desde":     sig,
                    # Comprobante asociado — requerido por AFIP para NC/ND
                    "cbte_asoc": {
                        "tipo":        fc[3],       # tipo de la factura original
                        "punto_venta": fc[2],       # punto de venta de la factura original
                        "numero":      fc[1] or 0,  # número de la factura original
                    },
                })
                if not res["success"]:
                    log_fn(f"AFIP rechazó NC: {res['message']}", "error")
                    txt_estado.value = f"Rechazada: {res['message']}"; page.update(); return

                letra_nc = _LETRA.get(tipo_nc, "C")
                t_nombre = tipos_dict.get(tipo_nc, (f"NC {letra_nc}", letra_nc))[0]

                txt_estado.value = "Generando PDF…"; page.update()
                letra_orig = fc[5] or "C"
                nro_orig   = fc[1] or 0
                pv_orig    = fc[2] or 1
                nro_orig_fmt = f"{pv_orig:04d}{letra_orig}{nro_orig:08d}"
                cbte_asoc_desc = f"{fc[4]}  N° {nro_orig_fmt}  CAE: {fc[10] or '—'}"

                pdf_path = generar_pdf_a4({
                    "tipo_letra":    letra_nc,
                    "tipo_nombre":   t_nombre,
                    "tipo_cbte":     tipo_nc,
                    "punto_venta":   pv,
                    "numero":        res["numero"],
                    "fecha":         datetime.now().strftime("%d/%m/%Y"),
                    "cuit_emisor":   cuit_e,
                    "razon_emisor":  razon_e,
                    "domicilio_emisor": dom_e,
                    "numero_ib":     ib_e,
                    "condicion_emisor": row_e[3] if row_e else "",
                    "cuit_receptor": fc[7] or "",
                    "razon_receptor":fc[6] or "Consumidor Final",
                    "importe_neto":  round(imp, 2),
                    "importe_iva":   0.0,
                    "importe_total": round(imp, 2),
                    "cae":           res["cae"],
                    "vencimiento_cae": res["vencimiento_cae"],
                    "cbte_asoc_desc": cbte_asoc_desc,
                    "items": [{"descripcion": motivo, "cantidad": 1,
                               "precio_unit": round(imp, 2), "subtotal": round(imp, 2),
                               "alicuota_iva": "0%"}],
                })

                save_factura({
                    "contribuyente_id": contribuyente_id,
                    "tipo_cbte":  tipo_nc, "punto_venta": pv,
                    "numero":     res["numero"],
                    "fecha":      datetime.now().strftime("%Y-%m-%d"),
                    "cuit_receptor":  fc[7] or "",
                    "razon_receptor": fc[6] or "Consumidor Final",
                    "importe_neto":   round(imp, 2),
                    "importe_iva":    0.0,
                    "importe_total":  round(imp, 2),
                    "cae":            res["cae"],
                    "vencimiento_cae":res["vencimiento_cae"],
                    "estado":         "AUTORIZADA",
                    "pdf_path":       pdf_path,
                    "autorizar":      0,
                })

                nro_fmt = f"{pv:04d}{letra_nc}{res['numero']:08d}"
                log_fn(f"✓ {t_nombre} N°{nro_fmt} CAE={res['cae']}", "ok")
                txt_estado.value = f"✅ Emitida N° {nro_fmt}  CAE: {res['cae']}"
                if on_emitida: on_emitida()
            except Exception as ex:
                log_fn(f"Excepción NC: {ex}", "error")
                import traceback; traceback.print_exc()
                txt_estado.value = f"Error: {ex}"
            finally:
                btn_emitir_nc.disabled = False; status_ring.visible = False
                set_status_fn("", False); page.update()

        threading.Thread(target=_task, daemon=True).start()

    btn_emitir_nc.on_click = _emitir

    # ── Layout del diálogo ────────────────────────────────────────────────
    def _cerrar(e=None):
        dlg.open = False; page.update()

    tabla_scroll = ft.Container(
        content=ft.Column([tabla_fc], scroll=ft.ScrollMode.AUTO, spacing=0),
        height=260, expand=False,
        border=ft.Border.all(1, C_BORDER), border_radius=6)

    contenido = ft.Column([
        ft.Text("Seleccioná la factura sobre la que emitir la nota:",
                size=12, color=C_MUTED),
        tabla_scroll,
        ft.Row([dd_tipo_nc, tf_importe], spacing=8),
        tf_motivo,
        ft.Row([status_ring, txt_estado], spacing=8),
        ft.Divider(height=1, color=C_BORDER),
        ft.Row([btn_emitir_nc,
                ft.TextButton("Cerrar", on_click=_cerrar,
                              style=ft.ButtonStyle(color=C_MUTED))],
               spacing=8),
    ], spacing=10, tight=True)

    dlg = ft.AlertDialog(
        modal=True,
        bgcolor=C_CARD,
        title=ft.Row([
            ft.Icon(ft.Icons.UNDO, color=C_ACCENT, size=20),
            ft.Text("Emitir Nota de Crédito / Débito", size=15,
                    weight=ft.FontWeight.BOLD, color=C_TEXT),
            ft.Container(expand=True),
            ft.IconButton(ft.Icons.CLOSE, icon_color=C_MUTED,
                          icon_size=18, on_click=_cerrar),
        ]),
        content=ft.Container(content=contenido, width=720, height=520),
        actions=[])

    page.overlay.append(dlg)
    dlg.open = True
    page.update()
