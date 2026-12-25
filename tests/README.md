# ClipCut v1.3.4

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

Kota her gün Türkiye saatiyle 00.00'da yenilenir. İlk varsayılan 3'tür. Yeni varsayılan mevcut hesaplara ertesi gün uygulanır. Bekleyen işlemlerin rezervasyonu iki saat sonra düşer. Tarayıcı başarı bildirdiğinde sayaç kesinleşir. Yerel kesim ve doğrudan CDN nedeniyle dosyanın gerçekten kaydedildiği sunucu tarafından bağımsız olarak doğrulanamaz. Bu sayaç bir faturalandırma kaydı değildir.

Pro düğmesi 30 gün tanımlar. Kodlar 24 saat, 30 gün veya 365 gün geçerlidir. CLIPCUTPRO başlangıçta bir hesaba bir defa 365 gün verir. Herkese açık kullanımı istemiyorsanız Promosyonlar sayfasında devre dışı bırakın. Plan seçimi ödeme başlatmaz.

Testler için proje kökünde python -m unittest discover ve node tests/auth.cjs çalıştırılabilir. İkincisi için Python, Node, Chrome ve Playwright gerekir. Kullanıcı testleri geçici veritabanları kullanır.


## v1.3.4 yönetim paneli

Güncellemeden önce stop.bat ile durdurun ve proje klasörünü veritabanı dahil yedekleyin. Arşivi aynı dizine çıkarın. İlk açılışta mevcut veritabanına promo_codes.expires_at alanı ve trim_logs tablosu eklenir. Arşivde veritabanı yoktur. Mevcut yönetici şifresi ve promosyonların durumu korunur. İlk kurulum talimatı yalnızca yeni veritabanları içindir.

Yönetim panelinde tüm tarihler Türkiye saatidir. Özet açık ve görünürken 15 saniyede bir yenilenir. Bugünkü üye sayısı oluşturulan mevcut hesapları, aktif Pro sayısı engellenmemiş Pro ve yönetici hesaplarını içerir. Ücretsiz üye sayısına süresi dolan kullanıcılar da dahildir. Toplam kesim sayısı eski kayıtları da içerir. Platform grafiği yalnızca yedi platformu, format grafiği ayrıca yerel ve örnek dosyaları kapsar. Yüzdeler kendi grafiklerinin toplamına göredir. Süre ve çözünürlük, tarayıcıdaki seçimdir. Ses dosyalarında çözünürlük gösterilmez. Kullanıcı silindiğinde anonim kesim verileri toplamda kalır.

Kullanıcılar sekmesinde Düzenle ile hesap bilgilerini ve yetkileri değiştirin. Şifre boş kalırsa korunur. Rol, engel, e-posta veya şifre değişikliklerinde oturumlar kapatılır. Kendi hesabınızı silemez, engelleyemez veya yönetici rolünüzü kaldıramazsınız. Yöneticilerin sınırsız erişimi planın önüne geçer. Yönetici rolü tüm hesapları ve site ayarlarını yönetebilir.

Promosyonun son kullanım zamanı, kodun kullanılabileceği son sınırdır ve kazanılan üyeliğin süresinden bağımsızdır. Tarihi boş bırakmak süre sınırını kaldırır. Silme, ilgili kodu ve kodu kimin kullandığına dair eşleşmeleri kalıcı olarak kaldırır. Kazanılmış üyelikler sürer. Aynı kod yeniden oluşturulursa yeni bir kampanya sayılır. Kodu geçici olarak durdurmak için devre dışı bırakın. Silinen CLIPCUTPRO yeniden başlatmada geri gelmez.
