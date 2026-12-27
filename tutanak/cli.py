"""tutanak — komut satırı.

  tutanak panel                           küçük pencere: tıklayarak kaydet, işaretle, bitir
  tutanak baslat "sprint planlama" --kisiler "Cengiz,Mert"
  tutanak baslat "fizik" --yuz-yuze --ders   aynı odadakiler (yalnız mikrofon) · ders notu düzeni
  tutanak aktar kayit.m4a                 hazır ses/video dosyasını dök ve notla
  tutanak durum | duraklat | devam | isaret "karar burada"
  tutanak durdur                          bitir + döküm + not (--isle: yalnız döküm, --yalniz: yalnız bitir)
  tutanak isle [kayıt] [--kisi N]        döküm: dokum.md/json/srt/vtt + izle.html
  tutanak not [kayıt]                     toplantı notu (Claude) → not.md (+ Obsidian)
  tutanak adlandir K0=Cengiz K1=Mert --ogret   etiketleri düzelt, sesleri öğren
  tutanak ara "bütçe" [--kim Cengiz]      bütün toplantılarda ara
  tutanak sor "bütçeye ne karar verdik?"   toplantılara soru sor, kaynaklı yanıt
  tutanak gorevler [--kim Mert]           bütün toplantılardan açık görevler
  tutanak duzelt "hacı katon=hackathon"   hep yanlış duyulan terimi öğret
  tutanak nobet [--otomatik]              toplantı başlayınca haber ver / kaydet
  tutanak liste | goster | kisiler | modeller | doktor | ayar | temizle | skill
"""
from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .ayar import ORNEK, ayar_yolu, yukle, oku_json, yaz_json


def _liste(s: str | None) -> list[str]:
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def k_baslat(a, ayar):
    from . import kontrol
    kontrol.baslat(ayar, a.ad or " ".join(a.konu) or "toplanti", _liste(a.kisiler), a.kisi, a.yuz_yuze,
                   "ders" if a.ders else "")


def k_aktar(a, ayar):
    from .aktar import aktar
    k = aktar(ayar, a.dosya, a.ad or "", _liste(a.kisiler), a.kisi, "ders" if a.ders else "", a.tarih or "")
    if a.yalniz:
        print(f"Dökmek için: tutanak isle \"{os.path.basename(k)}\" --not")
        return
    k_isle(argparse.Namespace(klasor=k, kisi=None, model=None, cpu=False, ham_sakla=False, not_=not a.isle,
                              ac=False), ayar)


def k_durdur(a, ayar):
    from . import kontrol
    k = kontrol.durdur(ayar)
    if a.yalniz:
        print(f"Dökmek için: tutanak isle \"{os.path.basename(k)}\" --not")
        return
    print("Döküm çıkarılıyor; bu pencereyi kapatma (kapanırsa: tutanak isle --not).", flush=True)
    k_isle(argparse.Namespace(klasor=k, kisi=None, model=None, cpu=False, ham_sakla=False,
                              not_=a.not_ or not a.isle, ac=False), ayar)


def k_isle(a, ayar):
    if getattr(a, "hepsi", False):
        return _hepsini_isle(a, ayar)
    from . import goster, kontrol
    from .isle import isle
    k = kontrol.sec(ayar, a.klasor)
    print("kayıt:", k, flush=True)
    isle(k, ayar, kisi=a.kisi, model_adi=a.model, cihaz="cpu" if a.cpu else "auto", ham_sil=not a.ham_sakla)
    html = goster.olustur(k)
    print("oynatıcı:", html)
    if a.not_ and ayar.not_motoru != "yok":
        from . import notyaz
        try:
            notyaz.yaz(k, ayar)
            goster.olustur(k)  # not oynatıcıya da girsin
        except Exception as e:  # döküm hazır; not sonradan yazılabilir
            print(f"\n⚠ Döküm hazır ama not yazılamadı: {e}\n"
                  f"  Yeniden dene: tutanak not \"{os.path.basename(k)}\"")
            sys.exit(1)
    if a.ac:
        os.startfile(html)  # noqa: S606 — kullanıcının kendi dosyası


