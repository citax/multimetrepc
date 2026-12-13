# cayasfpc

Bu dizüstü (Game Garaj Slayer R9T) için iki araç:

- `multimetre/`: arka planda çalışan durum izleyici (sıcaklık, güç çekişi, suçlu uygulamalar, kapanma öncesi kayıt, uyarılar). Kurulum: `multimetre\kur.ps1`.
- `multimetre-masaustu/`: Multimetre'nin masaüstü paneli (WPF + WPF-UI). `multimetre\kur.ps1` derleyip kurar; elle: `multimetre-masaustu\yayinla.ps1`.
- `pil/`: pil modu. Fiş çekilince güç planı, 60 Hz ve verimli güç modu; "Güç lazım" anahtarı. Kurulum: `python pil\pilmodu.py kur`, geri alma: `python pil\geri_al.py`.

Ayrıntılar her klasörün README'sinde.
