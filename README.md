# ClipCut v1.5.5

## E-posta teslimi

İlk yükseltmede Brevo HTTP API seçilir. Mevcut SMTP kullanıcı adı, sunucusu, adresi ve parolası korunur. /nyn → Site ayarları üzerinden SMTP seçerek geri dönebilirsiniz. Sonraki başlatmalarda seçiminiz korunur.

Brevo için varsayılan gönderen ClipCut <clipcutsupport@gmail.com> olarak ayarlanır. Göndereni Brevo hesabınızda doğrulayın. SMTP & API → API Keys üzerinden xkeysib- ile başlayan bir API anahtarı oluşturun. Brevo API Anahtarı alanına girip kaydedin. xsmtpsib- bir SMTP anahtarıdır ve HTTP isteğinde kullanılmaz. ZIP gerçek anahtar içermez. Anahtar alanını boş bırakmak kayıtlı anahtarı korur. Kaldırmak için silme kutusunu işaretleyip kaydedin.

Test Maili Gönder ile kaydedilen yöntemi deneyin. Brevo HTTP 201 isteğin kabul edildiğini gösterir. Teslimi alıcı kutusundan kontrol edin. Sunucudan api.brevo.com adresine HTTPS 443 çıkışı gerekir. Uygulamanın 9000 portu değişmez. Bir yöntem hata verirse diğeri otomatik denenmez.

Canlı kullanımda CLIPCUT_URL değerini sitenin HTTPS kök adresine ayarlayın. Seçili yöntemin bilgileri eksikse şifre sıfırlama bağlantısı önceki test akışında olduğu gibi yalnızca CMD penceresine yazılır. Sunucu konsolunu ve anahtarların saklandığı clipcut.db ile yedeklerini yetkisiz erişimden koruyun.


## Güncelleme

stop.bat ile kapatın. ZIP içeriğini mevcut ClipCut klasörüne çıkarıp dosyaları değiştirin. .venv klasörünü koruyun. Önceki sürümden kalmış filmstrip.py ve tests/filmstrip.cjs artık kullanılmaz. start.bat ile başlatın ve Ctrl+F5 ile yenileyin.

## Zaman çizelgesi

10 piksellik turkuaz çubuk, başlangıç ve bitiş tutamaçları ve oynatma işareti kullanılır. Ana kapak korunur. Zaman çizelgesi için resim veya video indirilmez.

## Aktarım

Önizleme önce gömülü oynatıcıyı veya CDN adresini dener. Dışa aktarmada /api/direct yalnızca bağlantı bilgisi döndürür. Tarayıcı doğrudan erişebildiği dosyaları veya desteklenen HLS bölümlerini alır. Tek dosyalı kaynaklarda kısa bir seçim için bile dosyanın tamamı ziyaretçiye indirilebilir. Ayrı ses ve görüntü izleri tarayıcıda birleştirilir. CORS, IP kısıtı, erişim hatası, desteklenmeyen akış veya canlı DVR için mevcut proxy ve /api/range kullanılabilir. Sunucu yeniden kodlama yapmaz. Dosyaları dönüştürmek için cihazda FFmpeg.wasm yüklenebilmelidir.

## Kontrol

Python testleri için python -m unittest discover komutunu çalıştırın. Chrome, Playwright, FFmpeg ve FFprobe bulunan bir ortamda proje kökünden node tests/cdn.cjs ve node tests/timeline.cjs komutlarıyla tarayıcı akışlarını denetleyebilirsiniz.
## Hesaplar ve yönetim

İlk kurulumda internet trafiğini açmadan önce sunucunun kendi tarayıcısında http://localhost:9000/nyn sayfasına gidin. Noyan hesabının başlangıç şifresiyle giriş yapın, istendiğinde güçlü ve benzersiz yeni şifrenizi yazıp tekrar gönderin. Yönetici sınırsızdır. Kurulum tamamlandıktan sonra kullanıcı adı veya e-posta ile giriş yapılır. Başlangıç şifresi sonraki çalıştırmalarda geri yüklenmez.

