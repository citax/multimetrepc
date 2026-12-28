<p align="center"><img src="docs/ikon.png" width="96" alt="Multimetre icon"></p>

<h1 align="center">Multimetre</h1>

<p align="center"><b>Follow and measure your PC's health.</b><br>
A lightweight Windows monitor that tells you <i>why</i> your laptop runs hot, drains its battery or shuts itself down, plus a battery mode that actually saves power.</p>

<p align="center"><a href="#türkçe">Türkçe ↓</a></p>

![Multimetre, live view](docs/simdi.png)

## Why

My laptop (Ryzen 9 9955HX3D + RTX 5070 Ti) got hot and loud just playing a video, lasted ~1.5 h on battery and sometimes switched itself off with no blue screen. Task Manager shows a load percentage, not *who* is pulling the watts or what happened in the minute before a crash. So I built something that measures it.

## What it does

- **Now:** power draw, CPU / GPU temperature, load, RAM, each with a 10-minute sparkline. A plain-language *"why is it hot / where is the battery going?"* list ranks the apps using CPU and GPU right now. It also names a high turbo clock at low load, says which script and project a busy Python / Node process belongs to, and shows the share of short-lived commands.
- **Where the watts go:** total battery draw split into CPU package, NVIDIA GPU and "the rest" (screen, RAM, SSD, Wi-Fi, lights, fans, conversion loss).
- **History:** 1 h / 6 h / 24 h / 7 day charts with a shared time axis. Crashes and driver errors are marked on the timeline.
- **Shutdown forensics:** when Windows reports an unexpected shutdown (Kernel-Power 41), it shows the last 5 minutes recorded before it (temperatures, watts, top apps, GPU state) and a likely cause. Samples are committed to disk at least every 15 s, so a hard power cut loses at most ~15 s.
- **Battery health:** capacity, daily drain, estimated runtime and the apps that drained the most on battery.
- **Alerts:** Windows notifications for overheating, thermal throttling, high draw on battery, low battery and unexpected shutdowns. They are rate-limited, so they don't spam.
- **Forgotten dev servers:** finds Vite / Next.js / `http.server` processes and headless browsers whose terminal or Claude Code session is long gone. If one keeps the CPU busy for 10 minutes, a small window offers *Close* or *Keep*; nothing is closed without your click.
- **Battery mode (`pil/`):** unplug and it switches on by itself: CPU turbo off, panel at 60 Hz, Windows power mode "best efficiency". Plug in and everything goes back. A one-click *"I need power"* mode is there for heavy work; the modes also switch Windows *Energy saver*, on AC too. Every setting is backed up first and can be undone with one command.

![History with tooltip](docs/gecmis.png)

### Measured on my laptop (on battery, light use)

| | Before | Battery mode |
|---|---|---|
| Total draw | 54 W | **39 W** |
| NVIDIA GPU (dGPU-only mode) | 19 W | 8 W |
| Runtime on 99 Wh | ~1.5 h | **~2.2–2.5 h** |

The CPU package power also showed that at idle only ~1 W goes to the cores; ~11 W is the I/O die, which a desktop-class HX chip never fully powers down.

## How it works

- **No admin rights, no drivers.** Everything comes from sources a normal user can read:
  - battery charge / discharge rate (`CallNtPowerInformation`, battery IOCTL)
  - CPU package power from the Windows *Energy Meter* (RAPL) counters
  - ACPI thermal zones and throttle reasons (PDH)
  - NVIDIA through NVML
  - per-app GPU use from the *GPU Engine* counters
  - the System / Application event logs
- **Cheap to run.** It spawns no child processes per sample and samples every 5 s on AC, 15 s on battery. Measured overhead: ~0.01 % CPU and ~75 MB RAM. The desktop window stops polling when minimized.
- **Doesn't wake the GPU it is measuring.** In hybrid mode NVML is only queried when the dGPU is already awake (checked via the device power state, which doesn't wake it). On battery it is read only once a minute.
- **Stack:** Python collector (SQLite, local JSON API on `127.0.0.1:47800`, tray icon) + a native WPF desktop app (WPF-UI for the Windows 11 look, ScottPlot charts).
- **Not available without admin:** fan RPM and battery cycle count. They are shown as unavailable, never faked.

## Install

Requirements: Windows 11, Python 3.12, .NET 8 SDK (to build the desktop app).

```powershell
git clone https://github.com/citax/multimetrepc.git
cd multimetrepc
powershell -ExecutionPolicy Bypass -File multimetre\kur.ps1     # monitor + desktop app, starts at logon
python pil\pilmodu.py kur                                       # optional: battery mode
```

Open it from the Start menu (**Multimetre**) or the tray icon.

To remove it: `multimetre\kaldir.ps1` (add `-VeriSil` to delete the data) and `python pil\geri_al.py`.

## Honest notes

- The UI is in **Turkish** for now.
- It is built and tested on **one** laptop: Game Garaj Slayer R9T (TongFang X6FR5), Ryzen 9 9955HX3D, RTX 5070 Ti, Windows 11. Other machines may expose different thermal zones or none at all. Issues and PRs are welcome.
- Battery mode values are tuned for this CPU. Read `pil/README.md` before using it on something else.

![Shutdown forensics](docs/kapanmalar.png)

---

## Türkçe

**Multimetre**, bilgisayarın neden ısındığını, pilinin neden bittiğini ya da neden kendi kendine kapandığını gösteren hafif bir Windows izleyicisi. Yanında gerçekten pil kazandıran bir pil modu da var.

**Neden yaptım:** dizüstüm (Ryzen 9 9955HX3D + RTX 5070 Ti) video izlerken bile ısınıp fan sesi çıkarıyordu. Pilde ~1,5 saat gidiyor, arada mavi ekran olmadan kapanıyordu. Görev Yöneticisi yük yüzdesini gösteriyor ama watt'ları kimin çektiğini, kapanmadan önce ne olduğunu göstermiyor. Ben de bunu ölçen bir şey yazdım.

**Neler var:**

- **Şimdi:** güç çekişi, işlemci ve ekran kartı sıcaklığı, yük ve bellek; "neden ısınıyor / pil neden gidiyor?" listesi.
- **Güç nereye gidiyor:** pilden çekilen gücün işlemci / NVIDIA / geri kalan olarak dökümü.
- **Geçmiş:** grafikler; kapanmalar ve sürücü hataları grafiğin üzerinde işaretli.
- **Kapanmalar:** beklenmeyen her kapanmada, kapanmadan önceki son 5 dakika ve olası neden.
- **Pil sağlığı** ve **uyarılar:** aşırı ısınma, ısıdan yavaşlama, pilde yüksek çekiş, düşük pil.
- **Pil modu:** fiş çekilince turbo kapanır, ekran 60 Hz'e iner, güç modu verimliye geçer; fişe takınca hepsi geri döner. Tek tıkla "Güç lazım" modu var; modlar Windows'un Enerji tasarrufu'nu da açıp kapatır, fişteyken de. Ayarlar önce yedeklenir, tek komutla geri alınır.

**Sonuç (benim dizüstümde, pilde):** 54 W → 39 W, tam şarjla ~1,5 saatten ~2,2-2,5 saate.

**Kurulum:** yukarıdaki komutlar. Yönetici izni gerekmez.

**Not:** yalnızca tek bir dizüstünde denendi. Başka makinelerde sıcaklık bölgeleri farklı olabilir; hata bildirimi ve katkıya açık.

## License

MIT
