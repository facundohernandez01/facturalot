"""
db_manager.py
─────────────
Capa de acceso a datos compartida entre:
  - facturacion_manager_ui.py  (emisión de facturas)
  - afip_gui_flet.py           (gestión de certificados)

La base de datos se crea en el mismo directorio que este archivo.
"""
import sqlite3
import os
from datetime import datetime

# ─── Ruta única compartida ────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(BASE_DIR, "facturacion.db")


# ─── Inicialización ───────────────────────────────────────────────────────────
def init_db():
    """Crea todas las tablas si no existen y carga datos semilla."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS tipos_comprobante (
            id           INTEGER PRIMARY KEY,
            codigo       INTEGER UNIQUE NOT NULL,
            nombre       TEXT    NOT NULL,
            letra        TEXT    NOT NULL,
            iva_incluido INTEGER DEFAULT 1,
            activo       INTEGER DEFAULT 1
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS contribuyentes (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            cuit          TEXT UNIQUE NOT NULL,
            razon_social  TEXT NOT NULL,
            condicion_iva TEXT DEFAULT 'Monotributista',
            punto_venta   INTEGER DEFAULT 1,
            cert_path     TEXT DEFAULT '',
            key_path      TEXT DEFAULT '',
            domicilio     TEXT DEFAULT '',
            numero_ib     TEXT DEFAULT '',
            activo        INTEGER DEFAULT 1
        )
    """)

    # Migraciones no destructivas contribuyentes
    for col, default in [("cert_path","''"),("key_path","''"),
                         ("domicilio","''"),("numero_ib","''")]:
        try:
            cur.execute(f"ALTER TABLE contribuyentes ADD COLUMN {col} TEXT DEFAULT {default}")
        except sqlite3.OperationalError:
            pass

    cur.execute("""
        CREATE TABLE IF NOT EXISTS facturas_emitidas (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            contribuyente_id INTEGER,
            tipo_cbte        INTEGER,
            punto_venta      INTEGER,
            numero           INTEGER,
            fecha            TEXT,
            cuit_receptor    TEXT,
            razon_receptor   TEXT,
            importe_neto     REAL,
            importe_iva      REAL,
            importe_total    REAL,
            cae              TEXT,
            vencimiento_cae  TEXT,
            estado           TEXT DEFAULT 'PENDIENTE',
            pdf_path         TEXT,
            autorizar        INTEGER DEFAULT 0,   -- 1 = marcada para autorizar en AFIP
            created_at       TEXT DEFAULT (datetime('now','localtime'))
        )
    """)

    # Migraciones no destructivas facturas_emitidas
    for _col, _def in [
        ("autorizar",        "INTEGER DEFAULT 0"),
        ("importe_tributos", "REAL DEFAULT 0.0"),
        ("concepto_afip",    "INTEGER DEFAULT 1"),
        ("condicion_venta",  "TEXT DEFAULT 'Contado'"),
        ("fecha_cbte",       "TEXT DEFAULT ''"),
    ]:
        try:
            cur.execute(f"ALTER TABLE facturas_emitidas ADD COLUMN {_col} {_def}")
        except sqlite3.OperationalError:
            pass

    # ── Seed tipos de comprobante ─────────────────────────────────────────
    tipos = [
        (1,  "Factura A",               "A", 1),
        (2,  "Nota de Débito A",        "A", 1),
        (3,  "Nota de Crédito A",       "A", 1),
        (6,  "Factura B",               "B", 1),
        (7,  "Nota de Débito B",        "B", 1),
        (8,  "Nota de Crédito B",       "B", 1),
        (11, "Factura C",               "C", 0),
        (12, "Nota de Débito C",        "C", 0),
        (13, "Nota de Crédito C",       "C", 0),
        (19, "Factura E (Exportación)", "E", 0),
        (51, "Factura M",               "M", 1),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO tipos_comprobante (codigo, nombre, letra, iva_incluido) VALUES (?,?,?,?)",
        tipos
    )

    # ── Seed contribuyentes de ejemplo ────────────────────────────────────
    contribs = [
        ("20341165537", "Juan García",        "Monotributista",      1),
        ("27373827938", "María López S.R.L.", "Responsable Inscripto", 2),
        ("30712345678", "Empresa Demo S.A.",  "Responsable Inscripto", 1),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO contribuyentes (cuit, razon_social, condicion_iva, punto_venta) VALUES (?,?,?,?)",
        contribs
    )

    con.commit()
    con.close()


