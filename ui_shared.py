"""
ui_shared.py
────────────
Constantes de estilo, helpers de UI, generador PDF y parser Excel.
Importado por todos los componentes para mantener consistencia visual.
"""
import os
import flet as ft
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PDF_DIR  = os.path.join(BASE_DIR, "facturas_pdf")
LOG_DIR  = os.path.join(BASE_DIR, "logs")
os.makedirs(PDF_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)

# ── Paleta ─────────────────────────────────────────────────────────────────────
C_BG      = "#12072BC9"; C_PANEL  = "#1D1E1F"; C_CARD   = "#021527"
C_ACCENT  = "#6499C4"; C_ACCENT2= "#D5FAFF"
C_SUCCESS = "#4CAF50"; C_WARNING= "#FF9800"; C_ERROR  = "#F44336"
C_TEXT    = "#E8EDF4"; C_MUTED  = "#7B97B5"; C_BORDER = "#243B55"

# ── Helpers de estilo ──────────────────────────────────────────────────────────
def card(content, padding=16):
    return ft.Container(content=content, bgcolor=C_CARD, border_radius=10,
                        padding=padding, border=ft.Border.all(1, C_BORDER))

def section_title(text, icon=None):
    ctrls = []
    if icon:
        ctrls.append(ft.Icon(icon, color=C_ACCENT, size=16))
    ctrls.append(ft.Text(text, size=12, weight=ft.FontWeight.BOLD, color=C_ACCENT,
                         style=ft.TextStyle(letter_spacing=1.2)))
    return ft.Row(ctrls, spacing=6)

def label_value(label, value, color=C_TEXT):
    return ft.Row([
        ft.Text(f"{label}:", size=12, color=C_MUTED, width=130),
        ft.Text(str(value),  size=12, color=color, weight=ft.FontWeight.W_500),
    ])

def estado_chip(estado: str):
    color = (C_SUCCESS if estado == "AUTORIZADA" else
             C_WARNING  if estado == "PENDIENTE"  else C_ERROR)
    return ft.Container(
        content=ft.Text(estado, size=9, color="white", weight=ft.FontWeight.BOLD),
        bgcolor=color, border_radius=12,
        padding=ft.Padding.symmetric(horizontal=8, vertical=2))

def btn_style_filled(color=None):
    return ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8),
                          bgcolor=color or C_ACCENT, color="white")

def btn_style_outlined(color=None):
    c = color or C_ACCENT2
    return ft.ButtonStyle(color=c, side=ft.BorderSide(1, c),
                          shape=ft.RoundedRectangleBorder(radius=8))


# ── Parser numérico ────────────────────────────────────────────────────────────
def parse_numero(valor) -> float:
    if valor is None: return 0.0
    if isinstance(valor, (int, float)): return float(valor)
    s = str(valor).strip().replace("$", "").replace(" ", "")
    if "," in s and "." in s: s = s.replace(".", "").replace(",", ".")
    elif "," in s: s = s.replace(",", ".")
    try: return float(s) if s else 0.0
    except ValueError: return 0.0


# ── Lector Excel ───────────────────────────────────────────────────────────────
def leer_excel_facturas(path: str) -> list[dict]:
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        raw = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
        headers = [str(h).strip().lower().replace(" ", "_") if h else f"col_{i}"
                   for i, h in enumerate(raw)]
        rows = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not any(v is not None for v in row): continue
            d = {headers[i]: row[i] for i in range(len(headers)) if i < len(row)}
            for campo in ("cantidad", "precio_unit", "importe", "precio", "monto"):
                if campo in d: d[campo] = parse_numero(d[campo])
            rows.append(d)
        return rows
    except Exception as e:
        return [{"error": str(e)}]


