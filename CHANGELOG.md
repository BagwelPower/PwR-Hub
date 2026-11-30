# Değişiklik günlüğü

## 1.2.2

- **Tek tıkla güncelleme düzeltildi.** Önceki sürümlerde *Güncelle*'ye basınca PwR Hub kapanıyor ama yeni sürüm kurulmuyordu: kurulumu başlatan gizli PowerShell penceresi virüs programlarınca engellenebiliyordu. Artık PowerShell kullanılmıyor: yeni kurulum (ya da taşınabilir sürümde yeni dosya) doğrudan başlatılır, PwR Hub'ın kapanmasını bekler, kurulur ve PwR Hub yeniden açılır. Derleme sunucusunda bu yolun tamamı, kullanıcının bastığı düğmeyle aynı şekilde denenir.
- **Eski sürüm açıkken yeni sürüme geçiş düzeltildi.** PwR Hub tepside açık kalırken yeni sürüm açılınca eskisinin penceresi öne geliyor, kullanıcı eski sürümü görmeye devam ediyordu. Artık yeni sürüm, açık olan eski sürümü kapatıp kendisi açılır. Kurulum da PwR Hub açıksa kapatmayı önerir ve kendisi kapatır. "Windows açılınca başlat" kaydı eski bir dosyayı gösteriyorsa yeni sürüme çevrilir.
- **1.1.0 – 1.2.1 kullanıyorsan** bu sürümü bir kez elle kurman gerekir (eski sürümdeki güncelleyici çalışmayabilir). Sonraki güncellemeler *Güncelle* ile gelir.

## 1.2.1

- Steam oynama sürelerinin okunması sağlamlaştırıldı: Steam'in ayar dosyasında beklenmeyen bir yer olsa da süreler bulunur, aynı bölüm iki kez yazılmışsa birleştirilir, bilgisayarda birden fazla Steam hesabı varsa her oyun için en büyük süre alınır. Kaç oyunun süresinin okunduğu günlük dosyasına yazılır.
- Taşınabilir sürümün güncellenmesi, dosya kısa süre kilitliyse (virüs taraması) yeniden dener; olmazsa PwR Hub kapanınca tamamlar.

## 1.2.0

- **Riot Games** (VALORANT, League of Legends), **Rockstar Games Launcher** (GTA V, RDR2) ve **Amazon Games** oyunları kendiliğinden bulunur. Riot oyunları Riot Client'ın kendi komutuyla açılır.
- **Steam'in oynama süreleri** okunur: PwR Hub'dan önce oynadığın saatler de görünür; PwR Hub'ın kaydıyla Steam'inkinden büyük olan gösterilir, iki kez sayılmaz.
- **Oyun sırasında uyarı:** ekran kartı ya da işlemci aşırı ısınırsa, bellek ya da ekran kartı belleği dolarsa oyun bitmeden bildirim gelir. *Ayarlar*'dan kapatılabilir.

## 1.1.0

- **İngilizce arayüz:** *Ayarlar → Genel → Dil / Language*. Varsayılan dil Windows'un dilidir.
- **EA app**, **Battle.net** ve **Xbox / Microsoft Store** (Game Pass dahil) oyunları kendiliğinden bulunur; kütüphanede filtreleri var.
- **Tek tıkla güncelleme:** yeni sürüm çıkınca *Güncelle*'ye basman yeterli; indirilir, doğrulanır, kurulur ve PwR Hub yeniden açılır (kurulan ve taşınabilir sürümde).
- **Güncelleme bildirimi** artık varsayılan olarak açık ve PwR Hub açık kaldıkça 6 saatte bir denetleniyor; yeni sürümde pencerede şerit, pencere kapalıysa bir kez bildirim çıkar. *Ayarlar*'dan kapatılabilir.
- **FPS ve kare süresi ölçümü** (PresentMon): ortalama FPS, %1 düşük FPS, takılma kareleri,
  raporda FPS grafiği ve en sert düşüşün sebebi. *Ayarlar → FPS ölçümü*'nden açılıp kapatılır.
- Rapordaki tablo başlığı "Kaynak" yerine "Donanım".

## 1.0.0

**Başlatıcı**
- GOG Galaxy ve Ubisoft Connect oyunları kendiliğinden bulunur.
- Oyun ayarları: ad, ek başlatma bağımsız değişkenleri, yönetici olarak çalıştırma, oyun başına Oyun Modu.
- Önce elle eklenen bir oyun sonradan bir mağazada bulunursa oynama geçmişi korunarak birleştirilir.
- Kart boyutu (Küçük / Orta / Büyük), tepside son oynanan 5 oyun, oyun sayfasında Oyna düğmesi.
- Klavye kısayolları (`Ctrl+1/2/3`, `F2`, `Ctrl+D`, `Ctrl+I`, `Delete`, `Ctrl+,`).

**Performans**
- Optimizasyon sayfasında sistem bilgisi (işlemci, bellek, ekran kartı, Windows, diskler) ve disk dolmaya yaklaşınca uyarı.
- İşlemci sıcaklığı (deneysel).
- Rapor, oturumu aynı oyunun önceki oturumlarıyla karşılaştırır; raporu düz metin olarak kopyalama.
- Bellek az olan bilgisayarlarda bellek sıkışmasına yönelik öneri.
- İsteğe bağlı mola hatırlatıcısı.

**Sağlamlık**
- Kurulum sihirbazı (yönetici izni gerektirmez, Başlat menüsü, kaldırma); kurulan sürüm daha hızlı açılır.
- Tek kopya: ikinci açılış var olan pencereyi öne getirir.
- Veritabanının günlük yedeği; bozulursa en yeni sağlam yedekten kendiliğinden devam edilir.
- Beklenmeyen hatalarda uygulama kapanmaz, kullanıcıya bilgi verilir.
- Yavaş disk ya da ağ varken çıkışta çökme olmaz.
- Dosyalarda ürün adı, sürüm ve yayıncı bilgisi.

## 0.2.0

- Oyunu kütüphaneden kaldırma ve geri getirme; favoriler; kaynağa göre filtreler; yeniden adlandırma.
- Oyun sayfasında son 30 gün ve zorlanma notu geçmişi grafikleri.
- Ayarlar penceresi, CSV dışa aktarma, eski ölçümleri temizleme.
- İsteğe bağlı güncelleme bildirimi.

## 0.1.0

- İlk sürüm: Steam, Epic ve klasör taraması; oynanma istatistikleri; performans kaydı ve takılma dedektifi; Optimizasyon sayfası ve Oyun Modu; sistem tepsisi; tek dosyalık `.exe`.
