# cayasfpc

Bu dizüstü (Game Garaj Slayer R9T) için iki araç:

- `nabiz/`: arka planda çalışan durum izleyici (sıcaklık, güç çekişi, suçlu uygulamalar, kapanma öncesi kayıt, uyarılar). Kurulum: `nabiz\kur.ps1`.
- `nabiz-masaustu/`: Nabız'ın masaüstü paneli (WPF + WPF-UI). `nabiz\kur.ps1` derleyip kurar; elle: `nabiz-masaustu\yayinla.ps1`.
- `pil/`: pil modu. Fiş çekilince güç planı, 60 Hz ve verimli güç modu; "Güç lazım" anahtarı. Kurulum: `python pil\pilmodu.py kur`, geri alma: `python pil\geri_al.py`.

Ayrıntılar her klasörün README'sinde.
