"""Model indirme (bir kez). Var olan atlanır; yarım indirme .part olarak kalır, bitince yerine konur.

Konuşmacı ayrımı modelleri `modeller/` klasörüne; Whisper Hugging Face önbelleğine
(HF_HOME / HF_HUB_CACHE ile yönlendirilebilir — başka araçlarla paylaşılır, iki kez inmez).
"""
from __future__ import annotations

import hashlib
import os
import tarfile
import urllib.request

SHERPA = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
SEG = f"{SHERPA}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
GOMMELER = {
    # VoxCeleb (çok dilli ünlü konuşmaları) ile eğitilmiş; Türkçe toplantıda varsayılan
    "wespeaker": f"{SHERPA}/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx",
    # Cengiz'in aracının kullandığı (Çince 3D-Speaker veri kümesi)
    "3dspeaker": f"{SHERPA}/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
}


SEG_OZET = "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"  # arşivdeki model.onnx
# GitHub'ın yayımladığı SHA-256 özetleri: inen dosya tam ve değiştirilmemiş mi?
OZET = {
    GOMMELER["wespeaker"]: "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b",
    GOMMELER["3dspeaker"]: "f1ee61be04000b50392a63442e5dd9feaea7e81dddd494d3647cf1c3d88a1498",
}


def indir(url: str, hedef: str) -> None:
    ozet = hashlib.sha256()
    gecici = hedef + ".part"
    print("indiriliyor:", url, flush=True)
    istek = urllib.request.Request(url, headers={"User-Agent": "tutanak"})
    try:
        _al(istek, gecici, ozet, url)
    except OSError as e:  # URLError, zaman aşımı, kopan bağlantı
        raise SystemExit(f"İndirilemedi ({getattr(e, 'reason', e)}). İnternet bağlantını denetleyip yeniden dene: "
                         f"tutanak modeller\n  {url}") from None
    os.replace(gecici, hedef)


def _al(istek: urllib.request.Request, gecici: str, ozet, url: str) -> None:
    with urllib.request.urlopen(istek, timeout=60) as r, open(gecici, "wb") as f:
        toplam = int(r.headers.get("Content-Length") or 0)
        alinan = 0
        while True:
            parca = r.read(1 << 20)
            if not parca:
                break
            f.write(parca)
            ozet.update(parca)
            alinan += len(parca)
            if toplam:
                print(f"\r  %{100 * alinan // toplam:3d}  {alinan >> 20}/{toplam >> 20} MB", end="", flush=True)
    print()
    if (toplam and alinan != toplam) or OZET.get(url, ozet.hexdigest()) != ozet.hexdigest():
        os.remove(gecici)
        raise SystemExit("İndirilen dosya eksik ya da bozuk; yeniden dene: " + url)


def hepsi(modeller: str, whisper: list[str], gomme: str = "wespeaker") -> None:
    from .motor import GOMME_DOSYA, SEG_KLASOR
    os.makedirs(modeller, exist_ok=True)
    seg = os.path.join(modeller, SEG_KLASOR)
    if not os.path.exists(os.path.join(seg, "model.onnx")):
        arsiv = os.path.join(modeller, "seg.tar.bz2")
        indir(SEG, arsiv)
        with tarfile.open(arsiv) as t:
            t.extractall(modeller, filter="data")
        os.remove(arsiv)
        with open(os.path.join(seg, "model.onnx"), "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != SEG_OZET:
                f.close()
                os.remove(f.name)
                raise SystemExit("Konuşmacı ayrımı modeli bozuk ya da değiştirilmiş; kullanılmadı: " + SEG)
    else:
        print("var: konuşmacı bölütleme (pyannote 3.0)")
    g = os.path.join(modeller, GOMME_DOSYA)
    if not os.path.exists(g):
        indir(GOMMELER[gomme], g)
    else:
        print("var: ses gömmesi")
    from faster_whisper.utils import download_model
    for ad in whisper:
        if os.path.isdir(ad):
            continue
        print("whisper:", ad, "(önbellekte varsa inmez)", flush=True)
        try:
            download_model(ad)
        except Exception as e:  # huggingface_hub ağ hatası türleri sürümden sürüme değişiyor
            raise SystemExit(f"Whisper modeli ({ad}) indirilemedi: {str(e).strip()[:200]}\n"
                             "İnternet bağlantını denetleyip yeniden dene: tutanak modeller") from None
    print("Modeller hazır:", modeller)
