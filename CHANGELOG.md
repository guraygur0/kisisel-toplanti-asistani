# Değişiklik günlüğü

## 1.5.0 — 2026-12-27

Yeni:

- `tutanak aktar dosya`: telefon kaydı, indirilmiş toplantı ya da ders videosu da dökülür; videoda slaytlar kare olur
- `baslat --yuz-yuze`: herkes aynı odadayken yalnız mikrofon kaydedilir, konuşmacılar ondan ayrılır
- `--ders`: not, ders notu düzeninde (Konular, Kavramlar, Örnekler, Vurgulananlar, ödevler)
- Panelden konuşanları adlandırma, önceki kayıtları açma, bir kayıt işlenirken yenisini başlatma

Kayıt:

- Tek bir ses yazma hatası (disk dolu) kaydediciyi sessizce öldürebiliyordu
- Aynı anda iki kez başlatılırsa iki kaydedici birden çalışıyor, `durdur` yalnız birini kapatıyordu
- Bozulmuş ya da silinmiş kaydı gösteren durum dosyası yeni kaydı kalıcı olarak engelliyordu
- Bilgisayar kayıt sırasında saatlerce uyursa ses dosyası 4 GB'ı aşıp bozuluyordu
- 5.1/7.1 ses çıkışı açılamıyordu (sahte sürücüyle denendi, gerçek 5.1 donanımla değil)
- Aynı şablondaki slaytların yalnız ilki kaydediliyordu (6 slaydın 1'i → 6'sı); hareketli kameralar ise kare
  yağdırıyordu (benzetimde 300 karenin 273'ü → 23'ü)
- Nöbetçi, toplantı sürerken ölen ya da başlayamayan kaydı dakikada bir yeniden dener

Güvenlik ve gizlilik:

- Notu yazan Claude'a claude.ai bağlayıcıları (Drive, Takvim…) da açılıyordu; artık kapalı. Çağrı başına ~270 bin
  jetonluk araç tanımı da gitti
- Nottaki etkin içerik (dataviewjs, Templater, uzak resim, gömme) Obsidian'da çalışmaz hâle getirilir
- `ffmpeg` ve `claude` çalışılan klasörden değil yalnız PATH'ten seçilir
- `kisiler --sil` kişinin ses örneğini eski kayıtların içinden de siler
- Konuşmacı ayrımı modelinin özeti denetlenir

Not, görev ve arama:

- Bitmeyen görev aynı adlı sonraki toplantının notuna taşınır; bitenler ve taşınanlar listede yinelenmez
- Ertelenen iş görev olarak yazılmıyor
- `gorevler --bitti` tarihten sonra yazı olan ya da `*` içeren satırda çalışmıyordu
- `sor` Türkçe ekleri tanır (kitabı/kitap, rengi/renk, şehre/şehir): denenen 46 çiftin 20'si bulunamıyordu
- 120 karakterden uzun adlı ikinci not sonsuz döngüye giriyordu
- Claude yanıt vermezse süre sınırında gerçekten kapatılır

Oynatıcı:

- Uzağa atlayınca sayfa çalan satıra gider; elle kaydırınca geri çekmez ("Çalan yere dön" düğmesi)
- Arama aksan ve büyük harf ayırmaz (butce, ISTANBUL); klavyeyle kullanılır; telefonda taşmaz; koyu tema düzeldi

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
