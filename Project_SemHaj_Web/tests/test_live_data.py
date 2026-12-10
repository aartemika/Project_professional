"""Проверки изоляции источников, полноты загрузки, сбоев и пересчёта кеша."""
import time
import pandas as pd
import pytest
from test_system import app, browser_login
from backend.live_data import LiveStore
from backend.superjob_sync import collect_city, normalize, synchronize, SyncError
from backend.services import summary, references
from backend.showcase import rating_data

def raw(ident=1,city='Москва',published=100,**kwargs):
    return dict(id=ident,profession='Разработчик',town={'title':city},date_published=published,
                payment_from=100000,payment_to=200000,currency='rub',
                catalogues=[{'id':1,'title':'IT'}],place_of_work={'id':2},experience={'id':2},**kwargs)

class Client:
    def __init__(self,items):self.items=items;self.calls=[]
    def get(self,params):
        self.calls.append(params)
        rows=[r for r in self.items if r['town']['title']==params['town'] and params['date_published_from']<=r['date_published']<=params['date_published_to']]
        size=min(params['count'],100);start=params['page']*size
        return {'total':len(rows),'objects':rows[start:min(start+size,500)]}

def test_recursive_loading_passes_500_without_duplicates():
    client=Client([raw(n,published=n) for n in range(1,806)])
    rows=collect_city(client,'Москва',1000)
    assert len(rows)==805
    assert any(p['date_published_from']>0 for p in client.calls)

def test_actual_page_size_smaller_than_requested():
    class Capped(Client):
        def get(self,params):return super().get({**params,'count':min(40,params['count'])})
    assert len(collect_city(Capped([raw(n,published=n) for n in range(1,315)]),'Москва',1000))==314

def test_republished_item_is_counted_once_across_intervals():
    items=[raw(n,published=n) for n in range(1,600)]
    items.append(raw(1,published=900))
    result=collect_city(Client(items),'Москва',1000)
    assert len(result)==599
    assert next(r for r in result if r['id']==1)['date_published']==900

def test_changed_page_is_reloaded_in_smaller_intervals():
    class Changing(Client):
        changed=False
        def get(self,params):
            result=super().get(params)
            if params['page']==1 and not self.changed:
                self.changed=True;result['total']-=1
            return result
    rows=collect_city(Changing([raw(n,published=n) for n in range(1,181)]),'Москва',1000)
    assert len(rows)==180

def test_saturated_timestamp_is_not_silently_truncated():
    with pytest.raises(SyncError):collect_city(Client([raw(n) for n in range(1,502)]),'Москва',200)

def test_duplicate_or_missing_page_is_rejected():
    class Broken:
        def get(self,params):return {'total':2,'objects':[raw(),raw()]}
    with pytest.raises(SyncError):collect_city(Broken(),'Москва',200)

def test_wrong_city_is_not_accepted():
    class Broken:
        def get(self,params):return {'total':1,'objects':[raw(city='Казань')]}
    with pytest.raises(SyncError):collect_city(Broken(),'Москва',200)

def test_normalization_preserves_unknowns():
    row=normalize(raw(),'Москва','2026-12-10T00:00:00+00:00')
    assert row['salary']==150000 and row['remote'] and row['responses'] is None
    assert row['experience']=='От 1 года'
    item=raw();item.update(currency='usd',place_of_work={},experience={})
    row=normalize(item,'Москва','2026-12-10T00:00:00+00:00')
    assert row['salary'] is None and not row['format_known'] and row['experience']=='Не указан'

def test_failure_keeps_previous_snapshot_and_hh(app):
    with app.app_context():
        store=LiveStore(app.config['SUPERJOB_DB'])
        first=store.publish([normalize(raw(),'Москва','2026-12-10T00:00:00+00:00')],['Москва'])
        class Failed:
            def get(self,params):raise SyncError('Сеть недоступна')
        result=synchronize(store,lambda:Failed(),['Москва'])
        assert result['status']=='error' and store.status()['active_snapshot']==first
        assert len(store.records())==1 and sum(r['count'] for r in summary())==4

