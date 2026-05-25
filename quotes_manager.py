import json
import logging
import os  #это для упаковки в экзешник
import sys #и это тоже
import sqlite3
import csv
import time
import shutil
from deep_translator import GoogleTranslator

# 1. загрузка настроек

def load_config():
    """Загружает конфиг с приоритетом: config.json → config.example.json"""
    import os
    import shutil
    
    if os.path.exists("config.json"):
        with open("config.json", "r", encoding="utf-8") as f:
            return json.load(f)
    elif os.path.exists("config.example.json"):
        print("⚠️  config.json не найден. Создаю из config.example.json...")
        shutil.copy("config.example.json", "config.json")
        with open("config.json", "r", encoding="utf-8") as f:
            return json.load(f)
    else:
        raise FileNotFoundError(
            "❌ Не найден config.json или config.example.json!\n"
            "Создайте config.json с настройками."
        )
    
CONFIG = load_config()

# 2. настройка логгера (файл +консоль)
logging.basicConfig(
    level=getattr(logging, CONFIG.get("log_level", "INFO")),
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("quotes_app.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# 3. Умный путь к базе
def get_base_path():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

DB_FILE = os.path.join(get_base_path(), CONFIG["db_file"])
TRANSLATOR = GoogleTranslator(source='en', target='ru')

def ensure_db_schema():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    try:
        # Пытаемся добавить колонку
        cursor.execute("ALTER TABLE quotes ADD COLUMN translation TEXT")
        conn.commit()
        logger.info("🔧 База обновлена: добавлена колонка 'translation'")
    except sqlite3.OperationalError:
        logger.debug("Колонка 'translation' уже существует")
    conn.close()

# Запускаем проверку сразу при старте
ensure_db_schema()

def show_menu():
    print("\n" + "="*40)
    print("📚 МЕНЕДЖЕР ЦИТАТ")
    print("="*40)
    print("1. 🎲 Случайная цитата")
    print("2. 🔍 Найти цитаты по автору")
    print("3. 📊 Экспорт всех цитат в CSV")
    print("4. 🌍 Перевести случайную цитату")
    print("5. 📜 Список авторов (А-Я)") 
    print("0. 🚪 Выход")
    print("="*40)

def get_random_quote():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM quotes ORDER BY RANDOM() LIMIT 1")
    row = cursor.fetchone()
    conn.close()

    if row:
        print(f"\n🎲 Случайная цитата:\n«{row[1]}»\n— {row[2]}\n")
    else:
        print("\n❌ База пуста!\n")

def search_by_author():
    author = input("🔍 Введи имя автора: ").strip()
    if not author:
        print("❌ Имя не введено.\n")
        return
    
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    # LIKE %...% ищет частичное совпадение (регистр не важен)
    cursor.execute("SELECT * FROM quotes WHERE author LIKE ?", (f"%{author}%",))
    rows = cursor.fetchall()
    conn.close()
    
    if rows:
        print(f"\n📖 Найдено {len(rows)} цитат по запросу «{author}»:\n")
        for row in rows:
            print(f"• «{row[1]}»\n  — {row[2]}\n")
    else:
        print(f"\n❌ Цитаты не найдены.\n")

def export_to_csv():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("SELECT id, author, text FROM quotes")
    rows = cursor.fetchall()
    conn.close()

    filename = CONFIG["export_filename"]
    with open(filename, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["ID", "Автор", "Текст цитаты"])
        writer.writerows(rows)
    
    logger.info("Экспортировано %d строк в %s", len(rows), filename)
    print(f"\n✅ Экспортировано {len(rows)} строк в {filename}\n")
    
def translate_random_quote():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    # 1. Берем случайную цитату (id, текст, перевод)
    cursor.execute("SELECT id, text, translation FROM quotes ORDER BY RANDOM() LIMIT 1")
    row = cursor.fetchone()
    
    if not row:
        print("❌ База пуста!")
        conn.close()
        return

    db_id, text, saved_translation = row
    
    print(f"\n🇬🇧 Оригинал: «{text}»")

    # 2. Проверяем, есть ли уже перевод в базе
    if saved_translation:
        print(f"📖 Из базы: «{saved_translation}»")
    else:
        # 3. Если нет — переводим
        logger.info("Начинаю перевод цитаты ID: %s", db_id)
        print("⏳ Перевожу... (запрос к Google)")
        
        try:
            # 2. Берем задержку из конфига, а не жестко "1"
            time.sleep(CONFIG["translation_delay"]) 
            
            new_translation = TRANSLATOR.translate(text)
            
            # 3. Показываем юзеру + пишем в лог
            print(f"🇺 Перевод: «{new_translation}»")
            logger.info("Перевод получен успешно")
            
            # 4. Сохраняем в базу
            cursor.execute("UPDATE quotes SET translation = ? WHERE id = ?", (new_translation, db_id))
            conn.commit()
            
            # 5. Логируем сохранение
            logger.info("Результат сохранен в базу")
            print("💾 Сохранено.")
            
        except Exception as e:
            print(f"❌ Ошибка перевода (проверь интернет): {e}")
            logger.error("Ошибка перевода ID %s: %s", db_id, e) # <-- Важно для дебага!
    
    conn.close()

def list_authors():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    # DISTINCT убирает дубликаты, ORDER BY ASC сортирует от А до Я
    cursor.execute("SELECT DISTINCT author FROM quotes ORDER BY author ASC")
    authors = cursor.fetchall()
    conn.close()
    
    if authors:
        print(f"\n📜 Авторы по алфавиту ({len(authors)} всего):")
        for i, row in enumerate(authors, 1):
            print(f"{i}. {row[0]}")
    else:
        print("\n❌ База пуста!")

def main():
    while True:
        show_menu()
        choice = input ("Выбери действие (0-5): ").strip()

        if choice == "1":
            print("\n🎲 Загружаю случайную цитату...")
            get_random_quote()
            input("\nНажми Enter, чтобы вернуться в меню...")

        elif choice == "2":
            search_by_author()
            input("\nНажми Enter, чтобы вернуться в меню...")
            
        elif choice == "3":
            print("\n📊 Экспортирую данные в CSV...")
            export_to_csv()
            print("✅ Готово!")
            input("\nНажми Enter, чтобы вернуться в меню...")

        elif choice == "4":
            translate_random_quote()
            input("\nНажми Enter, чтобы вернуться в меню...")    
            
        elif choice == "5":
            list_authors()
            input("\nНажми Enter, чтобы вернуться в меню...")
        
        elif choice == "0":
            print("\n👋 Сохраняю курс. До связи!")
            sys.exit(0)
            
        else:
            print("⚠️ Неверный ввод. Выбери 0, 1, 2, 3, 4 или 5.")

if __name__ == "__main__":
    main()
