from io import BytesIO

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw

from booking.models import Table, Zone
from core.models import GalleryImage, Service, SiteSettings, TeamMember

SERVICES = [
    {
        "title": "Бронирование столиков",
        "description": (
            "Выберите удобную дату, время и зал — свободные столики "
            "показываются сразу после выбора параметров."
        ),
        "icon": "🍽",
        "sort_order": 1,
    },
    {
        "title": "Банкеты и праздники",
        "description": (
            "Дни рождения, юбилеи и корпоративные вечера: подберём зал, "
            "составим меню и украсим пространство."
        ),
        "icon": "🎉",
        "sort_order": 2,
    },
    {
        "title": "Авторская кухня",
        "description": (
            "Сезонные блюда из локальных продуктов, классические рецепты "
            "и собственные гастрономические находки шефа."
        ),
        "icon": "👨‍🍳",
        "sort_order": 3,
    },
    {
        "title": "Винная карта",
        "description": (
            "Более сотни позиций вина, авторские коктейли и безалкогольные "
            "композиции для любого повода."
        ),
        "icon": "🍷",
        "sort_order": 4,
    },
    {
        "title": "Уютные залы и веранда",
        "description": (
            "Основной зал, столы у панорамных окон, отдельный банкетный зал и летняя веранда."
        ),
        "icon": "🌿",
        "sort_order": 5,
    },
]

TEAM = [
    {
        "name": "Алексей Смирнов",
        "position": "Шеф-повар",
        "bio": (
            "Более 15 лет в ресторанной кухне. Сочетает классические французские "
            "техники с любовью к русским сезонным продуктам."
        ),
        "sort_order": 1,
    },
    {
        "name": "Мария Ковалёва",
        "position": "Управляющая рестораном",
        "bio": (
            "Отвечает за атмосферу и сервис. Верит, что идеальный вечер "
            "складывается из внимания к деталям."
        ),
        "sort_order": 2,
    },
    {
        "name": "Дмитрий Орлов",
        "position": "Сомелье",
        "bio": (
            "Поможет выбрать вино к ужину или дегустационному сету, подберёт пару к каждому блюду."
        ),
        "sort_order": 3,
    },
]

ZONES = [
    {
        "name": "Основной зал",
        "description": "Просторный зал с камином и мягким светом.",
        "sort_order": 1,
        "tables": [
            (1, 2, "Уютный столик для пары"),
            (2, 2, "Рядом с камином"),
            (3, 4, "В центре зала"),
            (4, 4, "У стены"),
            (5, 6, "Большой стол для компании"),
            (6, 8, "Стол для семейного ужина"),
        ],
    },
    {
        "name": "У окна",
        "description": "Столики у панорамных окон с видом на город.",
        "sort_order": 2,
        "tables": [
            (7, 2, "Вид на улицу"),
            (8, 2, "Угловой столик"),
            (9, 4, "Просторный стол у окна"),
            (10, 4, "С видом на вечерний город"),
        ],
    },
    {
        "name": "Летняя веранда",
        "description": "Открытая площадка с зеленью и собственным баром.",
        "sort_order": 3,
        "tables": [
            (11, 2, "В тени деревьев"),
            (12, 4, "Столик у фонтана"),
            (13, 4, "У входа на веранду"),
            (14, 6, "Большой стол для компании"),
        ],
    },
    {
        "name": "Банкетный зал",
        "description": "Отдельный зал для праздников, банкетов и деловых встреч.",
        "sort_order": 4,
        "tables": [
            (15, 8, "Банкетный стол"),
            (16, 12, "Большой банкетный стол"),
        ],
    },
]

GALLERY = [
    ("Главный зал", "hall.png", ((43, 29, 20), (184, 115, 51)), (217, 119, 6)),
    ("Столики у окна", "window.png", ((28, 36, 52), (88, 116, 145)), (240, 196, 120)),
    ("Летняя веранда", "veranda.png", ((24, 48, 30), (88, 140, 90)), (236, 190, 116)),
    ("Авторская кухня", "kitchen.png", ((60, 24, 28), (150, 75, 70)), (245, 214, 160)),
]