def _hepsini_isle(a, ayar):
    """Yarım kalan ya da hiç işlenmemiş kayıtlar; biri başarısız olursa ötekiler sürer."""
    from . import kontrol
    bekleyen = kontrol.islenmemisler(ayar)
    print(f"{len(bekleyen)} işlenmemiş kayıt")
    hatali = []
    for k in bekleyen:
        try:
            k_isle(argparse.Namespace(**{**vars(a), "klasor": k, "hepsi": False, "ac": False}), ayar)
        except (SystemExit, Exception) as e:
            hatali.append(k)
            print(f"⚠ {os.path.basename(k)}: {e}")
    if hatali:
        raise SystemExit(f"{len(hatali)} kayıt tamamlanamadı: " + ", ".join(map(os.path.basename, hatali)))


def k_not(a, ayar):
    from . import goster, kontrol, notyaz
    govde = None
    if a.govde:
        with open(a.govde, encoding="utf-8") as f:
            govde = f.read()
    k = kontrol.sec(ayar, a.klasor)
    if a.ders:
        yol = os.path.join(k, "kayit.json")
        yaz_json(yol, {**oku_json(yol), "tur": "ders"}, ensure_ascii=False)
    notyaz.yaz(k, ayar, motor=a.motor, model=a.model, obsidian=not a.obsidian_yok, govde=govde)
    if os.path.exists(os.path.join(k, "dokum.json")):
        goster.olustur(k)


def k_sor(a, ayar):
    from . import kontrol, sor
    tek = kontrol.sec(ayar, a.kayit) if a.kayit else None
    print("\n" + sor.sor(ayar, " ".join(a.soru), kontrol.kayitlar(ayar), tek, a.motor, a.model))


def k_gorevler(a, ayar):
    import datetime as dt
    from . import gorevler, kontrol
    from .arama import sade
    hepsi = gorevler.topla(ayar, kontrol.kayitlar(ayar), a.kim, a.hepsi)
    if a.bitti:
        uyan = [g for g in hepsi if not g["bitti"] and sade(a.bitti) in sade(g["ne"])]
        if len(uyan) != 1:
            raise SystemExit("Eşleşen açık görev yok." if not uyan else "Birden çok görev eşleşti, daha ayırt edici yaz:\n" +
                             "\n".join(f"  - {g['ne']}" for g in uyan))
        gorevler.bitir(uyan[0])
        print(f"✅ {uyan[0]['ne']}")
        return
    if not hepsi:
        print("Açık görev yok.")
    bugun = dt.date.today().isoformat()
    for g in hepsi:
        gec = "  ⚠ gecikti" if g["tarih"] and g["tarih"] < bugun and not g["bitti"] else ""
        print(f" [{'x' if g['bitti'] else ' '}] {g['kim'] + ': ' if g['kim'] else ''}{g['ne']}"
              f"{' 📅 ' + g['tarih'] if g['tarih'] else ''}{gec}   · {g['toplanti']}")


def k_duzelt(a, ayar):
    from . import duzelt, goster, kontrol
    from .cikti import hepsini_yaz, json_oku
    from .isle import isaretler, kareler
    yol = ayar.duzeltme_dosyasi
    if a.sil:
        print("silindi:" if duzelt.sil(yol, a.sil) else "böyle bir düzeltme yok:", a.sil)
        return
    ciftler = {}
    for e in a.ciftler:
        y, ayrac, d = e.partition("=")
        if not ayrac or not y.strip() or not d.strip():
            raise SystemExit(f"Biçim: \"yanlış=doğru\" (verilen: {e})")
        ciftler[y] = d
    if not ciftler:
        for y, d in duzelt.oku(yol).items():
            print(f"  {y} → {d}")
        return
    sozluk = duzelt.ekle(yol, ciftler)
    print("öğrenildi; bundan sonraki dökümlerde kendiliğinden düzelir.")
    hedef = [k for k in (kontrol.kayitlar(ayar) if a.hepsi else kontrol.kayitlar(ayar)[:1])
             if os.path.exists(os.path.join(k, "dokum.json")) and not kontrol.islem(k)]
    for k in hedef:
        veri, ifadeler = json_oku(k)
        n = duzelt.uygula(ifadeler, sozluk)
        if n:
            bilgi = oku_json(os.path.join(k, "kayit.json"))
            bilgi.setdefault("ad", veri.get("ad"))
            hepsini_yaz(k, ifadeler, kareler(k), isaretler(k), bilgi, veri.get("notlar"))
            goster.olustur(k)
            print(f"  {os.path.basename(k)}: {n} yer düzeltildi")


