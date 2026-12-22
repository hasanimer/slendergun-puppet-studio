# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Google Cloud'daki (Vertex AI) Gemini Omni modeline hareket videosunu ve fotoğrafı gönderir, sonucu indirir.

Ayrı süreçte, Blender'ın python.exe'siyle çalışır; bpy kullanmaz:

    python -I vertex_islem.py --proje PROJE --klasor KLASOR --cozunurluk 720p    yeni üretim (ücretli)
    python -I vertex_islem.py --proje PROJE --klasor KLASOR --surdur             başlamış üretimin sonucunu alır

KLASOR'de foto.png, hareket.mp4 ve istem.txt bekler; ham.mp4 yazar. Üretimin kimliği is.json'da durur: bağlantı
koparsa ya da Blender kapanırsa ödenmiş sonuç buradan geri alınır. Ücretli istek hiçbir durumda kendiliğinden
yinelenmez. stdin'e "DUR" yazılırsa üretim Google'da da iptal edilir; stdin'in kapanması iptal sayılmaz.
"""

import argparse
import base64
import http.client
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

KOK = "https://aiplatform.googleapis.com/v1beta1"
MODEL = "gemini-omni-1.2-flash"
CIKTI_DOLAR, CIKTI_METIN_DOLAR, GIRDI_DOLAR = 12e-6, 9e-6, 1.5e-6   # birim (token) başına, Aralık 2026 liste fiyatı
CIKTI_BIRIM = {"360p": 1931, "720p": 5792, "1080p": 8688}          # videonun saniyesi başına
GIRDI_BIRIM = 5760
BEKLEME = 5             # sn, iki sorgu arası
EN_UZUN = 30 * 60       # sn, bundan sonra beklemeyi bırakır; sonuç sonradan alınabilir
KOPUK_SABRI = 5 * 60    # sn, bağlantı bu kadar kopuk kalabilir
KOPTU = (OSError, ValueError, http.client.HTTPException)
SONRA_AL = "Aynı düğmeyle sonucu ücretsiz geri alabilirsiniz."

BITTI = ("completed", "failed", "cancelled", "incomplete")

dur = threading.Event()


class Hata(Exception):
    """Kullanıcıya gösterilecek ileti."""


class Reddedildi(Hata):
    def __init__(self, kod, metin):
        super().__init__(metin)
        self.kod = kod


def yaz(satir):
    try:
        print(satir, flush=True)
    except OSError:     # Blender kapanmış; indirme yine de tamamlansın
        pass


def dinle():
    for satir in sys.stdin:
        if satir.strip() == "DUR":
            dur.set()


def tahmin(sure, cozunurluk):
    """Üretimin yaklaşık ücreti (dolar, vergi hariç)."""
    return sure * (CIKTI_BIRIM[cozunurluk] * CIKTI_DOLAR + GIRDI_BIRIM * GIRDI_DOLAR)


# ------------------------------------------------------------------ Google oturumu
def gcloud_yolu():
    adaylar = [shutil.which("gcloud.cmd") or shutil.which("gcloud")] + [
        os.path.join(os.environ.get(k, ""), "Google", "Cloud SDK", "google-cloud-sdk", "bin", "gcloud.cmd")
        for k in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles")]
    return next((a for a in adaylar if a and os.path.isfile(a)), None)


def gcloud(*secenek):
    """gcloud komutunun çıktısı; başarısızsa boş metin."""
    yol = gcloud_yolu()
    if not yol:
        raise Hata("Google Cloud aracı (gcloud) bu bilgisayarda bulunamadı. cloud.google.com/sdk adresinden kurun.")
    cevre = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    try:
        s = subprocess.run([yol, *secenek], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=cevre, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return s.stdout.strip() if not s.returncode else ""


def anahtar():
    """Kullanıcının gcloud oturumundan kısa ömürlü erişim anahtarı alır; hiçbir yere yazmaz."""
    a = gcloud("auth", "print-access-token") or gcloud("auth", "application-default", "print-access-token")
    if not a:
        raise Hata("Google Cloud oturumu açık değil. Komut satırında bir kez “gcloud auth login” çalıştırın.")
    return a


# ------------------------------------------------------------------ istekler
class _Yonlendirme(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):     # erişim anahtarı başka adrese taşınmasın
        return None


class Vertex:
    def __init__(self, proje):
        self.kok = f"{KOK}/projects/{proje}/locations/global/interactions"
        self.anahtar = anahtar()
        self.acici = urllib.request.build_opener(_Yonlendirme)

    def __call__(self, yontem, yol="", govde=None, sure=60):
        veri = None if govde is None else json.dumps(govde).encode()
        for deneme in (0, 1):
            istek = urllib.request.Request(self.kok + yol, veri, method=yontem, headers={
                "Authorization": f"Bearer {self.anahtar}", "Content-Type": "application/json; charset=utf-8"})
            try:
                with self.acici.open(istek, timeout=sure) as y:
                    metin = y.read()
                return json.loads(metin) if metin.strip() else {}
            except urllib.error.HTTPError as e:
                if e.code == 401 and not deneme:    # anahtarın süresi dolmuş; istek işlenmedi
                    self.anahtar = anahtar()
                    continue
                raise Reddedildi(e.code, aciklama(e.code, e.read())) from None


def aciklama(kod, ham):
    """Google'ın hata yanıtını ne yapılacağını söyleyen Türkçe bir iletiye çevirir."""
    try:
        d = json.loads(ham)
        d = d[0] if isinstance(d, list) else d
        ileti = str(d["error"]["message"])
    except (ValueError, KeyError, TypeError, IndexError):
        ileti = ham.decode("utf-8", "replace")
    kucuk, ileti = ileti.lower(), " ".join(ileti.split())[:220]
    if "billing" in kucuk:
        bas = "Bu Google Cloud projesinde faturalandırma açık değil."
    elif kod == 403 and ("disabled" in kucuk or "has not been used" in kucuk):
        bas = "Bu projede Vertex AI API kapalı. Google Cloud konsolunda “Vertex AI API”yi etkinleştirin."
    else:
        bas = {400: "Google isteği kabul etmedi.", 401: "Google Cloud oturumu geçersiz. “gcloud auth login” ile yeniden giriş yapın.",
               403: "Bu hesabın bu projede Vertex AI kullanma yetkisi yok.", 404: "Proje, model ya da üretim bulunamadı.",
               429: "Google Cloud kotanız doldu; biraz sonra yeniden deneyin."}.get(kod, f"Google hata verdi ({kod}).")
    return f"{bas} Google'ın iletisi: {ileti}" if ileti else bas


