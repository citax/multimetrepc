# Pil modu

Fişten çekiliyken dizüstü bilgisayar daha uzun gitsin. Takılıyken yalnızca sizin seçtiğiniz mod etkiler.
Yönetici izni gerekmez, sürekli çalışan bir program yoktur.

## Ne yapar

`pilmodu.py kur` şunları yapar:

1. Değiştireceği her şeyi yedekler: `%LOCALAPPDATA%\PilModu\yedek\<zaman>\`
   (etkin plan ve tüm değerleri, fişte/pilde güç modu, panelin yenileme hızı).
2. Dengeli'nin kopyası olan **"Pil Uzun Ömür"** planını oluşturup etkinleştirir. Fişteki
   (AC) değerleri Dengeli ile birebir aynıdır; yalnızca pildeki (DC) değerler ayarlanır.
3. Windows'un **pildeki güç modunu** "En iyi güç verimliliği" yapar (fişteki mod aynı kalır).
4. Dahili panelin yenileme hızını pilde **60 Hz**'e indirir, fişe takılınca eski hıza
   (240 Hz) döndürür. Harici monitörlere dokunmaz.
5. "PilModu Otomatik" adlı zamanlanmış görevi kurar. Görev şu durumlarda
   `pythonw pilmodu.py otomatik` çalıştırır, iş yaklaşık 0,2 saniyede biter:
   - güç kaynağı değişince (Sistem günlüğü, Kernel-Power olay **105**), bir kez hemen,
     bir kez de 40 sn sonra (Kontrol Merkezi araya girerse düzeltmek için),
   - oturum açılınca,
   - uykudan, Modern Bekleme'den veya hazırda beklemeden dönünce (Kernel-Power 107, 507;
     Power-Troubleshooter 1).
6. Masaüstüne ve Başlat menüsüne iki kısayol koyar: **"Pil - Güç lazım"** ve
   **"Pil - Tasarruf"**. Dosya adında ":" kullanılamadığı için tire var.

## Pildeki ayarlar ve nedenleri

| Ayar | Pilde | Neden |
|---|---|---|
| İşlemci hızlandırma (boost) | **Kapalı** | En büyük kazanç: 16 çekirdek 2,5 GHz'de günlük iş için yeter, 5,4 GHz'e çıkmak pili ve fanı yakar |
| Enerji/performans tercihi (EPP) | 80 | Zaten böyleydi; tasarrufa yakın ama tepkili |
| En düşük işlemci durumu | %5 | Zaten böyleydi; boştayken frekans tabana iner |
| Çekirdek park etme | Varsayılan (en az %17) | Değiştirilmedi; boost kapalıyken ek kazanç beklenmiyor, denenmedi |
| PCIe bağlantı durumu | En yüksek tasarruf | Boştaki PCIe aygıtları (SSD, Wi-Fi) düşük güce geçsin |
| USB seçici askıya alma | Açık | Kullanılmayan USB aygıtları uyusun |
| Kablosuz bağdaştırıcı | Orta tasarruf | En yüksek tasarruf Wi-Fi kopmalarına yol açabiliyor |
| Video kalite eğilimi / video oynatırken | Güç tasarrufu | Video kod çözme daha az güçle yapılsın |
| Değiştirilebilir grafik | Güç tasarruflu grafiği zorla | Yalnızca hibrit (Optimus açık) modda etkili; şimdiki dGPU-direkt modda bir şey değiştirmez |
| Ekranı kapat | 3 dk | Zaten böyleydi; ekran en büyük tüketicilerden |
| Uyku | 3 dk | Zaten böyleydi |
| Hazırda beklet | 30 dk | Zaten böyleydi; dGPU sürekli açık olduğu için bekleme modunda da pil harcıyor |
| Enerji Tasarrufu otomatik | %30 | Zaten böyleydi (%25'ten daha tasarruflu) |
| Ekran parlaklığı | Dokunulmaz | |
| Pildeki güç modu | En iyi güç verimliliği | Sürücülere "verimlilik" sinyali gider |
| Panel | 60 Hz | Ekran kartının ve panelin işi azalır |

## Windows enerji tasarrufu

İşlemci hızını asıl belirleyen, Windows'un *Enerji tasarrufu* anahtarıdır; fişteyken de çalışır.
Ölçülen (28.12.2026, fişte, benzer yük): açık 2,0 GHz / ~40 W, kapalı 4,4 GHz / ~62 W. Modlar onu da çevirir:

| Mod | Pilde | Fişte |
|---|---|---|
| Tasarruf | açık | açık |
| Güç lazım | kapalı | kapalı |
| Otomatik | açık | kapalı |

Elle değiştirirseniz bir sonraki güç olayına (fiş, uyku dönüşü, oturum açma) kadar öyle kalır.
Windows'un bunun için belgeli bir arayüzü yoktur; Ayarlar'ın kullandığı yol kullanılır (`sistem.py`).
Bir Windows güncellemesi bunu bozarsa `durum` uyarı gösterir. Açıkken Windows dahili ekranı da biraz karartır.

## İki mod

- **Tasarruf** (pilde `otomatik` ile aynı; fişte enerji tasarrufunu da açık tutar): yukarıdaki tablo.
- **Güç lazım** (pilde derleme ya da ağır bir program için): boost "verimli agresif",
  EPP 40, uyku 15 dk, pildeki güç modu "Dengeli", grafik ayarı "güç tasarrufunu
  iyileştir". Panel bu modda 120 Hz sunmadığı için (60/240/300) 60 Hz'de kalır.
  **Kendiliğinden kapanır:** fişe takıp yeniden çektiğinizde otomatik moda döner,
  açık unutulmaz.

Kısayollar küçük bir bilgi kutusu gösterir (2,5 sn sonra kendiliğinden kapanır).

## Komutlar

```
python pilmodu.py durum                      # tek satır JSON (izleme uygulaması bunu okur)
python pilmodu.py mod tasarruf|guc|otomatik  # modu değiştirir, JSON basar
python pilmodu.py kur                        # kurar / onarır (yedeği bir kez alır)
python pilmodu.py kaldir                     # = python geri_al.py
```

`durum` çıktısı:
`{"mod", "kaynak": "pil"|"fis", "plan", "hz", "overlay_dc", "overlay_ac", "enerji_tasarrufu", "dgpu_direkt", "uyarilar": [...]}`

Kayıt dosyası: `%LOCALAPPDATA%\PilModu\pilmodu.log`; mod bilgisi: `durum.json`.

## Geri alma

`python geri_al.py` her şeyi kurulum öncesine döndürür: eski plan etkinleşir, "Pil Uzun
Ömür" planı silinir, fişteki ve pildeki güç modu eski değerine döner, panel eski hızına
döner, zamanlanmış görev ve kısayollar silinir. Yedek klasörü güvenlik için yerinde kalır.

## Elle yapılabilecekler (isteğe bağlı)

- **Pil koruma (şarj sınırı):** Kontrol Merkezi > Pil > *Pil Koruma Modu*. "Sabit Mod" fişte
  çalışırken pili tam doldurmaz (pil ömrü için en iyisi), "Dengeli Mod" orta yol, "Yüksek
  Kapasite Modu" tam şarj. Şu an kapalı.
- Pildeki güç modu ileride bir şey tarafından değiştirilirse: Ayarlar > Sistem > Güç ve pil >
  Güç modu > Pilde: "En iyi güç verimliliği". Bir sonraki güç olayında araç bunu kendisi de
  düzeltir; `durum` bunu uyarı olarak gösterir.
