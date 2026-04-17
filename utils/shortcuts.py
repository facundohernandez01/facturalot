import flet as ft

class ShortcutManager:
    def __init__(self, page: ft.Page):
        self.page = page
        self.shortcuts = {}
        self.page.on_keyboard_event = self._handle_keypress

    def _handle_keypress(self, e: ft.KeyboardEvent):
            key = e.key.lower()
            if e.alt and key in self.shortcuts:
                func = self.shortcuts[key]
                # Intentamos pasar el evento, si falla la llamamos sin parámetros
                try:
                    func(e)
                except TypeError:
                    func()

    def register(self, key: str, func):
        self.shortcuts[key.lower()] = func

    def create_shortcut_button(self, text: str, key: str, on_click, icon=ft.Icons.SAVE):
        self.register(key, on_click)
        return ft.ElevatedButton(
            content=ft.Row([
                ft.Icon(icon, size=18),
                ft.Text(text),
                ft.Text(f"(Alt+{key.upper()})", size=10, color=ft.colors.GREY_400)
            ], tight=True),
            on_click=lambda _: on_click()
        )
    def unregister(self, key: str):
        """Elimina un atajo para que deje de escucharse"""
        key = key.lower()
        if key in self.shortcuts:
            del self.shortcuts[key]
            