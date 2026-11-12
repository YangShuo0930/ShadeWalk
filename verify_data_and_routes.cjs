/* Offline checks against the real snapshot and graph, with no browser emulation. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
process.chdir(__dirname);
const context=vm.createContext({window:{},console});
for(const file of ['data.js','network.js','popularity-data.js','routing-engine.js','exits-data.js','exits.js','map-modes.js','svi-data.js','svi-ui.js','popular-route.js']) vm.runInContext(fs.readFileSync(file,'utf8'),context);
context.createWalkingRouter=context.window.createWalkingRouter;
let inline=fs.readFileSync('index.html','utf8').split('<script>').at(-1).split('</script>')[0];
inline=inline.slice(0,inline.indexOf('const PAL ='));
vm.runInContext(inline,context);
vm.runInContext(fs.readFileSync('popularity-ui.js','utf8'),context);
function run(code){return vm.runInContext(code,context);}
assert.equal(run('D.pois.length'),797);
assert.equal(run('D.pois.filter(p=>p.routable).length'),789);
assert.equal(run('new Set(D.segs.map(g=>g[8])).size'),run('D.segs.length'));
// Geometry directions agree with source u/v nodes, including signed return paths.
assert(run(`D.segs.every(g=>{
 let x=0,y=0,first;
 for(let i=0;i<g[0].length;i+=2){x+=g[0][i];y+=g[0][i+1];if(!first)first=[OX+x/K,OY+y/K];}
 const last=[OX+x/K,OY+y/K],u=window.SHADE_NETWORK.nodes[g[6]],v=window.SHADE_NETWORK.nodes[g[7]];
 return Math.hypot(first[0]-u[0],first[1]-u[1])*111320<3 && Math.hypot(last[0]-v[0],last[1]-v[1])*111320<3;
})`));
assert.equal(run('D.pois.reduce((n,p,i)=>n+popularity(i).total,0)'),1649);
run("state.includeCaptions=false");
assert.equal(run('D.pois.reduce((n,p,i)=>n+popularity(i).total,0)'),1518);
run("state.period='all'");
assert.equal(run('D.pois.reduce((n,p,i)=>n+popularity(i).total,0)'),4320);
run('state.includeCaptions=true');
assert.equal(run('D.pois.reduce((n,p,i)=>n+popularity(i).total,0)'),4548);
run("state.period='custom';state.dateFrom='2014-01-26';state.dateTo='2014-01-26'");
assert.equal(run('D.pois.reduce((n,p,i)=>n+popularity(i).total,0)'),1);
run("state.period='recent';state.catalogue='reference'");
assert.equal(run('visiblePlaces().length'),331);
assert.equal(run('visiblePlaces().reduce((n,p)=>n+p.total,0)'),131);
run("state.catalogue='instagram'");
assert.equal(run('visiblePlaces().length'),466);
assert.equal(run('visiblePlaces().reduce((n,p)=>n+p.total,0)'),1518);
// Every signed path must walk from its declared source node to its target node.
run(`function checkPath(path,source,target){
 let node=source;
 for(const v of path){const g=D.segs[Math.abs(v)-1];if(node!==(v>0?g[6]:g[7]))throw Error('Disconnected path');node=v>0?g[7]:g[6];}
 if(node!==target)throw Error('Wrong destination');
}`);
for(const scheme of ['A','B1','C11','D11','P1_1']) {
  run(`for(const [a,b] of [[331,332],[10,600],[500,720]]) {
    const l=router.leg('${scheme}','p'+a,'p'+b);checkPath(l.s,D.pois[a].node,D.pois[b].node);
    const back=router.leg('${scheme}','p'+b,'p'+a);checkPath(back.s,D.pois[b].node,D.pois[a].node);
    const exit=router.leg('${scheme}','p'+a,'s0');checkPath(exit.s,D.pois[a].node,D.exits[exit.exit].node);
  }`);
}
// The distance-only itinerary must not exceed a shade-prioritized itinerary.
const a=run("plan('A').L"), c=run("plan('C').L");
assert(a<=c+0.2);
run(`function refresh(){curForTest=plan(state.scheme);} suggestPopularStops();`);
assert(run('state.sel.length')>0 && run('state.sel.length')<=3);
assert(run('curForTest.L / WALK')<=run('state.limit'));
run(`for(let i=0;i<state.sel.length;i++)for(let j=i+1;j<state.sel.length;j++)if(placeDistance(D.pois[state.sel[i]],D.pois[state.sel[j]])<200)throw Error('Repeated nearby stop');`);
const result={passed:true,catalogueRecords:797,routable:789,insideAll:4548,inside90:1649,
             recentTaggedOnly:1518,allTaggedOnly:4320,shortestMetres:Math.round(a),shadeRouteMetres:Math.round(c),
             suggestion:run('state.sel.map(i=>D.pois[i].en)'),suggestedWalkMinutes:run('curForTest.mins')};
fs.writeFileSync('verification.json',JSON.stringify(result,null,2));
console.log(JSON.stringify(result,null,2));