def _make_placeholder_image(colors: tuple[tuple[int, int, int], tuple[int, int, int]], accent):
    """Draw a simple abstract image so demo gallery has real files."""
    width, height = 800, 600
    start, end = colors
    image = Image.new("RGB", (width, height), start)
    draw = ImageDraw.Draw(image)

    for y in range(height):
        ratio = y / (height - 1)
        red = round(start[0] + (end[0] - start[0]) * ratio)
        green = round(start[1] + (end[1] - start[1]) * ratio)
        blue = round(start[2] + (end[2] - start[2]) * ratio)
        draw.line([(0, y), (width, y)], fill=(red, green, blue))

    draw.ellipse((430, 120, 760, 450), fill=accent)
    draw.ellipse((500, 190, 690, 380), fill=(*end,))
    draw.ellipse((90, 380, 330, 620), fill=(*start,))
    draw.rectangle((0, 470, width, height), fill=(18, 14, 12))

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class Command(BaseCommand):
    help = "Заполнить базу демонстрационными данными ресторана."

    def handle(self, *args, **options):
        self._seed_settings()
        self._seed_services()
        self._seed_team()
        self._seed_zones_and_tables()
        self._seed_gallery()

        self.stdout.write(
            self.style.SUCCESS(
                "Демо-данные готовы: настройки, услуги, команда, зоны, столики и галерея."
            )
        )

    def _seed_settings(self):
        settings = SiteSettings.load()
        settings.restaurant_name = "Тёплый вечер"
        settings.phone = "+7 (495) 123-45-67"
        settings.email = "info@teplyy-vecher.ru"
        settings.address = "г. Москва, ул. Примерная, д. 1"
        settings.map_url = "https://yandex.ru/maps/"
        settings.working_hours_start = settings.working_hours_start.replace(hour=10, minute=0)
        settings.working_hours_end = settings.working_hours_end.replace(hour=23, minute=0)
        settings.slot_step_minutes = 30
        settings.booking_duration_minutes = 120
        settings.cancellation_deadline_hours = 2
        settings.max_booking_days = 30
        settings.max_active_reservations = 3
        settings.hero_title = "Столик для особенного вечера"
        settings.hero_text = (
            "Уютная атмосфера, авторская кухня и внимание к каждой детали. "
            "Забронируйте столик онлайн и приходите в гости."
        )
        settings.about_history = (
            "«Тёплый вечер» открыл двери в 2014 году как небольшое семейное "
            "бистро на 20 мест. Со временем у нас появились основной зал с "
            "камином, столики у панорамных окон, летняя веранда и отдельный "
            "банкетный зал.\n\n"
            "Сегодня «Тёплый вечер» — место, где классические рецепты "
            "встречаются с сезонными продуктами и современными техниками. "
            "Мы сами печём хлеб, готовим соусы и десерты, а винная карта "
            "обновляется каждый сезон."
        )
        settings.mission = (
            "Создавать вечера, за которыми хочется возвращаться: вкусная еда, "
            "честный сервис и атмосфера домашнего тепла в центре города."
        )
        settings.values = (
            "Сезонные локальные продукты • Уважение к гостю • Команда, "
            "которая любит своё дело • Честные цены и открытая кухня"
        )
        settings.save()

    def _seed_services(self):
        for item in SERVICES:
            Service.objects.update_or_create(
                title=item["title"],
                defaults={
                    "description": item["description"],
                    "icon": item["icon"],
                    "sort_order": item["sort_order"],
                    "is_active": True,
                },
            )

    def _seed_team(self):
        for item in TEAM:
            TeamMember.objects.update_or_create(
                name=item["name"],
                defaults={
                    "position": item["position"],
                    "bio": item["bio"],
                    "sort_order": item["sort_order"],
                    "is_active": True,
                },
            )

    def _seed_zones_and_tables(self):
        for zone_data in ZONES:
            zone, _created = Zone.objects.update_or_create(
                name=zone_data["name"],
                defaults={
                    "description": zone_data["description"],
                    "sort_order": zone_data["sort_order"],
                    "is_active": True,
                },
            )
            for number, capacity, description in zone_data["tables"]:
                Table.objects.update_or_create(
                    zone=zone,
                    number=number,
                    defaults={
                        "capacity": capacity,
                        "description": description,
                        "is_active": True,
                    },
                )

    def _seed_gallery(self):
        for sort_order, (caption, filename, colors, accent) in enumerate(GALLERY, start=1):
            gallery_item, _created = GalleryImage.objects.get_or_create(
                caption=caption,
                defaults={"sort_order": sort_order, "is_active": True},
            )
            if not gallery_item.image:
                content = _make_placeholder_image(colors, accent)
                gallery_item.image.save(filename, ContentFile(content), save=True)
            elif gallery_item.sort_order != sort_order or not gallery_item.is_active:
                gallery_item.sort_order = sort_order
                gallery_item.is_active = True
                gallery_item.save(update_fields=["sort_order", "is_active"])
