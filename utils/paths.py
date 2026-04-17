import os
import sys

def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

def db_path(filename: str = "libreria.db") -> str:
    return os.path.join(app_dir(), filename)
