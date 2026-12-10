import json,re
from test_system import app

def points(client,path):
    response=client.get(path)
    assert response.status_code==200
    return json.loads(re.search(r'<script id="map-data" type="application/json">(.*?)</script>',response.text,re.S).group(1))

def test_map_uses_selected_category_and_salary_coverage(app):
    data=points(app.test_client(),'/panorama?category=IT')
    moscow=next(r for r in data if r['city']=='Москва')
    assert moscow['salary']==275 and moscow['salary_known']==2 and moscow['count']==2
    kazan=next(r for r in data if r['city']=='Казань')
    assert kazan['salary']==200 and kazan['salary_known']==1 and kazan['share']==50

def test_unknown_salary_is_not_zero(app):
    data=points(app.test_client(),'/panorama?category=Медицина')
    kazan=next(r for r in data if r['city']=='Казань')
    assert kazan['salary'] is None and kazan['salary_known']==0