Canlı kullanımda /nyn → Site ayarları → Genel Site Adresi (Public URL) alanına HTTPS adresinizi kaydedin. CLIPCUT_URL oturum çerezlerinin Secure ayarını belirlemeye devam eder.
Alan boşsa şifre sıfırlama bağlantısı istek adresinden türetilir. Host başlığını sunucuda doğrulayın veya CLIPCUT_ALLOWED_HOSTS ile izin verilen adresleri portlarıyla virgülle ayırın (ör. ornek.com,203.0.113.10:9000). Aksi halde istemci bağlantı adresini değiştirebilir.
Ters proxy için varsayılan güvenilen IP 127.0.0.1. Farklıysa CLIPCUT_TRUSTED_PROXY değişkenini proxy IP adresine ayarlayıp yeniden başlatın. Proxy X-Forwarded-Proto ve X-Forwarded-Host başlıklarını kendisi yazmalı ve 9000 portuna doğrudan dış erişim kapalı olmalıdır.

Veritabanı varsayılan olarak proje kökündeki clipcut.db dosyasıdır. CLIPCUT_DB ile ayrı bir kalıcı yol belirtilebilir. Yedek almadan önce stop.bat ile durdurun. Veritabanını ve varsa -wal, -shm dosyalarını birlikte saklayın. SMTP parolası bağlantı için okunabilir biçimde tutulur. Bu dosyaları, uygulama kodunu ve CMD kayıtlarını yalnızca yetkili Windows hesaplarına açın. Veritabanını silmek tüm hesapları kaybettirir ve ilk kurulumu geri getirir.

Site ayarlarından SMTP sunucusunu, portunu, göndereni ve gerekiyorsa kullanıcı ve uygulama parolasını kaydedin. Test Maili Gönder ile teslimatı kontrol edin. Yönetici adresi noyan@clipcut.app olduğundan bu posta kutusunu kontrol ettiğinizden emin olun. SMTP yoksa bağlantıyı sunucu konsolundan kopyalayın. Tek kullanımlık bağlantı 30 dakika geçerlidir. Yeni şifre tüm eski oturumları kapatır. Kayıt esnasında e-posta doğrulaması yapılmaz.

AdSense için yayıncı kimliğini ve üst/alt birim numaralarını girin. Serbest HTML ve JavaScript çalıştırılmaz. Reklamları etkinleştirmeden önce gizlilik ve izin yapılandırmanızı kontrol edin.

Kayıt başına en fazla 3 deneme hakkı verilir. Haklar gece yarısı yenilenmez. Son 30 günde aynı ağ, tarayıcı özeti veya normalleştirilmiş adresle kayıt varsa yeni hesap sıfır hakla açılır. Son 24 saatte bir IP veya tarayıcı özetiyle en fazla üç hesap açılabilir. Ağ paylaşımı yanlış eşleşmeye neden olabilir. Tarayıcı özellikleri değişebildiğinden cihaz tespiti kesin değildir. Kayıt için HTTPS veya localhost kullanın. Bekleyen işlemlerin rezervasyonu iki saat sonra düşer. Tarayıcı başarı bildirdiğinde sayaç kesinleşir. Yerel kesim ve doğrudan CDN nedeniyle dosyanın gerçekten kaydedildiği sunucu tarafından bağımsız olarak doğrulanamaz. Bu sayaç bir faturalandırma kaydı değildir.

Kullanıcılar bölümünde 14, 30, 365 gün, özel gün sayısı veya ömür boyu erişim seçilebilir. Süre kaydettiğiniz anda başlar. Ücretsiz Yap erişimi geri alır. Yeni kodlar 14 gün, 30 gün veya 365 gün geçerlidir. CLIPCUTPRO başlangıçta bir hesaba bir defa 365 gün verir. Herkese açık kullanımı istemiyorsanız Promosyonlar sayfasında devre dışı bırakın. Plan seçimi NOWPayments ödeme sayfasını açar.

Testler için proje kökünde python -m unittest discover ve node tests/auth.cjs çalıştırılabilir. İkincisi için Python, Node, Chrome ve Playwright gerekir. Kullanıcı testleri geçici veritabanları kullanır.


## v1.5.5 yönetim paneli