def k_panel(a, ayar):
    from . import panel
    if a.kisayol:
        print("Masaüstü kısayolu:", panel.kisayol())
    else:
        panel.calistir(ayar)


def k_goster(a, ayar):
    from . import goster, kontrol
    html = goster.olustur(kontrol.sec(ayar, a.klasor))
    print(html)
    if not a.yazdir and os.name == "nt":
        os.startfile(html)  # noqa: S606


def _elle_kaydet(k, ifadeler):
    """Verilen adları kümeyle birlikte sakla: yeniden işlemede (`isle`) kaybolmasın."""
    kj = os.path.join(k, "konusmacilar.json")
    if not os.path.exists(kj):
        return
    veri = oku_json(kj)
    veri["elle"] = {i.ham: i.kim for i in ifadeler
                    if i.ham in veri.get("merkezler", {}) and i.kim not in (i.ham, veri.get("eslesme", {}).get(i.ham))}
    yaz_json(kj, veri, ensure_ascii=False)


def k_adlandir(a, ayar):
    from . import goster, kontrol
    from .birlestir import etiketleri_uygula
    from .cikti import hepsini_yaz, json_oku
    from .isle import isaretler, kareler
    k = kontrol.sec(ayar, a.klasor)
    eslesme = {}
    for e in a.eslesme:
        if "=" not in e:
            raise SystemExit(f"Biçim: K0=Ad (verilen: {e})")
        x, y = e.split("=", 1)
        eslesme[x.strip()] = y.strip()
    if kontrol.islem(k):
        raise SystemExit("Bu kayıt şu an işleniyor; bitince yeniden dene.")
    veri, ifadeler = json_oku(k)
    etiketleri_uygula(ifadeler, eslesme)
    _elle_kaydet(k, ifadeler)
    bilgi = oku_json(os.path.join(k, "kayit.json"))
    bilgi.setdefault("ad", veri.get("ad"))
    hepsini_yaz(k, ifadeler, kareler(k), isaretler(k), bilgi, veri.get("notlar"))
    goster.olustur(k)
    print("etiketler güncellendi:", ", ".join(f"{x} → {y}" for x, y in eslesme.items()))
    if a.ogret:
        from .kisiler import Profiller
        kj = os.path.join(k, "konusmacilar.json")
        merkez = oku_json(kj).get("merkezler", {}) if os.path.exists(kj) else {}
        pr = Profiller(ayar.profil_dosyasi)
        for x, ad in eslesme.items():
            if x in merkez:
                n = pr.ogret(ad, merkez[x])
                print(f"ses öğrenildi: {ad} ({n} toplantı örneği)")
            else:
                print(f"{x} için ses örneği yok (yalnız karşı taraf kanalındaki K0, K1… öğretilebilir)")
        pr.kaydet()
    try:
        from .arama import Dizin
        Dizin(ayar.kayitlar).guncelle(k)
    except Exception:
        pass
    if os.path.exists(os.path.join(k, "not.md")):
        print(f"Not eski adlarla yazılmıştı; yenilemek için: tutanak not \"{os.path.basename(k)}\"")


def k_kisiler(a, ayar):
    from .kisiler import Profiller
    pr = Profiller(ayar.profil_dosyasi)
    if a.sil:
        print("silindi" if pr.sil(a.sil) else "böyle bir profil yok", a.sil)
        pr.kaydet()
        from . import kontrol
        n = pr.kayitlardan_sil(a.sil, kontrol.kayitlar(ayar))
        if n:
            print(f"{n} kaydın içindeki ses gömmesi de silindi")
        return
    if not pr.veri:
        print("Henüz ses profili yok. Bir toplantıyı işledikten sonra: tutanak adlandir K0=Ad --ogret")
    for ad in pr.adlar():
        print(f"  {ad:<20} {int(round(pr.veri[ad]['ornek']))} örnek")


def k_ara(a, ayar):
    from . import kontrol
    from .arama import Dizin
    from .cikti import kisa_sure
    d = Dizin(ayar.kayitlar)
    d.hepsini_guncelle(kontrol.kayitlar(ayar))
    sonuc = d.ara(" ".join(a.sorgu), a.kim, a.sinir)
    if not sonuc:
        print("Bulunamadı.")
    son = None
    for s in sonuc:
        if s["klasor"] != son:
            print(f"\n{s['ad']}  ({os.path.basename(s['klasor'])})")
            son = s["klasor"]
        print(f"  {kisa_sure(s['t']):>8}  {s['kim']}: {s['metin']}")