# ─── Tipos de comprobante ─────────────────────────────────────────────────────
def get_tipos_comprobante() -> list[tuple]:
    """Retorna (codigo, nombre, letra, iva_incluido) de los tipos activos."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        SELECT codigo, nombre, letra, iva_incluido
        FROM tipos_comprobante
        WHERE activo = 1
        ORDER BY codigo
    """)
    rows = cur.fetchall()
    con.close()
    return rows


# ─── Contribuyentes ───────────────────────────────────────────────────────────
def get_contribuyentes() -> list[tuple]:
    """Retorna (id, cuit, razon_social, condicion_iva, punto_venta,
               cert_path, key_path, domicilio, numero_ib)."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        SELECT id, cuit, razon_social, condicion_iva, punto_venta,
               COALESCE(cert_path,''), COALESCE(key_path,''),
               COALESCE(domicilio,''), COALESCE(numero_ib,'')
        FROM contribuyentes
        WHERE activo = 1
        ORDER BY razon_social
    """)
    rows = cur.fetchall()
    con.close()
    return rows


def get_contribuyente_by_id(cid: int) -> tuple | None:
    """Retorna un contribuyente por su id, o None si no existe."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        SELECT id, cuit, razon_social, condicion_iva, punto_venta,
               COALESCE(cert_path,''), COALESCE(key_path,''),
               COALESCE(domicilio,''), COALESCE(numero_ib,'')
        FROM contribuyentes WHERE id = ?
    """, (cid,))
    row = cur.fetchone()
    con.close()
    return row


def save_contribuyente(cuit: str, razon: str, condicion: str, punto_venta: int,
                       cert_path: str = "", key_path: str = "",
                       domicilio: str = "", numero_ib: str = "") -> int:
    """Inserta o actualiza un contribuyente. Retorna su id."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        INSERT INTO contribuyentes
            (cuit, razon_social, condicion_iva, punto_venta, cert_path, key_path, domicilio, numero_ib)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(cuit) DO UPDATE SET
            razon_social  = excluded.razon_social,
            condicion_iva = excluded.condicion_iva,
            punto_venta   = excluded.punto_venta,
            cert_path     = CASE WHEN excluded.cert_path != '' THEN excluded.cert_path ELSE cert_path END,
            key_path      = CASE WHEN excluded.key_path  != '' THEN excluded.key_path  ELSE key_path  END,
            domicilio     = CASE WHEN excluded.domicilio != ''  THEN excluded.domicilio  ELSE domicilio END,
            numero_ib     = CASE WHEN excluded.numero_ib != ''  THEN excluded.numero_ib  ELSE numero_ib END
    """, (cuit, razon, condicion, punto_venta, cert_path, key_path, domicilio, numero_ib))
    cid = cur.lastrowid
    con.commit()
    con.close()
    return cid


def update_contribuyente(cid: int, cuit: str, razon: str, condicion: str,
                         punto_venta: int, cert_path: str = "", key_path: str = "",
                         domicilio: str = "", numero_ib: str = ""):
    """Actualiza todos los campos de un contribuyente existente por id."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        UPDATE contribuyentes
        SET cuit = ?, razon_social = ?, condicion_iva = ?, punto_venta = ?,
            cert_path = CASE WHEN ? != '' THEN ? ELSE cert_path END,
            key_path  = CASE WHEN ? != '' THEN ? ELSE key_path  END,
            domicilio = CASE WHEN ? != '' THEN ? ELSE domicilio END,
            numero_ib = CASE WHEN ? != '' THEN ? ELSE numero_ib END
        WHERE id = ?
    """, (cuit, razon, condicion, punto_venta,
          cert_path, cert_path, key_path, key_path,
          domicilio, domicilio, numero_ib, numero_ib, cid))
    con.commit()
    con.close()