Güncellemeden önce stop.bat ile durdurun ve proje klasörünü veritabanı dahil yedekleyin. Arşivi aynı dizine çıkarın. İlk açılışta mevcut veritabanına promo_codes.expires_at alanı ve trim_logs tablosu eklenir. Arşivde veritabanı yoktur. Mevcut yönetici şifresi ve promosyonların durumu korunur. İlk kurulum talimatı yalnızca yeni veritabanları içindir.

Yönetim panelinde tüm tarihler Türkiye saatidir. Özet açık ve görünürken 15 saniyede bir yenilenir. Bugünkü üye sayısı oluşturulan mevcut hesapları, aktif Pro sayısı engellenmemiş Pro ve yönetici hesaplarını içerir. Ücretsiz üye sayısına süresi dolan kullanıcılar da dahildir. Toplam kesim sayısı eski kayıtları da içerir. Platform grafiği yalnızca yedi platformu, format grafiği ayrıca yerel ve örnek dosyaları kapsar. Yüzdeler kendi grafiklerinin toplamına göredir. Süre ve çözünürlük, tarayıcıdaki seçimdir. Ses dosyalarında çözünürlük gösterilmez. Kullanıcı silindiğinde anonim kesim verileri toplamda kalır.

Kullanıcılar sekmesinde Düzenle ile hesap bilgilerini ve yetkileri değiştirin. Şifre boş kalırsa korunur. Rol, engel, e-posta veya şifre değişikliklerinde oturumlar kapatılır. Kendi hesabınızı silemez, engelleyemez veya yönetici rolünüzü kaldıramazsınız. Yöneticilerin sınırsız erişimi planın önüne geçer. Yönetici rolü tüm hesapları ve site ayarlarını yönetebilir.

Promosyonun son kullanım zamanı, kodun kullanılabileceği son sınırdır ve kazanılan üyeliğin süresinden bağımsızdır. Tarihi boş bırakmak süre sınırını kaldırır. Silme, ilgili kodu ve kodu kimin kullandığına dair eşleşmeleri kalıcı olarak kaldırır. Kazanılmış üyelikler sürer. Aynı kod yeniden oluşturulursa yeni bir kampanya sayılır. Kodu geçici olarak durdurmak için devre dışı bırakın. Silinen CLIPCUTPRO yeniden başlatmada geri gelmez.

## NOWPayments kurulumu

Güncellemeden önce clipcut.db dosyanızı güvenli bir yere yedekleyin. İlk başlatmada önceki sağlayıcının ayarları ve bekleyen ödeme oturumları kaldırılır. Mevcut üyelikler ve işlem geçmişi korunur. Önceki sağlayıcıdaki abonelikler otomatik iptal edilmez.

1. /nyn → Site ayarları bölümüne NOWPayments API Key ve IPN Secret Key değerlerini girin. Her üç planın fiyatını USD olarak kaydedin.
2. https://clip-cut.xyz/api/payment/webhook adresinin dışarıdan HTTPS POST kabul ettiğini kontrol edin. Fiyat ve sipariş bilgilerini yalnızca sunucu belirler.
3. Fiyatlar ilk geçişte 14 gün için 11,99 USD, 30 gün için 19,99 USD ve 365 gün için 59,99 USD olur. Mevcut anahtarlar korunur. Kart kabulü için NOWPayments On-Ramp etkinleştirilmelidir. Kripto para seçimi serbesttir. Sağlayıcı limitleri geçerlidir.
4. confirmed veya finished durumundaki imzalı bildirimin ardından erişim bir kez uzatılır. Dönüş adresi erişim vermez. Satışlar tek seferliktir. İadeler ve sonradan değişen işlem durumları için yönetici kontrolü gerekir.

## Dışa aktarma

Kaynak boyutu korunuyorsa uyumlu akışlar kopyalanır. Kesim noktaları anahtar karelere bağlıdır. Kırpma, boyut değiştirme ve uyumsuz kodek dönüşümleri yeniden kodlama gerektirir. Mobil cihazlarda büyük dosyalar için yeterli bellek gerekir. Pinterest fotoğraflarında yalnızca originals dosyası kullanılır.

## v1.5.5

