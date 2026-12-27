"""Hazır kaydı içe alma: telefonla çekilmiş ses, indirilmiş Zoom/Teams kaydı, ders videosu.

Dosyanın kendisine dokunulmaz ve kopyası alınmaz; sesi 16 kHz FLAC olarak yeni bir kayıt klasörüne yazılır.
Videoda ekran değiştikçe kare de çıkarılır (canlı kayıttaki ölçütle). Sonrası öteki kayıtlarla aynıdır.
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess

import numpy as np

from . import kontrol, ses as S
from .ayar import Ayar, log, yaz_json
from .cikti import kisa_sure
from .gorsel import DegisimAlgilayici

EN, BOY = 160, 90
# Yalnız yerel dosya: içinde uzak adres yazan bir çalma listesi (m3u8) ağa çıkmasın.
_GIRDI = ["-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe"]


def aktar(ayar: Ayar, dosya: str, ad: str = "", kisiler: list[str] | None = None, kisi: int | None = None,
          tur: str = "", tarih: str = "") -> str:
    """Yeni kayıt klasörünü döndürür; işlemek ayrı adımdır."""
    dosya = os.path.abspath(os.path.expanduser(dosya))
    if not os.path.isfile(dosya):
        raise SystemExit(f"Dosya yok: {dosya}")
    if not S.ffmpeg_var():
        raise SystemExit("ffmpeg bulunamadı. Kur: winget install Gyan.FFmpeg (sonra terminali yeniden aç)")
    if tarih:
        try:
            verilen = dt.datetime.fromisoformat(tarih).timestamp()
        except ValueError:
            raise SystemExit(f"Tarih anlaşılmadı: {tarih} (örnek: 2026-12-20 14:00)") from None
    os.makedirs(ayar.kayitlar, exist_ok=True)
    gecici = os.path.join(ayar.kayitlar, f".aktar-{os.getpid()}.flac")
    try:
        p = subprocess.run([S.FFMPEG, *_GIRDI, "-y", "-i", dosya, "-map", "0:a:0", "-ac", "1", "-ar", str(S.SR),
                            "-c:a", "flac", gecici], capture_output=True, creationflags=S._PENCERESIZ)
        if p.returncode != 0 or not os.path.exists(gecici):
            raise SystemExit("Dosyadan ses okunamadı: " + (p.stderr.decode("utf-8", "replace").strip()[-300:] or dosya))
        sure = len(S.oku_16k(gecici)) / S.SR
        if sure < 1:
            raise SystemExit("Dosyada ses yok.")
        # Kayıt bitince yazılan dosyanın zamanı bitiş anıdır.
        bas = verilen if tarih else os.path.getmtime(dosya) - sure
        ad = ad or os.path.splitext(os.path.basename(dosya))[0]
        klasor = kontrol.yeni_klasor(ayar.kayitlar, f"{dt.datetime.fromtimestamp(bas):%Y-%m-%d-%H%M}-" + kontrol.slug(ad))
        os.replace(gecici, os.path.join(klasor, "diger-16k.flac"))
    finally:
        if os.path.exists(gecici):
            os.remove(gecici)
    n = 0
    try:
        n = _kareler(dosya, klasor, ayar.ekran_araligi)
    except Exception as e:  # ses alındı; kareler isteğe bağlı
        log(f"⚠ videodan kare çıkarılamadı: {e}")
    bilgi = {"ad": ad, "katilimcilar": kisiler or [], "kisi": kisi, "baslangic": bas,
             "kaynak": os.path.basename(dosya), "ekran_araligi": ayar.ekran_araligi}
    if tur:
        bilgi["tur"] = tur
    yaz_json(os.path.join(klasor, "durum.json"), {"t": round(sure, 1), "kare": n, "kanallar": {}}, ensure_ascii=False)
    open(os.path.join(klasor, "BITTI"), "w").close()
    yaz_json(os.path.join(klasor, "kayit.json"), bilgi, ensure_ascii=False)  # en son: yarım klasör kayıt sayılmasın
    print(f"aktarıldı: {klasor}\n  {kisa_sure(sure)} ses" + (f" · {n} ekran karesi" if n else ""))
    return klasor


def _kareler(dosya: str, klasor: str, aralik: float) -> int:
    """Videoyu küçük gri önizleme olarak tarar, ekran anlamlı değiştiğinde o anın tam karesini alır."""
    boy = EN * BOY
    # attached_pic: ses dosyasındaki albüm kapağı video sayılmasın (V = kapak olmayan video)
    p = subprocess.Popen([S.FFMPEG, *_GIRDI, "-i", dosya, "-map", "0:V:0", "-vf",
                          f"select='gte(t,selected_n*{aralik})',scale={EN}:{BOY}:flags=area,format=gray",
                          "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=S._PENCERESIZ)
    alg, anlar, i = DegisimAlgilayici(), [], 0
    with p:
        while len(ham := p.stdout.read(boy)) == boy:
            if alg.bak(np.frombuffer(ham, dtype=np.uint8).reshape(BOY, EN).astype(np.float32))[0]:
                anlar.append(i * aralik)
            i += 1
    if not anlar:
        return 0
    kd = os.path.join(klasor, "kareler")
    os.makedirs(kd, exist_ok=True)
    n = 0
    for t in anlar:
        hedef = os.path.join(kd, f"kare-{int(t):05d}.jpg")
        subprocess.run([S.FFMPEG, *_GIRDI, "-y", "-ss", f"{t:.2f}", "-i", dosya, "-map", "0:V:0", "-frames:v", "1",
                        "-vf", "scale='min(2560,iw)':-2", "-q:v", "3", hedef], capture_output=True,
                       creationflags=S._PENCERESIZ)
        n += os.path.exists(hedef)
    return n
