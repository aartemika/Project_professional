"""Полная проверяемая загрузка SuperJob и ежедневное обновление при работающем сайте."""
import json
import gzip
import math
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlparse
from urllib.error import HTTPError, URLError
from .live_data import LiveStore, CITIES, now

class SyncError(Exception):
    """Безопасное сообщение без ключа, заголовков и ответа сервера."""

class SuperJobClient:
    def __init__(self, key, tls_context, delay=.5, max_requests=2000):
        if not key: raise SyncError('Ключ SuperJob не настроен. Последний успешный снимок сохранён.')
        self.key, self.context = key, tls_context
        self.delay, self.max_requests, self.requests = delay, max_requests, 0
        self.rate_lock=threading.Lock()
        self.last_request=0

    def get(self, params):
        for attempt in range(3):
            if hasattr(self,'heartbeat'):self.heartbeat()
            with self.rate_lock:
                self.requests += 1
                if self.requests>self.max_requests: raise SyncError('Превышен бюджет загрузки. Предыдущий снимок сохранён.')
                time.sleep(max(0,self.delay-(time.monotonic()-self.last_request)))
                self.last_request=time.monotonic()
            req = Request('https://api.superjob.ru/2.0/vacancies/?'+urlencode(params),
                          headers={'X-Api-App-Id':self.key,'Accept':'application/json','Accept-Encoding':'gzip'})
            try:
                with urlopen(req, timeout=30, context=self.context) as response:
                    result=json.load(gzip.GzipFile(fileobj=response)) if response.headers.get('Content-Encoding','').lower()=='gzip' else json.load(response)
                if isinstance(result,dict) and result.get('total')==0 and not result.get('objects'):
                    result['objects']=[]
                if (not isinstance(result,dict) or result.get('error') or
                    not isinstance(result.get('objects'),list) or
                    type(result.get('total')) is not int or result['total']<0):
                    raise SyncError('SuperJob вернул неожиданный ответ. Предыдущий снимок сохранён.')
                return result
            except HTTPError as exc:
                if exc.code in (401,403): raise SyncError('SuperJob отклонил ключ или доступ. Проверьте настройки API.') from None
                if exc.code==429 or exc.code>=500:
                    if attempt<2: time.sleep(2**(attempt+1));continue
                raise SyncError('Ошибка HTTP SuperJob. Предыдущий снимок сохранён.') from None
            except (URLError,TimeoutError,OSError):
                if attempt<2: time.sleep(2**(attempt+1));continue
                raise SyncError('Нет защищённого соединения с SuperJob. Предыдущий снимок сохранён.') from None
            except (ValueError,TypeError):
                raise SyncError('Некорректный ответ SuperJob. Предыдущий снимок сохранён.') from None

def collect_city(client, city, end):
    """API ограничено 500 результатами: делим интервал времени, не обрезаем выдачу."""
    rows={}
    def interval(start, stop, depth=0):
        params=dict(town=city,count=100,page=0,date_published_from=start,date_published_to=stop)
        page=client.get(params);total=page['total']
        if total>500:
            if start>=stop or depth>40:
                raise SyncError('Слишком много вакансий с одной датой публикации. Полнота загрузки не подтверждена.')
            middle=(start+stop)//2
            # Не тратим запросы на пустые десятилетия при первом разбиении.
            if stop-start>90*86400: middle=stop-30*86400
            return interval(start,middle,depth+1)+interval(middle+1,stop,depth+1)
        batch=list(page['objects'])
        # Реальный API может вернуть меньше запрошенного count (например, 40).
        # Используем фактический размер страницы, иначе часть вакансий будет пропущена.
        page_size=min(100,len(batch)) if total else 100
        if total and not page_size:raise SyncError('Пустая страница непустой выдачи SuperJob.')
        unstable=False
        with ThreadPoolExecutor(max_workers=3) as pages:
            results=[pages.submit(client.get,{**params,'page':number,'count':page_size})
                for number in range(1,math.ceil(total/page_size))]
            for future in as_completed(results):
                following=future.result()
                if following['total']!=total:unstable=True
                batch.extend(following['objects'])
        ids=[str(r.get('id','')) for r in batch if isinstance(r,dict)]
        if unstable or len(batch)!=total or len(ids)!=total or len(set(ids))!=total or '' in ids:
            # Изменившийся небольшой интервал перечитываем более мелкими частями,
            # вместо повторной загрузки всех девяти городов.
            if start<stop and depth<40:
                middle=(start+stop)//2
                return interval(start,middle,depth+1)+interval(middle+1,stop,depth+1)
            raise SyncError('SuperJob вернул неполную выдачу. Предыдущий снимок сохранён.')
        for item in batch:
            ident=str(item['id'])
            town=item.get('town') or {}
            published=item.get('date_published')
            if town.get('title')!=city or not isinstance(published,(int,float)) or not start<=published<=stop:
                raise SyncError('Город или дата в ответе SuperJob не совпадают с запросом.')
            previous=rows.get(ident)
            if previous is None or item['date_published']>=previous['date_published']:
                rows[ident]=item
        return total
    interval(0,end)
    return list(rows.values())

