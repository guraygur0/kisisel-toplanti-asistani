"""Kaydı dökür: zaman çizgisi → konuşmacı ayrımı → Whisper (kelime düzeyi) → eşleme → çıktılar."""
from __future__ import annotations

import os
import re
import time

from . import duzelt
from . import ses as S
from .ayar import Ayar, log, oku_json, oku_jsonl, yaz_json
from .birlestir import (Parca, etiketleri_uygula, ifadelere_bol, kelimelere_konusmaci, konusma_istatistigi,
                        enerji_yankisi, etkinlik, kelime_seviyeleri, sinirlari_duzelt, temizle_ifadeler, yanki_kelimelerini_at, yankiyi_ayikla)
from .cikti import hepsini_yaz, kisa_sure
from .kontrol import Kilit, ayni_surec
from .temizle import ipucu_yankisi_mi


def _log(m: str) -> None:
    log(m)


def kareler(klasor: str) -> list[tuple[float, str]]:
    kd = os.path.join(klasor, "kareler")
    if not os.path.isdir(kd):
        return []
    return [(float(f[5:10]), f"kareler/{f}") for f in sorted(os.listdir(kd))
            if f.startswith("kare-") and f.endswith(".jpg") and f[5:10].isdigit()]


def isaretler(klasor: str) -> list[tuple[float, str]]:
    sonuc = []
    for ad, bicim in (("isaretler.jsonl", None), ("duraklamalar.jsonl", "dur")):
        yol = os.path.join(klasor, ad)
        if not os.path.exists(yol):
            continue
        for o in oku_jsonl(yol):
            if bicim == "dur":
                sonuc.append((o["bas"], f"⏸ kayıt duraklatıldı ({kisa_sure(o['son'] - o['bas'])})"))
            else:
                sonuc.append((o["t"], o["metin"]))
    return sorted(sonuc)


def elle_adlar(klasor: str, merkezler: dict[str, list]) -> dict[str, str]:
    """Önceki işlemede kullanıcının verdiği adları yeni kümelere taşır.

    Yeniden ayrımda K0/K1 numaraları değişebilir; bu yüzden numara değil, kümenin sesi eşlenir.
    """
    yol = os.path.join(klasor, "konusmacilar.json")
    if not os.path.exists(yol):
        return {}
    from .kisiler import kosinus
    eski = oku_json(yol)
    adaylar = sorted(((kosinus(m, eski["merkezler"][k]), yk, ad)
                      for k, ad in eski.get("elle", {}).items() if k in eski.get("merkezler", {})
                      for yk, m in merkezler.items() if len(m) == len(eski["merkezler"][k])), reverse=True)
    sonuc: dict[str, str] = {}
    for skor, yk, ad in adaylar:
        if skor >= 0.75 and yk not in sonuc:
            sonuc[yk] = ad
    return sonuc


def isle(klasor: str, ayar: Ayar, kisi: int | None = None, model_adi: str | None = None,
         cihaz: str = "auto", ham_sil: bool = True) -> dict:
    if not os.path.isdir(klasor):
        raise SystemExit(f"Kayıt klasörü yok: {klasor}")
    with Kilit(klasor) as kilit:
        return _isle(klasor, ayar, kisi, model_adi, cihaz, ham_sil, kilit)