# ── Generador PDF A4 ───────────────────────────────────────────────────────────
def generar_pdf_a4(factura_data: dict) -> str:
    """
    Genera un PDF de factura A4.
    factura_data["items"] → lista de dicts con:
        descripcion, cantidad, precio_unit, subtotal, alicuota_iva
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas as rl_canvas

        letra = factura_data.get("tipo_letra", "C")
        pv    = factura_data.get("punto_venta", 1)
        nro   = factura_data.get("numero", 0)
        filepath = os.path.join(PDF_DIR, f"factura_{letra}_{pv:04d}_{nro:08d}.pdf")

        c = rl_canvas.Canvas(filepath, pagesize=A4)
        ancho, alto = A4

        # Cabecera emisor
        c.setFillColorRGB(0.10, 0.18, 0.32)
        c.rect(0, alto - 45*mm, ancho, 45*mm, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1); c.setFont("Helvetica-Bold", 17)
        c.drawString(15*mm, alto - 17*mm, factura_data.get("razon_emisor", "MI EMPRESA S.A."))
        c.setFont("Helvetica", 9)
        c.drawString(15*mm, alto - 24*mm, f"CUIT: {factura_data.get('cuit_emisor', '')}")
        c.drawString(15*mm, alto - 30*mm,
                     f"Domicilio: {factura_data.get('domicilio_emisor', '')}")
        c.drawString(15*mm, alto - 36*mm,
                     f"Cond. IVA: {factura_data.get('condicion_emisor', 'Monotributista')}")
        c.drawString(15*mm, alto - 42*mm,
                     f"IIBB: {factura_data.get('numero_ib', '')}")

        cx = ancho / 2
        c.setStrokeColorRGB(1, 1, 1); c.setLineWidth(2)
        c.rect(cx - 15*mm, alto - 40*mm, 30*mm, 35*mm, fill=0, stroke=1)
        c.setFont("Helvetica-Bold", 36)
        c.drawCentredString(cx, alto - 23*mm, letra)
        c.setFont("Helvetica", 8)
        c.drawCentredString(cx, alto - 38*mm,
                            factura_data.get("tipo_nombre", f"Factura {letra}").upper())

        c.setFont("Helvetica-Bold", 12)
        c.drawRightString(ancho - 15*mm, alto - 18*mm,
                          f"N\u00b0 {pv:04d} - {nro:08d}")
        c.setFont("Helvetica", 10)
        c.drawRightString(ancho - 15*mm, alto - 26*mm,
                          f"Fecha: {factura_data.get('fecha', datetime.now().strftime('%d/%m/%Y'))}")
        c.drawRightString(ancho - 15*mm, alto - 34*mm, f"Punto de Venta: {pv:04d}")

        # Receptor
        y = alto - 60*mm
        # Caja receptora ampliada para incluir condicion_venta y concepto
        c.setFillColorRGB(0.93, 0.95, 0.98)
        c.rect(15*mm, y - 30*mm, ancho - 30*mm, 30*mm, fill=1, stroke=0)
        c.setFillColorRGB(0.10, 0.18, 0.32); c.setFont("Helvetica-Bold", 9)
        c.drawString(17*mm, y - 6*mm, "RECEPTOR")
        c.setFillColorRGB(0, 0, 0); c.setFont("Helvetica", 9)
        c.drawString(17*mm, y - 12*mm,
                     f"Raz\u00f3n Social: {factura_data.get('razon_receptor', 'Consumidor Final')}")
        c.drawString(17*mm, y - 18*mm,
                     f"CUIT/DNI: {factura_data.get('cuit_receptor', '') or 'Consumidor Final'}")
        c.drawString(ancho / 2, y - 12*mm,
                     f"Domicilio: {factura_data.get('domicilio_receptor', '')}")
        c.drawString(ancho / 2, y - 18*mm,
                     f"Cond. IVA: {factura_data.get('condicion_receptor', 'Consumidor Final')}")
        _cond_venta = factura_data.get("condicion_venta", "Contado")
        _concepto_txt = "Productos" if factura_data.get("concepto_afip", 1) == 1 else "Servicios"
        _fecha_cbte = factura_data.get("fecha_cbte", factura_data.get("fecha", ""))
        c.drawString(17*mm, y - 24*mm,
                     f"Cond. de Venta: {_cond_venta}   |   Tipo: {_concepto_txt}")
        c.drawString(ancho / 2, y - 24*mm,
                     f"Fecha Comprobante: {_fecha_cbte}")

        # Items
        y -= 36*mm
        items = factura_data.get("items", [])
        if not items:
            items = [{"descripcion": factura_data.get("descripcion", "Venta de mercanc\u00edas"),
                      "cantidad": 1,
                      "precio_unit": factura_data.get("importe_neto", 0),
                      "subtotal":    factura_data.get("importe_neto", 0),
                      "alicuota_iva": "0%"}]

        c.setFillColorRGB(0.10, 0.18, 0.32)
        c.rect(15*mm, y - 7*mm, ancho - 30*mm, 7*mm, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1); c.setFont("Helvetica-Bold", 8)
        cols = [17*mm, 95*mm, 120*mm, 148*mm, 173*mm]
        for hx, ht in zip(cols, ["Descripci\u00f3n", "Cant.", "Precio Unit.", "IVA %", "Subtotal"]):
            c.drawString(hx, y - 5*mm, ht)
        y -= 7*mm
        c.setFillColorRGB(0, 0, 0); c.setFont("Helvetica", 8)
        for i, item in enumerate(items):
            bg = 0.97 if i % 2 == 0 else 1.0
            c.setFillColorRGB(bg, bg, bg)
            c.rect(15*mm, y - 6*mm, ancho - 30*mm, 6*mm, fill=1, stroke=0)
            c.setFillColorRGB(0, 0, 0)
            c.drawString(cols[0], y - 4*mm, str(item.get("descripcion", ""))[:55])
            c.drawString(cols[1], y - 4*mm, str(item.get("cantidad", 1)))
            c.drawRightString(cols[2] + 22*mm, y - 4*mm, f"${item.get('precio_unit', 0):,.2f}")
            c.drawString(cols[3], y - 4*mm, str(item.get("alicuota_iva", "0%")))
            c.drawRightString(ancho - 15*mm, y - 4*mm, f"${item.get('subtotal', 0):,.2f}")
            y -= 6*mm

        c.setStrokeColorRGB(0.80, 0.85, 0.90); c.setLineWidth(0.5)
        c.line(15*mm, y - 2*mm, ancho - 15*mm, y - 2*mm)
        y -= 8*mm

        # Totales
        neto_v  = float(factura_data.get("importe_neto", 0))
        iva_v   = float(factura_data.get("importe_iva",  0))
        total_v = float(factura_data.get("importe_total", neto_v + iva_v))
        c.setFont("Helvetica", 9)
        for lbl, val in [("Subtotal / Importe Neto:", f"${neto_v:,.2f}"),
                         ("IVA:", f"${iva_v:,.2f}")]:
            c.drawRightString(ancho - 50*mm, y, lbl)
            c.drawRightString(ancho - 15*mm, y, val); y -= 6*mm
        c.setFillColorRGB(0.10, 0.18, 0.32)
        c.rect(ancho - 90*mm, y - 7*mm, 75*mm, 11*mm, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1); c.setFont("Helvetica-Bold", 12)
        c.drawRightString(ancho - 52*mm, y - 3*mm, "TOTAL:")
        c.drawRightString(ancho - 15*mm, y - 3*mm, f"${total_v:,.2f}")
        y -= 14*mm

        # CAE + QR
        cae = factura_data.get("cae", "")
        if cae:
            c.setFillColorRGB(0.93, 0.97, 0.93)
            c.setStrokeColorRGB(0.50, 0.80, 0.50)
            c.rect(15*mm, y - 18*mm, ancho - 30*mm, 18*mm, fill=1, stroke=1)
            c.setFillColorRGB(0.10, 0.40, 0.10); c.setFont("Helvetica-Bold", 9)
            c.drawString(17*mm, y - 7*mm, "CAE (C\u00f3digo de Autorizaci\u00f3n Electr\u00f3nico)")
            c.setFont("Helvetica", 9)
            c.drawString(17*mm, y - 13*mm, f"CAE N\u00b0: {cae}")
            c.drawString(17*mm, y - 18*mm, f"Vencimiento: {factura_data.get('vencimiento_cae','')}")
            try:
                import qrcode, json, base64, io
                from reportlab.lib.utils import ImageReader
                dq = {"ver": 1, "fecha": datetime.now().strftime("%Y-%m-%d"),
                      "cuit": int(factura_data.get("cuit_emisor","0").replace("-","")),
                      "ptoVta": int(pv), "tipoCmp": factura_data.get("tipo_cbte", 11),
                      "nroCmp": int(nro), "importe": round(total_v, 2),
                      "moneda": "PES", "ctz": 1.0, "tipoDocRec": 99, "nroDocRec": 0,
                      "tipoCodAut": "E", "codAut": int(cae)}
                b64 = base64.b64encode(
                    json.dumps(dq, separators=(",", ":")).encode()).decode()
                qr = qrcode.QRCode(version=1,
                                   error_correction=qrcode.constants.ERROR_CORRECT_L,
                                   box_size=4, border=1)
                qr.add_data(f"https://www.afip.gob.ar/fe/qr/?p={b64}")
                qr.make(fit=True)
                buf = io.BytesIO(); qr.make_image().save(buf, "PNG"); buf.seek(0)
                c.drawImage(ImageReader(buf), ancho - 45*mm, y - 18*mm, 25*mm, 25*mm)
            except Exception:
                pass

        # Pie
        c.setFillColorRGB(0.10, 0.18, 0.32)
        c.rect(0, 0, ancho, 12*mm, fill=1, stroke=0)
        c.setFillColorRGB(0.60, 0.70, 0.85); c.setFont("Helvetica", 7)
        c.drawCentredString(ancho / 2, 4*mm,
            f"Comprobante emitido electr\u00f3nicamente \u2014 "
            f"{datetime.now().strftime('%d/%m/%Y %H:%M')} \u2014 AFIP/ARCA")
        c.save()
        return filepath
    except ImportError:
        return ""
