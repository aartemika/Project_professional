"""Локальная классификация фрагментов запроса, без вызова API вакансий."""
import re
from functools import lru_cache
from threading import Lock

from .directions import INDUSTRIES, JOB_NAMES, ROLES, SECTOR_NAMES, jobs, sectors

EMPTY = "Укажите профессию, отрасль деятельности или оба параметра"
UNCLEAR = "Уточните запрос или выберите профессию и отрасль вручную."
PREFIX = re.compile(
    r"^(?:(?:я|мечтаю|планирую|желаю|очень|бы|мне|нужна|нужен|хотел[аи]?|хочу|ищу|"
    r"интересует|интересн[аоы]|рассматриваю|подыскиваю|подберите|покажите|требуется|меня|найти|устроиться|"
    r"работу|работа|работать|трудиться|стать|быть|вакансии|вакансию|должность|на должность|"
    r"по профессии|в качестве|по специальности|поиск работы|поиск|кем|где|можно|на позиции|как)\s+)+"
)
SEPARATOR = re.compile(r"(?:^| )(?:в|во|для|на|из|отрасль|сфера|сектор) (?:сфере |отрасли |секторе |области )?")
MODEL_LOCK = Lock()


def clean(text):
    return " ".join(re.findall(r"[а-яa-z0-9]+", text.casefold().replace("ё", "е")))


class Classifier:
    def __init__(self):
        import pymorphy3
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.neighbors import NearestNeighbors

        self.morph = pymorphy3.MorphAnalyzer()
        samples = {}
        for kind, choices, aliases, official in (
            ("job", jobs, JOB_NAMES, ROLES), ("sector", sectors, SECTOR_NAMES, INDUSTRIES)
        ):
            for key, direction in choices.items():
                examples = [direction.label, *aliases.get(key, "").split("|")]
                if key in official:
                    examples.append(official[key])
                for phrase in examples:
                    if phrase:
                        samples.setdefault(self.normalize(clean(phrase)), f"{kind}:{key}")
        self.phrases = list(samples)
        self.vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)
        matrix = self.vectorizer.fit_transform(self.phrases)
        self.model = NearestNeighbors(n_neighbors=6, algorithm="brute", metric="cosine")
        self.model.fit(matrix)
        self.labels = list(samples.values())

    @lru_cache(maxsize=4096)
    def lemma(self, word):
        variants = self.morph.parse(word)
        # В названиях должностей «системного», «главного» чаще прилагательные.
        if word.endswith(("ого", "его")):
            for parse in variants:
                if parse.tag.POS == "ADJF":
                    return parse.normal_form.replace("ё", "е")
        return variants[0].normal_form.replace("ё", "е")

    def normalize(self, phrase):
        tokens = phrase.split()
        lemmas = [self.lemma(word) for word in tokens]
        for index in range(1, len(tokens)):
            if tokens[index - 1].endswith(("ого", "его")):
                for parse in self.morph.parse(tokens[index]):
                    if parse.tag.animacy == "anim" and parse.tag.case in {"gent", "accs"}:
                        lemmas[index] = parse.normal_form.replace("ё", "е")
                        break
        return " ".join(lemmas)

    @lru_cache(maxsize=1024)
    def identify(self, phrase):
        """Метрика близости не является вероятностью. Не теряем неизвестные слова."""
        from difflib import SequenceMatcher
        normalized = self.normalize(phrase)
        vector = self.vectorizer.transform([normalized])
        distances, indices = self.model.kneighbors(vector, n_neighbors=6)
        # char_wb не различает перестановку слов. При равной близости выбираем точное совпадение.
        best = next((i for i in indices[0] if self.phrases[i] == normalized), indices[0][0])
        label = self.labels[best]
        if normalized != self.phrases[best]:
            if len(normalized) < 5 or distances[0][0] > .55:
                return None
            if any(self.labels[i] != label and d - distances[0][0] < .09
                   for d, i in zip(distances[0], indices[0])):
                return None
            source, target = normalized.split(), self.phrases[best].split()
            # «Строитель» и «строительство» близки по буквам, но оба слова существуют.
            # Исправляем только незнакомые словарю формы, а не разные понятия.
            if len(source) != len(target) or any(
                a != b and (self.morph.word_is_known(a) or min(len(a), len(b)) < 4
                            or SequenceMatcher(None, a, b).ratio() < .80)
                for a, b in zip(source, target)
            ):
                return None
        return tuple(label.split(":"))

    def parse(self, text):
        phrase = PREFIX.sub("", clean(text) + " ").strip()
        if not phrase:
            return {"message": EMPTY}
        if re.fullmatch(r"(?:it|ит|айти) юрист(?:ом|а)?", phrase):
            return {"message": "Юрист в IT-компании или специалист по информационному праву?",
                    "choices": [{"job": "146", "sector": "7"}, {"job": "it-law", "sector": ""}]}
        if len(phrase.split()) > 40 or re.search(r"\b(?:не|кроме|либо|или|без)\b", phrase):
            return {"message": UNCLEAR}
        phrase = re.sub(r"\bкомпани(?:и|ю) по (?=добыче|разработке|производству)", "", phrase)
        single = self.identify(phrase)
        if single:
            return {"job": "", "sector": "", single[0]: single[1]}
        reversed_order = re.fullmatch(r"в(?:о)? (.+?) (?:нужен|нужна|требуется|ищут) (.+)", phrase)
        if reversed_order:
            industry, role = reversed_order.groups()
            phrase = f"{role} в {industry}"
        for split in SEPARATOR.finditer(phrase):
            left, right = phrase[:split.start()], phrase[split.end():]
            sector = self.identify(right)
            if not sector or sector[0] != "sector":
                continue
            if not left:
                return {"job": "", "sector": sector[1]}
            job = self.identify(left)
            if job and job[0] == "job":
                return {"job": job[1], "sector": sector[1]}
        # Короткие сочетания без предлога, в том числе «банк, юрист».
        tokens = phrase.split()
        if len(tokens) <= 7:
            for index in range(1, len(tokens)):
                a = self.identify(" ".join(tokens[:index]))
                b = self.identify(" ".join(tokens[index:]))
                if a and b and a[0] != b[0]:
                    return dict([a, b])
        return {"message": UNCLEAR}


@lru_cache(maxsize=1)
def model():
    return Classifier()


def recognize(text):
    if not text.strip():
        return {"message": EMPTY}
    if len(text) > 320:
        return {"message": UNCLEAR}
    with MODEL_LOCK:
        classifier = model()
    return classifier.parse(text)
