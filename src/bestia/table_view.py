"""Offline viewer for exploratory V5 studies."""

import json


def render(metadata: dict, rows: list[dict]) -> str:
    payload = json.dumps([metadata, rows], separators=(",", ":"), allow_nan=False)
    return HTML.replace("__DATA__", payload.replace("<", r"\u003c"))


HTML = r"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bestia • Table study</title><style>
*{box-sizing:border-box}body{background:#f4f3ec;color:#153932;font:15px/1.5 system-ui;margin:0}
main{max-width:1100px;margin:auto;padding:22px 12px 50px}
header,section,details{padding:21px;border-radius:16px;margin-bottom:15px;background:white}
header{background:#113f37;color:#fff}h1{font:36px Georgia;margin:6px 0}
h2{font-size:20px;margin:0 0 8px}p{margin:8px 0;color:#526960}
.filters{display:flex;flex-wrap:wrap;gap:12px}label{flex:1;min-width:135px;font-size:13px;font-weight:600}
select{display:block;width:100%;margin-top:5px;border:1px solid #afc5ba;padding:9px;border-radius:7px;background:white;color:inherit;font:inherit}
#hand{min-width:245px}#signal{padding:14px;background:#e4f2e9;border-radius:10px;font-weight:600;margin:15px 0}
#signal.warn{background:#fff0c8;color:#714717}
.scroll{overflow:auto}table{border-collapse:collapse;font-variant-numeric:tabular-nums;width:100%;white-space:nowrap}
td,th{padding:9px;text-align:right;border-bottom:1px solid #e3e9e4}th{font-size:13px;color:#49645f}
td:first-child,th:first-child{text-align:left;position:sticky;left:0;background:white}
.active td{background:#ebf4ef}summary{cursor:pointer;font-weight:bold}
button{color:#154638;border:1px solid #a7c7b9;background:white;border-radius:6px;padding:6px 10px;cursor:pointer}
</style><main><header>BESTIA &nbsp; / &nbsp; V5.0<h1>At the table</h1><div id="run"></div></header>
<section><div class="filters">
<label>Mode<select id="mode"><option value="A">A · No exchange</option><option value="B">B · Exchange</option></select></label>
<label>Table behavior<select id="profile"><option value="usual">Usual pot</option><option value="high">High pot</option><option value="baseline">V4.7 baseline</option></select></label>
<label>My turn<select id="pos"></select></label><label>Already declared<select id="prior"></select></label>
<label>Hand class<select id="hand"></select></label></div>
<p id="sample"></p><div id="signal"></div>
<div class="scroll"><table id="actions"></table></div>
<p>EV is per deal in pot units. Bestia risk and mean tricks are conditional on playing. Active includes accepted redeals. Changed counts actual exchanges.</p>
<div id="delta"></div></section>
<section><h2>How does the table change the outcome?</h2>
<p>Same hand, position and mode. Each profile may produce different public histories. Select a row to inspect it.</p>
<div class="scroll"><table id="compare"></table></div></section>
<section><h2>Tricks when active</h2><div class="scroll"><table id="tricks"></table></div></section>
<details><summary>Assumptions and uncertainty</summary>
<p>Baseline declares with any trump or Asso and requests a redeal 50% of the time when eligible. Usual and high are hypothetical scenarios. High changes opponent behavior only. Payouts remain normalized. Dealer acts last. Seat numbers here refer to declaration order.</p>
<div class="scroll"><table id="assume"></table></div>
<p>Trump Asso or three trumps always declare. Strong means trump Tre or two trumps led by Fante or better. Middle means a lone Fante, Cavallo or Re. Weak means a lone Quattro through Sette. A side Asso takes priority over these bands. Crowded starts at four prior declarations.</p>
<p id="draw"></p>
<p>Fold is permanent. Redeal requests new cards whenever possible. Exchange means H3, up to two low non-trumps below Fante. Comparisons use the same deals within a row. Positive gaps favor the first named action. SE is one standard error.</p>
<p>Exploratory screen only. A side leads if one of its actions beats both opposing actions by over 1.96 paired SE with positive SE and at least 100 deals. No multiple-testing correction or independent validation of a selected policy. Sparse or constant outcomes can be misleading. A dash means unavailable. Class results pool compatible indicators and lower cards.</p></details></main>
<script>
const [m,data]=__DATA__;
const $=id=>document.getElementById(id),v=id=>$(id).value,p=x=>x==null?"—":(x*100).toFixed(1)+"%";
const names={fold:"Fold",redeal:"Pass & redeal",keep:"Declare & keep",exchange:"Declare & exchange"};
const profiles={usual:"Usual",high:"High",baseline:"Baseline"};
const header=a=>"<tr>"+a.map(x=>"<th>"+x+"</th>").join("")+"</tr>";
const row=(a,active=false)=>'<tr class="'+(active?'active':'')+'">'+a.map(x=>"<td>"+x+"</td>").join("")+"</tr>";
const label=h=>h.replace(/^t(\d)_high_(\w+)_asso(\d)_tre(\d)$/,"$1 trump · $2 · side Asso $3 · Tre $4");
const hands=[...new Set(data.map(r=>r.hand))].sort();
for(const h of hands)$("hand").add(new Option(label(h),h));
if(hands.includes("t1_high_tre_asso1_tre0"))$("hand").value="t1_high_tre_asso1_tre0";
for(const i of m.positions)$("pos").add(new Option(i+(i===m.table?" · dealer":""),i));
$("pos").value=m.positions.at(-1);
$("run").textContent=m.table+" players · "+m.trials+" deals per position and hand · "+(m.cards?m.cards.slice(0,3).join(", ")+" · Indicator "+m.cards[3]:"Pooled classes")+" · Simulated";
function gap(r,a,b){const x=r.pairs[a+"-"+b];if(x)return x;const [d,s]=r.pairs[b+"-"+a];return [-d,s]}
function verdict(r){
 if(!r||r.size<100)return "Small sample";
 const call=r.mode==="A"?["keep"]:["keep","exchange"],pass=["fold","redeal"];
 const beats=(a,b)=>{const [d,s]=gap(r,a,b);return s>0&&d>1.96*s};
 const wins=(a,b)=>a.some(x=>b.every(y=>beats(x,y)));
 return wins(call,pass)?"Declare":wins(pass,call)?"Pass":"Uncertain";
}
function update(){
 const list=data.filter(r=>r.position===+v("pos")&&r.hand===v("hand")&&r.mode===v("mode"));
 const old=v("prior");$("prior").replaceChildren(new Option("All histories","all"));
 for(let i=0;i<+v("pos");i++)$("prior").add(new Option(i,i));
 if(old==="all"||old!==""&&+old<+v("pos"))$("prior").value=old;
 const find=(s,b)=>list.find(r=>r.profile===s&&r.prior===b);
 const r=find(v("profile"),v("prior"));
 $("compare").innerHTML=header(["Scenario","Prior","Deals","Keep EV","Exchange EV","Redeal EV","Decision"])+Object.keys(profiles).map(s=>list.filter(x=>x.profile===s).sort((a,b)=>(a.prior==="all"?-1:+a.prior)-(b.prior==="all"?-1:+b.prior)).map(x=>row(['<button data-s="'+s+'" data-b="'+x.prior+'">'+profiles[s]+'</button>',x.prior,x.size,p(x.actions.keep.ev),p(x.actions.exchange?.ev),p(x.actions.redeal.ev),verdict(x)],x===r)).join("")).join("");
 $("sample").textContent=(r?.size||0)+" of "+m.trials+" deals in this group. "+(v("prior")==="all"?"Before observing declarations.":"Conditioned on the count observed before your turn.");
 $("actions").innerHTML=$("tricks").innerHTML=$("delta").textContent="";
 const sign=verdict(r);$("signal").className=["Declare","Pass"].includes(sign)?"":"warn";
 $("signal").textContent=r?"Initial decision · "+sign:"No matching deals. Try all histories.";
 if(!r)return;
 const items=Object.entries(r.actions);
 $("actions").innerHTML=header(["Action","EV","EV SE","Active","Bestia","Mean tricks","Changed"])+items.map(([a,x])=>row([names[a],p(x.ev),p(x.se),p(x.active/r.size),p(x.risk),x.tricks?.toFixed(2)??"—",a==="exchange"?p(x.changed/r.size):"—"])).join("");
 $("tricks").innerHTML=header(["Action","Active","0","1","2","3"])+items.map(([a,x])=>row([names[a],x.active,...x.counts.map(n=>x.active?p(n/x.active):"—")])).join("");
 const info=(a,b)=>{const [d,s]=gap(r,a,b);return names[a]+" vs "+names[b]+": "+(100*d).toFixed(2)+" pp (paired SE "+(s==null?"—":(100*s).toFixed(2))+")"};
 $("delta").textContent=info("redeal","fold")+(r.mode==="B"?" · "+(r.actions.exchange.changed?info("exchange","keep"):"H3 changed no cards in this sample."):"");
}
$("compare").onclick=e=>{const b=e.target.closest("button");if(b){$("profile").value=b.dataset.s;$("prior").value=b.dataset.b;update();$("signal").scrollIntoView({block:"center"})}};
$("assume").innerHTML=header(["Assumption","Side Asso","Strong","Two low","Middle","Weak","Lone Due","No trump"])+Object.entries(m.assumptions).map(([k,o])=>["open","crowded"].map(t=>row([profiles[k]+" · "+t,...o[t].map(p)])).join("")).join("");
$("draw").textContent="Redeal given 1 / 2 / 3 / 4+ declarers: "+Object.entries(m.assumptions).map(([k,o])=>profiles[k]+" "+o.redeal.map(p).join(" / ")).join(" · ");
document.querySelectorAll("select").forEach(s=>s.onchange=update);update();
</script></html>"""
