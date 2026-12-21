const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const read = file => fs.readFileSync(__dirname + "/../static/js/" + file + ".js","utf8");
const score = vm.runInNewContext(read("seeker-score") + "; seekerRating");
let checked = 0;
for (const n of [1,2,4,5,6,9,10,30,100,500,2000]) {
    for (const unknown of [0, Math.ceil(n / 2), n]) {
        let previous = -1;
        for (let k=0; k<=n-unknown; ++k) {
            const [r] = score([{count:n, preference_count:k, unknown, preferred_pay:[]}],90000,5000);
            assert.ok(r.score >= previous && r.score <= 100 && r.score >= 0);
            assert.equal(r.evidence,n-unknown);
            if (r.personal) assert.ok(Math.abs(Object.values(r.parts).reduce((s,p)=>s+p.share,0)-100)<1e-8);
            assert.equal(r.score,Object.values(r.parts).reduce((s,p)=>s+p.points,0));
            assert.ok(r.missing.some(x=>x.startsWith("зарплата")));
            previous = r.score;
            checked++;
        }
    }
}
const job = {count:40, preference_count:null, salary_count:4, distribution:[],skills_requested:true,skill_sample:2};
assert.ok(score([job],100,0)[0].missing[0].includes("4 из"));
const source = read("hiring");
const conclusions = vm.runInNewContext(source.slice(source.indexOf("function hiringConclusions")) + "; hiringConclusions");
const team = [{title:"Повар",qty:2},{title:"Кассир",qty:1}];
const cities = [{city:"А", known:true,activity:25, cost:300,rows:[{typical:100},{typical:100}]},
    {city:"Б", known:true,partial:true,activity:5,cost:null,rows:[{typical:80},{typical:null}]}];
const summary = order => JSON.stringify(conclusions(order, team, String));
assert.equal(summary(cities),summary(cities.slice().reverse()));
assert.doesNotMatch(summary(cities), /Б — 160/); // Partial team cannot win a full comparison
assert.match(summary(cities), /А — 300/);
assert.match(summary([{known:false}]), /не вернули/);
assert.match(summary([cities[0],{...cities[0],city:"В"}]), /Одинаковый бюджет/);
assert.match(summary([cities[0],{...cities[0],city:"В",cost:280}]), /В — 280/);
const node = () => ({style:{}, children:[], classList:{add(){}}, setAttribute(){},
    append(...items){this.children.push(...items)}, replaceChildren(){this.children=[]}});
const window = {};
vm.runInNewContext(read("city-summary"),{window, document:{createElement:node}});
const target = node();
window.drawCitySummary(target,[["А",3,120,8],["Б",5,130,16],["В",null,null,0]],["Условия","Медиана"],true);
assert.deepEqual(JSON.parse(JSON.stringify(target.charts[0].rows)), [["А (3 из 8)",37.5],["Б (5 из 16)",31.25],["В",null]]);
assert.equal(target.charts[0].unit,"%");
assert.equal(target.children[0].children[1].children[2].textContent,"37,5%");
assert.equal(target.children[0].children[2].children[1].children[0].style.width,"31.25%");
assert.equal(target.children[0].children[3].children[2].textContent,"—");
assert.equal(target.charts[1].note,"");
console.log(checked,"rating scenarios + hiring and chart checks passed");
const mixed = [...cities, {...cities[0],city:"В",cost:720}, {...cities[0],city:"Г"}];
assert.equal(conclusions(mixed, team, String).length,2);
assert.match(summary(mixed), /А, Г — 300/);
assert.match(summary(mixed), /Максимальный бюджет команды.*В — 720/);
assert.doesNotMatch(summary(mixed), /420|срок найма/);
assert.match(summary([cities[1],{...cities[1], city:"Д",rows:[{typical:120},{typical:null}]}]), /Только часть команды.*Б — 160.*Д — 240/);