def normalize(item, city, stamp):
    ident=item.get('id');name=str(item.get('profession') or '').strip()
    if not ident or not name: raise SyncError('В вакансии отсутствует идентификатор или название.')
    def positive(value):
        try:
            result=float(value)
            return result if math.isfinite(result) and result>0 else None
        except (ValueError,TypeError):return None
    amounts=[v for v in [positive(item.get('payment_from')),positive(item.get('payment_to'))] if v is not None]
    # Валюта не переводится предположительно. Оклад API хранится отдельно от HH.
    salary=sum(amounts)/len(amounts) if amounts and item.get('currency')=='rub' else None
    catalogues=item.get('catalogues') or []
    categories=sorted((r for r in catalogues if isinstance(r,dict) and r.get('title')),key=lambda r:str(r.get('id','')))
    category=categories[0]['title'] if categories else 'Не указана'
    place=item.get('place_of_work') or {};place_id=place.get('id')
    exp=(item.get('experience') or {}).get('id')
    link=item.get('link') or '';parsed=urlparse(link)
    if parsed.scheme!='https' or not parsed.hostname or not (parsed.hostname=='superjob.ru' or parsed.hostname.endswith('.superjob.ru')):link=''
    return dict(id=str(ident),name=name,city=city,category=str(category),salary=salary,
        responses=None,remote=place_id==2,hybrid=False,on_site=place_id==1,
        format_known=place_id in (1,2,3),field_work=place_id==3,
        company=str(item.get('firm_name') or 'Не указан'),
        publication_time=datetime.fromtimestamp(item['date_published'],timezone.utc).isoformat(),
        snapshot_date=stamp[:10],experience={1:'Без опыта',2:'От 1 года',3:'От 3 лет',4:'От 6 лет'}.get(exp,'Не указан'),
        link=link,source='superjob',salary_currency=item.get('currency'),
        salary_from=positive(item.get('payment_from')),salary_to=positive(item.get('payment_to')))

def synchronize(store, client_factory, cities=None, progress=None):
    """Межпроцессный замок. Сбой любого города не меняет последний полный снимок."""
    cities=list(cities or CITIES);token=uuid.uuid4().hex;clock=time.time()
    with store.connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        old=conn.execute('SELECT * FROM sync_lock WHERE id=1').fetchone()
        if old and old['expires']>clock:return {'status':'busy'}
        conn.execute('INSERT OR REPLACE INTO sync_lock(id,token,expires) VALUES(1,?,?)',(token,clock+120))
        conn.execute('UPDATE state SET attempted_at=?,running=1,error=NULL WHERE id=1',(now(),))
    try:
        client=client_factory();end=int(time.time());stamp=now();records=[];ids=set()
        def heartbeat():
            with store.connect() as conn:
                changed=conn.execute('UPDATE sync_lock SET expires=? WHERE token=?',(time.time()+120,token)).rowcount
                if not changed:raise SyncError('Право обновления перешло другому процессу. Незавершённый снимок не сохранён.')
        client.heartbeat=heartbeat
        def city_records(city):
            saved=store.pending(city)
            if saved is not None:return saved
            try:result=[normalize(item,city,stamp) for item in collect_city(client,city,end)]
            except Exception as exc:
                if progress:progress(city,str(exc) if isinstance(exc,SyncError) else type(exc).__name__)
                raise
            store.save_pending(city,result)
            return result
        with ThreadPoolExecutor(max_workers=min(3,len(cities))) as pool:
            pending={pool.submit(city_records,city):city for city in cities}
            for future in as_completed(pending):
                city=pending[future]
                try:batch=future.result()
                except SyncError as exc:raise SyncError(city+': '+str(exc)) from None
                for row in batch:
                    if row['id'] in ids: raise SyncError('Вакансия одновременно попала в разные города. Повторим загрузку.')
                    ids.add(row['id']);records.append(row)
                heartbeat()
                if progress:progress(city,len(batch))
        # Сбой/неожиданное опустошение источника не должен стирать рабочий рынок.
        if not records: raise SyncError('Источник вернул пустую выборку для всех городов. Предыдущий снимок сохранён.')
        heartbeat()
        ident=store.publish(records,cities)
        with store.connect() as conn:conn.execute('DELETE FROM pending_city')
        return {'status':'ok','snapshot':ident,'rows':len(records)}
    except Exception as exc:
        message=str(exc) if isinstance(exc,SyncError) else 'Не удалось обработать обновление SuperJob. Предыдущий снимок сохранён.'
        with store.connect() as conn:conn.execute('UPDATE state SET error=? WHERE id=1',(message,))
        return {'status':'error','message':message}
    finally:
        with store.connect() as conn:
            owned=conn.execute('DELETE FROM sync_lock WHERE token=?',(token,)).rowcount
            if owned:conn.execute('UPDATE state SET running=0 WHERE id=1')

def sync_app(app):
    from .api.superjob_api import secret_key, superjob_tls_context
    with app.app_context():
        return synchronize(LiveStore(app.config['SUPERJOB_DB']),
            lambda:SuperJobClient(secret_key(),superjob_tls_context()),app.config.get('SUPERJOB_CITIES'))

def start_worker(app):
    """Один поток на экземпляр приложения; база защищает от дублирующих процессов."""
    event=threading.Event()
    def run():
        while True:
            storage=LiveStore(app.config['SUPERJOB_DB'])
            state=storage.status()
            attempt=state['attempted_at']
            elapsed=(datetime.now(timezone.utc)-datetime.fromisoformat(attempt)).total_seconds() if attempt else float('inf')
            due=86400 if state['completed_at'] and not state['error'] else 3600
            if state['running']:
                with storage.connect() as conn:
                    lease=conn.execute('SELECT expires FROM sync_lock WHERE id=1').fetchone()
                if not lease or lease[0]<time.time():elapsed=float('inf')
            if event.is_set() or elapsed>=due:
                event.clear()
                sync_app(app)
            event.wait(60)
    app.extensions['superjob_refresh_event']=event
    thread=threading.Thread(target=run,name='superjob-refresh',daemon=True)
    app.extensions['superjob_refresh_thread']=thread
    thread.start()
