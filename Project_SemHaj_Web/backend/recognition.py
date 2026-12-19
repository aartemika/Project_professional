"""Локальная классификация фрагментов запроса, без вызова API вакансий."""
import re
from difflib import SequenceMatcher
from functools import lru_cache
from threading import Lock

from .directions import (
    INDUSTRIES, JOB_NAMES, MAX_DIRECTION_LENGTH, ROLES, SECTOR_NAMES, job_text_value, jobs, sectors,
)

EMPTY = "Укажите профессию, отрасль деятельности или оба параметра"
UNCLEAR = "Уточните запрос или выберите профессию и отрасль вручную."
PREFIX = re.compile(
    r"^(?:(?:я|мечтаю|планирую|желаю|очень|бы|мне|нужна|нужен|хотел[аи]?|хочу|ищу|"
    r"интересует|интересн[аоы]|рассматриваю|подыскиваю|подберите|покажите|требуется|меня|найти|устроиться|"
    r"работу|работа|работать|трудиться|стать|быть|вакансии|вакансию|место|в должности|"
    r"должность|на должность|"
    r"по профессии|в качестве|по специальности|поиск работы|поиск|кем|где|можно|на позиции|как)\s+)+",
    re.IGNORECASE,
)
SEPARATOR = re.compile(
    r"(?:^| )(?:в|во|для|на|из) "
    r"(?:(?P<industry_marker>(?:компании из )?(?:сфере|сферы|отрасли|секторе|области)) )?",
    re.IGNORECASE,
)
INDUSTRY_LABEL = re.compile(r"^(?:отрасль|сфера|сектор)(?:\s*:\s*|\s+)", re.IGNORECASE)
JOB_LABEL = re.compile(r"^(?:профессия|должность)\s*:\s*", re.IGNORECASE)
JOIN_WORDS = {"в", "во", "на", "для", "из", "вне", "по", "при", "с", "со", "к", "и"}
MODEL_LOCK = Lock()


def clean(text):
    return " ".join(re.findall(r"[а-яa-z0-9]+", text.casefold().replace("ё", "е")))


def trim_phrase(text):
    phrase = JOB_LABEL.sub("", " ".join(text.split()))
    phrase = PREFIX.sub("", phrase + " ").strip(" ,;·—–")
    return JOB_LABEL.sub("", phrase)


def title_candidate(phrase):
    words = clean(phrase).split()
    if not words or words[0] in JOIN_WORDS or words[-1] in JOIN_WORDS:
        return ""
    try:
        return job_text_value(phrase)
    except ValueError:
        return ""


def near_word(source, target):
    if SequenceMatcher(None, source, target, autojunk=False).ratio() >= .80:
        return True
    return any(source[:i] + source[i:i + 2][::-1] + source[i + 2:] == target
               for i in range(len(source) - 1))


def one_edit(left, right):
    """Одно удаление, вставка, замена или перестановка соседних букв."""
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) < len(right):
        left, right = right, left
    index = next((i for i, pair in enumerate(zip(left, right)) if pair[0] != pair[1]), len(right))
    if len(left) > len(right):
        return left[index + 1:] == right[index:]
    return (left[index + 1:] == right[index + 1:] or
            left[index:index + 2][::-1] + left[index + 2:] == right[index:])


