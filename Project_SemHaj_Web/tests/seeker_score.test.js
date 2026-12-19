const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const score = vm.runInNewContext(fs.readFileSync(__dirname + "/../static/js/seeker-score.js", "utf8") + "; seekerRating");
const row = (n, k, tags=0, hits=0, pay=[]) => ({city:"Город", count:n, preference_count:k, unknown:0,
    skill_sample:tags, skill_hits:hits, skill_percent:tags>=5?100*hits/tags:null, preferred_pay:pay, distribution:[]});
const points = d => score([d],120000,10000)[0].score;
assert.ok(points(row(8,3,6,6)) > points(row(16,5,8,4)));
assert.ok(points(row(7,0,7,2)) > points(row(2,0)));
assert.ok(points(row(1,1)) < points(row(29,10)));
assert.ok(points(row(5,2)) < 40);
assert.ok(points(row(50,20,8,8)) > points(row(50,20,8,4)));
assert.equal(points(row(10,4,0,0,[100000])),points(row(10,4)));
const pay = [109999,110000,115000,120000,300000];
assert.equal(score([row(10,5,0,0,pay)],120000,10000)[0].fit.value,.6);
assert.equal(score([row(10,5,0,0,pay)],0,10000)[0].fit,null);
assert.ok(points(row(5000,null)) <= 5);
assert.ok(score([row(8,0),row(8,0)],0,0).length === 2);
assert.ok(Number.isFinite(points({...row(15,0),unknown:15})));
