"""Emplacements : ressources embarquées, réglages, cache et créations."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def asset(*parts):
    base = os.path.join(getattr(sys, "_MEIPASS", ""), "studio") if getattr(sys, "frozen", False) else HERE
    return os.path.join(base, "assets", *parts)


def _appdata(env, fallback):
    root = os.environ.get(env) or os.path.join(os.path.expanduser("~"), fallback)
    path = os.path.join(root, "HyperOS-wcreator")
    os.makedirs(path, exist_ok=True)
    return path


def config_dir():
    return _appdata("APPDATA", ".config")


def cache_dir():
    path = os.path.join(_appdata("LOCALAPPDATA", ".cache"), "cadrans-telephone")
    os.makedirs(path, exist_ok=True)
    return path


def default_creations_dir():
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(docs if os.path.isdir(docs) else os.path.expanduser("~"), "HyperOS-wcreator")