def k_liste(a, ayar):
    import datetime as dt
    from . import kontrol
    from .cikti import kisa_sure
    hepsi = kontrol.kayitlar(ayar)
    if not hepsi:
        print("Kayıt yok:", ayar.kayitlar)
    for k in hepsi[: a.sinir]:
        b = oku_json(os.path.join(k, "kayit.json"))
        durum = "📝" if os.path.exists(os.path.join(k, "not.md")) else ("✓" if os.path.exists(
            os.path.join(k, "dokum.md")) else "·")
        sure = ""
        dj = os.path.join(k, "durum.json")
        if os.path.exists(dj):
            sure = kisa_sure(oku_json(dj)["t"])
        tarih = dt.datetime.fromtimestamp(b["baslangic"]).strftime("%d.%m %H:%M") if "baslangic" in b else "?"
        print(f" {durum} {tarih}  {sure:>8}  {b.get('ad', os.path.basename(k))}")
    print("\n📝 not var · ✓ döküm var · · işlenmedi")


def k_nobet(a, ayar):
    from . import nobet
    try:
        nobet.calistir(ayar, a.otomatik, a.isle)
    except KeyboardInterrupt:
        print("\nnöbet bitti")


def k_modeller(a, ayar):
    from . import modeller
    whisper = [ayar.whisper_model] if not a.kucuk else [ayar.yedek_model]
    modeller.hepsi(ayar.modeller, whisper, a.gomme)


def k_doktor(a, ayar):
    from . import doktor
    sys.exit(doktor.calistir(ayar, a.derin))


def k_ayar(a, ayar):
    yol = ayar_yolu()
    if a.olustur:
        if os.path.exists(yol):
            print("zaten var:", yol)
        else:
            os.makedirs(os.path.dirname(yol), exist_ok=True)
            open(yol, "w", encoding="utf-8").write(ORNEK)
            print("oluşturuldu:", yol)
        return
    from dataclasses import asdict
    print("#", yol, "(var)" if os.path.exists(yol) else "(yok, varsayılanlar)")
    for k, v in asdict(ayar).items():
        print(f"{k} = {v!r}")


def k_temizle(a, ayar):
    from . import kontrol, saklama
    yollar = saklama.adaylar(kontrol.kayitlar(ayar), a.gun, a.kareler)
    boy = sum(os.path.getsize(y) for y in yollar)
    print(f"{len(yollar)} dosya, {boy / 1e9:.2f} GB ({a.gun} günden eski, işlenmiş kayıtlar)")
    for y in yollar[:15]:
        print("  ", y)
    if len(yollar) > 15:
        print(f"   … {len(yollar) - 15} dosya daha")
    if not a.uygula:
        print("\nKuru çalıştırma. Geri Dönüşüm Kutusu'na göndermek için: --uygula")
    elif yollar:
        saklama.cope(yollar)
        print("Geri Dönüşüm Kutusu'na gönderildi.")


def k_skill(a, ayar):
    kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hedef = os.path.join(os.path.expanduser("~"), ".claude", "skills", "tutanak")
    os.makedirs(hedef, exist_ok=True)
    metin = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "SKILL.md"), encoding="utf-8").read()
    metin = metin.replace("{{PY}}", sys.executable.replace("\\", "/")).replace("{{KOK}}", kok.replace("\\", "/"))
    with open(os.path.join(hedef, "SKILL.md"), "w", encoding="utf-8") as f:
        f.write(metin)
    print("Claude Code skill'i kuruldu:", hedef)


