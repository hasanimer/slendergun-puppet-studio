"""Kukla Stüdyosu: fotoğraftaki kişileri 3B mankenlerle canlandıran Blender eklentisi."""

from . import arayuz, islemler


def register():
    islemler.kaydet()
    arayuz.kaydet()


def unregister():
    arayuz.kaldir()
    islemler.kaldir()
