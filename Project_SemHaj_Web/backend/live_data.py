"""Отдельные снимки SuperJob. HH остаётся в исходной базе без изменений."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
from flask import current_app, has_request_context, session, g

CITIES = ['Москва', 'Санкт-Петербург', 'Екатеринбург', 'Нижний Новгород',
          'Новосибирск', 'Ростов-на-Дону', 'Краснодар', 'Казань', 'Владивосток']
COLUMNS = ['id','name','city','category','salary','responses','remote','hybrid','on_site',
           'company','publication_time','snapshot_date','experience','link','format_known','field_work']
SJ_EXPERIENCE = ['Без опыта', 'От 1 года', 'От 3 лет', 'От 6 лет']

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

class LiveStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript('''
            CREATE TABLE IF NOT EXISTS snapshot (
                id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, rows INTEGER NOT NULL,
                cities TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS vacancy (
                snapshot_id INTEGER NOT NULL REFERENCES snapshot(id), id TEXT NOT NULL,
                city TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY (snapshot_id,id));
            CREATE TABLE IF NOT EXISTS state (
                id INTEGER PRIMARY KEY CHECK(id=1), active_snapshot INTEGER,
                attempted_at TEXT, completed_at TEXT, error TEXT, running INTEGER DEFAULT 0);
            INSERT OR IGNORE INTO state(id) VALUES(1);
            CREATE TABLE IF NOT EXISTS sync_lock (
                id INTEGER PRIMARY KEY CHECK(id=1), token TEXT NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS pending_city (
                city TEXT PRIMARY KEY, completed_at TEXT NOT NULL, payload TEXT NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def status(self):
        with self.connect() as conn:
            row = dict(conn.execute('SELECT * FROM state WHERE id=1').fetchone())
            active = conn.execute('SELECT * FROM snapshot WHERE id=?',(row['active_snapshot'],)).fetchone()
            row.update(rows=active['rows'] if active else 0,
                       cities=json.loads(active['cities']) if active else [],
                       updated_at=active['created_at'] if active else None)
            return row

    def publish(self, records, cities):
        """Одна транзакция: сохраняем снимок и только затем меняем активный указатель."""
        if len({r['id'] for r in records}) != len(records):
            raise ValueError('Повторы идентификаторов в готовом снимке')
        with self.connect() as conn:
            stamp = now()
            ident = conn.execute('INSERT INTO snapshot(created_at,rows,cities) VALUES(?,?,?)',
                (stamp,len(records),json.dumps(cities,ensure_ascii=False))).lastrowid
            conn.executemany('INSERT INTO vacancy(snapshot_id,id,city,payload) VALUES(?,?,?,?)',
                [(ident,r['id'],r['city'],json.dumps(r,ensure_ascii=False,allow_nan=False)) for r in records])
            conn.execute('UPDATE state SET active_snapshot=?,completed_at=?,error=NULL WHERE id=1',(ident,stamp))
            old=[r[0] for r in conn.execute('SELECT id FROM snapshot ORDER BY id DESC LIMIT -1 OFFSET 7')]
            for old_id in old:
                conn.execute('DELETE FROM vacancy WHERE snapshot_id=?',(old_id,))
                conn.execute('DELETE FROM snapshot WHERE id=?',(old_id,))
        return ident

    def records(self, snapshot_id=None):
        with self.connect() as conn:
            if snapshot_id is None:
                snapshot_id=conn.execute('SELECT active_snapshot FROM state WHERE id=1').fetchone()[0]
            return [json.loads(r[0]) for r in conn.execute('SELECT payload FROM vacancy WHERE snapshot_id=? ORDER BY id',(snapshot_id,))]

    def pending(self, city):
        with self.connect() as conn:
            row=conn.execute('SELECT * FROM pending_city WHERE city=?',(city,)).fetchone()
            if not row:return None
            if (datetime.now(timezone.utc)-datetime.fromisoformat(row['completed_at'])).total_seconds()>7200:return None
            return json.loads(row['payload'])

    def save_pending(self, city, rows):
        with self.connect() as conn:
            conn.execute('INSERT OR REPLACE INTO pending_city VALUES(?,?,?)',
                (city,now(),json.dumps(rows,ensure_ascii=False,allow_nan=False)))

def store():
    return LiveStore(current_app.config['SUPERJOB_DB'])

def source():
    if has_request_context() and session.get('analysis_source') in ('hh','superjob'):
        return session['analysis_source']
    return current_app.config.get('ANALYTICS_SOURCE','superjob')

def active_snapshot():
    if has_request_context():
        if not hasattr(g,'superjob_snapshot'):g.superjob_snapshot=store().status()['active_snapshot']
        return g.superjob_snapshot
    return store().status()['active_snapshot']

def live_frame():
    ident=active_snapshot()
    data = pd.DataFrame(store().records(ident) if ident is not None else [], columns=COLUMNS)
    for key in ['salary','responses']:
        data[key] = pd.to_numeric(data[key], errors='coerce')
    for key in ['remote','hybrid','on_site','format_known','field_work']:
        data[key] = data[key].astype(bool)
    return data

def experience_options():
    return SJ_EXPERIENCE if source()=='superjob' else ['Без опыта','1-3 года','3-6 лет','Более 6 лет']

def source_info():
    if source()=='hh':
        return dict(id='hh', label='HH - историческая выборка', short='hh.ru',
                    available=True, updated_at=None, rows=None, error=None, running=False,
                    note='Архивная выборка. Не отражает текущий рынок и не смешивается с SuperJob.')
    state = store().status()
    stamp = state['updated_at']
    display = datetime.fromisoformat(stamp).astimezone().strftime('%d.%m.%Y %H:%M') if stamp else None
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds() if stamp else None
    return dict(id='superjob', label='SuperJob - обновляемые данные', short='SuperJob',
                available=state['active_snapshot'] is not None, updated_at=display, rows=state['rows'],
                error=state['error'], running=bool(state['running']), stale=age is not None and age>86400*2,
                note='Активные предложения в 9 городах на момент загрузки. Отклики недоступны; они исключены из подбора. Удалённо - признак «на дому» SuperJob; гибрид отдельно не определяется.')
