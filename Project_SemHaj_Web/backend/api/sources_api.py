"""Выбор аналитического источника и управление обновлением без раскрытия ключей."""
from urllib.parse import urlsplit
from flask import Blueprint, request, session, redirect, abort, current_app, jsonify
from .auth_api import browsing_allowed
from ..database.models import db, User
from ..live_data import source_info

bp=Blueprint('sources',__name__)

@bp.post('/sources/select')
@browsing_allowed
def select():
    value=request.form.get('source')
    if value not in ('hh','superjob'):abort(400)
    session['analysis_source']=value
    target=request.form.get('next','/analysis')
    parsed=urlsplit(target)
    if parsed.scheme or parsed.netloc or not target.startswith('/') or target.startswith('//') or '\\' in target:target='/analysis'
    # Параметры старой категории не переносятся в другую классификацию.
    return redirect(parsed.path if target==parsed.geturl() else '/analysis')

@bp.get('/sources/status')
@browsing_allowed
def status():
    return jsonify(source_info())

@bp.post('/sources/refresh')
@browsing_allowed
def refresh():
    user=db.session.get(User,session.get('user_id')) if session.get('user_id') else None
    if not user or not user.active or not user.is_admin:abort(403)
    event=current_app.extensions.get('superjob_refresh_event')
    if event is None:abort(409,description='Автообновление отключено в этой конфигурации.')
    event.set()
    return redirect('/analysis')
