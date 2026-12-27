"""Ses parçalarını tek zaman çizgisine dizer (16 kHz mono float32) ve arşivler.

Cengiz'in araç biçimindeki eski kayıtları da (kök klasörde diger.wav / ben.wav) okur.
"""
from __future__ import annotations

import os
import subprocess
import wave

import numpy as np

from . import wavfix
from . import surec
from .ayar import log, oku_jsonl

SR = 16000
FFMPEG = os.environ.get("TUTANAK_FFMPEG") or surec.bul("ffmpeg") or "ffmpeg"
_PENCERESIZ = 0x08000000 if os.name == "nt" else 0


def ffmpeg_var() -> bool:
    return surec.bul(FFMPEG) is not None


def oku_16k(yol: str) -> np.ndarray:
    """Her biçimden 16 kHz mono float32."""
    if yol.lower().endswith(".wav"):
        wavfix.onar(yol)
    p = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-i", yol, "-ac", "1", "-ar", str(SR),
                        "-f", "f32le", "-"], capture_output=True, creationflags=_PENCERESIZ)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg okuyamadı: {yol}: {p.stderr.decode('utf-8', 'replace')[-400:]}")
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


def parcalar(klasor: str) -> dict[str, list[dict]]:
    """{kanal: [{dosya, bas}]} — yeni biçim parcalar.jsonl'dan, eski biçim kök WAV/FLAC'tan."""
    sonuc: dict[str, list[dict]] = {"diger": [], "ben": []}
    pj = os.path.join(klasor, "parcalar.jsonl")
    if os.path.exists(pj):
        for p in oku_jsonl(pj):
            if p.get("kanal") in sonuc and os.path.exists(os.path.join(klasor, p.get("dosya") or "?")):
                sonuc[p["kanal"]].append(p)
    for kanal in sonuc:
        if sonuc[kanal]:
            continue
        for ad in (f"{kanal}-16k.flac", f"{kanal}.wav"):  # arşiv ya da Cengiz biçimi
            if os.path.exists(os.path.join(klasor, ad)):
                sonuc[kanal].append({"kanal": kanal, "dosya": ad, "bas": 0.0})
                break
    return sonuc


def ham_uzunluk(klasor: str, liste: list[dict]) -> int:
    """Ham WAV parçalarının zaman çizgisindeki sonu (16 kHz örnek), sesi okumadan."""
    son = 0.0
    for p in liste:
        yol = os.path.join(klasor, p["dosya"])
        wavfix.onar(yol)
        try:
            with wave.open(yol, "rb") as w:
                son = max(son, float(p["bas"]) + w.getnframes() / w.getframerate())
        except (wave.Error, EOFError):
            continue
    return int(son * SR)


def zaman_cizgisi(klasor: str, kanal: str, liste: list[dict]) -> np.ndarray | None:
    """Kanalın bütün parçalarını yerlerine koyar. Arşiv FLAC'ı varsa onu kullanır."""
    arsiv = os.path.join(klasor, f"{kanal}-16k.flac")
    ham = [p for p in liste if p["dosya"].lower().endswith(".wav")]
    if os.path.exists(arsiv) and os.path.getsize(arsiv) > 1000:
        x = oku_16k(arsiv)
        # Ham parçalar hâlâ duruyorsa arşiv onlardan kısa olamaz; kısaysa yarım kalmıştır (eski sürüm).
        if not ham or len(x) >= ham_uzunluk(klasor, ham) - SR // 2:
            return x
        os.remove(arsiv)
    if not liste:
        return None
    dizi = []
    for p in liste:
        try:
            x = oku_16k(os.path.join(klasor, p["dosya"]))
        except RuntimeError as e:  # tek bozuk parça bütün toplantıyı yakmasın; dosyası da silinmez
            p["bozuk"] = True
            log(f"⚠ okunamayan ses parçası atlandı (dosya duruyor): {p['dosya']}: {str(e)[-120:]}")
            continue
        dizi.append((int(round(float(p["bas"]) * SR)), x))
    if not dizi:
        return None
    boy = max(b + len(x) for b, x in dizi)
    tam = np.zeros(boy, dtype=np.float32)
    for b, x in dizi:
        tam[b:b + len(x)] = x
    return tam


def arsivle(klasor: str, kanal: str, ses: np.ndarray, liste: list[dict], ham_sil: bool) -> str:
    """16 kHz mono FLAC yazar; doğrulanınca (ve istenirse) ham WAV parçalarını siler."""
    hedef = os.path.join(klasor, f"{kanal}-16k.flac")
    if not os.path.exists(hedef):
        # Geçici ada yaz, bitince taşı: yarıda kesilen arşiv tamamlanmış sanılıp ham ses silinmesin.
        gecici = os.path.join(klasor, f"{kanal}-16k.yarim.flac")
        p = subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1",
                            "-i", "-", "-c:a", "flac", gecici], input=memoryview(ses).cast("B"),
                           capture_output=True, creationflags=_PENCERESIZ)
        if p.returncode != 0:
            raise RuntimeError("FLAC yazılamadı: " + p.stderr.decode("utf-8", "replace")[-400:])
        os.replace(gecici, hedef)
    if ham_sil and os.path.getsize(hedef) > 1000:
        geri = oku_16k(hedef)
        if abs(len(geri) - len(ses)) <= SR // 10:  # FLAC tam: ham parçalar gidebilir
            for p in liste:
                yol = os.path.join(klasor, p["dosya"])
                if yol.lower().endswith(".wav") and not p.get("bozuk") and os.path.exists(yol):
                    os.remove(yol)
            try:
                os.rmdir(os.path.join(klasor, "ses"))  # yalnız boşsa
            except OSError:
                pass
    return hedef


def karisim(klasor: str) -> str | None:
    """İzleyici (HTML) için iki kanalın karışımı: kayit.m4a (AAC, küçük)."""
    girdiler = [os.path.join(klasor, f"{k}-16k.flac") for k in ("diger", "ben")]
    girdiler = [g for g in girdiler if os.path.exists(g)]
    if not girdiler:
        return None
    hedef = os.path.join(klasor, "kayit.m4a")
    if os.path.exists(hedef):
        return hedef
    komut = [FFMPEG, "-v", "error", "-y"]
    for g in girdiler:
        komut += ["-i", g]
    if len(girdiler) == 2:
        komut += ["-filter_complex", "amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95"]
    gecici = os.path.join(klasor, "kayit.yarim.m4a")
    komut += ["-c:a", "aac", "-b:a", "48k", "-movflags", "+faststart", gecici]
    p = subprocess.run(komut, capture_output=True, creationflags=_PENCERESIZ)
    if p.returncode != 0:
        return None
    os.replace(gecici, hedef)
    return hedef


def sessiz_mi(ses: np.ndarray | None) -> bool:
    if ses is None or ses.size == 0:
        return True
    # Uzun kayıtta ortalama RMS yanıltır: konuşulan bölümlerin en gürültülü %5'ine bak.
    pencere = SR // 2
    n = ses.size // pencere
    if n == 0:
        return float(np.sqrt(np.mean(ses ** 2))) < 0.003
    rms = np.sqrt(np.mean(ses[:n * pencere].reshape(n, pencere) ** 2, axis=1))
    return float(np.percentile(rms, 95)) < 0.003
