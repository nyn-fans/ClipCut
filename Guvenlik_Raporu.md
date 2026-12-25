# ClipCut v1.5.2 güvenlik raporu

## Kapsam

Masaüstündeki uygulama dosyaları v1.5.1 dağıtımıyla karşılaştırıldı. Değişiklikler ayrı bir çalışma kopyasında yapıldı. İnceleme, istenen korumaların kaynak kodda uygulanmasını ve çevrimdışı işlev testlerini kapsar. Aşağıdaki maddeler kod düzeyindeki riskleri ve alınan önlemleri açıklar. Bir saldırının gerçekleştiğine dair kanıt veya eksiksiz güvenlik sertifikası anlamına gelmez.

## Uygulanan düzeltmeler

1. **Medya hedefleri.** Kaynak bağlantıları zaten yedi platformla sınırlıydı. Çözümleyici, kısa bağlantı, medya aktarımı ve dönüştürme yollarındaki farklı adres kuralları için ortak bir media_guard.py katmanı eklendi. Geçersiz sunucu adları, yerel adlar, kullanıcı bilgisi içeren adresler, standart dışı portlar ve HTTP(S) dışındaki medya protokolleri reddedilir. Siteye verilen kaynak bağlantılarında mevcut HTTPS kuralı sürer. Uygun YouTube paylaşım bağlantıları HTTPS biçimine çevrilir.
2. **DNS sonuçları.** Sunucu tarafındaki medya bağlantılarında adres çözümleme denetlenir. Sonuçların tamamının genel ağ adresi olması gerekir. Özel ağ, döngü, bağlantı yerel, çoklu yayın ve ayrılmış adresler ile IPv4 eşlemeli IPv6 adresleri kontrol edilir. Başarısız çözümleme bağlantıya izin vermez. Kısa bağlantıların her açık yönlendirme adımı yeniden denetlenir. yt-dlp istek adresleri ve dönen son adres kontrol edilir. Tarayıcıdaki doğrudan indirme yolu da yerel ve sayısal hedefleri reddeder.
3. **FFmpeg ve FFprobe.** Uygulamanın Python alt süreçlerinde argüman listeleri korunarak shell=False açıkça belirtildi. Gereksiz standart giriş kapatıldı. Ağ kopyalama ve yedek indirme yollarında FFmpeg protokol listesi daraltıldı. Yerel DVR işlemi ayrı kalır. Yetkilendirme, çerez, API anahtarı ve geçersiz başlıkların uygulamanın oluşturduğu FFmpeg ağ başlıklarına taşınması sınırlandı.
4. **Kesim parametreleri.** Başlangıç ve bitiş değerleri sonlu, sıralı ve sınırlandırılmış olmalıdır. Mantıksal değerler sayı olarak kabul edilmez. Sunucu biçim ve oran listelerini, kaynak yüksekliklerini ve doğrudan aktarımda önbellek veya standart yükseklik listesini kullanır. Tarayıcı dört oranı ve dört biçimi kontrol eder. Kodlayıcı çalışanı yalnızca uygulamanın ürettiği kırpma, ölçekleme ve piksel oranı filtrelerini kabul eder.
5. **Geçici dosyalar.** İndirme uzantısı, çıktı dosyasının türü, gerçek yolu ve bağlantı sayısı kontrol edilir. İstek için açılmış geçici dizin dışındaki dosyalar, sembolik bağlantılar ve çoklu sabit bağlantılar istemciye gönderilmez. Yedek indirmede dosya adı, uzantı ve dizin kontrolü de yapılır.
6. **İlk yönetici kurulumu.** Sabit ilk parola yerine rastgele geçici parola kullanılır. Yalnızca kurulum bekleyen Noyan hesabı için sunucu konsolunda gösterilir. İlk giriş localhost üzerinden yapılır ve parola değiştirilir. Kurulum bitmeden sunucu yeniden başlatılırsa son üretilen parola kullanılmalıdır. Tamamlanmış hesapların parolaları korunur. Eski e-posta geçişi de artık parolayı sabit bir değere döndürmez.
7. **Deneme sınırları.** IP temelli kısa süreli sınırlara SQLite üzerinde beş dakikalık kayan pencere eklendi. Girişte hesap başına 20 istek, parola yenileme e-postasında normalleştirilmiş adres başına 5 istek, yenilemede belirteç başına 10 istek, OTP doğrulamasında amaç ve alıcı başına 15 istek uygulanır. OTP için IP başına ve amaç başına 12 doğrulama sınırı da vardır. Önceden var olan daha düşük sınır önce devreye girebilir. Başarılı istekler de sayılır. Sınır aşımında HTTP 429 döner. Sayaçlar ham adresler yerine anahtarlı özet tutar ve süresi geçen satırlar sonraki işlemlerde temizlenir.
8. **Oturum ve doğrulama.** Oturum belirtecinin biçimi denetlenir ve veritabanı sorgusundan sonra özeti hmac.compare_digest ile karşılaştırılır. Aynı yöntem OTP bağlamı ve parola yenileme belirteci için de kullanılır. Veritabanı sorgusunun veya tüm HTTP isteğinin sabit süreli olduğu iddia edilmez. Geçersiz yenileme bağlantıları için pahalı parola özeti üretimi yapılmaz. Kullanım anında süre ve tek kullanımlık olma koşulu tekrar denetlenir.
9. **Çerezler ve yetkiler.** Giriş ve çıkış aynı Secure kararını kullanır. HTTPS, güvenilen vekilden aktarılan HTTPS bilgisi ve yapılandırılmış HTTPS site alanı desteklenir. HttpOnly ve SameSite=Lax korunur. Yönetici API yolları ortak bir rol kontrolünden geçer. Yönetim ekranı gösterilmeden ve değişiklik işlemi sırasında yetki yeniden denetlenir. Yetkisiz ziyaretçiler /nyn giriş formunu kullanabilir.
10. **Parola yenileme bağlantıları.** Panelde genel adres boş olduğunda uygulama yapılandırmasındaki PUBLIC_ORIGIN tercih edilir. Standart kurulumda bağlantı adresi isteğin Host başlığından türetilmez.
11. **HTML ve kullanıcı verileri.** İçe aktarma, ilerleme ve sonuç pencerelerinde değişken etiketler, başlıklar ve dosya bilgileri metin düğümleri veya DOM özellikleri üzerinden atanır. Yorumlar, kullanıcı adları ve promosyon kodları mevcut metin tabanlı gösterimi korur. Yorumlar JSON içinde veri olarak taşınır. HTML kodu olarak çalıştırılmaz.
12. **SQLite.** trusted_schema kapatıldı. Destekleyen Python ve SQLite sürümlerinde savunma modu açıldı. WAL, yabancı anahtarlar ve mevcut zaman aşımı korundu. Kullanıcı değerleri sorgulara parametre olarak bağlanır. Tablo ve sütun adları gibi SQL tanımlayıcılarını soru işaretiyle bağlamak mümkün değildir. Bu bölümlerde uygulama sabitleri ve geçiş şeması kullanılır.
13. **HTTP başlıkları.** X-Content-Type-Options nosniff korundu. İstenen X-Frame-Options SAMEORIGIN ve Referrer-Policy strict-origin-when-cross-origin ayarlarına geçildi. Önceki DENY ve no-referrer politikaları daha kısıtlayıcıydı. Yeni ayarlar aynı kaynaktan çerçevelemeye ve uygun dış isteklere sitenin köken bilgisinin iletilmesine izin verir.

