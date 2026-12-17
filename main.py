from datetime import datetime
import os
import pandas as pd
import requests
import yfinance as yf


def calculate_atr(df: pd.DataFrame, period: int = 12) -> pd.Series:
  """Berechnet die Average True Range (ATR)."""
  high_low = df["High"] - df["Low"]
  high_close = (df["High"] - df["Close"].shift()).abs()
  low_close = (df["Low"] - df["Close"].shift()).abs()
  ranges = pd.concat([high_low, high_close, low_close], axis=1)
  true_range = ranges.max(axis=1)
  return true_range.rolling(period).mean()


def fetch_twelvedata_spot(
    symbol: str = "XAU/USD", interval: str = "1h", outputsize: int = 120
):
  """Lädt Spot-Gold (XAU/USD) über Twelve Data, falls TWELVEDATA_API_KEY gesetzt ist."""
  api_key = os.getenv("TWELVEDATA_API_KEY")
  if not api_key:
    return None, None

  url = "https://api.twelvedata.com/time_series"
  params = {
      "symbol": symbol,
      "interval": interval,
      "outputsize": outputsize,
      "apikey": api_key,
  }
  try:
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    payload = resp.json()

    if payload.get("status") == "error":
      print(f"Twelve Data API-Fehler: {payload.get('message')}")
      return None, None

    values = payload.get("values")
    if not values or len(values) < 50:
      print("Twelve Data lieferte zu wenig Kerzen.")
      return None, None

    df = pd.DataFrame(values)
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.sort_values("datetime").set_index("datetime")
    for col in ["open", "high", "low", "close"]:
      df[col.capitalize()] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["High", "Low", "Close"])
    if len(df) < 50:
      return None, None
    return df, "Gold Spot (XAU/USD - TwelveData)"
  except Exception as e:
    print(f"Fehler bei Twelve Data: {e}")
    return None, None


def get_gold_data(interval: str = "1h", period: str = "1mo"):
  """Versucht zuerst Twelve Data (XAU/USD), dann Yahoo XAUUSD=X und als Fallback GC=F."""
  td_df, td_label = fetch_twelvedata_spot(symbol="XAU/USD", interval=interval)
  if td_df is not None:
    return td_df, td_label

  candidates = [
      ("XAUUSD=X", "Gold Spot (XAUUSD=X)"),
      ("GC=F", "Gold Futures Fallback (GC=F)"),
  ]

  session = requests.Session()
  session.headers.update({
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
          " (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
      )
  })

  for symbol, label in candidates:
    print(f"Lade Marktdaten fuer {label} ({interval}, {period})...")
    try:
      ticker = yf.Ticker(symbol, session=session)
      df = ticker.history(period=period, interval=interval)

      if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

      if not df.empty and len(df) >= 50:
        return df, label

      print(f"Zu wenig Daten fuer {symbol} (Zeilen: {len(df)}).")
    except Exception as e:
      print(f"Fehler bei {symbol}: {e}")

  return None, None