class Classifier:
    def __init__(self):
        import pymorphy3
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.neighbors import NearestNeighbors

        self.morph = pymorphy3.MorphAnalyzer()
        self.exact = {}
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
                        surface = clean(phrase)
                        label = (kind, key)
                        self.exact.setdefault(surface, label)
                        samples.setdefault(self.normalize(surface), set()).add(label)
        self.by_length = {}
        for surface, label in self.exact.items():
            tokens = surface.split()
            self.by_length.setdefault((len(tokens), len(surface)), []).append((tokens, label))
        self.normalized = samples
        self.phrases = list(samples)
        self.vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)
        matrix = self.vectorizer.fit_transform(self.phrases)
        self.model = NearestNeighbors(n_neighbors=16, algorithm="brute", metric="cosine")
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
        if phrase in self.exact:
            return self.exact[phrase]
        normalized = self.normalize(phrase)
        labels = self.normalized.get(normalized)
        if labels is not None:
            return next(iter(labels)) if len(labels) == 1 else None
        # Короткие слова с опечаткой теряют слишком много общих n-грамм.
        # Сверяем исходное написание до возможного искажения при лемматизации.
        tokens = phrase.split()
        unknown = [i for i, word in enumerate(tokens) if len(word) >= 5 and not self.known(word)]
        if len(unknown) == 1:
            i = unknown[0]
            options = set()
            for length in range(len(phrase) - 1, len(phrase) + 2):
                for target, label in self.by_length.get((len(tokens), length), ()):
                    if (target[:i] == tokens[:i] and target[i + 1:] == tokens[i + 1:]
                            and len(target[i]) >= 4 and one_edit(tokens[i], target[i])):
                        options.add(label)
            # Лишняя буква в склоняемом слове может помешать определению падежа.
            for repeat in re.finditer(r"(.)\1", tokens[i]):
                fixed = tokens[i][:repeat.start()] + tokens[i][repeat.start() + 1:]
                if self.known(fixed):
                    corrected = tokens[:i] + [fixed] + tokens[i + 1:]
                    options.update(self.normalized.get(self.normalize(" ".join(corrected)), ()))
            if options:
                return next(iter(options)) if len(options) == 1 else None
        if len(normalized) < 5:
            return None
        source = normalized.split()
        if all(self.known(word) for word in source):
            return None
        vector = self.vectorizer.transform([normalized])
        distances, indices = self.model.kneighbors(vector)
        candidates = {}
        for distance, index in zip(distances[0], indices[0]):
            if distance > .55:
                break
            target = self.phrases[index].split()
            if len(source) == len(target) and all(
                a == b or (not self.known(a) and min(len(a), len(b)) >= 4 and near_word(a, b))
                for a, b in zip(source, target)
            ):
                for label in self.labels[index]:
                    candidates.setdefault(label, distance)
        ranked = sorted(candidates, key=candidates.get)
        if ranked and (len(ranked) == 1 or candidates[ranked[1]] - candidates[ranked[0]] >= .09):
            return ranked[0]
        return None

    @lru_cache(maxsize=4096)
    def known(self, word):
        return self.morph.word_is_known(word)

    def parse(self, text):
        phrase = trim_phrase(text)
        normalized = clean(phrase)
        if not phrase:
            return {"message": EMPTY}
        if re.fullmatch(r"(?:it|ит|айти) юрист(?:ом|а)?", normalized):
            return {"message": "Юрист в IT-компании или специалист по информационному праву?",
                    "choices": [{"job": "146", "sector": "7"}, {"job": "it-law", "sector": ""}]}
        if len(normalized.split()) > 40 or re.search(
            r"\b(?:не|кроме|либо|или|без|(?:чего|кого|что) нибудь)\b", normalized
        ):
            return {"message": UNCLEAR}

        # Средняя точка и точка с запятой отделяют поля. В названиях бывают запятые.
        fields = re.split(r"[·;]", phrase)
        if len(fields) == 2:
            left, right = map(trim_phrase, fields)
            pairs = set()
            for profession, industry in ((left, right), (right, left)):
                sector = self.industry(industry)
                if profession and sector:
                    self.add_pair(pairs, profession, sector)
            if pairs:
                return self.choose_pair(pairs)

        explicit_industry = INDUSTRY_LABEL.match(phrase)
        if explicit_industry:
            sector = self.industry(phrase[explicit_industry.end():])
            if sector:
                return {"job": "", "sector": sector}
            if not re.search(r"[,;·]", phrase):
                return {"message": "Выберите отрасль из справочника."}

        single = self.identify(normalized)
        if single:
            return {"job": "", "sector": "", single[0]: single[1]}

        # Явные границы имеют приоритет над попыткой разбить фразу по пробелам.
        explicit, partial, conflicts = self.explicit_pairs(phrase)
        if conflicts:
            return {"message": "В запросе несколько профессий или отраслей. Уточните, что искать."}
        if explicit:
            return self.choose_pair(explicit)
        pairs, conflicts = self.implicit_pairs(phrase)
        if conflicts:
            return {"message": "В запросе несколько отраслей. Выберите одну для поиска."}
        if pairs:
            return self.choose_pair(pairs)
        if len(partial) == 1:
            key, value = next(iter(partial))
            return {"message": "Уточните отрасль или выберите поиск по профессии.",
                    "partial": {"job": "", "sector": "", key: value}}
        if partial:
            return {"message": UNCLEAR}
        if explicit_industry:
            return {"message": "Выберите отрасль из справочника."}
        title = title_candidate(phrase)
        return {"job": "", "job_text": title, "sector": ""} if title else {"message": UNCLEAR}

    def industry(self, phrase):
        phrase = INDUSTRY_LABEL.sub("", clean(phrase))
        # «В компании по добыче нефти» описывает ту же отрасль, что «в добыче нефти».
        phrase = re.sub(r"^компани(?:и|ю) по (?=добыче|разработке|производству)", "", phrase)
        match = self.identify(phrase)
        return match[1] if match and match[0] == "sector" else ""

    def occupation(self, phrase):
        match = self.identify(clean(phrase))
        return match[1] if match and match[0] == "job" else ""

    def add_pair(self, pairs, occupation, sector):
        job = self.occupation(occupation)
        raw = title_candidate(occupation) if not job and not self.industry(occupation) else ""
        if job or raw or not occupation:
            pairs.add((job, raw, sector))

    def explicit_pairs(self, phrase):
        pairs, partial = set(), set()
        conflicts = False
        reversed_order = re.fullmatch(r"в(?:о)? (.+?) (?:нужен|нужна|требуется|ищут) (.+)", phrase, re.IGNORECASE)
        if reversed_order:
            industry, occupation = reversed_order.groups()
            phrase = f"{occupation} в {industry}"
        splits = [(phrase[:m.start()].strip(" ,;·"), phrase[m.end():], bool(m["industry_marker"]))
                  for m in SEPARATOR.finditer(phrase)]
        matched_spans = []
        separators = list(re.finditer(r"[,;·]+", phrase))
        for separator in separators:
            left, right = (trim_phrase(part) for part in (phrase[:separator.start()], phrase[separator.end():]))
            for occupation, industry in ((left, right), (right, left)):
                splits.append((occupation, industry, bool(INDUSTRY_LABEL.match(industry))))
        for occupation, industry, marked in splits:
            sector = self.industry(industry)
            if sector:
                matched_spans.append((occupation, industry, sector))
                continue
            job = self.occupation(occupation)
            job_only = self.occupation(industry)
            if job and job_only and separators:
                conflicts = True
            if not occupation and phrase.casefold().startswith(("для ", "на ")):
                if job_only:
                    pairs.add((job_only, "", ""))
            elif job and industry and not job_only:
                partial.add(("job", job))
            elif marked or re.match(
                r"(?:неизвестн\w* )?(?:компани[ию]|фирм[еу]|отрасл[ьи]|сфер[еу])\b", industry, re.IGNORECASE
            ):
                title = title_candidate(occupation)
                if title:
                    partial.add(("job_text", title))
        # Не выделяем часть отрасли из уже распознанного полного названия.
        # Например, «Школа» внутри «Школа, детский сад».
        for occupation, industry, sector in matched_spans:
            if any(
                industry != longer and industry.casefold() in longer.casefold()
                for _, longer, _ in matched_spans
            ):
                continue
            if self.industry(occupation):
                conflicts = True
            # «Дизайнер в банке, образование» оставляет другую отрасль внутри профессии.
            if any(self.industry(occupation[match.end():]) for match in SEPARATOR.finditer(occupation)):
                conflicts = True
            self.add_pair(pairs, occupation, sector)
        # Отрасль с запятыми может стоять рядом с профессией без предлога.
        if matched_spans and separators and not conflicts:
            implicit, multiple = self.implicit_pairs(phrase)
            if not multiple:
                # Сохраняем незатронутые совпадения. Заменяем только разборы,
                # в которых часть составного названия отрасли попала в должность.
                for candidate in implicit:
                    _, raw, _ = candidate
                    if not raw:
                        continue
                    nested = {pair for pair in pairs if pair[1] and (
                        pair[1].startswith(raw + " ") or pair[1].endswith(" " + raw)
                    )}
                    if nested:
                        pairs.difference_update(nested)
                        pairs.add(candidate)
        return pairs, partial, conflicts

    def implicit_pairs(self, phrase):
        pairs = set()
        conflicts = False
        left_matches, right_matches = [], []
        for separator in re.finditer(r" ", phrase):
            left, right = phrase[:separator.start()], phrase[separator.end():]
            left_sector, right_sector = self.industry(left), self.industry(right)
            if left_sector and right_sector:
                conflicts = True
            if right_sector:
                right_matches.append((left, right, right_sector))
            if left_sector:
                left_matches.append((right, left, left_sector))
        for matches in (left_matches, right_matches):
            if matches:
                profession, _, sector = max(matches, key=lambda match: len(match[1]))
                self.add_pair(pairs, profession, sector)
        return pairs, conflicts

    @staticmethod
    def choose_pair(pairs):
        # Полное совпадение обеих частей лучше свободной интерпретации должности.
        known_pairs = {pair for pair in pairs if pair[0]}
        options = [
            {"job": job, "sector": sector, **({"job_text": raw} if raw else {})}
            for job, raw, sector in sorted(known_pairs or pairs)
        ]
        if len(options) == 1:
            return options[0]
        return {"message": "Есть несколько разборов. Выберите подходящий вариант.", "choices": options}


@lru_cache(maxsize=1)
def model():
    return Classifier()


def recognize(text):
    if not text.strip():
        return {"message": EMPTY}
    if len(text) > MAX_DIRECTION_LENGTH:
        return {"message": UNCLEAR}
    with MODEL_LOCK:
        classifier = model()
    return classifier.parse(text)