def _isle(klasor: str, ayar: Ayar, kisi: int | None, model_adi: str | None, cihaz: str, ham_sil: bool,
          kilit: Kilit) -> dict:
    t_bas = time.time()
    bilgi_yolu = os.path.join(klasor, "kayit.json")
    if not os.path.exists(bilgi_yolu):
        raise SystemExit(f"kayit.json yok, bu bir kayıt klasörü değil: {klasor}")
    bilgi = oku_json(bilgi_yolu)
    bilgi.setdefault("ad", os.path.basename(klasor))
    if os.path.exists(os.path.join(klasor, "kayit.log")) and not os.path.exists(os.path.join(klasor, "BITTI")) \
            and "baslangic" in bilgi and ayni_surec(bilgi.get("pid"), bilgi["baslangic"]):
        raise SystemExit("Bu kayıt hâlâ sürüyor. Önce: tutanak durdur")
    if not S.ffmpeg_var():
        raise SystemExit("ffmpeg bulunamadı. Kur: winget install Gyan.FFmpeg (sonra terminali yeniden aç)")

    katilimcilar = [k for k in bilgi.get("katilimcilar", []) if k]
    kisi = kisi or bilgi.get("kisi") or None
    notlar: list[str] = []

    # 1) Ses zaman çizgileri
    kilit.asama("ses hazırlanıyor")
    liste = S.parcalar(klasor)
    sesler = {}
    for kanal in ("ben", "diger"):
        x = S.zaman_cizgisi(klasor, kanal, liste[kanal])
        if x is not None:
            S.arsivle(klasor, kanal, x, liste[kanal], ham_sil)
            sesler[kanal] = x
            _log(f"{kanal}: {kisa_sure(len(x) / S.SR)} ses" + (" (sessiz)" if S.sessiz_mi(x) else ""))
        else:
            _log(f"{kanal}: ses yok")
    if not sesler:
        raise SystemExit("Hiç ses parçası bulunamadı.")
    if bilgi.get("yuz_yuze") and "ben" in sesler:  # tek mikrofonda herkes var: konuşmacılar ondan ayrılır
        sesler = {"diger": sesler["ben"]}
    if "ben" not in sesler and S.sessiz_mi(sesler["diger"]):
        notlar.append("Kayıt baştan sona sessiz: mikrofon kapalı ya da yanlış cihaz seçilmiş olabilir.")

    # 2) Modeller
    from . import motor
    model = None
    istem = motor.ipucu(ayar.sozluk, katilimcilar + [ayar.ben_adi if ayar.ben_adi != "Ben" else ""])
    dil = (ayar.dil or "").strip() or None

    def whisper():
        nonlocal model
        if model is None:
            model = motor.whisper_yukle(model_adi or ayar.whisper_model, ayar.modeller, cihaz)
        return model

    def gpu_yedekli(is_):
        """is_(model); ekran kartının belleği yetmezse (oyun, render) işi CPU'da baştan yapar."""
        nonlocal model
        try:
            return is_(whisper())
        except RuntimeError as e:
            if not re.search(r"cuda|out of memory|cublas|cudnn", str(e), re.I):
                raise
            _log(f"⚠ ekran kartı yetmedi, işlemciyle sürüyor (yavaş): {str(e)[:120]}")
            model = None
            model = motor.whisper_yukle(model_adi or ayar.whisper_model, ayar.modeller, "cpu")
            return is_(model)

    ben_ifadeleri, diger_ifadeleri = [], []
    ben_kel, diger_kel = [], []
    diger_var = "diger" in sesler and not S.sessiz_mi(sesler["diger"])

    # 3) Konuşmacı ayrımı CPU'da, arka planda: Whisper GPU'da dökerken paralel ilerler.
    ayrim_isi = None
    if diger_var:
        # Ayrı süreç: sherpa-onnx çalışırken Python kilidini (GIL) tutuyor; iş parçacığında koşunca
        # Whisper'ı aç bırakıyordu (ölçüm: 6 dk kayıt, mikrofon dökümü 2 sn → 64 sn).
        from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
        havuz = (ThreadPoolExecutor(max_workers=1) if os.environ.get("TUTANAK_AYRIM_ISPARCACIGI")
                 else ProcessPoolExecutor(max_workers=1))
        t_ayrim = time.time()
        ayrim_isi = havuz.submit(motor.ayir, sesler["diger"], ayar.modeller, kisi)

    # 4) Mikrofon = kaydı alan kişi
    if "ben" in sesler and not S.sessiz_mi(sesler["ben"]):
        t = time.time()
        kilit.asama("model yükleniyor")
        ben_kel = gpu_yedekli(lambda m: motor.dok(m, sesler["ben"], dil, istem, kilit.oran("mikrofon dökülüyor")))
        _log(f"mikrofon döküldü: {len(ben_kel)} kelime · {time.time() - t:.0f} sn")
    elif "ben" in sesler:
        notlar.append("Mikrofon kanalı sessiz: mikrofon kapalı ya da yanlış cihaz seçilmiş olabilir.")

    # 5) Sistem sesi = diğerleri: tek seferde döküm + kelime → konuşmacı
    merkezler = {}
    eslesme = {}
    elle: dict[str, str] = {}
    if diger_var:
        x = sesler["diger"]
        t = time.time()
        diger_kel = gpu_yedekli(lambda m: motor.dok(m, x, dil, istem, kilit.oran("karşı taraf dökülüyor")))
        _log(f"sistem sesi döküldü: {len(diger_kel)} kelime · {time.time() - t:.0f} sn")
        kilit.asama("konuşmacılar ayrılıyor")
        try:
            parcalar = ayrim_isi.result()
        except Exception as e:  # döküm boşa gitmesin: konuşmacısız sürdür
            _log(f"⚠ konuşmacı ayrımı başarısız, herkes tek kişi (K0) yazılacak: {e}")
            notlar.append("Konuşmacı ayrımı çalışmadı; karşı taraf tek kişi (K0) görünüyor. "
                          "`tutanak doktor` ile denetle, sonra `tutanak isle`.")
            parcalar = [Parca(0.0, len(x) / S.SR, 0)]
        havuz.shutdown()
        diger_kel, _ = gpu_yedekli(lambda m: motor.bosluklari_doldur(
            m, x, [(p.bas, p.son) for p in parcalar], diger_kel, dil, istem))
        konusmaci_sayisi = len({p.konusmaci for p in parcalar})
        _log(f"ayrım: {len(parcalar)} parça · {konusmaci_sayisi} konuşmacı · {time.time() - t_ayrim:.0f} sn (paralel)")
        etiket = kelimelere_konusmaci(diger_kel, parcalar)
        etiket = [f"K{e}" if e is not None else "K?" for e in etiket]

        # 6) Ses gömmeleri: cümle düzeyinde düzeltme, sonra ses profilleriyle adlandır
        try:
            g = motor.Gommeci(ayar.modeller)
            merkezler = g.kume_merkezleri(x, parcalar)
            from .kisiler import kumeleri_birlestir
            sure = {}
            for p in parcalar:
                sure[f"K{p.konusmaci}"] = sure.get(f"K{p.konusmaci}", 0.0) + p.son - p.bas
            eslem, merkezler = kumeleri_birlestir(merkezler, ayar.kume_birlestir, sure)
            if any(a != b for a, b in eslem.items()):
                _log("  aynı kişinin kümeleri birleştirildi: " +
                     ", ".join(f"{a}→{b}" for a, b in sorted(eslem.items()) if a != b))
                etiket = [eslem.get(e, e) for e in etiket]
            if os.environ.get("TUTANAK_YENIDEN_ATA", "1") != "0":
                etiket = motor.yeniden_ata(diger_kel, etiket, g, x, merkezler)
        except Exception as e:
            _log(f"  gömme adımı atlandı: {e}")
        diger_ifadeleri = ifadelere_bol(diger_kel, etiket, "diger")
        sinirlari_duzelt(diger_ifadeleri)
        diger_ifadeleri = temizle_ifadeler(diger_ifadeleri)
        try:
            from .kisiler import Profiller, esle
            pr = Profiller(ayar.profil_dosyasi)
            if pr.veri:
                bulunan = esle(merkezler, pr.veri, ayar.ses_esigi)
                eslesme = {k: ad for k, (ad, _) in bulunan.items()}
                for k, (ad, skor) in sorted(bulunan.items()):
                    _log(f"  tanındı: {k} → {ad} (benzerlik {skor:.2f})")
                etiketleri_uygula(diger_ifadeleri, eslesme)
        except Exception as e:
            _log(f"  ses profili adımı atlandı: {e}")
        elle = elle_adlar(klasor, merkezler)
        if elle:  # daha önce `adlandir` ile verilen adlar yeniden işlemede kaybolmasın
            _log("  elle verilen adlar korundu: " + ", ".join(f"{k} → {ad}" for k, ad in sorted(elle.items())))
            etiketleri_uygula(diger_ifadeleri, elle)
        if not kisi and konusmaci_sayisi > 1 and not katilimcilar:
            notlar.append("Konuşmacı sayısı verilmedi; ayrım otomatik. Biliniyorsa `--kisi N` ayrımı iyileştirir.")

    # 7) Kulaklıksız kayıtta mikrofona sızan karşı taraf sesi: önce kelime, sonra ifade düzeyinde
    if ben_kel or ("ben" in sesler and not S.sessiz_mi(sesler["ben"])):
        e_ben, k_ben = etkinlik(sesler["ben"])
        ben_kel, _ = gpu_yedekli(lambda m: motor.bosluklari_doldur(
            m, sesler["ben"], motor.etkin_bolgeler(e_ben, k_ben), ben_kel, dil, istem))
    atilan_kel = 0
    if ben_kel and diger_kel:
        etkin, kare = etkinlik(sesler["diger"])
        ben_kel, n1 = enerji_yankisi(ben_kel, kelime_seviyeleri(ben_kel, sesler["ben"]), etkin, kare)
        ben_kel, n2 = yanki_kelimelerini_at(ben_kel, diger_kel)
        atilan_kel = n1 + n2
    if ben_kel:
        ben_ifadeleri = temizle_ifadeler(ifadelere_bol(ben_kel, [ayar.ben_adi] * len(ben_kel), "ben"))
    atilan = 0
    if ben_ifadeleri and diger_ifadeleri:
        ben_ifadeleri, atilan = yankiyi_ayikla(ben_ifadeleri, diger_ifadeleri)
    if atilan_kel or atilan:
        _log(f"yankı: mikrofondan {atilan_kel} kelime + {atilan} ifade ayıklandı (kulaklık takılı değildi)")
        if atilan_kel > 30 or atilan > 3:
            notlar.append("Mikrofon karşı tarafı da duymuş; yankı ayıklandı. Bir dahakine kulaklık tak.")

    kilit.asama("yazılıyor")
    ifadeler = sorted(ben_ifadeleri + diger_ifadeleri, key=lambda i: i.bas)
    terimler = [*ayar.sozluk, *katilimcilar, ayar.ben_adi]
    gercek = [i for i in ifadeler if not ipucu_yankisi_mi(i.metin, i.guven, terimler)]
    if len(gercek) < len(ifadeler):
        _log(f"uydurma: ipucundaki adları sayan {len(ifadeler) - len(gercek)} ifade atıldı")
        ifadeler = gercek
    n = duzelt.uygula(ifadeler, duzelt.oku(ayar.duzeltme_dosyasi))
    if n:
        _log(f"düzeltme sözlüğü: {n} yer düzeltildi")
    yaz_json(os.path.join(klasor, "konusmacilar.json"),
             {"merkezler": merkezler, "eslesme": eslesme, "elle": elle}, ensure_ascii=False)
    yollar = hepsini_yaz(klasor, ifadeler, kareler(klasor), isaretler(klasor), bilgi, notlar)
    try:
        S.karisim(klasor)
    except Exception as e:
        _log(f"karışım (izleyici sesi) yazılamadı: {e}")

    try:
        from .arama import Dizin
        Dizin(ayar.kayitlar).guncelle(klasor)
    except Exception as e:
        _log(f"arama dizini güncellenemedi: {e}")

    ist = konusma_istatistigi(ifadeler)
    _log(f"\nbitti · {time.time() - t_bas:.0f} sn · {len(ifadeler)} ifade · {len(kareler(klasor))} kare")
    for t in ist:
        _log(f"  {t['kim']:<14} %{t['pay']:<5} {kisa_sure(t['sure'])}")
    tanimsiz = sorted({i.kim for i in ifadeler if re.fullmatch(r"K(\d+|\?)", i.kim)})
    if tanimsiz:
        _log(f"\nTanınmayan konuşmacılar: {', '.join(tanimsiz)}. Adlandır ve sesini öğret:\n"
             f"  tutanak adlandir {tanimsiz[0]}=<Ad> --ogret")
    _log(yollar["md"])
    return yollar