# ------------------------------------------------------------------ üretim
def b64(yol):
    return base64.b64encode(yol.read_bytes()).decode()


def baslat(vertex, klasor, cozunurluk):
    govde = {"model": MODEL, "background": True, "store": True,
             "input": [{"type": "text", "text": (klasor / "istem.txt").read_text(encoding="utf-8")},
                       {"type": "image", "mime_type": "image/png", "data": b64(klasor / "foto.png")},
                       {"type": "video", "mime_type": "video/mp4", "data": b64(klasor / "hareket.mp4")}],
             "response_format": [{"type": "video", "delivery": "inline", "resolution": cozunurluk}],
             "generation_config": {"video_config": {"task": "edit"}}}
    if dur.is_set():
        raise Hata("Üretim başlamadan durduruldu; ücret oluşmadı.")
    try:
        yanit = vertex("POST", govde=govde, sure=300)
        kimlik = yanit["id"]
    except Reddedildi as e:
        if e.kod >= 500:
            raise Hata(f"{e} Üretim başlamış olabilir; yeniden denemeden önce Google Cloud'daki kullanımınıza bakın.") from None
        raise
    except (*KOPTU, KeyError, TypeError):
        raise Hata("Google'dan geçerli bir yanıt gelmedi. Üretim başlamış ve ücretlendirilmiş olabilir; yeniden denemeden önce "
                   "Google Cloud'daki kullanımınıza bakın.") from None
    return kimlik


def bekle(vertex, kimlik):
    """Üretim bitene kadar yoklar; son yanıtı döndürür."""
    bas = son_yanit = time.monotonic()
    while True:
        try:
            if dur.is_set():
                return iptal(vertex, kimlik)
            yanit = vertex("GET", f"/{kimlik}", sure=180)
            if yanit.get("status") in BITTI:
                return yanit
            son_yanit = time.monotonic()
        except (*KOPTU, Reddedildi) as e:
            if isinstance(e, Reddedildi) and e.kod < 500 and e.kod != 429:
                raise
            if time.monotonic() - son_yanit > KOPUK_SABRI:
                raise Hata(f"İnternet bağlantısı kesildi; üretim Google'da sürüyor olabilir. {SONRA_AL}") from None
        gecen = time.monotonic() - bas
        if gecen > EN_UZUN:
            raise Hata(f"Üretim yarım saatte bitmedi. {SONRA_AL}")
        yaz(f"ILERLEME {.05 + .9 * (1 - math.exp(-gecen / 90)):.3f}")
        dur.wait(BEKLEME)


def iptal(vertex, kimlik):
    """Üretimi Google'da durdurur. Bu arada bitmişse ödenmiş sonucu döndürür."""
    try:
        try:
            vertex("POST", f"/{kimlik}/cancel", {})
        except Reddedildi:
            pass        # bitmiş üretim iptal edilemez
        for _ in range(10):
            yanit = vertex("GET", f"/{kimlik}", sure=180)
            if yanit.get("status") in BITTI:
                return yanit
            time.sleep(2)
    except (*KOPTU, Reddedildi):
        pass
    raise Hata(f"İptal isteği Google'a ulaşmadı; üretim sürüyor ve ücretlendiriliyor olabilir. {SONRA_AL}")


