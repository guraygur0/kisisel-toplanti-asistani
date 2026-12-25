"""1.3: kilit, süreç kimliği, ad koruma, düzeltme sözlüğü, görevler, soru bağlamı, panel durumu."""
import contextlib
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tutanak import ayar as ayar_mod  # noqa: E402
from tutanak import cli, duzelt, gorevler, goster, isle, kontrol, notyaz, panel, sor  # noqa: E402
from tutanak.ayar import Ayar  # noqa: E402
from tutanak.birlestir import Ifade  # noqa: E402
from tutanak.cikti import hepsini_yaz, json_oku  # noqa: E402


class Ortam(unittest.TestCase):
    """Geçici ev + kayıt klasörü; kullanıcının ~/.tutanak'ına dokunmaz."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        y = mock.patch.object(ayar_mod, "EV", os.path.join(self.d, "ev"))
        y.start()
        self.addCleanup(y.stop)
        os.makedirs(os.path.join(self.d, "ev"))
        self.ayar = Ayar(kayitlar=os.path.join(self.d, "k"), obsidian_klasor=os.path.join(self.d, "obs"))
        os.makedirs(self.ayar.obsidian_klasor)

    def kayit(self, klasor, ad, gun, sozler=(), **bilgi):
        k = os.path.join(self.ayar.kayitlar, klasor)
        os.makedirs(k)
        b = {"ad": ad, "baslangic": dt.datetime(2026, 12, gun, 10).timestamp(), **bilgi}
        with open(os.path.join(k, "kayit.json"), "w", encoding="utf-8") as f:
            json.dump(b, f)
        if sozler:
            hepsini_yaz(k, [Ifade(i * 10.0, i * 10.0 + 5, kim, m, ham=ham) for i, (ham, kim, m) in enumerate(sozler)],
                        [], [], b)
        return k

    def cli(self, *arg):
        c = io.StringIO()
        with mock.patch.object(cli, "yukle", lambda: self.ayar), contextlib.redirect_stdout(c):
            cli.main(list(arg))
        return c.getvalue()

    def notla(self, k, govde):
        with open(os.path.join(k, "dokum.md"), "a", encoding="utf-8"):
            pass
        with contextlib.redirect_stdout(io.StringIO()):
            return notyaz.yaz(k, self.ayar, govde=govde)


class Surec(Ortam):
    def test_pid_baska_programa_gecmisse_bizim_degil(self):
        self.assertTrue(kontrol.ayni_surec(os.getpid(), time.time()))
        self.assertFalse(kontrol.ayni_surec(0, time.time()))
        with mock.patch.object(kontrol, "surec_baslangici", lambda p: 5000.0):
            self.assertFalse(kontrol.ayni_surec(os.getpid(), 1000.0))

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_surec_baslangici_gercek(self):
        once = time.time()
        p = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        try:
            self.assertAlmostEqual(kontrol.surec_baslangici(p.pid), once, delta=3)
        finally:
            p.communicate(b"\n")

    def test_yeniden_baslatmadan_sonra_yeni_kayit_engellenmez(self):
        k = self.kayit("x", "x", 1)
        ayar_mod.yaz_json(kontrol.aktif_yolu(self.ayar), {"klasor": k, "pid": os.getpid()})
        with mock.patch.object(kontrol, "surec_baslangici", lambda p: time.time() + 100), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(kontrol.aktif(self.ayar))
        self.assertTrue(os.path.exists(os.path.join(k, "BITTI")))


class KilitTest(Ortam):
    def test_ikinci_isleme_reddedilir_ve_iz_birakmaz(self):
        k = self.kayit("x", "x", 1)
        with kontrol.Kilit(k) as kilit:
            kilit.oran("dökülüyor")(0.42)
            self.assertEqual(kontrol.islem(k)["asama"], "dökülüyor %42")
            with self.assertRaises(SystemExit), kontrol.Kilit(k):
                pass
            self.assertIsNotNone(kontrol.islem(k))
        self.assertFalse(os.path.exists(os.path.join(k, kontrol.KILIT)))

    def test_olu_kilit_engellemez(self):
        k = self.kayit("x", "x", 1)
        ayar_mod.yaz_json(os.path.join(k, kontrol.KILIT), {"pid": 0, "bas": 1, "asama": "eski"})
        with kontrol.Kilit(k):
            pass

    def test_hata_kilidi_birakir(self):
        k = self.kayit("x", "x", 1)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            isle.isle(k, self.ayar)  # ses yok
        self.assertFalse(os.path.exists(os.path.join(k, kontrol.KILIT)))

    def test_islenmemisler(self):
        a = self.kayit("2026-a", "a", 1)
        self.kayit("2026-b", "b", 2, [("K0", "K0", "tamam")])
        os.makedirs(os.path.join(a, "ses"))
        self.assertEqual(kontrol.islenmemisler(self.ayar), [a])


class AdKoruma(Ortam):
    def test_yeniden_islemede_numara_degisse_de_ad_kalir(self):
        k = self.kayit("x", "x", 1, [("K0", "K0", "Merhaba."), ("K1", "K1", "Selam.")])
        ayar_mod.yaz_json(os.path.join(k, "konusmacilar.json"), {"merkezler": {"K0": [1, 0], "K1": [0, 1]}, "eslesme": {}})
        self.cli("adlandir", "K0=Cengiz")
        self.assertEqual(isle.elle_adlar(k, {"K0": [0.05, 1], "K1": [1, 0.05]}), {"K1": "Cengiz"})
        self.assertEqual(isle.elle_adlar(k, {"K0": [0.7, 0.75]}), {})  # benzemiyorsa ad verme


class Duzelt(Ortam):
    def test_turkce_harf_ek_ve_tam_kelime(self):
        s = {"hacı katon": "hackathon", "ıso": "ISO"}
        self.assertEqual(duzelt.metin_duzelt("Hacı Katon'a, HACI  KATON.", s), ("hackathon'a, hackathon.", 2))
        self.assertEqual(duzelt.metin_duzelt("Isolde ISO", s), ("Isolde ISO", 1))

    def test_zincirleme_ve_ters_bolu(self):
        self.assertEqual(duzelt.metin_duzelt("a b", {"a": "b", "b": "c"})[0], "b c")
        self.assertEqual(duzelt.metin_duzelt("yol", {"yol": r"C:\1\g<0>"})[0], r"C:\1\g<0>")

    def test_komut_en_yeni_dokumu_duzeltir(self):
        k = self.kayit("x", "x", 1, [("K0", "Ali", "Hacı katon cuma.")])
        self.cli("duzelt", "hacı katon=hackathon")
        self.assertEqual(json_oku(k)[1][0].metin, "hackathon cuma.")
        self.assertIn("hacı katon → hackathon", self.cli("duzelt"))
        self.assertIn("silindi", self.cli("duzelt", "--sil", "HACI KATON"))


GOVDE = "## Görevler\n- [ ] Mert: göçü bitir 📅 2026-12-09\n- [ ] **Ali**: sunumu hazırla\n- [x] Ali: eski iş\n"


class Gorevler(Ortam):
    def test_obsidianda_isaretlenen_bitmis_sayilir(self):
        k = self.kayit("t1", "Haftalık", 1)
        y = self.notla(k, GOVDE)
        self.assertEqual([g["ne"] for g in gorevler.topla(self.ayar, [k])], ["göçü bitir", "sunumu hazırla"])
        with open(y["obsidian"], encoding="utf-8") as f:
            m = f.read()
        yeni = os.path.join(self.ayar.obsidian_klasor, "adı değişmiş.md")
        os.remove(y["obsidian"])
        with open(yeni, "w", encoding="utf-8") as f:
            f.write(m.replace("- [ ] Mert", "- [x] Mert"))
        self.assertEqual([g["kim"] for g in gorevler.topla(self.ayar, [k])], ["Ali"])

    def test_bitti_yalniz_o_satiri_degistirir(self):
        k = self.kayit("t1", "Haftalık", 1)
        yol = self.notla(k, GOVDE)["obsidian"]
        with open(yol, encoding="utf-8", newline="") as f:
            once = f.read().replace("\n", "\r\n")
        with open(yol, "w", encoding="utf-8", newline="") as f:
            f.write(once)
        self.assertIn("✅ sunumu hazırla", self.cli("gorevler", "--bitti", "SUNUMU"))
        with open(yol, encoding="utf-8", newline="") as f:
            sonra = f.read()
        fark = [(a, b) for a, b in zip(once.split("\r\n"), sonra.split("\r\n")) if a != b]
        self.assertEqual(len(fark), 1)
        self.assertTrue(fark[0][1].startswith("- [x] **Ali**: sunumu hazırla ✅ "))
        self.assertEqual(once.count("\r\n"), sonra.count("\r\n"))
        with self.assertRaises(SystemExit):
            self.cli("gorevler", "--bitti", "olmayan")

    def test_kisi_ve_gecikme(self):
        self.notla(self.kayit("t1", "Haftalık", 1), GOVDE)
        c = self.cli("gorevler", "--kim", "mert")
        self.assertIn("göçü bitir", c)
        self.assertNotIn("sunumu", c)

    def test_onceki_toplantinin_acik_gorevleri_yeni_nota_tasinir(self):
        self.notla(self.kayit("t1", "HSD Haftalık", 1), GOVDE)
        self.notla(self.kayit("t0", "Başka", 2), "- [ ] X: alakasız")
        k = self.kayit("t2", "hsd haftalık", 8, [("K0", "K0", "Göç bitti.")])
        istem, _ = notyaz._baglam(k, self.ayar)
        self.assertIn("Mert: göçü bitir (son tarih 2026-12-09)", istem)
        self.assertNotIn("alakasız", istem)
        self.assertNotIn("eski iş", istem)

    def test_adsiz_kayitlar_birbirine_baglanmaz(self):
        self.notla(self.kayit("t1", "toplanti", 1), GOVDE)
        k = self.kayit("t2", "toplanti", 8, [("K0", "K0", "Selam.")])
        self.assertNotIn("göçü bitir", notyaz._baglam(k, self.ayar)[0])


class HazirNot(Ortam):
    def test_govde_cift_baslik_olusturmaz_ve_oynaticiya_girer(self):
        k = self.kayit("t1", "A", 1, [("K0", "K0", "Selam.")])
        dosya = os.path.join(self.d, "taslak.md")
        with open(dosya, "w", encoding="utf-8") as f:
            f.write("---\ntitle: x\n---\n## Özet\n- </script> kısa [00:05]\n")
        self.cli("not", "--govde", dosya)
        with open(os.path.join(k, "not.md"), encoding="utf-8") as f:
            m = f.read()
        self.assertEqual(m.count("title:"), 1)
        with open(os.path.join(k, "izle.html"), encoding="utf-8") as f:
            h = f.read()
        self.assertIn("kısa [00:05]", h)
        self.assertEqual(h.count("</script>"), 1)


class Sor(Ortam):
    def test_kokler(self):
        self.assertEqual(sor.kokler("Bütçeyle ilgili ne karar verdik?")[0], "bütçe")
        self.assertEqual(sor.kokler("ne dedi mi?"), [])

    def test_baglam_en_yeni_tam_digerleri_ilgili_yer(self):
        eski = self.kayit("2026-1", "Bütçe", 1, [("K0", "Ali", f"dolgu {i}") for i in range(20)] +
                          [("K1", "Mert", "Bütçeyi elli bin yaptık.")])
        self.kayit("2026-2", "İlgisiz", 2, [("K0", "Ali", "hava güzel")])
        yeni = self.kayit("2026-3", "Son", 3, [("K0", "Ali", "bugün kısa keselim")])
        m, n = sor.baglam(self.ayar, "bütçe ne oldu?", kontrol.kayitlar(self.ayar))
        self.assertEqual(n, 2)
        self.assertIn("bugün kısa keselim", m)
        self.assertIn("[03:20] Mert: Bütçeyi elli bin yaptık.", m)
        self.assertNotIn("dolgu 3\n", m)
        self.assertNotIn("hava güzel", m)
        self.assertEqual(sor.baglam(self.ayar, "x", kontrol.kayitlar(self.ayar), eski)[1], 1)
        self.assertLessEqual(len(sor.baglam(self.ayar, "x", [yeni], azami=50)[0]), 90)

    def test_soru_aracsiz_gider(self):
        self.kayit("2026-3", "Son", 3, [("K0", "Ali", "selam")])
        with mock.patch.object(notyaz, "claude_bul", lambda a: "claude"), \
                mock.patch.object(notyaz.subprocess, "run") as r:
            r.return_value = mock.Mock(returncode=0, stdout="yanıt", stderr="")
            self.assertIn("yanıt", self.cli("sor", "ne", "dendi"))
        arg = r.call_args[0][0]
        self.assertEqual(arg[arg.index("--tools") + 1], "")
        self.assertNotIn("--add-dir", arg)


class PanelDurum(Ortam):
    def test_haller(self):
        self.assertEqual(panel.durum_oku(self.ayar)["hal"], "bos")
        k = self.kayit("x", "Haftalık", 1)
        ayar_mod.yaz_json(kontrol.aktif_yolu(self.ayar), {"klasor": k, "pid": os.getpid()})
        ayar_mod.yaz_json(os.path.join(k, "durum.json"), {"t": 65, "kanallar": {"diger": {"seviye_db": -20, "son_ses": 60}}})
        d = panel.durum_oku(self.ayar)
        self.assertEqual((d["hal"], d["sure"], d["ad"]), ("kayit", "01:05", "Haftalık"))
        self.assertEqual(d["uyarilar"], ["Mikrofon KAYDEDİLMİYOR"])
        os.remove(kontrol.aktif_yolu(self.ayar))
        with kontrol.Kilit(k) as kilit:
            kilit.asama("yazılıyor")
            self.assertEqual(panel.durum_oku(self.ayar)["asama"], "yazılıyor")

    def test_uyarilar(self):
        c = {"diger": {"son_ses": 10}, "ben": {"son_ses": 595}}
        self.assertEqual(panel.uyarilar({"t": 600, "kanallar": c}, 1), ["Karşı taraf: 09:50 süredir ses yok"])
        self.assertEqual(panel.uyarilar({"t": 600, "kanallar": c, "duraklatildi": True}, 1), [])
        self.assertIn("yanıt vermiyor", panel.uyarilar({"t": 600, "kanallar": c}, 30)[0])

    def test_isleme_hatasi_gorunur(self):
        k = self.kayit("x", "x", 1)
        i = panel.Isleme(k, "isle", os.path.join(self.d, "yok-boyle-kayit"))
        i.p.wait(60)
        self.assertIn("bulunamadı", i.hata())


class IpucuYankisi(unittest.TestCase):
    def test_ad_listesi_uydurmasi(self):
        from tutanak.temizle import ipucu_yankisi_mi as f
        t = ["HSD", "Cengiz", "Mert", "Güray"]
        self.assertTrue(f("Mert, Cengiz, Mert, Güray, Güray...", 0.5, t))
        self.assertTrue(f("Toplantı notu. Geçen adlar ve terimler: Cengiz", 0.9, t))
        self.assertTrue(f("Cengiz, Mert.", 0.3, t))
        self.assertFalse(f("Cengiz, Mert.", 0.9, t))
        self.assertFalse(f("Mert?", 0.3, t))
        self.assertFalse(f("Geçen toplantı notu ve", 0.9, t))
        self.assertFalse(f("Mert, Cengiz, Mert, Güray geldi.", 0.5, t))


class AtomikYazim(Ortam):
    def test_okuyan_varken_yeniden_dener(self):
        yol, gercek, n = os.path.join(self.d, "a.json"), os.replace, []

        def yavas(a, b):
            n.append(1)
            if len(n) < 3:
                raise PermissionError
            gercek(a, b)
        with mock.patch.object(ayar_mod.os, "replace", yavas):
            ayar_mod.yaz_json(yol, {"a": 1})
        self.assertEqual(ayar_mod.oku_json(yol), {"a": 1})


class Oynatici(Ortam):
    def test_notsuz_kayit(self):
        k = self.kayit("t1", "A", 1, [("K0", "K0", "Selam.")])
        with open(goster.olustur(k), encoding="utf-8") as f:
            self.assertNotIn('"not":', f.read())


if __name__ == "__main__":
    unittest.main()
