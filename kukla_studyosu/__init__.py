# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Kukla Stüdyosu: fotoğraftaki kişileri 3B mankenlerle canlandıran Blender eklentisi."""

from . import arayuz, islemler


def register():
    islemler.kaydet()
    arayuz.kaydet()


def unregister():
    arayuz.kaldir()
    islemler.kaldir()