def check_gold_setup() -> dict | None:
  """Analysiert Gold auf 1H und berechnet Trend, Buy/Sell-Einstieg sowie SL/TP."""
  df, source_label = get_gold_data(interval="1h", period="1mo")
  if df is None:
    return None

  df = df.copy()
  df["EMA_20"] = df["Close"].ewm(span=20, adjust=False).mean()
  df["EMA_50"] = df["Close"].ewm(span=50, adjust=False).mean()
  df["ATR"] = calculate_atr(df, period=12)

  current_price = float(df["Close"].iloc[-1])
  prev_close = float(df["Close"].iloc[-2])
  prev_high = float(df["High"].iloc[-2])
  prev_low = float(df["Low"].iloc[-2])
  prev_ema_20 = float(df["EMA_20"].iloc[-2])
  ema_20 = float(df["EMA_20"].iloc[-1])
  ema_50 = float(df["EMA_50"].iloc[-1])
  atr = float(df["ATR"].iloc[-1])

  if any(
      pd.isna(x)
      for x in [
          current_price,
          prev_close,
          prev_high,
          prev_low,
          prev_ema_20,
          ema_20,
          ema_50,
          atr,
      ]
  ):
    print("Indikatoren enthalten NaN-Werte.")
    return None

  buffer = 0.1 * atr

  # Trigger-Preise für Buy & Sell (inkl. fallendem Kurs / Short)
  buy_entry = max(current_price, prev_high) + buffer
  sell_entry = min(current_price, prev_low) - buffer

  # SL & TP für beide Richtungen vorab berechnen (1.5 ATR SL / 3.0 ATR TP)
  buy_sl = buy_entry - (1.5 * atr)
  buy_tp = buy_entry + (3.0 * atr)
  sell_sl = sell_entry + (1.5 * atr)
  sell_tp = sell_entry - (3.0 * atr)

  strong_bullish = current_price > ema_20 and ema_20 > ema_50
  strong_bearish = current_price < ema_20 and ema_20 < ema_50

  early_bullish_break = (
      current_price > ema_20 and prev_close <= prev_ema_20
  ) or (current_price > ema_50 and current_price > ema_20)
  early_bearish_break = (
      current_price < ema_20 and prev_close >= prev_ema_20
  ) or (current_price < ema_50 and current_price < ema_20)

  if strong_bullish:
    entry_price = buy_entry
    trend = "BULLISH 🟢"
    signal = "BUY (LONG) 🟢"
    trade_advice = f"JA (Long ab ${round(entry_price, 2)}) 🟢"
    stop_loss = buy_sl
    take_profit = buy_tp
  elif early_bullish_break:
    entry_price = max(buy_entry, ema_20 + buffer)
    trend = "BULLISH / AUSBRUCH 🟢"
    signal = "BUY (EARLY LONG) 🟢"
    trade_advice = f"FRÜHES LONG-SIGNAL (ab ${round(entry_price, 2)}) 🟢"
    stop_loss = entry_price - (1.5 * atr)
    take_profit = entry_price + (3.0 * atr)
  elif strong_bearish:
    entry_price = sell_entry
    trend = "BEARISH 🔴"
    signal = "SELL (SHORT) 🔴"
    trade_advice = f"JA (Short ab ${round(entry_price, 2)}) 🔴"
    stop_loss = sell_sl
    take_profit = sell_tp
  elif early_bearish_break:
    entry_price = min(sell_entry, ema_20 - buffer)
    trend = "BEARISH / RÜCKSETZER 🔴"
    signal = "SELL (EARLY SHORT) 🔴"
    trade_advice = f"FRÜHES SHORT-SIGNAL (ab ${round(entry_price, 2)}) 🔴"
    stop_loss = entry_price + (1.5 * atr)
    take_profit = entry_price - (3.0 * atr)
  else:
    entry_price = current_price
    trend = "NEUTRAL / KORREKTUR 🟡"
    signal = "KEIN KLARES SIGNAL (NEUTRAL) 🟡"
    trade_advice = (
        f"NEUTRAL (Buy ab ${round(buy_entry, 2)} | Sell ab"
        f" ${round(sell_entry, 2)}) 🟡"
    )
    stop_loss = 0.0
    take_profit = 0.0

  return {
      "symbol": source_label,
      "timeframe": "1H",
      "trend": trend,
      "signal": signal,
      "trade_advice": trade_advice,
      "price": round(current_price, 2),
      "buy_entry": round(buy_entry, 2),
      "sell_entry": round(sell_entry, 2),
      "entry": round(entry_price, 2),
      "sl": round(stop_loss, 2),
      "tp": round(take_profit, 2),
      "buy_sl": round(buy_sl, 2),
      "buy_tp": round(buy_tp, 2),
      "sell_sl": round(sell_sl, 2),
      "sell_tp": round(sell_tp, 2),
      "ema_20": round(ema_20, 2),
      "ema_50": round(ema_50, 2),
  }


def send_telegram_message(message_text: str) -> None:
  """Sendet die Nachricht an Telegram ueber Umgebungsvariablen (Secrets)."""
  token = os.getenv("TELEGRAM_TOKEN")
  chat_id = os.getenv("TELEGRAM_CHAT_ID")

  if not token or not chat_id:
    print(
        "Keine Telegram-Secrets gesetzt (TELEGRAM_TOKEN / TELEGRAM_CHAT_ID) -"
        " Ausgabe nur in der Konsole."
    )
    return

  url = f"https://api.telegram.org/bot{token}/sendMessage"
  payload = {
      "chat_id": chat_id,
      "text": message_text,
  }
  try:
    response = requests.post(url, json=payload, timeout=10)
    if not response.ok:
      print(f"Telegram API-Fehler ({response.status_code}): {response.text}")
      return
    print("Telegram-Nachricht erfolgreich gesendet.")
  except Exception as e:
    print(f"Telegram-Fehler: {e}")


def format_report(data: dict, current_time: str) -> str:
  """Formatiert den Analysebericht mit Aktuell, Buy-Einstieg, Sell-Einstieg und SL/TP."""
  lines = [
      "",
      "📊 1H UPDATE: GOLD STATUS 📊",
      "-----------------------------------",
      f"• Asset: {data['symbol']} ({data['timeframe']})",
      f"• Signal / Status: {data['signal']}",
      f"• Trend: {data['trend']}",
      f"• Empfehlung: {data['trade_advice']}",
      "",
      f"1️⃣ Aktuell: ${data['price']}",
      f"2️⃣ Buy-Einstieg: ${data['buy_entry']}",
      f"3️⃣ Sell-Einstieg: ${data['sell_entry']}",
  ]

  if data["sl"] > 0:
    lines.append(
        f"4️⃣ SL / TP (Aktiv): SL ${data['sl']} | TP ${data['tp']}"
    )
  else:
    lines.append("4️⃣ SL / TP (Neutral): Noch kein aktiver Trade")

  lines.extend([
      f"   • Buy-Plan: SL ${data['buy_sl']} | TP ${data['buy_tp']}",
      f"   • Sell-Plan: SL ${data['sell_sl']} | TP ${data['sell_tp']}",
      "",
      f"• EMA 20: ${data['ema_20']} | EMA 50: ${data['ema_50']}",
      f"🕒 Zeit: {current_time}",
  ])
  return "\n".join(lines)


def run_once() -> None:
  current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
  print(f"\n[{current_time}] Starte 1H Gold-Analyse...")

  data = check_gold_setup()

  if data:
    report = format_report(data, current_time)
    print(report)
    send_telegram_message(report)
  else:
    print("Konnte keine Daten abrufen.")
    send_telegram_message(
        "⚠️ 1H Gold-Bot: Warnung - Konnte keine Marktdaten abrufen."
    )


def main() -> None:
  run_once()


if __name__ == "__main__":
  main()