def main(argv: list[str] | None = None) -> None:
    for akim in (sys.stdout, sys.stderr):
        try:
            akim.reconfigure(encoding="utf-8")
        except Exception:
            pass
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        from . import kontrol
        kontrol.durum(yukle())
        print("\nBaşlat: tutanak baslat \"konu\"   Bitir + döküm + not: tutanak durdur   Bütün komutlar: tutanak -h")
        return
    ap = argparse.ArgumentParser(prog="tutanak", description="Yerel toplantı kaydı, konuşmacı ayrımlı döküm ve not.")
    ap.add_argument("--surum", action="version", version=f"tutanak {__version__}")
    alt = ap.add_subparsers(dest="komut", required=True, metavar="komut")

    p = alt.add_parser("baslat", help="kaydı arka planda başlat")
    p.add_argument("konu", nargs="*", help="toplantının konusu")
    p.add_argument("--ad", help="konu (eski biçim)")
    p.add_argument("--kisiler", help="katılımcı adları, virgülle (Whisper'a ipucu, nota bağlam)")
    p.add_argument("--kisi", type=int, help="karşı taraftaki konuşmacı sayısı (biliniyorsa)")
    p.add_argument("--yuz-yuze", action="store_true", help="herkes aynı odada: yalnız mikrofon, konuşmacılar ondan ayrılır")
    p.add_argument("--ders", action="store_true", help="not, ders notu düzeninde yazılsın")
    p.set_defaults(f=k_baslat)

    p = alt.add_parser("aktar", help="hazır ses/video dosyasını dök ve notunu yaz")
    p.add_argument("dosya", help="telefon kaydı, indirilmiş toplantı ya da ders videosu (dosyaya dokunulmaz)")
    p.add_argument("--ad", help="konu (yoksa dosya adı)")
    p.add_argument("--kisiler", help="konuşanların adları, virgülle")
    p.add_argument("--kisi", type=int, help="konuşmacı sayısı (biliniyorsa)")
    p.add_argument("--tarih", help="kaydın başladığı an, ör. \"2026-12-20 14:00\" (yoksa dosyanın tarihi)")
    p.add_argument("--ders", action="store_true", help="not, ders notu düzeninde yazılsın")
    p.add_argument("--isle", action="store_true", help="dök ama not yazma")
    p.add_argument("--yalniz", action="store_true", help="yalnız içe al")
    p.set_defaults(f=k_aktar)

    alt.add_parser("durum", help="süren kayıt: süre, ses seviyeleri, uyarılar").set_defaults(
        f=lambda a, y: __import__("tutanak.kontrol", fromlist=["x"]).durum(y))
    p = alt.add_parser("durdur", help="kaydı bitir, dök ve not yaz")
    p.add_argument("--yalniz", action="store_true", help="yalnız kaydı bitir")
    p.add_argument("--isle", action="store_true", help="dök ama not yazma")
    p.add_argument("--not", dest="not_", action="store_true", help="dök ve not yaz (varsayılan)")
    p.set_defaults(f=k_durdur)
    alt.add_parser("duraklat", help="kaydı duraklat").set_defaults(
        f=lambda a, y: __import__("tutanak.kontrol", fromlist=["x"]).duraklat(y, False))
    alt.add_parser("devam", help="duraklatılan kaydı sürdür").set_defaults(
        f=lambda a, y: __import__("tutanak.kontrol", fromlist=["x"]).duraklat(y, True))
    p = alt.add_parser("isaret", help="şu ana ⭐ işaret koy")
    p.add_argument("metin", nargs="*")
    p.set_defaults(f=lambda a, y: __import__("tutanak.kontrol", fromlist=["x"]).isaret(y, " ".join(a.metin)))

    p = alt.add_parser("isle", help="döküm çıkar (konuşmacı ayrımı + Whisper)")
    p.add_argument("klasor", nargs="?", help="kayıt klasörü ya da adının bir parçası (yoksa en yeni)")
    p.add_argument("--kisi", type=int, help="karşı taraftaki konuşmacı sayısı")
    p.add_argument("--model", help="Whisper modeli (ad, HF repo ya da klasör)")
    p.add_argument("--cpu", action="store_true", help="GPU'yu deneme")
    p.add_argument("--ham-sakla", action="store_true", help="ham WAV parçalarını silme")
    p.add_argument("--not", dest="not_", action="store_true", help="ardından not yaz")
    p.add_argument("--ac", action="store_true", help="bitince oynatıcıyı aç")
    p.add_argument("--hepsi", action="store_true", help="işlenmemiş bütün kayıtlar")
    p.set_defaults(f=k_isle)

    p = alt.add_parser("not", help="dökümden toplantı notu yaz (Claude)")
    p.add_argument("klasor", nargs="?")
    p.add_argument("--motor", choices=["claude-cli", "api"])
    p.add_argument("--model")
    p.add_argument("--obsidian-yok", action="store_true")
    p.add_argument("--govde", metavar="DOSYA", help="modeli çağırma, bu dosyadaki hazır notu yerine koy")
    p.add_argument("--ders", action="store_true", help="ders notu düzeninde yaz")
    p.set_defaults(f=k_not)

    p = alt.add_parser("panel", help="küçük kontrol penceresi")
    p.add_argument("--kisayol", action="store_true", help="masaüstüne kısayol koy")
    p.set_defaults(f=k_panel)

    p = alt.add_parser("sor", help="toplantılara soru sor (Claude, kaynak göstererek)")
    p.add_argument("soru", nargs="+")
    p.add_argument("--kayit", help="yalnız bu kayıt (adının bir parçası)")
    p.add_argument("--motor", choices=["claude-cli", "api"])
    p.add_argument("--model")
    p.set_defaults(f=k_sor)

    p = alt.add_parser("gorevler", help="bütün toplantılardan çıkan açık görevler")
    p.add_argument("--kim")
    p.add_argument("--hepsi", action="store_true", help="bitenler de")
    p.add_argument("--bitti", metavar="METİN", help="metni geçen görevi notunda işaretle")
    p.set_defaults(f=k_gorevler)

    p = alt.add_parser("duzelt", help="hep yanlış duyulan terimi öğret: \"yanlış=doğru\"")
    p.add_argument("ciftler", nargs="*")
    p.add_argument("--hepsi", action="store_true", help="eski dökümlerin hepsine de uygula (yoksa yalnız en yeni)")
    p.add_argument("--sil", metavar="YANLIŞ")
    p.set_defaults(f=k_duzelt)

    p = alt.add_parser("goster", help="oynatıcıyı (izle.html) üret ve aç")
    p.add_argument("klasor", nargs="?")
    p.add_argument("--yazdir", action="store_true", help="açma, yalnız yolu yaz")
    p.set_defaults(f=k_goster)

    p = alt.add_parser("adlandir", help="K0/K1 etiketlerini adlandır; --ogret ile sesi hatırla")
    p.add_argument("eslesme", nargs="+", help="K0=Cengiz K1=Mert")
    p.add_argument("--klasor")
    p.add_argument("--ogret", action="store_true", help="sesleri profillere ekle (sonraki toplantılarda otomatik)")
    p.set_defaults(f=k_adlandir)

    p = alt.add_parser("kisiler", help="kayıtlı ses profilleri")
    p.add_argument("--sil", metavar="AD")
    p.set_defaults(f=k_kisiler)

    p = alt.add_parser("ara", help="bütün toplantılarda tam metin arama")
    p.add_argument("sorgu", nargs="+")
    p.add_argument("--kim", help="yalnız bu konuşmacı")
    p.add_argument("--sinir", type=int, default=40)
    p.set_defaults(f=k_ara)

    p = alt.add_parser("liste", help="kayıtlar")
    p.add_argument("--sinir", type=int, default=30)
    p.set_defaults(f=k_liste)

    p = alt.add_parser("nobet", help="toplantı uygulaması mikrofonu açınca haber ver")
    p.add_argument("--otomatik", action="store_true", help="kaydı kendiliğinden başlat/bitir")
    p.add_argument("--isle", action="store_true", help="(--otomatik ile) bitince döküm + not")
    p.set_defaults(f=k_nobet)

    p = alt.add_parser("modeller", help="modelleri indir")
    p.add_argument("--kucuk", action="store_true", help="büyük Whisper yerine small")
    p.add_argument("--gomme", choices=["wespeaker", "3dspeaker"], default="wespeaker")
    p.set_defaults(f=k_modeller)

    p = alt.add_parser("doktor", help="kurulum denetimi")
    p.add_argument("--derin", action="store_true", help="Whisper'ı da yükleyip dene")
    p.set_defaults(f=k_doktor)

    p = alt.add_parser("ayar", help="ayarları göster")
    p.add_argument("--olustur", action="store_true", help="örnek ayar.toml yaz")
    p.set_defaults(f=k_ayar)

    p = alt.add_parser("temizle", help="eski kayıtların seslerini çöpe gönder (döküm/not kalır)")
    p.add_argument("--gun", type=int, default=60)
    p.add_argument("--kareler", action="store_true", help="ekran karelerini de")
    p.add_argument("--uygula", action="store_true")
    p.set_defaults(f=k_temizle)

    alt.add_parser("skill", help="Claude Code skill'ini kur").set_defaults(f=k_skill)

    a = ap.parse_args(argv)
    a.f(a, yukle())


if __name__ == "__main__":
    main()
