"""Фильтры соискателя по справочникам поиска вакансий hh.ru."""
from dataclasses import dataclass
import re

FORMATS = {"ON_SITE": "На месте работодателя", "REMOTE": "Удалённо",
           "HYBRID": "Гибрид", "FIELD_WORK": "Разъездной"}
EMPLOYMENT = {"FULL": "Полная занятость", "PART": "Частичная занятость",
              "PROJECT": "Подработка", "FLY_IN_FLY_OUT": "Вахта", "internship": "Стажировка"}
HOURS = {"2–4 часа": (2, 3, 4), "5–7 часов": (5, 6, 7), "8 часов": (8,),
         "9–12 часов": (9, 10, 11, 12), "24 часа": (24,), "По договорённости": ()}
EDUCATION = {"secondary": "Среднее общее", "special_secondary": "Среднее профессиональное",
             "unfinished_higher": "Неоконченное высшее", "bachelor": "Высшее — бакалавриат",
             "master": "Высшее — магистратура", "higher": "Высшее — специалитет",
             "degree": "Учёная степень"}
ALIASES = {"питон": "python", "пайтон": "python", "ms excel": "excel", "microsoft excel": "excel",
           "эксель": "excel", "1с": "1c", "javascript": "js", "postgres": "postgresql",
           "ms word": "word", "microsoft word": "word", "power bi": "powerbi", "си шарп": "c#"}


def skill_key(text):
    text = " ".join(text.casefold().replace("ё", "е").split())
    return ALIASES.get(text, text)


@dataclass(frozen=True)
class Preferences:
    formats: tuple = ()
    employment: tuple = ()
    hours: tuple = ()
    education: str = ""
    skills: tuple = ()

    @classmethod
    def parse(cls, form):
        def choices(key, allowed):
            values = tuple(dict.fromkeys(form.getlist(key)))
            if not set(values) <= allowed.keys():
                raise ValueError(key)
            return values
        education = form.get("education", "")
        skills = tuple(dict.fromkeys(skill_key(x) for x in form.getlist("skill")))
        if (education and education not in EDUCATION or len(skills) > 15
                or any(not x or len(x) > 60 or not x.isprintable() for x in skills)):
            raise ValueError("preferences")
        return cls(choices("work_format", FORMATS), choices("employment_form", EMPLOYMENT),
                   choices("hours", HOURS), education, skills)

    def queries(self):
        params = {}
        if self.formats:
            params["work_format"] = self.formats
        if self.hours:
            params["working_hours"] = tuple(code for group in self.hours for code in
                                            ([f"HOURS_{h}" for h in HOURS[group]] or ["FLEXIBLE"]))
        if self.education:
            levels = ["not_required_or_not_specified"]
            if self.education not in ("secondary", "unfinished_higher"):
                levels.append("special_secondary")
            if self.education in ("bachelor", "master", "higher", "degree"):
                levels.append("higher")
            params["education"] = tuple(levels)
        forms = tuple(x for x in self.employment if x != "internship")
        if forms:
            yield dict(params, employment_form=forms)
        if "internship" in self.employment:
            yield dict(params, label="internship")
        elif not forms:
            yield params


def skill_match(item, skills):
    tags = {skill_key(x["name"]) for x in item.get("key_skills") or [] if x.get("name")}
    if not tags:
        return None
    return any(s == tag or (s in {"1c", "excel", "python"} and
               re.match(re.escape(s) + r"(?=[: .\-])", tag.replace("1с", "1c")))
               for s in skills for tag in tags)


def matches_conditions(item, conditions):
    """Перепроверяем явные признаки. При отсутствии поля остаётся фильтр API."""
    for name in ("work_format", "working_hours", "employment_form", "education"):
        if name not in conditions:
            continue
        raw = item.get(name)
        values = raw if isinstance(raw, list) else [raw]
        ids = {x.get("id") if isinstance(x, dict) else x for x in values if x}
        ids.discard(None)
        if name == "employment_form" and "SIDE_JOB" in ids:
            ids.add("PROJECT")
        if name == "education":
            ids &= {"higher", "special_secondary", "not_required_or_not_specified"}
        if ids and ids.isdisjoint(conditions[name]):
            return False
    return conditions.get("label") != "internship" or item.get("internship") is not False


def condition_text(item):
    labels = []
    for key in ("work_format", "employment_form", "working_hours"):
        raw = item.get(key)
        for value in raw if isinstance(raw, list) else [raw]:
            if isinstance(value, dict) and value.get("name"):
                labels.append(value["name"])
    if item.get("internship"):
        labels.append("Стажировка")
    return " · ".join(labels)
