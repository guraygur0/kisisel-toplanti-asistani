# Değişiklik günlüğü

## 1.4.0 — 2026-12-27

Baştan sona denetim.

Kayıt:

- **Kulaklık takıp çıkarma gerçekte çalışmıyordu:** PortAudio aygıt listesini kayıt sürdükçe donduruyor. Varsayılan
  aygıt artık doğrudan Windows'tan okunuyor, değişince akışlar yeniden kuruluyor (~1 sn boşluk)
- Görüşmeler için ayrı bir çıkış seçiliyse uyarı (toplantının sesi kaydedilmeyebilir)
- Kayıt başlarken pencere kapanırsa kayıt görünmez biçimde sürmüyor

Güvenlik ve gizlilik:

- Not yazan Claude bilgisayardaki her dosyayı okuyabiliyordu; artık yalnız kaydın klasörünü
- README ekranın bilgisayardan çıkmadığını söylüyordu; not yazımında kareler gönderilir. Yeni ayar: `nota_kareler`
- İndirilen ses modelinin SHA-256 özeti denetleniyor

Döküm:

- Karşı taraf az önce aynı sözcüğü söylediyse senin kısa yanıtın ("Tamam.", "Evet, olur.") yankı sanılıp siliniyordu
- Ekran kartının belleği yetmezse işlemciyle sürüyor
- Yarım kalmış satır ya da tek bozuk ses parçası bütün kaydın işlenmesini engellemiyor; okunamayan ses silinmiyor

Öteki:

- Nöbetçi, bilgisayar kapanırken açık kalmış uygulamayı "toplantıda" sanmıyor
- Kayıt konusuyla bulunuyor (`tutanak not "HSD haftalık"`); K ile başlayan adlar "tanınmayan" sayılmıyor
- Depo dışına kurulumda (`pip install .`) skill ve kayıt klasörü düzeldi; API ile not için `anthropic>=0.120`

## 1.3.0 — 2026-12-25

Repo adı: Kişisel Toplantı Asistanı (`kisisel-toplanti-asistani`). Komut hâlâ `tutanak`.

Yeni:

- `tutanak panel`: tıklanan küçük pencere (başlat, işaretle, duraklat, bitir + not); `--kisayol` masaüstüne koyar
- `tutanak sor`: toplantılara soru; kaynaklı (toplantı, tarih, dakika) yanıt
- `tutanak gorevler`: bütün notlardan açık görevler, geciken uyarısı, `--bitti`
- Aynı adlı toplantıda önceki açık görevler yeni notta izlenir ("Geçen toplantıdan")
- `tutanak duzelt "yanlış=doğru"`: hep yanlış duyulan terimler için kalıcı düzeltme sözlüğü
- `tutanak isle --hepsi`; `durum` işlemenin hangi aşamada olduğunu gösterir
- Oynatıcıda toplantı notu; nottaki [SS:DD] damgası o ana atlar
- `tutanak not --govde dosya.md`: hazır notu doğru başlık ve yerle kaydeder

Düzeltilen:

- Bilgisayar kapanıp açılınca eski kaydedicinin süreç numarası başka programa verilirse kayıt "sürüyor" görünüyor,
  yeni kayıt başlatılamıyordu
- `adlandir` ile verilen adlar kayıt yeniden işlenince kayboluyordu
- Aynı kayıt aynı anda iki kez işlenebiliyordu
- Sessiz mikrofonda Whisper, ipucu verilen adları konuşulmuş gibi yazabiliyordu ("Mert, Cengiz, Mert")
- Kayıt sırasında Windows saati eşitlenirse zaman çizgisi kayabiliyordu
- Durum dosyası okunurken yazma denemesi Windows'ta hata verebiliyordu

## 1.2.0 — 2026-12-23

Güvenilirlik: kayıt kaybettirebilecek hatalar ve kullanım.

- **Veri kaybı:** arşivleme yarıda kesilirse (bilgisayar kapandı, süreç öldü) sonraki `isle` yarım FLAC'ı tam
  sanıp ham sesi siliyordu. Arşiv artık geçici ada yazılıp bitince taşınıyor; eski yarım arşivler ham sesle
  karşılaştırılıp yeniden üretiliyor
- **Veri kaybı:** aynı dakikada aynı adla başlatılan ikinci kayıt ilkinin klasörüne yazıyordu
- Ses parçası geçişlerinde (10 dakikada bir, cihaz değişiminde) ~1 sn'lik ses sessizlikle eziliyordu; ölçülen
  boşluk artık en çok 0,06 sn
- Yeni cihaz açılamazsa eski kayıt sürüyor ve 3 sn'de bir yeniden deneniyor; kopan sistem sesi akışı algılanıyor
- Kayıt sürerken bilgisayar uyumuyor; uzun boşluklar belleği şişirmiyor
- Kaydedilemeyen kanal başlangıçta açıkça uyarılıyor
- `tutanak durdur` artık döküm + notu da çıkarıyor (`--isle` notsuz, `--yalniz` yalnız bitirir);
  `tutanak baslat "konu"` çalışıyor; yalnız `tutanak` süren kaydı gösteriyor
- Not yazılamazsa ya da konuşmacı ayrımı çökerse döküm boşa gitmiyor
- Nöbetçi: kayıt başlatma hatasında ölmüyor, elle başlatılan kaydı durdurmuyor
- Not: Claude Opus 5.6; kullanıcının Claude Code kancaları ve CLAUDE.md'si nota karışmıyor, oturum kaydı bırakmıyor
- Arama: `--kim` Türkçe harflerde büyük/küçük ayrımı yapmıyor
- Sahte ses sürücüsüyle kaydedici testleri (cihaz değişimi, açılamayan cihaz, kopan akış)

## 1.1.0 — 2026-12-15

Ölçerek iyileştirme: `degerlendirme/` (sentetik toplantı üretici + kelime düzeyinde puanlayıcı, 5 senaryo).

- Bölünmüş konuşmacı kümelerini birleştirme (uzun kayıtta %88,4 → %99,3)
- Cümle düzeyinde gömmeyle konuşmacı düzeltmesi (zor senaryoda %86 → %93)
- İkinci geçiş: kaçırılan kısa onaylar ve atlanan cümleler, enerji kapısıyla (uydurmasız)
- Ayrım ayrı süreçte (GIL çekişmesi giderildi): 1,5–2× hız
- Ses düzeyine dayalı yankı ayıklama
- Çöken kaydedicinin algılanması ve kaydın kurtarılması; yolların normalleştirilmesi
- Dökümde kayıt içi süre + saat; notlarda oynatıcıyla uyumlu zaman damgaları
- izle.html'e gömülü veride `<` kaçışı
- 41 birim testi

## 1.0.0 — 2026-12-15

İlk sürüm. Cengiz Onur İzci'nin `toplanti-asistani` aracı temel alınarak yeniden yazıldı:
paket yapısı, parçalı ve cihaz değişimine dayanıklı kaydedici, paralel GPU döküm + CPU ayrım,
kelime düzeyinde konuşmacı ataması, yankı ayıklama, ses profilleri, uydurma temizliği,
duraklat/işaret, izle.html oynatıcı, tam metin arama, toplantı nöbetçisi, Claude ile not,
Obsidian çıktısı, saklama/temizlik, doktor, birim testleri ve CI.