def update_cert_paths(cuit: str, cert_path: str, key_path: str):
    """Actualiza solo las rutas de certificado para un CUIT dado.
    Llamado desde afip_gui_flet al importar un certificado."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        UPDATE contribuyentes
        SET cert_path = CASE WHEN ? != '' THEN ? ELSE cert_path END,
            key_path  = CASE WHEN ? != '' THEN ? ELSE key_path  END
        WHERE cuit = ?
    """, (cert_path, cert_path, key_path, key_path, cuit))
    con.commit()
    con.close()


def desactivar_contribuyente(cid: int):
    """Soft-delete: marca activo=0."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("UPDATE contribuyentes SET activo = 0 WHERE id = ?", (cid,))
    con.commit()
    con.close()


# ─── Facturas emitidas ────────────────────────────────────────────────────────
def save_factura(datos: dict) -> int:
    """Inserta una nueva factura. Retorna su id."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        INSERT INTO facturas_emitidas
            (contribuyente_id, tipo_cbte, punto_venta, numero, fecha,
             cuit_receptor, razon_receptor, importe_neto, importe_iva,
             importe_total, cae, vencimiento_cae, estado, pdf_path, autorizar,
             concepto_afip, condicion_venta, fecha_cbte)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        datos.get("contribuyente_id"), datos.get("tipo_cbte"),  datos.get("punto_venta"),
        datos.get("numero"),           datos.get("fecha"),
        datos.get("cuit_receptor"),    datos.get("razon_receptor"),
        datos.get("importe_neto"),     datos.get("importe_iva"),  datos.get("importe_total"),
        datos.get("cae"),              datos.get("vencimiento_cae"),
        datos.get("estado", "PENDIENTE"),
        datos.get("pdf_path"),
        1 if datos.get("autorizar") else 0,
        datos.get("concepto_afip", 1),
        datos.get("condicion_venta", "Contado"),
        datos.get("fecha_cbte", datos.get("fecha", "")),
    ))
    fid = cur.lastrowid
    con.commit()
    con.close()
    return fid


def get_facturas_recientes(limit: int = 200,
                            contribuyente_id: int = None,
                            busqueda: str = "",
                            estado: str = "") -> list[tuple]:
    """
    Retorna facturas con filtros opcionales.
    Columnas: (id, razon_social, tipo_nombre, numero, importe_total,
               estado, fecha, cae, autorizar, punto_venta, tipo_cbte,
               pdf_path, cuit_receptor, razon_receptor)
    """
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    where = []
    params = []

    if contribuyente_id:
        where.append("f.contribuyente_id = ?")
        params.append(contribuyente_id)

    if busqueda:
        b = f"%{busqueda}%"
        where.append("""(
            CAST(f.numero AS TEXT) LIKE ?
            OR c.razon_social LIKE ?
            OR f.cae LIKE ?
            OR f.cuit_receptor LIKE ?
            OR f.razon_receptor LIKE ?
        )""")
        params.extend([b, b, b, b, b])

    if estado:
        where.append("f.estado = ?")
        params.append(estado)

    where_clause = ("WHERE " + " AND ".join(where)) if where else ""

    cur.execute(f"""
        SELECT f.id, c.razon_social, t.nombre, f.numero,
               f.importe_total, f.estado, f.fecha, f.cae,
               COALESCE(f.autorizar, 0),
               f.punto_venta, f.tipo_cbte,
               COALESCE(f.pdf_path, ''),
               COALESCE(f.cuit_receptor, ''),
               COALESCE(f.razon_receptor, 'Consumidor Final')
        FROM facturas_emitidas f
        LEFT JOIN contribuyentes   c ON f.contribuyente_id = c.id
        LEFT JOIN tipos_comprobante t ON f.tipo_cbte        = t.codigo
        {where_clause}
        ORDER BY f.id DESC LIMIT ?
    """, params + [limit])
    rows = cur.fetchall()
    con.close()
    return rows


