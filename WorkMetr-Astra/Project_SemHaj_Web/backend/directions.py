"""Поисковые направления на основе снимка /professional_roles и /industries hh.ru."""
import json
from .preferences import Preferences
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def directory(name):
    return json.loads(Path(__file__).with_name(name + ".json").read_text(encoding="utf-8-sig"))


ROLES = directory("professional_roles")
INDUSTRIES = directory("industries")
MAX_DIRECTION_LENGTH = 320


def job_text_value(text: str) -> str:
    value = " ".join(text.split())
    if (len(value) > MAX_DIRECTION_LENGTH or not any(char.isalpha() for char in value)
            or not value.isprintable()):
        raise ValueError("Введите название профессии")
    return value


@dataclass(frozen=True)
class Direction:
    label: str
    ids: tuple[str, ...]
    # Уточнение в названии вакансии, если роль hh.ru шире запроса.
    title: str = ""


jobs = {key: Direction(name, (key,)) for key, name in ROLES.items() if key != "40"}
sectors = {key: Direction(name, (key,)) for key, name in INDUSTRIES.items() if key != "36.403"}
jobs.update({
    "146": Direction("Юрист", ("146", "145")),
    "builder": Direction("Строитель", ("175", "59", "100")),
    "backend": Direction("Backend-разработчик", ("96",), "backend OR бэкенд OR бекенд OR back-end"),
    "96": Direction("Программист", ("96",)),
    "21": Direction("Водитель", ("21",), "водитель"),
    "web": Direction("Веб-разработчик", ("96",), "веб OR web OR frontend OR фронтенд OR сайтов"),
    "engineer": Direction("Инженер", tuple(k for k, v in ROLES.items() if "инженер" in v.lower() and k != "80")),
    "swimming": Direction("Тренер по плаванию", ("138",), "плаванию"),
    "cashier": Direction("Кассир", ("51", "97"), "кассир"),
    "aircraft-designer": Direction("Авиаконструктор", ("48",),
                                   "авиаконструктор OR (конструктор AND (авиационный OR самолет OR вертолет OR летательный))"),
    "it-law": Direction("Юрист по информационному праву", ("146", "145"), "IT OR ИТ OR информационное"),
    "python": Direction("Python-разработчик", ("96",), "Python"),
    "java": Direction("Java-разработчик", ("96",), "Java"),
    "power-engineer": Direction("Энергетик", ("144",), "энергетик"),
    "crane": Direction("Машинист крана", ("63",), "крана OR крановщик"),
    "frontend": Direction("Frontend-разработчик", ("96",), "frontend OR фронтенд"),
    "corporate-law": Direction("Корпоративный юрист", ("146", "145"), "корпоративный"),
    "math": Direction("Учитель математики", ("132",), "математики"),
    "electrician": Direction("Электрик", ("143", "144"), "электрик"),
    "dentist": Direction("Стоматолог", ("24",), "стоматолог"),
    "surgeon": Direction("Хирург", ("24",), "хирург"),
    "accountant": Direction("Главный бухгалтер", ("18",), "главный бухгалтер"),
})
sectors.update({
    "43.647": Direction("Банковская деятельность", ("43.647",)),
    "11.459": Direction("Маркетинг и реклама", ("11.459",)),
    "construction": Direction("Строительство", tuple(k for k, v in INDUSTRIES.items()
                                                   if k.startswith("13.") and v.startswith("Строительство"))),
    "47": Direction("Нефтегазовая отрасль", ("47",)),
    "7": Direction("Информационные технологии", ("7",)),
    "medicine": Direction("Медицинская отрасль", ("48.679", "48.680", "48.681")),
})

# Уточняем отдельные должности, объединённые в одну роль в справочнике.
for role, titles in {
    "89": ["Официант", "Бармен", "Бариста"], "94": ["Повар", "Пекарь", "Кондитер"],
    "21": ["Экспедитор"], "58": ["Курьер", "Почтальон"], "34": ["Дизайнер", "Художник"],
    "23": ["Воспитатель", "Няня"], "132": ["Учитель", "Преподаватель", "Педагог"],
    "128": ["Токарь", "Фрезеровщик", "Шлифовщик"], "55": ["Редактор", "Копирайтер", "Корректор"],
    "115": ["Слесарь", "Сантехник"], "48": ["Инженер-конструктор", "Инженер-проектировщик"],
    "193": ["Столяр", "Плотник"], "5": ["Автослесарь", "Автомеханик"],
    "64": ["Медицинская сестра", "Медицинский брат"], "41": ["Журналист", "Корреспондент"],
}.items():
    for index, title in enumerate(titles):
        jobs[f"{role}-{index}"] = Direction(title, (role,), title.lower())

