# 🎮 Mafia in Minecraft — Telegram Bot

## O'rnatish

### 1. Python kutubxonalarini o'rnatish
```bash
pip install -r requirements.txt
```

### 2. Bot tokenini sozlash
`config.py` faylini oching va o'z tokeningizni kiriting:
```python
BOT_TOKEN = "YOUR_BOT_TOKEN_HERE"
```
Token olish uchun Telegram'da [@BotFather](https://t.me/BotFather) ga yozing.

### 3. Botni ishga tushirish
```bash
python bot.py
```

---

## Botni guruhga qo'shish va sozlash

1. Botni guruhga qo'shing
2. **Botni admin qiling** (xabarlarni o'chirish uchun zarur!)
   - Kerakli huquqlar: `Delete messages`

---

## Buyruqlar

| Buyruq | Qayerda | Kimga |
|--------|---------|-------|
| `/newgame` | Guruh | Istalgan kishi |
| `/stopgame` | Guruh | Admin / O'yin boshlovchi |
| `/exit` | Shaxsiy chat | O'yinda bo'lgan kishi |
| `/start` | Shaxsiy chat | Istalgan kishi |

---

## O'yin rollari

| Rol | Jamoa | Kuni/Tuni |
|-----|-------|-----------|
| 🔥 Herobrine | Qotillar | Tunda bitta o'ldiradi |
| 👾 Entity303 | Qotillar | Herobrine yordamchisi (6+ kishi) |
| ⚒️ Notch | Tinch aholi | Tekshiradi yoki o'ldiradi |
| 🛡️ Steve | Tinch aholi | Notch yordamchisi (6+ kishi) |
| 💊 Alex | Tinch aholi | Kechasi bir kishini davolaydi |
| 💕 Jenny | Tinch aholi | Kechasi kimnikigadir boradi |
| 🌾 Villager | Tinch aholi | Kunduz ovoz beradi |

---

## Vaqtlar (config.py'da o'zgartirish mumkin)

- Qo'shilish vaqti: **60 sekund**
- Tun vaqti: **45 sekund**
- Ovoz berish vaqti: **45 sekund**
- Oxirgi so'z vaqti: **45 sekund**

---

## O'yin oqimi

```
/newgame → Qo'shilish (60s) → Rollar tarqatildi
    ↓
  TUN (45s): Herobrine/Entity303 o'ldiradi, Notch/Alex/Jenny harakat qiladi
    ↓
  Natijalar e'lon qilinadi, oxirgi so'z (45s)
    ↓
  KUNDUZ: Muhokama + Ovoz berish (45s)
    ↓
  Ko'p ovoz olgan osiladi → rol oshkor qilinadi
    ↓
  G'alaba tekshiruvi → Agar yutuvchi yo'q → TUN ...
```

---

## G'alaba shartlari

- **Tinch aholi yutadi**: Barcha qotillar o'lsa
- **Qotillar yutadi**: Qotillar soni ≥ tinch aholi soni bo'lsa
