const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const read = file => fs.readFileSync(__dirname + "/../static/js/" + file + ".js", "utf8");
const doc = {createDocumentFragment: () => ({children: [], append(el){this.children.push(el);}}), createElement: () => ({})};
const ui = vm.runInNewContext(read("seeker-results")+";seekerResults", {document: doc});
const rate = vm.runInNewContext(read("seeker-score")+";seekerRating");
const openings = [
    ["other", 200000, "yes"], ["yes", "", "yes"], ["yes", 100000, "unknown"],
    ["yes", 90000, "yes"], ["yes", 100000, "yes"], ["yes", 105000, "no"]
].map(([work,pay,skill],order) => ({
    dataset:{order,work,pay,skill}, querySelector:()=>({}), classList:{toggle(_,value){this.best=value;}}
}));
const ul = {querySelectorAll:()=>openings, replaceChildren(fragment){this.items=fragment.children;}};
const panel = {dataset:{},querySelector:()=>ul};
const order = () => ul.items.filter(x=>x.dataset).map(x=>x.dataset.order);
ui.sortOpenings(panel,100000,10000);
assert.deepEqual(order(),[4,3,2,5,1,0]);
assert.deepEqual(openings.map(x=>x.classList.best),[false,false,false,true,true,false]);
ui.sortOpenings(panel,100000,0);
assert.deepEqual(order(),[4,2,5,3,1,0]);
assert.equal(openings[3].classList.best,false);
assert.equal(ui.evaluateOpening({},0,0).best,true);
const base={city:"А", count:12, unknown:2, preference_count:8,preferred_pay:[99,100,101,103,105],distribution:[]};
const rows=rate([base,{...base,city:"Б",unknown:12,preference_count:0,preferred_pay:[]}],100,5);
const html=ui.highlights(rows[0],rows,100);
assert.match(html,/8 из 10/);
assert.match(html,/4 из 5/);
assert.doesNotMatch(html,/metric-count|metric-skills|metric-median/);
assert.match(ui.highlights(rows[1],rows,100),/city-empty/);
console.log("Seeker cards, missing data and vacancy ordering passed");
