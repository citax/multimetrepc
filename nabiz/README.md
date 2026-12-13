# Nabız

Bilgisayarın nabzını arka planda tutan küçük bir izleyici.

## Ne yapar

- Her 5 saniyede (pilde 15 saniyede) sıcaklığı, güç çekişini, işlemci / ekran kartı yükünü ve hangi uygulamanın ne kadar kullandığını kaydeder.
- **Şimdi**: anlık durum ve "Neden ısınıyor / pil neden gidiyor?" kutusu (suçlu uygulamalar, açık kalan NVIDIA kartı, 240 Hz ekran, "En iyi performans" güç modu gibi nedenler).
- **Geçmiş**: 1 saat / 6 saat / 24 saat / 7 günlük grafikler; kapanmalar ve sürücü hataları grafikte işaretli.
- **Kapanmalar**: bilgisayar kendi kendine kapandığında, kapanmadan önceki son 5 dakikayı ve olası nedeni gösterir.
- **Pil sağlığı**: kapasite, günlük pil tüketimi, pilde en çok harcayan uygulamalar.
- **Uyarılar**: aşırı ısınma, ısıdan yavaşlama, pilde yüksek çekiş, düşük pil ve beklenmeyen kapanmada Windows bildirimi gösterir (aynı uyarı en erken 30 dakikada bir).
- Kendi yükü çok düşüktür (ölçülen: işlemcinin ortalama %0,003-0,01'i, ~75 MB bellek). Fan hızı bu dizüstünde yönetici yetkisi olmadan okunamadığı için gösterilmez.

## Nasıl açılır

- Başlat menüsünde **Nabız**'a tıklayın: masaüstü paneli açılır (Windows 11 görünümlü, `..\nabiz-masaustu`).
- Sistem tepsisindeki simgeye tıklayın ya da sağ tıklayın: *Paneli aç*, *Tarayıcıda aç*, *Duraklat 1 saat*, *Çıkış*.
- Tarayıcıdaki eski panel de duruyor: <http://127.0.0.1:47800/>
- Masaüstü paneli yalnızca penceresi açıkken veri çeker; simge durumuna küçültünce durur. Pencereyi kapatmak yalnız paneli kapatır, ölçüm arka planda sürer.
- Oturum açıldığında kendiliğinden başlar ("Nabiz" zamanlanmış görevi).

## Kurulum / kaldırma

PowerShell'de bu klasörde:

```powershell
powershell -ExecutionPolicy Bypass -File .\kur.ps1      # kurar ve başlatır
powershell -ExecutionPolicy Bypass -File .\kaldir.ps1   # kaldırır, veriler kalır
powershell -ExecutionPolicy Bypass -File .\kaldir.ps1 -VeriSil   # verilerle birlikte kaldırır
```

Yönetici yetkisi gerekmez. `kur.ps1`, masaüstü paneli kurulu değilse onu da derler (`..\nabiz-masaustu\yayinla.ps1`, .NET 8 SDK gerekir; panel `%LOCALAPPDATA%\Nabiz\app\` içine kurulur). Paneli güncellemek için yalnızca `yayinla.ps1`'i çalıştırmak yeter.

## Veriler nerede

- Kayıtlar: `%LOCALAPPDATA%\Nabiz\nabiz.db` (ham ölçümler 7 gün, dakikalık özetler 90 gün, kapanma kayıtları kalıcı).
- Günlük dosyası: `%LOCALAPPDATA%\Nabiz\nabiz.log`
- Eşikler: bu klasördeki `config.json`. Kişisel değişiklikler için aynı adlı dosyayı `%LOCALAPPDATA%\Nabiz\` içine koyabilirsiniz; Nabız'ı yeniden başlatınca geçerli olur.
- Veriler bilgisayardan dışarı gönderilmez; panel yalnızca bu bilgisayardan (127.0.0.1) açılır.