def set_autorizar_factura(fid: int, valor: int):
    """Actualiza el flag autorizar (0 o 1) de una factura."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("UPDATE facturas_emitidas SET autorizar = ? WHERE id = ?", (valor, fid))
    con.commit()
    con.close()


def get_facturas_para_autorizar() -> list[tuple]:
    """Retorna las facturas marcadas con autorizar=1 y estado PENDIENTE.
    p[0]=id            p[1]=contribuyente_id  p[2]=tipo_cbte    p[3]=punto_venta
    p[4]=importe_neto  p[5]=importe_iva       p[6]=importe_total
    p[7]=cuit_receptor p[8]=razon_receptor    p[9]=pdf_path
    p[10]=cuit_contrib p[11]=razon_social     p[12]=importe_tributos
    p[13]=cert_path    p[14]=key_path
    p[15]=domicilio    p[16]=numero_ib        p[17]=condicion_iva
    p[18]=concepto_afip p[19]=condicion_venta p[20]=fecha_cbte
    """
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        SELECT f.id, f.contribuyente_id, f.tipo_cbte, f.punto_venta,
               f.importe_neto, f.importe_iva, f.importe_total,
               f.cuit_receptor, f.razon_receptor, f.pdf_path,
               c.cuit, c.razon_social,
               COALESCE(f.importe_tributos, 0.0),
               c.cert_path, c.key_path,
               COALESCE(c.domicilio,''), COALESCE(c.numero_ib,''),
               COALESCE(c.condicion_iva,'Monotributista'),
               COALESCE(f.concepto_afip, 1),
               COALESCE(f.condicion_venta,'Contado'),
               COALESCE(f.fecha_cbte, f.fecha, '')
        FROM facturas_emitidas f
        JOIN contribuyentes c ON f.contribuyente_id = c.id
        WHERE f.autorizar = 1 AND f.estado = 'PENDIENTE'
        ORDER BY f.id
    """)
    rows = cur.fetchall()
    con.close()
    return rows


def update_factura_autorizada(fid: int, numero: int, cae: str,
                              vencimiento_cae: str, pdf_path: str = ""):
    """Actualiza una factura con los datos de autorización AFIP."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        UPDATE facturas_emitidas
        SET numero = ?, cae = ?, vencimiento_cae = ?,
            estado = 'AUTORIZADA', autorizar = 0,
            pdf_path = CASE WHEN ? != '' THEN ? ELSE pdf_path END
        WHERE id = ?
    """, (numero, cae, vencimiento_cae, pdf_path, pdf_path, fid))
    con.commit()
    con.close()


def update_factura_rechazada(fid: int, mensaje_error: str):
    """Marca una factura como RECHAZADA y limpia el flag autorizar."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute("""
        UPDATE facturas_emitidas
        SET estado = 'RECHAZADA', autorizar = 0,
            cae = ?
        WHERE id = ?
    """, (f"ERROR: {mensaje_error[:200]}", fid))
    con.commit()
    con.close()


def delete_factura(fid: int):
    """Elimina físicamente una factura PENDIENTE o RECHAZADA."""
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    cur.execute(
        "DELETE FROM facturas_emitidas WHERE id = ? AND estado IN ('PENDIENTE','RECHAZADA')",
        (fid,))
    con.commit()
    con.close()


def get_facturas_autorizadas(contribuyente_id: int = None) -> list[tuple]:
    """Facturas AUTORIZADAS para el diálogo de NC.
    Columnas: (id, numero, punto_venta, tipo_cbte, tipo_nombre, tipo_letra,
               razon_receptor, cuit_receptor, importe_total, fecha, cae)
    """
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()
    where = "WHERE f.estado = 'AUTORIZADA'"
    params = []
    if contribuyente_id:
        where += " AND f.contribuyente_id = ?"
        params.append(contribuyente_id)
    cur.execute(f"""
        SELECT f.id, f.numero, f.punto_venta, f.tipo_cbte,
               COALESCE(t.nombre,'?'), COALESCE(t.letra,'?'),
               COALESCE(f.razon_receptor,'Consumidor Final'),
               COALESCE(f.cuit_receptor,''),
               f.importe_total, f.fecha,
               COALESCE(f.cae,'')
        FROM facturas_emitidas f
        LEFT JOIN tipos_comprobante t ON f.tipo_cbte = t.codigo
        {where}
        ORDER BY f.id DESC LIMIT 200
    """, params)
    rows = cur.fetchall()
    con.close()
    return rows
