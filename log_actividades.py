import flet as ft
import os
from datetime import datetime
from ui_shared import (C_ACCENT, C_ACCENT2, C_SUCCESS, C_WARNING,
                       C_ERROR, C_TEXT, C_BORDER, LOG_DIR, section_title)


class LogActividades:
    def __init__(self, page: ft.Page):
        self.page = page
        self._log_path = os.path.join(
            LOG_DIR, f"log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")

        self._col = ft.Column([], spacing=3, scroll=ft.ScrollMode.AUTO)
        self._box = ft.Container(
            content=self._col,
            bgcolor="#010A02", border_radius=6,
            padding=10, height=200,
            width=760,                 # altura fija → no empuja el layout
            border=ft.Border.all(1, C_BORDER),
            expand=False)              # NO expand para no desplazar otros widgets

        self._status_txt = ft.Text("", size=11, color=C_WARNING, font_family="Mono")
        self._status_bar = ft.Container(
            content=ft.Row([
                ft.ProgressRing(width=14, height=14, stroke_width=2, color=C_ACCENT),
                self._status_txt,
            ], spacing=8),
            padding=ft.Padding.symmetric(horizontal=10, vertical=5),
            bgcolor="#000000", border_radius=6, visible=False)

        self.widget = ft.Column([
            ft.Row([
                section_title("LOG DE ACTIVIDAD", ft.Icons.TERMINAL),
                ft.Container(expand=True),
                ft.Text(os.path.basename(self._log_path), size=9, color="#7B97B5"),
            ]),
            self._status_bar,
            self._box,
        ], spacing=5, tight=True)

    def log(self, msg: str, lvl: str = "info"):
        color = {"info": C_ACCENT2, "ok": C_SUCCESS,
                 "warn": C_WARNING,  "error": C_ERROR}.get(lvl, C_TEXT)
        ts = datetime.now().strftime("%H:%M:%S")
        for linea in str(msg).split("\n"):
            if not linea.strip(): continue
            self._col.controls.insert(0,
                ft.Text(f"[{ts}] {linea}", size=12, color=color,
                        font_family="Mono", selectable=True))
        if len(self._col.controls) > 200:
            self._col.controls = self._col.controls[:200]
        # Persistir en archivo
        try:
            with open(self._log_path, "a", encoding="utf-8") as f:
                for linea in str(msg).split("\n"):
                    if linea.strip():
                        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]"
                                f" [{lvl.upper()}] {linea}\n")
        except Exception:
            pass
        self.page.update()

    def set_status(self, msg: str, visible: bool = True):
        self._status_txt.value  = msg
        self._status_bar.visible = visible
        self.page.update()