Mevcut kurulumda ZIP dosyasını ayrı klasöre çıkarın. Masaüstündeki ClipCut klasöründe stop.bat çalıştırın. Ardından ZIP içinden çıkardığınız Guncelle.bat dosyasını çalıştırıp mevcut kurulumdaki start.bat ile yeniden başlatın. Güncelleyici önce değişen dosyaları yedekler. Canlı veritabanı, API anahtarları ve hesaplar pakete eklenmez. Yeni kurulumda veritabanı otomatik oluşturulur.

Ödeme isteği POST /api/payment/checkout yoluna gider. Tarayıcı HTML veya yönlendirme hatası gösterirse ters proxy üzerinde /api/ isteklerinin yöntem, gövde ve oturum çerezleri korunarak 9000 portundaki ClipCut'a iletildiğini kontrol edin. HTML hata sayfaları, giriş ekranları veya ana sayfa yönlendirmeleri API yanıtının yerine geçmemelidir. Webhook yolu /api/payment/webhook olarak kalır. Üyelik yalnızca doğrulanmış bildirimle verilir.

Kullanıcılar bölümünde Sil işlemi kalıcıdır. Geçmiş ödeme kayıtları kimlikten ayrılarak saklanır.

## v1.5.5 · Sunucu izleme

Waitress 64 iş parçacığı, 500 bağlantı, 60 sn kanal zaman aşımı, 10 sn temizlik aralığı ve 2048 backlog ile başlatılır. Mevcut create_server döngüsü stop.bat için korunur. En fazla 40 medya isteği eşzamanlı çalışır. Kapasite dolunca istemciye 503 ve Retry-After döner. Aynı video çözümlemesi ortak yürütülür. Bekleyenler 3 sn içinde sonuç alamazsa tekrar deneyebilir.

SQLite her bağlantıda WAL, synchronous=NORMAL ve 5000 ms busy_timeout kullanır. Yazarlar sırayla çalışır. HTTP çağrılarında bağlantı ve okuma için 5 ve 15 saniye kullanılır. yt-dlp tek soket süresi kullanır, en fazla 15 saniye. FFmpeg ve FFprobe kendi ağ sürelerini uygular. Bu sınırlar dosyanın tamamı için süre sınırı değildir.

CMD ve .runtime/requests.log içinde istek kimliği, rota, HTTP durumu, yavaş istek süresi, NOWPayments hata sınıfı ve hata izleri yer alır. Tarayıcının Ağ sekmesindeki X-Request-ID ile eşleştirin. Dosya 2 MiB'de döndürülür ve 3 eski dosya tutulur. Günlükleri herkese açık sunmayın. Uygulamanın önündeki proxy istekleri reddederse uygulamada o isteğe ait kayıt oluşmayabilir.

Geçmiş CMD çıktısı saklanmadığından canlı olayın kesin kaynağı bilinmiyor. Çevrimdışı testte aynı video için 8 eşzamanlı istek v1.4.1'de dokuzuncu isteği kuyruğa aldı. v1.4.2'de aynı testte hesap isteği medya çözümlemesini beklemedi. Kaynağın yanlış bayt aralığı döndürdüğü testte önceki genel HTTP 502 mesajı da doğrulandı.

## E-posta doğrulaması

Kaydedilmiş Brevo HTTP API anahtarı varsa her yönetici girişinde clipcutsupport@gmail.com adresine 5 dakikalık kod gönderilir. Yeni kayıtların kodu 10 dakika geçerlidir. Kod başına 5 deneme vardır. Yeniden gönderim için 60 saniye bekleyin. Sunucuyu yeniden başlattıktan sonra yeni kod isteyin. Gönderim hatası erişim sağlamaz. Anahtar yoksa e-posta adımı devre dışı kalır. Anahtarı kaydettikten sonra mevcut yönetici oturumunu kapatmadan önce teslimi ve ayrı bir tarayıcıda girişi sınayın.

Önceki sürümde kayıt IP ve cihaz bilgileri saklanmadığı için eski kullanıcılar yalnızca mevcut kayıt tarihleri ve e-posta özetleriyle değerlendirilir. Paylaşımlı ağlarda gerekiyorsa Düzenle ile hakları elle değiştirin. Üretimde yalnızca güvenilen ters vekilin istemci IP bilgilerini ilettiğinden emin olun.
