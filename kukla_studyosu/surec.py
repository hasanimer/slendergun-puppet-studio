# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Uzun işleri ayrı süreçte çalıştırır; ilerlemeyi arayüze taşır, Blender'ı kilitlemez."""

import os
import shutil
import subprocess
import sys
import threading

import bpy

from .ceviri import T

_calisan = None


class Surec:
    def __init__(self, ad, komut, bitince, nazik, gecici):
        self.ad, self.bitince, self.nazik, self.gecici, self.oran, self.bilgi = ad, bitince, nazik, gecici, 0., ""
        cevre = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        self.p = subprocess.Popen(komut, stdin=subprocess.PIPE if nazik else subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=cevre, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.hata = []
        self.okuyucular = [threading.Thread(target=self._oku, daemon=True), threading.Thread(target=self._hata_oku, daemon=True)]
        for o in self.okuyucular:
            o.start()

    def _oku(self):
        for satir in self.p.stdout:
            if satir.startswith("ILERLEME "):
                self.oran = float(satir.split()[1])
            elif satir.startswith("BILGI "):
                self.bilgi = satir[6:].strip()

    def _hata_oku(self):
        for satir in self.p.stderr:
            if satir.strip():
                self.hata = [*self.hata[-30:], satir.strip()]


def calisan():
    return _calisan


def baslat(ad, komut, bitince, nazik=False, gecici=None):
    """bitince(kod, metin) ana iş parçacığında çağrılır; metin son hata satırı ya da sürecin bıraktığı bilgidir.

    nazik süreç öldürülmez: durdurma isteği ona yazılır, Blender kapanırsa işini kendi başına bitirir.
    gecici: iş yarıda kesilirse silinecek klasör (bitince çağrılırsa silmek onun işidir).
    """
    global _calisan
    _calisan = Surec(ad, [str(k) for k in komut], bitince, nazik, gecici)
    if not bpy.app.timers.is_registered(_yokla):
        bpy.app.timers.register(_yokla, first_interval=.2)


def durdur():
    """Süreci durdurur. Nazik süreçte yalnız isteği iletir ve False döndürür; sonucu yine bitince bildirir."""
    global _calisan
    s = _calisan
    if s and s.nazik:       # tam bu sırada bitmişse sonucu _yokla işler
        s.ad = T("İptal ediliyor")
        try:
            s.p.stdin.write("DUR\n")
            s.p.stdin.flush()
        except OSError:
            pass
        return False
    birak()
    return True


def birak():
    """Dosya ya da Blender kapanırken: sıradan süreci öldürür, nazik olanı kendi haline bırakır."""
    global _calisan
    s, _calisan = _calisan, None
    if s and not s.nazik and s.p.poll() is None:
        s.p.kill()
        s.p.wait()
    if s and not s.nazik and s.gecici:
        shutil.rmtree(s.gecici, ignore_errors=True)


def _yenile():
    for pencere in bpy.context.window_manager.windows:
        for alan in pencere.screen.areas:
            if alan.type == "VIEW_3D":
                alan.tag_redraw()


def _yokla():
    global _calisan
    s = _calisan
    if not s:
        return None
    _yenile()
    if s.p.poll() is None:
        return .2
    if any(o.bl_idname.startswith(("TRANSFORM_OT", "KUKLA_OT")) for w in bpy.context.window_manager.windows for o in w.modal_operators):
        return .2       # kullanıcı fareyle bir şey taşırken ya da kayıt yaparken altındaki manken değişmesin
    for o in s.okuyucular:
        o.join(1)
    _calisan = None
    kod = s.p.returncode
    s.bitince(kod, (s.hata[-1] if s.hata else "") if kod else s.bilgi)
    _yenile()
    return .2 if _calisan else None     # bitince yeni bir iş başlatmış olabilir


def python_yolu():
    """Blender'ın kendi python.exe'si."""
    return os.path.join(sys.prefix, "bin", "python.exe")