def icerikler(yanit):
    return [i for adim in yanit.get("steps") or [] if adim.get("type") != "user_input" for i in adim.get("content") or []]


def video_al(yanit):
    veri = next((i["data"] for i in icerikler(yanit) if i.get("type") == "video" and i.get("data")), None)
    if veri:
        return base64.b64decode(veri)
    if yanit.get("status") == "cancelled":
        raise Hata("Üretim iptal edildi. Google o ana kadar üretilen bölümü ücretlendirebilir.")
    hata = yanit.get("error")
    neden = (hata.get("message") if isinstance(hata, dict) else hata) or yanit.get("message") or " ".join(
        i["text"] for i in icerikler(yanit) if i.get("text"))
    raise Hata("Google video üretmedi. Tanınmış kişileri, çocukları ya da uygunsuz bulduğu görüntüleri reddedebilir."
               + (f" Google'ın iletisi: {' '.join(str(neden).split())[:220]}" if neden else ""))


def tutar(kullanim):
    """Google'ın bildirdiği birimlerden liste fiyatıyla tutar (dolar); bilgi yoksa None."""
    try:
        cikti = sum(m["tokens"] for m in kullanim["output_tokens_by_modality"] if m["modality"] == "video")
        metin = kullanim["total_output_tokens"] - cikti + kullanim.get("total_thought_tokens", 0)
        return cikti * CIKTI_DOLAR + max(0, metin) * CIKTI_METIN_DOLAR + kullanim["total_input_tokens"] * GIRDI_DOLAR if cikti else None
    except (KeyError, TypeError):
        return None


def calistir(proje, klasor, cozunurluk, surdur):
    kayit, ham = klasor / "is.json", klasor / "ham.mp4"
    if surdur:
        is_ = json.loads(kayit.read_text(encoding="utf-8"))
        if is_.get("bitti") and ham.is_file():      # Blender kapalıyken inmiş
            return yaz(f"BILGI {is_['bitti']}")
        vertex, kimlik = Vertex(is_["proje"]), is_["kimlik"]
    else:
        vertex = Vertex(proje)
        ham.unlink(missing_ok=True)
        yaz("ILERLEME 0.02")
        kimlik = baslat(vertex, klasor, cozunurluk)
        is_ = {"proje": proje, "kimlik": kimlik}
        kayit.write_text(json.dumps(is_), encoding="utf-8")
    try:
        yanit = bekle(vertex, kimlik)
        (klasor / "yanit.json").unlink(missing_ok=True)
        try:
            video = video_al(yanit)
        except Hata:        # Google'dan silinmeden önce yanıtın tamamı dursun
            (klasor / "yanit.json").write_text(json.dumps(yanit, ensure_ascii=False, indent=1), encoding="utf-8")
            raise
    except Reddedildi as e:
        if e.kod == 404:
            kayit.unlink(missing_ok=True)
            raise Hata("Google bu üretimi artık saklamıyor (en çok 7 gün tutar).") from None
        raise Hata(f"{e} {SONRA_AL}") from None
    except Hata as e:
        if SONRA_AL not in str(e):      # üretim kesin olarak sonuçsuz bitti
            kayit.unlink(missing_ok=True)
            sil(vertex, kimlik)
        raise
    ham.with_suffix(".yeni").write_bytes(video)
    ham.with_suffix(".yeni").replace(ham)
    dolar = tutar(yanit.get("usage"))
    bilgi = "Omni videosu hazır." + (f" Google'ın bildirdiği kullanıma göre yaklaşık {dolar:.2f}".replace(".", ",") + " dolar." if dolar else "")
    if not sil(vertex, kimlik):
        bilgi += " Google'daki kopya silinemedi; en geç 7 gün sonra kendiliğinden silinir."
    kayit.write_text(json.dumps({**is_, "bitti": bilgi}, ensure_ascii=False), encoding="utf-8")
    yaz(f"BILGI {bilgi}")
    yaz("ILERLEME 1")


def sil(vertex, kimlik):
    """Fotoğrafı ve videoyu içeren kaydı Google'dan siler."""
    try:
        vertex("DELETE", f"/{kimlik}")
        return True
    except (*KOPTU, Reddedildi):
        return False


def main():
    for akis in (sys.stdout, sys.stderr):
        akis.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--proje", default="")
    p.add_argument("--klasor", required=True, type=Path)
    p.add_argument("--cozunurluk", default="720p", choices=CIKTI_BIRIM)
    p.add_argument("--surdur", action="store_true")
    a = p.parse_args()
    threading.Thread(target=dinle, daemon=True).start()
    try:
        calistir(a.proje, a.klasor, a.cozunurluk, a.surdur)
    except Hata as e:
        sys.exit(str(e))
    except OSError as e:
        sys.exit(f"Google'a bağlanılamadı ya da dosya yazılamadı: {e}")


if __name__ == "__main__":
    main()