JOB_NAMES = {
    "backend": "бэкенд разработчик|бекенд разработчик|backend developer|бэкенд программист|backend",
    "96": "разработчик|software developer|software engineer|девелопер ПО|кодер|программер|программист разработчик",
    "web": "web разработчик|разработчик сайтов|разработчик веб сайтов|веб программист|web developer|веб разработчик",
    "python": "программист на python|python developer|разработчик python|программист на питоне|python программист",
    "frontend": "фронтенд разработчик|frontend developer|фронтендер", "crane": "крановщик",
    "java": "java developer|программист на java|программист java|разработчик java", "swimming": "инструктор по плаванию",
    "it-law": "юрист по ит праву|юрист по цифровому праву",
    "21": "шофер|водитель экспедитор", "68": "маркетолог|интернет маркетолог",
    "64-0": "медсестра", "64-1": "медбрат", "24": "доктор", "dentist": "врач стоматолог",
    "124": "QA|QA engineer|QA инженер|тестировщик ПО", "113": "сисадмин|системный админ",
    "118": "рекрутер|рекрутер по персоналу", "69": "HR|эйчар|HR менеджер",
    "156": "дата аналитик|аналитик данных|data analyst", "165": "data scientist|дата сайентист",
    "160": "devops|девопс", "116": "специалист по ИБ", "107": "проектный менеджер|project manager",
    "70": "специалист по продажам|менеджер по продажам|продажник|менеджер по работе с клиентами", "18": "бух",
    "accountant": "главбух|главного бухгалтера", "97": "продавец", "3": "smm|смм менеджер",
    "6": "риелтор|риэлтор", "52": "кладовщик", "19": "ветеринар",
    "aircraft-designer": "авиа конструктор|инженер конструктор авиационной техники|конструктор самолетов|конструктор летательных аппаратов",
    "67": "логист|менеджер по логистике", "47": "сметчик|инженер ПТО",
    "138": "фитнес тренер", "177": "инженер кип и а", "133": "фармацевт|провизор",
    "26": "CEO|гендиректор|генеральный директор", "135": "CFO", "125": "CTO",
    "2": "пиар менеджер", "36": "CIO", "37": "CMO", "110": "секретарь|помощник руководителя",
}

# Самостоятельные должности внутри составных ролей получают узкий поиск.
# Явные варианты и синонимы имеют приоритет над автоматическими.
_known = {entry.label.casefold() for entry in jobs.values()}
_known.update(alias.casefold() for names in JOB_NAMES.values() for alias in names.split("|"))
for role, name in ROLES.items():
    if role not in jobs or role == "162" or ", " not in name:
        continue
    for index, title in enumerate(name.split(", ")):
        if title.casefold().replace("-", " ") not in _known and title.casefold() not in _known:
            jobs[f"role-{role}-{index}"] = Direction(title[0].upper() + title[1:], (role,), title.lower())
            _known.add(title.casefold())


@lru_cache(maxsize=512)
def job_phrases(key):
    """Формы названия для поиска и проверки на площадках без кодов hh."""
    job = jobs[key]
    phrases = job.label.split(", ")
    if not job.title:
        for role in job.ids:
            if role != "162":
                phrases.extend(ROLES[role].split(", "))
            phrases.extend(JOB_NAMES.get(role, "").split("|"))
        # Дочерние специальности подходят для общего запроса, обратное неверно.
        for child, entry in jobs.items():
            if entry.title and len(entry.ids) == 1 and entry.ids[0] in job.ids:
                phrases.append(entry.label)
                phrases.extend(JOB_NAMES.get(child, "").split("|"))
    phrases.extend(JOB_NAMES.get(key, "").split("|"))
    return tuple(dict.fromkeys(p.casefold() for p in phrases if p))



SECTOR_NAMES = {
    "43.647": "банк|банковская сфера|банковский сектор|банковское дело|банковская отрасль",
    "11.459": "маркетинг|реклама|рекламное агентство|маркетинговое агентство|рекламная компания|маркетинговая компания",
    "construction": "стройка|строительная компания|строительная отрасль|строительная фирма|строительная сфера",
    "47": "нефтянка|нефть и газ|нефтегаз|нефтяная компания|нефтегазовая компания|нефтяная отрасль|газовая компания",
    "46": "энергетическая компания|энергетическая отрасль|энергетический сектор",
    "medicine": "медицина|медицинская сфера|медицинская компания|здравоохранение",
    "48.681": "больница|клиника|поликлиника|медицинский центр",
    "7": "IT|ИТ|айти|IT компания|ИТ компания|айти компания|айти сфера|IT сфера",
    "7.540": "разработка ПО", "5": "логистика|логистическая компания|транспорт|транспортная компания|перевозки",
    "39": "образование|образовательная сфера", "39.443": "школа|детский сад", "39.442": "вуз|университет",
    "41": "магазин|ритейл|розница|розничная сеть|ретейл", "43": "финансы|финансовая компания",
    "43.646": "страхование|страховая компания", "49.412": "туризм|турфирма",
    "50.528": "ресторан|общепит|кафе", "50.527": "отель", "44.398": "юридическая деятельность|юридическая компания|юридическая фирма",
    "9": "телеком|телекоммуникации",
    "29": "агросектор|агропром|сельхоз|сельхоз отрасль|агрокомпания|сельскохозяйственное предприятие",
    "24": "металлургия|металлургическое предприятие|металлургическая промышленность",
    "27": "пищевая промышленность|пищепром",
    "42.589": "производство косметики",
    "48": "фармацевтика",
    "33.428": "авиационная промышленность|авиастроение|самолетостроение",
    "45": "добыча сырья|горнодобывающая промышленность", "36": "госсектор", "49.410": "фитнес клуб",
}


@dataclass(frozen=True)
class Filters:
    job: str = ""
    sector: str = ""
    experience: str = ""
    job_text: str = ""
    preferences: Preferences = Preferences()

    def __post_init__(self):
        if self.job_text:
            object.__setattr__(self, "job_text", job_text_value(self.job_text))
        if (not (self.job or self.job_text or self.sector) or (self.job and self.job_text)
                or (self.job and self.job not in jobs) or (self.sector and self.sector not in sectors)):
            raise ValueError("Уточните профессию или отрасль")

    @property
    def label(self):
        job_label = jobs[self.job].label if self.job else self.job_text
        sector_label = sectors[self.sector].label if self.sector else ""
        return " · ".join(filter(None, (job_label, sector_label)))
