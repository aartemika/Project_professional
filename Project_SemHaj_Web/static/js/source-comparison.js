(() => {
  const root = document.getElementById('source-comparison');
  if (!root) return;
  const citySelect = document.getElementById('source-city');
  const summary = root.querySelector('.source-comparison-summary');
  const hhList = document.getElementById('hh-profile');
  const sjList = document.getElementById('superjob-profile');
  const conclusion = root.querySelector('.source-comparison-conclusion');
  const count = new Intl.NumberFormat('ru-RU');
  const money = value => value == null ? 'нет надёжной выборки зарплат' : `${count.format(value)} ₽`;
  const date = value => value ? new Date(value).toLocaleString('ru-RU', {dateStyle:'short',timeStyle:'short'}) : 'дата неизвестна';

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function statCard(title, value, detail) {
    const card = element('article', null, 'source-stat-card');
    card.append(element('b', title), element('strong', value), element('span', detail));
    return card;
  }

  function profileCard(item, source) {
    const card = element('article', null, 'source-profile-card');
    const title = element('h4', item.category);
    const facts = element('p', null, 'source-profile-facts');
    if (source === 'hh') {
      facts.textContent = `${item.share}% вакансий города · специализация ×${item.coefficient} · медианная зарплата: ${money(item.salary)}${item.competition == null ? '' : ` · конкуренция: индекс ${item.competition}`}${item.responses_week == null ? '' : ` (около ${count.format(item.responses_week)} откликов в неделю)`}`;
    } else {
      facts.textContent = `${count.format(item.count)} вакансий · ${item.share}% текущей выдачи города · медианная зарплата: ${money(item.salary)} · опыт: ${item.experience} · удалённо: ${item.remote}%`;
    }
    const roles = element('p', item.roles?.length ? `Примеры: ${item.roles.join(' · ')}` : 'Примеры должностей не указаны', 'source-profile-roles');
    card.append(title, facts, roles);
    if (source === 'hh') {
      const current = root._liveByCategory?.[item.category];
      const badge = element('span', current
        ? `Есть в SuperJob сейчас: ${count.format(current.count)} вакансий`
        : 'В текущем снимке SuperJob точного совпадения не найдено',
        `source-match ${current ? 'is-found' : 'is-uncertain'}`);
      card.append(badge);
    }
    return card;
  }

  async function update() {
    const url = new URL(root.dataset.url, location.href);
    if (citySelect.value) url.searchParams.set('city', citySelect.value);
    root.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch(url, {headers:{Accept:'application/json'}});
      if (!response.ok) throw new Error('Сравнение источников недоступно');
      const data = await response.json();
      const selected = data.city;
      if (citySelect.options.length !== data.cities.length || ![...citySelect.options].some(option => option.value === selected)) {
        citySelect.replaceChildren(...data.cities.map(city => {
          const option = element('option', city);
          option.value = city;
          return option;
        }));
      }
      citySelect.value = selected;
      const hhDates = data.hh_first_date
        ? `Снимок вакансий: ${data.hh_first_date}${data.hh_last_date && data.hh_last_date !== data.hh_first_date ? ` — ${data.hh_last_date}` : ''}`
        : 'Даты архивного снимка не указаны';
      summary.replaceChildren(
        statCard('Архив HH', count.format(data.hh_total), `${hhDates}${data.hh_city_salary == null ? '' : ` · медиана зарплат города ${money(data.hh_city_salary)}`}`),
        statCard('SuperJob', !data.superjob_available ? 'Нет снимка' : !data.superjob_city_available ? 'Город не охвачен' : count.format(data.superjob_total),
          data.superjob_available ? `Снимок обновлён ${date(data.superjob_updated_at)}` : 'Снимок SuperJob ещё не загружен')
      );
      root._liveByCategory = data.superjob_by_category || {};
      hhList.replaceChildren(...(data.hh_profile || []).map(item => profileCard(item, 'hh')));
      sjList.replaceChildren(...(data.superjob_profile || []).map(item => profileCard(item, 'sj')));
      if (!data.hh_profile?.length) hhList.append(element('p', 'Архив не выделяет выраженные специализации по текущему порогу.'));
      if (!data.superjob_profile?.length) sjList.append(element('p', !data.superjob_available ? 'Снимок SuperJob ещё не загружен.' : !data.superjob_city_available ? 'Этот город не вошёл в снимок SuperJob.' : 'В этом городе нет вакансий в текущем снимке.'));
      conclusion.textContent = data.conclusion;
    } catch (error) {
      conclusion.textContent = 'Не удалось загрузить профиль. Обновите страницу позже.';
    } finally {
      root.removeAttribute('aria-busy');
    }
  }

  citySelect.addEventListener('change', update);
  update();
})();