## Önceden mevcut olup korunan kontroller

- Brevo OTP kodu ve NOWPayments webhook HMAC imzası zaten hmac.compare_digest ile karşılaştırılıyordu. Ödeme kodu ve fiyatlandırma değiştirilmedi.
- Yönetici OTP süresi 5 dakika, kayıt OTP süresi 10 dakika, kod başına deneme sayısı 5 ve yeniden gönderme bekleme süresi 60 saniyedir. Kodlar tek kullanımlıktır. Brevo anahtarı boşsa önceki doğrudan giriş davranışı geçerlidir.
- Genel hesap yanıtlarında izin verilen alanlar seçilir. Yönetim ayarlarında anahtarlar ve parolalar çıkarılır. Beklenmeyen hatalar için istemciye ham istisna veya çağrı yığını gönderilmez.
- Kullanıcı düzenleme, oturum iptali, üyelik ve indirme yetkileri, hesap başına yorum sınırı, ödeme bildirimi ve deneme korumaları korunur.

## Dağıtım sınırları

- DNS ön kontrolü, bağlantı kurulduğunda aynı IP adresinin kullanılmasını garanti etmez. yt-dlp ve FFmpeg içindeki otomatik yönlendirmeler, alt oynatma listeleri ve vekil sunucunun bağımsız DNS çözümlemesi uygulamanın her adımını kontrol edebildiği bir alan değildir. Sunucu ve medya vekilinde özel ağlara ve bulut meta verisi adreslerine çıkışı ağ düzeyinde de sınırlandırın. Yerel WARP kullanılıyorsa yalnızca gereken vekil bağlantısını koruyun.
- CLIPCUT_TRUSTED_PROXY gerçek son vekil IP adresi olmalıdır. Sunucuya doğrudan erişimi sınırlandırın. HTTPS bilgisinin vekilden doğru aktarıldığını kontrol edin. Canlı Cloudflare yapılandırması incelenmedi.
- Yönetici 2FA için geçerli Brevo anahtarı gerekir. İlk kurulum parolasını ve posta ayarlanmamışken üretilen yerel parola sıfırlama bağlantılarını içerebilen konsol kayıtlarını paylaşmayın. Uygulama konsoluna erişimi sınırlandırın.
- Bu sürüm canlı hizmete kurulmadı. Gerçek ödeme, e-posta, harici platform indirmesi veya canlı sisteme yönelik saldırı testi yapılmadı. Üçüncü taraf bileşenlerin bütün sürümleri için açık taraması yapılmadı.

## Doğrulama ve kurulum

120 Python testi geçti. Chrome testlerinde kayıt, yönetici girişleri, yorum yönetimi, ödeme ekranı, mobil düzen, yedi platformun stüdyo varsayılanları, doğrudan aktarım ve dosya adları denetlendi. Harici servisler için test yanıtları kullanıldı. Yerel FFmpeg ile dört biçim, doğrudan kopyalama ve kırpma denetlendi. Önceki sürümde bilinen yapay bellek hatası sonrası otomatik kurtarma senaryosu bu sonuçlara dahil değildir.

Veritabanının yerel kopyasında kullanıcılar, oturumlar, site ayarları, ödemeler, faturalar, yorumlar, promosyon kodları ve kayıt sinyalleri karşılaştırıldı. Bütünlük ve yabancı anahtar kontrolleri geçti.

Önce stop.bat çalıştırın ve mevcut kurulumun yedeğini alın. Arşivi mevcut ClipCut klasörüne çıkarın. clipcut.db ve varsa ilişkili WAL dosyalarını koruyun. start.bat ile başlatın. auth_limits tablosu otomatik oluşturulur. Veritabanı, çalışma günlükleri ve sanal ortam dağıtıma dahil edilmemiştir.