def test_publish_switches_atomically_and_invalidates_cache(app):
    with app.app_context():
        app.config['ANALYTICS_SOURCE']='superjob'
        store=LiveStore(app.config['SUPERJOB_DB'])
        store.publish([normalize(raw(),'Москва','2026-12-10T00:00:00+00:00')],['Москва'])
        assert rating_data()[0]['salary']==150000
        item=raw();item.update(payment_from=300000,payment_to=300000)
        store.publish([normalize(item,'Москва','2026-12-10T00:00:00+00:00')],['Москва'])
        assert rating_data()[0]['salary']==300000
        assert rating_data()[0]['competition'] is None
        assert references()['categories']==['IT']

def test_source_selection_and_pages(app):
    with app.app_context():
        store=LiveStore(app.config['SUPERJOB_DB'])
        store.publish([normalize(raw(),'Москва','2026-12-10T00:00:00+00:00')],['Москва'])
    client=app.test_client();browser_login(client);client.get('/analysis')
    with client.session_transaction() as state:csrf=state['csrf']
    assert client.post('/sources/select',data={'csrf_token':csrf,'source':'superjob','next':'/analysis?category=old'}).location=='/analysis'
    for path in ['/','/analysis','/navigator','/navigator/data','/analytics','/competition','/vacancies','/report.pdf']:
        result=client.get(path)
        assert result.status_code==200,path
    assert client.get('/navigator/data').json[0]['count']==1
    assert client.get('/sources/status').json['short']=='SuperJob'
    assert client.post('/sources/select',data={'csrf_token':csrf,'source':'hh','next':'/analysis'}).status_code==302
    assert sum(r['count'] for r in client.get('/navigator/data').json)==4

def test_empty_live_source_does_not_fall_back_to_hh(app):
    app.config['ANALYTICS_SOURCE']='superjob'
    client=app.test_client()
    for path in ['/','/analysis','/navigator','/navigator/data','/analytics','/competition','/vacancies']:
        result=client.get(path)
        assert result.status_code==200,path
    assert client.get('/navigator/data').json==[]
    assert client.get('/report.pdf').status_code==400
    assert 'Первая загрузка' in client.get('/analysis').text

def test_empty_sync_preserves_previous_snapshot(tmp_path):
    store=LiveStore(tmp_path/'live.db')
    ident=store.publish([normalize(raw(),'Москва','2026-12-10T00:00:00+00:00')],['Москва'])
    assert synchronize(store,lambda:Client([]),['Москва'])['status']=='error'
    assert store.status()['active_snapshot']==ident

def test_multi_process_lock_blocks_second_update(tmp_path):
    store=LiveStore(tmp_path/'live.db')
    with store.connect() as conn:conn.execute('INSERT INTO sync_lock VALUES(1,?,?)',('other',time.time()+100))
    assert synchronize(store,lambda:None,['Москва'])['status']=='busy'

def test_expired_lock_recovers_after_interrupted_process(tmp_path):
    store=LiveStore(tmp_path/'live.db')
    with store.connect() as conn:
        conn.execute('INSERT INTO sync_lock VALUES(1,?,?)',('dead-process',time.time()-1))
        conn.execute('UPDATE state SET running=1 WHERE id=1')
    assert synchronize(store,lambda:Client([raw()]),['Москва'])['status']=='ok'
    assert not store.status()['running'] and store.status()['rows']==1

def test_late_city_failure_does_not_publish_partial_data(tmp_path):
    store=LiveStore(tmp_path/'live.db')
    class Partial(Client):
        def get(self,params):
            if params['town']=='Казань':raise SyncError('Обрыв')
            return super().get(params)
    assert synchronize(store,lambda:Partial([raw()]),['Москва','Казань'])['status']=='error'
    assert store.status()['active_snapshot'] is None
    assert store.records()==[]
    assert len(store.pending('Москва'))==1
    result=synchronize(store,lambda:Client([raw(2,city='Казань')]),['Москва','Казань'])
    assert result['status']=='ok' and result['rows']==2

def test_refresh_requires_csrf_and_admin(app):
    import threading
    event=threading.Event();app.extensions['superjob_refresh_event']=event
    reader=app.test_client();browser_login(reader,'reader','reader-password');reader.get('/analysis')
    with reader.session_transaction() as state:token=state['csrf']
    assert reader.post('/sources/refresh',data={'csrf_token':token}).status_code==403
    assert not event.is_set()
    admin=app.test_client();browser_login(admin);admin.get('/analysis')
    assert admin.post('/sources/refresh').status_code==400
    with admin.session_transaction() as state:token=state['csrf']
    assert admin.post('/sources/refresh',data={'csrf_token':token}).status_code==302
    assert event.is_set()
