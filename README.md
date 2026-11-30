<p align="center">
  <img src="pwrhub/assets/logo.svg" width="160" alt="PwR Hub logosu">
</p>

# PwR Hub

Windows için açık kaynaklı oyun başlatıcısı ve performans izleme aracı.

*An open-source game launcher and performance monitor for Windows. The app is
available in Turkish and English (Settings → Language). [English summary below.](#in-english)*

PwR Hub, farklı yerlerdeki oyunlarını (Steam, Epic Games, GOG, Ubisoft, EA app,
Battle.net, Xbox, Riot, Rockstar, Amazon, kendi klasörlerin)
tek bir kütüphanede toplar ve tek tıkla başlatır. Ne kadar oynadığını kaydeder,
oyun sırasında bilgisayarının ne kadar zorlandığını ölçer ve oyun bitince
takılmanın olası sebebini sade bir dille anlatır.

**Verilerin sende kalır.** Kütüphanen, oynama geçmişin ve performans
kayıtların yalnızca bilgisayarında durur; kapak resimleri dahil her şey
bilgisayarındaki dosyalardan okunur. Tek istisna güncelleme denetimidir:
PwR Hub açıkken 6 saatte bir GitHub'a yalnızca "en son sürüm hangisi" diye
sorulur, hiçbir kişisel veri gönderilmez. *Ayarlar*'dan kapatılabilir.

## Tanıtım videosu

<p align="center">
  <a href="docs/tanitim/PwRHub-tanitim.mp4"><img src="docs/tanitim/onizleme.gif" width="300" alt="PwR Hub tanıtım videosundan kısa bir önizleme"></a>
  <br>
  <a href="docs/tanitim/PwRHub-tanitim.mp4"><b>▶ 60 saniyelik tanıtım videosunu izle</b></a> (müzikli, dikey)
</p>

## Ekran görüntüleri

| Kütüphane | İstatistikler |
| --- | --- |
| ![Oyun kütüphanesi](docs/screenshots/kutuphane.png) | ![İstatistikler](docs/screenshots/istatistikler.png) |
| **Performans raporu** | **Optimizasyon** |
| ![Performans raporu](docs/screenshots/performans-raporu.png) | ![Optimizasyon](docs/screenshots/optimizasyon.png) |
| **Oyun sayfası: genel bakış** | **Ayarlar** |
| ![Oyun sayfası](docs/screenshots/genel-bakis.png) | ![Ayarlar](docs/screenshots/ayarlar.png) |
| **Oyun ayarları** | **İngilizce arayüz** |
| ![Oyun ayarları](docs/screenshots/oyun-ayarlari.png) | ![English interface](docs/screenshots/english.png) |

> Görüntüler uydurma oyun adları ve verilerle alınmıştır; her sürümde
> `python tools/make_screenshots.py` ile yeniden üretilir.

## Özellikler

### Oyun kütüphanesi

- Oyunları kendiliğinden bulur: **Steam** (birden fazla diskteki kütüphaneler
  dahil), **Epic Games**, **GOG Galaxy**, **Ubisoft Connect**, **EA app**,
  **Battle.net**, **Xbox / Microsoft Store** (Game Pass dahil), **Riot Games**
  (VALORANT, League of Legends), **Rockstar Games Launcher** (GTA V, RDR2) ve
  **Amazon Games**.
- Elle eklediğin klasörlerdeki oyunları ya da tek tek seçtiğin `.exe` dosyalarını ekler.
  Önce elle eklediğin bir oyun sonradan bir mağazada bulunursa oynama geçmişi korunarak birleştirilir.
- Oyunları kapak resmi ve adıyla ızgara görünümünde gösterir; kart boyutu
  Küçük / Orta / Büyük seçilebilir (`Ctrl+artı` / `Ctrl+eksi`).
- Arama (Türkçe harflere duyarlı) ve sıralama: ada göre, son oynanan, en çok oynanan, son eklenen, kaynağa göre.
- Filtreler: Tümü, Favoriler ve her mağaza.
- Karta tıklayınca oyunu başlatır; tepsi simgesinin menüsünden son oynanan 5 oyun tek tıkla açılır.
- **Oyun ayarları** (sağ tık → *Oyun ayarları…* ya da `F2`): ad, ek başlatma
  bağımsız değişkenleri (ör. `-windowed`), yönetici olarak çalıştırma ve o oyunda
  Oyun Modu kullanılıp kullanılmayacağı.
- Sağ tık menüsü: oyna, istatistikler, oyun klasörünü aç, favorilere ekle,
  oyun ayarları, kendi kapak resmini seç, kütüphaneden kaldır.
- **Kütüphaneden kaldırma:** oyun bilgisayarından silinmez, yalnızca listeden
  çıkar ve artık izlenmez. İstersen oynama geçmişi de silinir. Kaldırılan
  oyunlar **⋯ → Kaldırılan oyunlar** bölümünden geri getirilir.

### Oynanma istatistikleri

- PwR Hub açıkken oyunların açılıp kapanmasını kendiliğinden fark eder; oyunu
  Steam'den ya da masaüstü kısayolundan açsan da oturum kaydedilir.
- Her oyun için toplam süre, son oynanma, oturum sayısı ve ortalama oturum süresi.
- **Steam'in kendi oynama süreleri** de okunur: PwR Hub'ı kurmadan önce
  oynadığın saatler de görünür. İkisinden büyük olan gösterilir, süreler iki kez
  sayılmaz. (Steam'in bilgisayardaki dosyasından okunur, internete çıkılmaz.)
- İstatistikler sayfası: günlük (son 14 gün) ve haftalık (son 8 hafta) süre
  grafikleri, en çok oynanan oyunlar, toplam oynama süresi.

### Performans kaydı ve takılma dedektifi

- Oyun açıkken 3 saniyede bir işlemci, en yoğun işlemci çekirdeği, bellek ve
  disk kullanımını; deneysel olarak da ekran kartı kullanımını, ekran kartı
  belleğini (VRAM) ve ekran kartı sıcaklığını kaydeder. Oyunun kendi payını ve
  arka plandaki programların payını ayrı tutar.
- Oyun kapanınca kısa bir rapor açılır: ortalama ve en yüksek kullanım,
  bilgisayarın en çok zorlandığı an ve o anda kaynağı en çok tüketen program.
- 0-100 arası **zorlanma notu** ve sade dilde yorum. Örnek: *"Saat 21:40
  civarında bellek %95 seviyesine çıktı; o sırada Chrome (tarayıcı) belleğin
  %48 kadarını tek başına kullanıyordu."*
- Her oturum için işlemci / bellek / disk / ekran kartı grafiği (oyuna sağ tık →
  **İstatistikler ve performans**, ya da İstatistikler sayfasında oyuna tıkla).
- Tek çekirdek darboğazını yakalar: toplam işlemci kullanımı düşük görünse
  bile tek bir çekirdek sınırdaysa bunu raporlar.
- Oturumu aynı oyunun önceki oturumlarıyla karşılaştırır ("bu oturum
  ortalamandan belirgin şekilde daha zorlu geçti").
- **Raporu kopyala** düğmesiyle rapor düz metin olarak panoya alınır (forumda ya
  da Discord'da yardım istemek için).
- Deneysel olarak **işlemci sıcaklığı** da kaydedilir (aşağıda *Bilinen sınırlar*).
- **Oyun sırasında uyarı:** ekran kartı 90°C, işlemci 95°C, bellek %95 ya da
  ekran kartı belleği %98 seviyesini 20 saniyeden uzun aşarsa oyun bitmeden bir
  Windows bildirimi gelir (aynı uyarı 10 dakikada bir en fazla). Bellek dolunca
  en çok yer kaplayan programın adı da söylenir. *Ayarlar*'dan kapatılabilir.
  Windows'un "oyun oynarken rahatsız etme" ayarı açıksa bildirim bildirim
  merkezine düşer.
- **FPS ve kare süresi:** oyunun ortalama FPS'i, %1 düşük FPS'i ve gözle
  görülen takılmalar (normalden çok uzun süren kareler) kaydedilir. Raporda
  FPS grafiği ve en sert FPS düşüşünün sebebi yer alır: *"En sert düşüş saat
  21:40 civarındaydı (31 FPS); o sırada bellek zorlanıyordu."* Ölçüm Intel'in
  açık kaynaklı [PresentMon](https://github.com/GameTechDev/PresentMon) aracıyla
  Windows'un kendi kayıtlarından yapılır: oyuna hiçbir şey eklenmez, hile
  koruma sistemleriyle sorun çıkarmaz. Windows bu kayıtları yalnızca izin
  verilen hesaplara gösterdiği için ilk seferde **Ayarlar → FPS ölçümü →
  İzin ver** ile bir kez yönetici onayı verip Windows oturumunu kapatıp açman
  gerekir.

### Optimizasyon

- **Anlık kullanım:** işlemci, işlemci sıcaklığı, bellek, disk, ekran kartı,
  ekran kartı belleği (VRAM) ve ekran kartı sıcaklığı.
- **Bilgisayarın:** işlemci modeli ve çekirdek sayısı, bellek, ekran kartları,
  Windows sürümü ve disklerin doluluğu; disk dolmaya yaklaşınca uyarı.
- **Arka plan programları:** en çok kaynak kullanan programları gösterir;
  istediğini tek tıkla (onay sorarak) kapatabilirsin. Hiçbir program
  kendiliğinden kapatılmaz ve Windows'un kendi programları kapatılamaz.
- **Oyun Modu** (isteğe bağlı, varsayılan olarak kapalı): bir oyun açılınca
  kendiliğinden devreye girer, oyun kapanınca **her şeyi geri alır**:
  - oyuna işlemci önceliği verir,
  - tarayıcı ve dosya eşitleme programlarının önceliğini düşürür (kapatmaz),
  - Windows güç planını "Yüksek performans" yapar.
  - İstemediğin oyunlarda kapatılabilir (*Oyun ayarları*).

Oyun Modu oyun dosyalarına, oyunların grafik ayarlarına ve ekran kartı
ayarlarına dokunmaz. Sihirli bir FPS artışı vaat etmez; arka planda çok
program açıkken ya da dizüstünde güç tasarrufu planı etkinken fark yaratır.

### Arka planda çalışma

- Pencereyi kapatınca PwR Hub saatin yanındaki bildirim alanında (sistem
  tepsisi) çalışmaya devam eder; oturumlar kaydedilir, oyun bitince bildirim
  gelir. Tamamen kapatmak için simgeye sağ tıkla → **Çıkış**.
- Oyun sırasında aşırı ısınma ya da bellek dolması uyarıları, mola
  hatırlatıcısı ve yeni sürüm haberi de buradan bildirim olarak gelir.
- İstersen **⋯ → Ayarlar → Windows açılınca PwR Hub'ı başlat** ile bilgisayar
  açılınca kendiliğinden (pencere açmadan) başlar.

### Ayarlar ve veriler

- **⋯ → Ayarlar** penceresinde: arayüz dili (Türkçe / English), Windows ile
  başlatma, arka planda çalışma, oyun sonu raporu, oyun sırasında uyarılar,
  güncelleme denetimi (*Şimdi denetle*), **mola hatırlatıcısı** (uzun
  oturumlarda 1 / 1,5 / 2 / 3 saatte bir bildirim; varsayılan kapalı) ve FPS
  ölçümü.
- Veritabanının **her gün yedeği** alınır (son 5 gün saklanır). Dosya bozulursa
  PwR Hub en yeni sağlam yedekten kendiliğinden devam eder.
- Beklenmeyen bir hata olursa uygulama kapanmaz; ne olduğunu anlatan bir pencere
  gösterir ve ayrıntıyı günlük dosyasına yazar.
- Oynama geçmişini **CSV** olarak dışa aktarma (Excel'de doğrudan açılır).
- Eski oturumların ayrıntılı performans ölçümlerini silerek yer açma; oynama
  süreleri ve zorlanma notları korunur.
- **Tek tıkla güncelleme:** GitHub'da yeni sürüm yayınlanınca pencerenin üstünde
  (pencere kapalıysa bildirim alanında) haber verir. **Güncelle**'ye basınca
  yeni sürüm indirilir, boyutu ve SHA-256 özeti denetlenir, PwR Hub kapanıp
  güncellenir ve kendiliğinden yeniden açılır; kütüphanen ve ayarların korunur.
  Kurulan sürümde yeni kurulum dosyası sessizce çalıştırılır, taşınabilir
  `PwRHub.exe`'de dosya yenisiyle değiştirilir. Kullanıcı basmadıkça hiçbir şey
  indirilmez. PwR Hub açık kaldıkça 6 saatte bir denetlenir (*Ayarlar → Şimdi
  denetle* ile hemen); denetim *Ayarlar*'dan kapatılabilir.

## Kurulum

[Releases](https://github.com/BagwelPower/PwR-Hub/releases/latest) sayfasında iki dosya var:

| Dosya | Ne için? |
| --- | --- |
| **PwRHub-Kurulum-x.y.z.exe** (önerilen) | Kurulum sihirbazı. Yönetici izni istemez; Başlat menüsüne (istersen masaüstüne) kısayol ekler, *Ayarlar → Uygulamalar*'dan kaldırılabilir. Kurulan sürüm daha hızlı açılır. |
| **PwRHub.exe** | Taşınabilir tek dosya. Kurulum gerektirmez; istediğin klasöre koyup çift tıkla. |

İkisi de aynı verileri kullanır; birinden diğerine geçince kütüphanen ve
geçmişin korunur. Python gerekmez.

- **İlk açılışta Windows uyarı gösterebilir** ("Windows kişisel bilgisayarınızı
  korudu"). Dosyalar dijital olarak imzalı olmadığı için bu olağandır:
  **Ek bilgi → Yine de çalıştır**.
- Taşınabilir tek dosya her açılışta kendini açtığı için birkaç saniye geç başlar.
- Taşınabilir sürümde "Windows açılınca başlat" ayarını kullanıyorsan `.exe`
  dosyasını sonradan başka bir klasöre taşıma; taşırsan ayarı kapatıp yeniden aç.
- Kaldırırken kullanıcı verilerin (`%APPDATA%\PwRHub`) silinmez.

### Kaynak koddan çalıştırma

Gerekenler: Windows 10/11 ve [Python 3.10 ya da üstü](https://www.python.org/downloads/)
(kurarken "Add Python to PATH" kutusunu işaretle).

Proje klasöründe bir komut satırı (PowerShell) aç ve sırayla çalıştır:

```bash
python -m venv .venv
```

```bash
.venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

```bash
python -m pwrhub
```

Sonraki açılışlarda yalnızca `.venv\Scripts\activate` ve `python -m pwrhub`
yeterlidir.

### PwRHub.exe dosyasını kendin üretmek

Windows'ta proje klasöründe:

```bash
build.bat
```

Çıktı `dist\PwRHub.exe` olur. Kurulum sihirbazı için klasör sürümü
(`set PWRHUB_ONEDIR=1` ile `pyinstaller pwrhub.spec`) ve
[Inno Setup 6](https://jrsoftware.org/isinfo.php) gerekir:
`iscc /DAppVersion=1.2.0 installer\pwrhub.iss`. FPS ölçümü için
[PresentMon](https://github.com/GameTechDev/PresentMon/releases)'un
`PresentMon-*-x64.exe` dosyası `pwrhub\tools\PresentMon.exe` olarak konmalıdır
(GitHub'daki iş akışı bunu kendisi indirir).

GitHub'daki iş akışı (`.github/workflows/build.yml`) her gönderimde testleri
gerçek Windows üzerinde çalıştırır, iki dosyayı da üretir; kurulumu sessizce
kurup kurulan uygulamayı açar, tek tıkla güncellemeyi (kurulum ve taşınabilir
dosya) dener, sonra kaldırır. `pwrhub/__init__.py` içindeki
sürüm numarası artırılıp `main` dalına gönderildiğinde iki dosya da
kendiliğinden Releases sayfasına eklenir.

## Kullanım

| Ne yapmak istiyorsun? | Nasıl? |
| --- | --- |
| Oyunu başlatmak | Kartına tıkla |
| Oyun aramak | Üstteki arama kutusuna yaz (`Ctrl+F`) |
| Kütüphaneyi yeniden taramak | **Yenile** düğmesi (`F5`) |
| Kendiliğinden bulunmayan bir oyunu eklemek | **+ Oyun ekle → Oyun klasörü ekle…** |
| Kapak resmini değiştirmek | Karta sağ tıkla → **Kapak resmi seç…** |
| Oynama sürelerini görmek | Üstteki **İstatistikler** düğmesi |
| Bir oyunun oturumlarını ve performans raporlarını görmek | Karta sağ tıkla → **İstatistikler ve performans** |
| Bir oyunu favorilere eklemek | Sağ tık → **Favorilere ekle**; sonra üstteki **Favoriler** filtresi |
| Oyunun adını, başlatma seçeneklerini değiştirmek | Sağ tık → **Oyun ayarları…** (`F2`) |
| Bir oyunu kütüphaneden kaldırmak | Sağ tık → **Kütüphaneden kaldır…** |
| Kaldırılan oyunu geri getirmek | **⋯ → Kaldırılan oyunlar…** → **Geri getir** |
| Ayarları değiştirmek | **⋯ → Ayarlar…** (`Ctrl+,`) |
| Kart boyutunu değiştirmek | **⋯ → Kart boyutu** (`Ctrl+artı` / `Ctrl+eksi`) |
| Raporu birine göndermek | Oyun sayfası → **Oturumlar** → **Raporu kopyala** |
| FPS ölçümünü açmak | **⋯ → Ayarlar → FPS ölçümü → İzin ver**, sonra Windows oturumunu kapatıp aç |
| Dili İngilizce yapmak | **⋯ → Ayarlar → Dil / Language** (PwR Hub yeniden açılınca geçerli) |
| PwR Hub'ı güncellemek | Yeni sürüm şeridinde **Güncelle**; ya da **⋯ → Ayarlar → Şimdi denetle** |

**Klavye kısayolları:** `Ctrl+1` / `Ctrl+2` / `Ctrl+3` sayfalar, `Ctrl+F` arama,
`F5` yeniden tara, `Enter` seçili oyunu başlat, `F2` oyun ayarları, `Ctrl+I`
istatistikler, `Ctrl+D` favori, `Delete` kütüphaneden kaldır (ızgara seçiliyken),
`Ctrl+,` ayarlar.

**Klasör ekleme nasıl çalışır?** İçinde birçok oyun bulunan bir klasör
(ör. `D:\Oyunlar`) eklersen her alt klasör ayrı bir oyun olarak görünür. Tek bir
oyunun klasörünü eklersen yalnızca o oyun eklenir. Yanlış dosya seçilirse
oyunu **Tek bir oyun (.exe) ekle…** ile doğrudan gösterebilirsin.

**Kapak resimleri:** Steam oyunlarının kapakları Steam'in bilgisayarındaki
önbelleğinden, Xbox oyunlarının logoları oyunun kendi klasöründen alınır.
Kapağı bulunmayan oyunlar için oyunun simgesi ve adıyla renkli bir kart
çizilir; istersen kendi resmini seçebilirsin. İnternetten kapak indirilmez.

## Oturum takibi ve performans kaydı nasıl çalışır?

- **PwR Hub çalışıyor olmalı.** Pencereyi kapatman sorun değil (tepside
  çalışmaya devam eder), ama uygulamadan tamamen çıkarsan oturumlar kaydedilmez.
- Bir program, dosyası bir oyunun kurulum klasöründeyse o oyuna ait sayılır.
  Oyun kapandıktan 30 saniye sonra oturum biter; 20 saniyeden kısa oturumlar
  kaydedilmez.
- Oyun açık değilken PwR Hub 5 saniyede bir yalnızca "oyun başladı mı" diye
  bakar; ayrıntılı ölçüm sadece oyun sırasında yapılır.
- Arka plandaki programların payı 12 saniyede bir güncellenir; bu yüzden
  rapordaki "o sırada en çok kullanan program" birkaç saniye öncesine ait olabilir.
- **"Disk %"** diskin doluluğu değil, okuma/yazma ile ne kadar meşgul
  olduğudur (Görev Yöneticisi'ndeki değer gibi). Takılmalarla ilgili olan budur.

**Zorlanma notu:** Her ölçümde bir kaynak rahat eşiğini aştıkça zorlanma
artar. O anın zorlanması, kaynaklardan en kötüsüdür. Oturum notu, en kötü
anlar ile ortalamanın karışımıdır: 0-24 *Rahat*, 25-49 *Hafif zorlandı*,
50-74 *Zorlandı*, 75-100 *Çok zorlandı*.

| Kaynak | Zorlanma başlar | Nota en fazla katkısı |
| --- | --- | --- |
| İşlemci (toplam) | %70 | 100 |
| Bellek | %80 | 100 |
| Disk | %80 | 100 |
| En yoğun işlemci çekirdeği | %85 | 60 |
| Ekran kartı kullanımı | %90 | 50 |
| Ekran kartı belleği (VRAM) | %90 | 80 |
| Ekran kartı sıcaklığı | 83°C (95°C'de en yüksek) | 60 |
| İşlemci sıcaklığı (deneysel) | 90°C (100°C'de en yüksek) | 60 |

Tek çekirdek ve ekran kartı kullanımının katkısı bilerek sınırlıdır: FPS sınırı
olmayan oyunlarda bunların sınırda çalışması olağandır ve tek başına takılma
demek değildir. VRAM dolunca dokular diske taşar ve oyun takılır; ekran kartı
çok ısınınca kendini korumak için yavaşlar.

**Bilinen sınırlar**

- **Ekran kartı ölçümleri deneyseldir** ve yalnızca okuma yapar (fan, hız
  aşırtma, sürücü ayarlarına dokunulmaz):
  - *Kullanım ve VRAM:* Windows 10 (1709) ve sonrasında, Görev Yöneticisi'nin
    kullandığı sayaçlardan okunur; ekran kartının markası fark etmez.
  - *Sıcaklık:* NVIDIA kartlarda sürücüyle gelen `nvidia-smi` aracından,
    diğer kartlarda Windows'un kendi çağrısından okunur. İşlemciye gömülü
    ekran kartları ve bazı sürücüler sıcaklık bildirmez.
  - Okunamayan değer "Ölçülemiyor" olarak görünür, raporda o satır gizlenir;
    uygulamanın geri kalanı etkilenmez.
- **İşlemci sıcaklığı deneyseldir.** Windows'un yönetici izni gerektirmeyen
  "Thermal Zone" sayaçlarından okunur; bu, anakartın bildirdiği ısı bölgesidir.
  Birçok bilgisayarda işlemciye yakın bir değer verir, bazılarında hiç yoktur ya
  da hiç değişmeyen sahte bir değerdir. Anlamsız ve uzun süre hiç değişmeyen
  değerler gösterilmez. Tam doğru işlemci sıcaklığı çekirdek düzeyinde bir
  sürücü gerektirir; virüs programları bunu genelde zararlı saydığı ve yönetici
  izni gerektiği için PwR Hub bu yolu bilerek kullanmaz.
- **FPS ölçümü** PresentMon ile yapılır ve Windows'un "Performans Günlüğü
  Kullanıcıları" grubunda olmayı gerektirir (*Ayarlar → FPS ölçümü → İzin ver*,
  sonra oturumu kapatıp aç). İzin yoksa FPS ölçülmez, diğer her şey çalışır.
  Oyun açık değilken PresentMon çalışmaz.
- **Xbox / Microsoft Store:** Xbox PC ve Game Pass oyunları (klasöründe
  `MicrosoftGame.config` olan paketler) bulunur ve Windows'un kendi uygulama
  adresiyle açılır. Bu dosyayı taşımayan çok eski Store oyunları (Windows 8
  dönemi) listelenmez.
- **EA app ve Battle.net** oyunları, bu uygulamaların Windows'a yazdığı kurulum
  kayıtlarından bulunur. EA oyunları doğrudan oyun dosyasından açılır (gerekirse
  EA app'i kendisi açar); Battle.net'te tanınan oyunlar Battle.net'in "başlat"
  komutuyla, tanınmayanlar oyun dosyasıyla açılır.
- **Riot, Rockstar ve Amazon** oyunları da bu uygulamaların Windows'a ya da
  kendi klasörlerine yazdığı kayıtlardan bulunur. Riot oyunları Riot Client'ın
  kendi komutuyla, Rockstar oyunları kendi açılış dosyasıyla (Rockstar Games
  Launcher'ı kendisi açar), Amazon oyunları Amazon Games üzerinden açılır.
  League of Legends'ta istemci penceresi de oyunun klasöründe olduğundan
  istemcide geçen süre de oynama süresine sayılır.
- **Steam oynama süreleri** en son oturum açılan Steam hesabından okunur.
  Steam'in kaydı yalnızca Steam oyunlarında vardır; diğer mağazalarda süre
  PwR Hub kurulduktan sonra sayılmaya başlar.
- Hile koruması olan bazı oyunlarda oyunun kendi işlemci/bellek payı
  okunamayabilir; oturum süresi yine de kaydedilir.
- Eşikler genel değerlerdir; her bilgisayar ve oyun için kusursuz değildir.

## PwR Hub'ın kendisi ne kadar kaynak harcar?

Performans ölçen bir araç kendisi yük olmamalı. Bunun için:

- **Oyun kapalıyken** 5 saniyede bir yalnızca "yeni bir program açıldı mı"
  diye bakılır; bilinen programlar için hiçbir sorgu yapılmaz.
- **Oyun açıkken** her 3 saniyede yalnızca oyunun kendi süreçleri ölçülür.
  Bütün programların ölçümü (arka planda en çok kaynak tüketeni bulmak için)
  12 saniyede bir yapılır; aradaki ölçümlerde son bilinen değerler kullanılır.
- **Diske yazma** seyrektir: ölçümler bellekte biriktirilip yaklaşık 15
  saniyede bir tek seferde yazılır. PwR Hub beklenmedik kapanırsa en fazla
  son 15 saniye kaybolur.
- İzleme düşük öncelikle çalışır; oyunun işlemci zamanını kapmaz.
- FPS ölçümü için PresentMon yalnızca bir oyun açıkken çalışır ve oyun
  kapanınca durdurulur.
- Pencere kapalıyken (tepside) kapak resimleri bellekten atılır;
  Optimizasyon sayfası yalnızca açıkken ölçüm yapar.

Geliştirme ortamında (yaklaşık 380 çalışan program, 60 oyunluk kütüphane)
ölçülen değerler: oyun kapalıyken tek bir işlemci çekirdeğinin yaklaşık
%0,01'i, oyun açıkken yaklaşık %0,13'ü; bellek yaklaşık 85-90 MB. Windows'ta
değerler biraz farklı olabilir.

## Veriler nerede?

Her şey `%APPDATA%\PwRHub` klasöründedir:

- `pwrhub.db` — kütüphane, oturumlar ve performans ölçümleri (SQLite)
- `pwrhub.log` — günlük dosyası; bir şey çalışmıyorsa (ör. ekran kartı
  "Ölçülemiyor" diyorsa) sebebi burada yazar
- `covers\` — senin seçtiğin kapak resimleri
- `yedekler\` — veritabanının son 5 günlük yedeği
- `language.txt` — seçtiğin arayüz dili

Bu klasörü silmek uygulamayı sıfırlar; oyunlarına dokunulmaz.

## Geliştirme

```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest
```

Testler gerçek mağaza kurulumlarına ihtiyaç duymaz; geçici klasörlerde sahte
kurulumlar oluşturur.

### Proje yapısı

```
pwrhub/
  app.py            Giriş noktası
  config.py         Veri klasörü yolları
  models.py         Game veri modeli
  db.py             SQLite veritabanı
  vdf.py            Steam'in VDF/ACF dosya biçimi için ayrıştırıcı
  library.py        Bütün kaynakları tarayıp veritabanını günceller
  launcher.py       Oyun başlatma
  scanners/         Steam, Epic, GOG, Ubisoft, EA app, Battle.net, Xbox, Riot, Rockstar,
                    Amazon ve klasör tarayıcıları
  registry.py       Windows kayıt defterini okuma (testlerde sahtesi kullanılır)
  cmdline.py        Komut satırı ayrıştırma ve kurma
  procscan.py       Çalışan programları ve sistem kullanımını okur (psutil)
  matching.py       Çalışan programları oyunlarla eşleştirir
  sessions.py       Oturum takibi (başlangıç, bitiş, kısa kesintiler)
  monitor.py        İzleme motoru: oturumlar + performans örnekleri
  report.py         Takılma dedektifi: zorlanma notu ve sade dilde rapor
  stats.py          Günlük/haftalık toplamlar, süre biçimlendirme
  gpu.py            Ekran kartı kullanımı, VRAM ve sıcaklık (deneysel, yalnızca Windows)
  boost.py          Oyun Modu: öncelikler ve güç planı (geri alınabilir)
  optimizer.py      Arka plan programlarını listeler, istenince kapatır
  autostart.py      Windows açılışında başlatma ayarı
  updater.py        Yeni sürüm denetimi
  selfupdate.py     Tek tıkla güncelleme: indirme, doğrulama, kurma
  export.py         Oynama geçmişini CSV'ye aktarır
  sysinfo.py        Donanım bilgisi ve disk doluluğu
  thermal.py        İşlemci sıcaklığı (deneysel)
  fps.py            FPS ve kare süresi ölçümü (PresentMon)
  i18n.py           Arayüz dili; çeviriler locale/ klasöründe
  reminder.py       Mola hatırlatıcısı
  alerts.py         Oyun sırasında aşırı ısınma / bellek uyarıları
  backup.py         Günlük yedek ve bozuk veritabanından kurtarma
  crash.py          Beklenmeyen hatalarda günlük ve kullanıcıya bilgi
  single_instance.py Tek kopya: ikinci açılış var olan pencereyi öne getirir
  ui/               PySide6 arayüzü (ızgara, istatistik sayfası, grafikler, rapor)
  assets/           Logo dosyaları (SVG, PNG, .ico)
tools/make_logo.py  Logoyu yeniden üretir (yalnızca logo değişecekse)
tools/fps_check.py  Derleme sunucusunda FPS ölçümünü uçtan uca dener
tools/make_screenshots.py  README'deki ekran görüntülerini üretir
tools/i18n_strings.py      Çeviri için işaretlenmiş metinleri listeler
pwrhub.spec         .exe tarifi: tek dosya ya da kurulum için klasör (PyInstaller)
installer/          Kurulum sihirbazı (Inno Setup)
build.bat           Windows'ta .exe üretir
tests/              pytest testleri
```

### Neden Python + PySide6?

- Çekirdek zaten Python (psutil, SQLite); arayüz de Python olunca tek dil,
  tek süreç olur. Electron'da arayüz ile Python çekirdeği arasında ayrı bir
  köprü kurmak gerekirdi.
- PwR Hub oyun sırasında arka planda açık kalacak. Qt, Electron'a göre çok
  daha az bellek kullanır; performans ölçen bir aracın kendisi yük olmamalı.
- Qt'nin ızgara görünümü yüzlerce oyunda bile akıcıdır ve tek dosyalık
  `.exe` paketlemesi (PyInstaller) kolaydır.

## Yol haritası

- [x] **1. aşama — Oyun kütüphanesi:** Steam, Epic ve klasör taraması; ızgara, arama, sıralama; tek tıkla başlatma
- [x] **2. aşama — Oynanma istatistikleri:** oturum takibi; oyun başına toplam süre, son oynanma, oturum sayısı; günlük/haftalık grafikler
- [x] **3. aşama — Performans kaydı ve takılma dedektifi:** işlemci, bellek, disk kaydı; oturum sonu raporu; 0-100 zorlanma notu ve sade dilde yorum

Sonraki fikirler:

- [x] Tek çekirdek darboğazını ölçmek ve raporlamak
- [x] Sistem tepsisinde arka planda çalışma ve Windows ile birlikte açılma
- [x] Ekran kartı kullanımı (deneysel)
- [x] Optimizasyon sayfası ve Oyun Modu
- [x] Ekran kartı sıcaklığı ve belleği (VRAM) (deneysel)
- [x] Kütüphaneden kaldırma, favoriler, filtreler, yeniden adlandırma (0.2.0)
- [x] Ayarlar penceresi, CSV dışa aktarma, eski kayıtları temizleme (0.2.0)
- [x] Oyun sayfasında son 30 gün ve zorlanma notu geçmişi grafikleri (0.2.0)
- [x] İsteğe bağlı güncelleme bildirimi (0.2.0)
- [x] Tek dosyalık `.exe` paketi (PyInstaller)
- [x] **1.0.0:** GOG Galaxy ve Ubisoft Connect, oyun ayarları (başlatma
  bağımsız değişkenleri, yönetici olarak çalıştırma), oyun başına Oyun Modu
  ayarı, kart boyutu, tepside son oynananlar, klavye kısayolları
- [x] **1.0.0:** kurulum sihirbazı, tek kopya, günlük yedek ve bozulmaya karşı
  kurtarma, hata penceresi
- [x] **1.0.0:** sistem bilgisi ve disk uyarısı, işlemci sıcaklığı (deneysel),
  rapor karşılaştırma ve kopyalama, mola hatırlatıcısı
- [x] **1.1.0:** İngilizce arayüz
- [x] **1.1.0:** EA app ve Battle.net oyunlarını bulma
- [x] **1.1.0:** FPS ve kare süresi ölçümü (PresentMon)
- [x] **1.2.0:** Riot Games, Rockstar Games ve Amazon Games oyunlarını bulma
- [x] **1.2.0:** Steam'in oynama sürelerini içe aktarma
- [x] **1.2.0:** oyun sırasında aşırı ısınma ve bellek dolması uyarısı
- [ ] Oyun açıkken küçük bir ekran üstü FPS göstergesi (oyuna dokunmadan, ayrı pencere)
- [x] **1.1.0:** Xbox / Microsoft Store (Game Pass) oyunlarını bulma
- [x] **1.1.0:** güncelleme bildirimi varsayılan açık, 6 saatte bir denetim

Kapsam dışı: ekran kartı ayarlarını değiştirme (overclock, fan hızı, sürücü),
oyunların grafik ayar dosyalarını değiştirme, oyun içi filtreler, ekran kaydı,
mod tarama ve güvenlik özellikleri.

## In English

PwR Hub is an open-source game launcher and performance monitor for Windows.

- **Library:** finds Steam, Epic Games, GOG Galaxy, Ubisoft Connect, EA app,
  Battle.net, Xbox / Microsoft Store, Riot, Rockstar and Amazon games automatically
  (Steam play time recorded before installing PwR Hub is imported too); add any other game folder or `.exe` yourself.
  Search, sort, favorites, filters, custom covers and per-game launch options.
- **Play statistics:** sessions are recorded however you start the game; daily
  and weekly charts, total time per game.
- **Stutter detective:** while you play, processor (including the busiest core),
  memory, disk, graphics card, VRAM, temperatures and **FPS / frame times** are
  recorded. After the game you get a 0-100 strain score and a plain-language
  explanation of what slowed things down and which program was responsible.
- **Live warnings:** a notification during play if the graphics card or
  processor overheats or the memory fills up.
- **One-click updates:** when a new version is published, click **Update**;
  PwR Hub downloads, verifies and installs it, then reopens.
- **Optimization:** live usage, your computer's specs, low-disk warning, closing
  background programs, and an optional Game Mode that undoes everything when the
  game closes.
- **Your data stays on your computer.** The only network request is the update
  check (every 6 hours, asking GitHub for the latest version number; can be turned off).

Switch the interface language in **⋯ → Settings → Language**. Download the
installer or the portable `PwRHub.exe` from
[Releases](https://github.com/BagwelPower/PwR-Hub/releases/latest).

## Lisans

[MIT](LICENSE)

FPS ölçümü için paketle birlikte gelen PresentMon, Intel Corporation'ın MIT
lisanslı yazılımıdır; lisans metni `pwrhub/tools/PresentMon-LICENSE.txt`
dosyasıyla birlikte dağıtılır.
