import os
import requests
import argparse
from PIL import Image
from io import BytesIO


# Функція для завантаження фотографій з API NASA
def download_photos(earth_date, camera, api_key):
    # Формуємо URL для запиту до API NASA
    url = f"https://api.nasa.gov/mars-photos/api/v1/rovers/curiosity/photos"

    # Параметри запиту
    params = {
        'earth_date': earth_date,  # Дата у форматі YYYY-MM-DD
        'camera': camera,  # Камера, з якої робили фото (FHAZ)
        'api_key': api_key  # Наш API ключ
    }

    # Виконуємо запит до API
    response = requests.get(url, params=params)

    # Логування відповіді API для діагностики
    print(f"Запит до API: {url}")
    print(f"Параметри: {params}")
    print(f"Статус код відповіді: {response.status_code}")

    # Якщо статус код не 200, вивести помилку та контент відповіді
    if response.status_code != 200:
        print(f"Помилка при отриманні даних: {response.status_code}")
        print("Тіло відповіді:")
        print(response.text)  # Вивести текст відповіді для діагностики
        return []

    # Отримуємо список фотографій
    photos = response.json().get('photos', [])

    # Якщо фото не знайдено
    if not photos:
        print(f"Не знайдено фотографій для дати {earth_date} та камери {camera}.")
        return []

    # Створюємо папку для збереження фото
    folder_name = f"{earth_date.replace('-', '')}_{camera}"  # Назва папки без тире в даті
    if not os.path.exists(folder_name):
        os.makedirs(folder_name)

    # Завантажуємо фото
    for i, photo in enumerate(photos):
        img_url = photo['img_src']
        img_response = requests.get(img_url)
        img = Image.open(BytesIO(img_response.content))

        # Формуємо ім'я файлу, використовуючи дату без тире
        img_name = f"{folder_name}/photo_{i + 1}_{earth_date.replace('-', '')}.jpg"

        # Зберігаємо фото
        img.save(img_name)
        print(f"Фото {i + 1} збережено: {img_name}")

    return photos


# Функція для перегляду фотографії
def show_photo(photo):
    img_url = photo['img_src']
    img_response = requests.get(img_url)
    img = Image.open(BytesIO(img_response.content))
    img.show()


def main():
    parser = argparse.ArgumentParser(description="Завантаження фото з Марсу за допомогою NASA API.")
    parser.add_argument('--earth-date', required=True, help="Дата на Землі у форматі YYYYMMDD.")
    parser.add_argument('--camera', required=True, help="Камера для знімків (наприклад, 'FHAZ').")
    parser.add_argument('--key', required=True, help="Ваш API ключ для доступу до NASA API.")
    args = parser.parse_args()

    # Перевірка формату дати і перетворення її в формат YYYY-MM-DD
    try:
        # Перевіряємо, чи дата у форматі YYYYMMDD
        if len(args.earth_date) != 8 or not args.earth_date.isdigit():
            raise ValueError("Дата повинна бути у форматі YYYYMMDD (наприклад, 20200603).")

        # Перетворення дати у формат YYYY-MM-DD
        year = args.earth_date[:4]
        month = args.earth_date[4:6]
        day = args.earth_date[6:]
        earth_date = f"{year}-{month}-{day}"

    except ValueError:
        print("Невірний формат дати. Використовуйте формат YYYYMMDD.")
        return

    # Завантажуємо фотографії за заданими параметрами
    photos = download_photos(earth_date, args.camera, args.key)

    # Якщо фото є, питаємо користувача, чи хоче він переглянути перше фото
    if photos:
        view_photo = input("Бажаєте переглянути перше фото? (y/n): ")
        if view_photo.lower() == 'y':
            show_photo(photos[0])


# Викликаємо головну функцію
if __name__ == "__main__":
    main()