DEPLOY
1) GitHub repository root'a main.py, requirements.txt ve render.yaml dosyalarini koy.
2) Render'da mevcut Web Service'i bu repo'ya bagla.
3) Build Command: pip install -r requirements.txt
4) Start Command: python main.py
5) Environment Variables:
   BOT_TOKEN = BotFather'dan YENI aldigin yonetim botu tokeni
   ADMIN_ID = Telegram sayisal kullanici ID'n
   MAX_TOTAL_BOTS = 20 (servis icin toplam aktif bot ust siniri)
6) Persistent Disk ekle: Mount Path /data, en az 1 GB.
7) Health Check Path: /health

NOTLAR
- Gercek tokeni GitHub'a koyma; yalnizca Render Environment'a gir.
- Bu servis kullanici .py dosyalarini ayri bir guvenlik sandbox'inda calistirmiyor.
  Islem kaynak limitleri ve yonetim botu ortam degiskenlerinden ayirma var, ancak bunlar
  tam sandbox degildir. Herkese acik kullanima gecmeden once ayri izole worker gerekir.
- Ucretsiz Render instance'i 7/24 acik kalma garantisi vermez. Always-on icin uygun
  ucretli instance gerekir.
- Bot dosyalarinin dis paketleri ortak servise otomatik pip ile kurulmaz. Gereken
  ortak paketleri requirements.txt dosyasina ekleyip yeniden deploy et.
