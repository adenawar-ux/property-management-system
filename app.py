# -*- coding: utf-8 -*-
"""종합 자산 포트폴리오 — 개인 웹 대시보드 서버
엑셀(종합자산포트폴리오.xlsx)을 매 요청마다 새로 읽어 대시보드를 보여줍니다.
실행:  python3 app.py   →  브라우저에서 http://localhost:8000
같은 집 네트워크의 폰/태블릿에서는 화면에 표시되는 http://<PC주소>:8000 으로 접속.
"""
import json, os, socket, sys, webbrowser, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import openpyxl
except ImportError:
    sys.exit("openpyxl 이 필요합니다.  터미널에서:  python3 -m pip install --user openpyxl")

HERE = os.path.dirname(os.path.abspath(__file__))
XLSX = os.path.join(HERE, "종합자산포트폴리오.xlsx")
PORT = 8000

# (표시명, 시트명, 유형)
ACCOUNTS = [
    ("연금계좌 A", "연금계좌A", "개인연금"),
    ("연금계좌 B", "연금계좌B", "개인연금"),
    ("IRP계좌 A", "IRP계좌A", "IRP"),
    ("IRP계좌 B", "IRP계좌B", "IRP"),
    ("주식계좌 A", "주식계좌A", "주식"),
    ("ISA계좌", "ISA계좌", "주식"),
    ("해외주식", "해외주식계좌", "주식"),
]
TYPE_COLOR = {"개인연금": "#1D9E75", "IRP": "#534AB7", "주식": "#EF9F27"}
DATA_START, DATA_END, GOAL_CELL = 7, 31, "B4"


def num(v):
    return v if isinstance(v, (int, float)) else 0


def read_data():
    """엑셀을 새로 읽어 원금/평가금액을 직접 합산(수식 캐시에 의존하지 않음)."""
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    accounts = []
    for disp, sheet, typ in ACCOUNTS:
        ws = wb[sheet]
        principal = sum(num(ws.cell(r, 2).value) for r in range(DATA_START, DATA_END + 1))
        value = sum(num(ws.cell(r, 3).value) for r in range(DATA_START, DATA_END + 1))
        goal = num(ws[GOAL_CELL].value)
        accounts.append({"name": disp, "type": typ, "color": TYPE_COLOR[typ],
                         "principal": principal, "value": value, "goal": goal})

    # 주간 히스토리
    history = []
    if "주간 히스토리" in wb.sheetnames:
        hs = wb["주간 히스토리"]
        r = 6
        while True:
            d = hs.cell(r, 1).value
            if d in (None, ""):
                break
            tp = sum(num(hs.cell(r, c).value) for c in range(2, 16, 2))   # 원금 (B,D,F,H,J,L,N)
            tv = sum(num(hs.cell(r, c).value) for c in range(3, 17, 2))   # 평가 (C,E,G,I,K,M,O)
            if isinstance(d, (datetime.date, datetime.datetime)):
                label = d.strftime("%Y-%m-%d")
            else:
                label = str(d)
            history.append({"date": label, "principal": tp, "value": tv,
                            "ret": (tv - tp) / tp if tp else 0})
            r += 1
    wb.close()
    return accounts, history


def build_page():
    accounts, history = read_data()
    tot_p = sum(a["principal"] for a in accounts)
    tot_v = sum(a["value"] for a in accounts)
    tot_goal = sum(a["goal"] for a in accounts)
    payload = {
        "accounts": accounts, "history": history,
        "totP": tot_p, "totV": tot_v, "totGain": tot_v - tot_p,
        "totRet": (tot_v - tot_p) / tot_p if tot_p else 0,
        "goalPct": tot_v / tot_goal if tot_goal else 0,
        "updated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return HTML.replace("__DATA__", json.dumps(payload, ensure_ascii=False))


HTML = r"""<!DOCTYPE html><html lang="ko"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>종합 자산 포트폴리오</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<style>
:root{--bg:#f6f7f9;--card:#fff;--line:#e6e8ec;--t1:#1a1c1e;--t2:#6b7280;--t3:#9aa1ab;--pos:#0f8a5f;--neg:#c0392b;--accent:#185fa5}
@media(prefers-color-scheme:dark){:root{--bg:#15171a;--card:#1f2226;--line:#2c3036;--t1:#f1f3f5;--t2:#9aa1ab;--t3:#6b7280;--pos:#3fb985;--neg:#e7625f;--accent:#5b9be0}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--t1);font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Malgun Gothic",sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1080px;margin:0 auto;padding:24px 18px 60px}
.top{display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:8px;margin-bottom:22px}
h1{font-size:22px;font-weight:600;margin:0}
.sub{font-size:13px;color:var(--t2)}
.refresh{font-size:13px;color:var(--accent);text-decoration:none;border:1px solid var(--line);padding:6px 12px;border-radius:8px;background:var(--card)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:24px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.kpi .l{font-size:13px;color:var(--t2);margin-bottom:6px}
.kpi .v{font-size:22px;font-weight:600}
.bar{height:6px;background:var(--line);border-radius:3px;margin-top:10px;overflow:hidden}
.bar>i{display:block;height:100%;background:var(--accent)}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-bottom:24px}
@media(max-width:680px){.grid2{grid-template-columns:1fr}}
.panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.panel h2{font-size:15px;font-weight:600;margin:0 0 12px}
.legend{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;color:var(--t2);margin-bottom:10px}
.legend span{display:flex;align-items:center;gap:5px}.dot{width:10px;height:10px;border-radius:2px}
.cv{position:relative;width:100%;height:210px}
.row{display:flex;align-items:center;gap:12px;padding:11px 14px;background:var(--card);border:1px solid var(--line);border-radius:10px;margin-bottom:8px}
.row .nm{font-size:14px;font-weight:600}.row .ty{font-size:11px;color:var(--t3);font-weight:400;margin-left:4px}
.row .pr{height:4px;background:var(--line);border-radius:2px;margin-top:6px;overflow:hidden}.row .pr>i{display:block;height:100%}
.row .amt{font-size:14px;font-weight:600;text-align:right}.row .gn{font-size:12px;text-align:right}
.pos{color:var(--pos)}.neg{color:var(--neg)}
.muted{color:var(--t3);font-size:13px;text-align:center;padding:20px}
</style></head><body><div class="wrap">
<div class="top"><div><h1>💼 종합 자산 포트폴리오</h1><div class="sub" id="upd"></div></div>
<a class="refresh" href="javascript:location.reload()">↻ 새로고침</a></div>
<div class="kpis" id="kpis"></div>
<div class="grid2">
 <div class="panel"><h2>유형별 자산 비중</h2><div class="legend" id="pieLeg"></div><div class="cv"><canvas id="pie"></canvas></div></div>
 <div class="panel"><h2>계좌별 수익률</h2><div class="cv" style="height:240px"><canvas id="bar"></canvas></div></div>
</div>
<div class="panel" style="margin-bottom:24px"><h2>계좌별 상세</h2><div id="rows"></div></div>
<div class="grid2">
 <div class="panel"><h2>총 자산 추이</h2><div class="cv"><canvas id="trend"></canvas></div></div>
 <div class="panel"><h2>수익률 추이</h2><div class="cv"><canvas id="retc"></canvas></div></div>
</div>
</div>
<script>
const D=__DATA__;
const won=n=>'₩'+Math.round(n).toLocaleString();
const pct=n=>(n>=0?'+':'')+(n*100).toFixed(2)+'%';
document.getElementById('upd').textContent='엑셀 실시간 연동 · 갱신 '+D.updated;
const sign=v=>v>=0?'pos':'neg';
document.getElementById('kpis').innerHTML=[
 ['총 평가금액',won(D.totV),''],
 ['총 투자원금',won(D.totP),''],
 ['총 평가손익','<span class="'+sign(D.totGain)+'">'+(D.totGain>=0?'+':'')+won(D.totGain)+'</span>',''],
 ['총 수익률','<span class="'+sign(D.totRet)+'">'+pct(D.totRet)+'</span>',''],
 ['목표 진행률',(D.goalPct*100).toFixed(1)+'%','<div class="bar"><i style="width:'+Math.min(D.goalPct*100,100).toFixed(1)+'%"></i></div>']
].map(k=>'<div class="kpi"><div class="l">'+k[0]+'</div><div class="v">'+k[1]+'</div>'+k[2]+'</div>').join('');

// 유형 집계
const types={};D.accounts.forEach(a=>{const t=types[a.type]||(types[a.type]={v:0,c:a.color});t.v+=a.value;});
const tNames=Object.keys(types);
document.getElementById('pieLeg').innerHTML=tNames.map(t=>'<span><span class="dot" style="background:'+types[t].c+'"></span>'+t+' '+(types[t].v/D.totV*100).toFixed(1)+'%</span>').join('');
new Chart(pie,{type:'doughnut',data:{labels:tNames,datasets:[{data:tNames.map(t=>types[t].v),backgroundColor:tNames.map(t=>types[t].c),borderWidth:2,borderColor:'rgba(127,127,127,.15)'}]},options:{responsive:true,maintainAspectRatio:false,cutout:'62%',plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>c.label+': '+won(c.raw)}}}}});

// 계좌별 수익률 (값 있는 계좌만, 내림차순)
const ra=D.accounts.filter(a=>a.principal>0).map(a=>({n:a.name,r:(a.value-a.principal)/a.principal*100,c:a.color})).sort((x,y)=>y.r-x.r);
new Chart(bar,{type:'bar',data:{labels:ra.map(a=>a.n),datasets:[{data:ra.map(a=>+a.r.toFixed(2)),backgroundColor:ra.map(a=>a.c)}]},options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>c.raw+'%'}}},scales:{x:{ticks:{callback:v=>v+'%'}},y:{ticks:{autoSkip:false}}}}});

// 계좌 상세
document.getElementById('rows').innerHTML=D.accounts.map(a=>{
 const g=a.value-a.principal,r=a.principal?g/a.principal*100:0,w=D.totV?a.value/D.totV*100:0,s=sign(g);
 return '<div class="row"><span class="dot" style="background:'+a.color+'"></span>'+
 '<div style="flex:1;min-width:0"><div class="nm">'+a.name+'<span class="ty">'+a.type+'</span></div>'+
 '<div class="pr"><i style="width:'+w.toFixed(1)+'%;background:'+a.color+'"></i></div></div>'+
 '<div><div class="amt">'+won(a.value)+'</div><div class="gn '+s+'">'+(g>=0?'+':'')+won(g)+' · '+(g>=0?'+':'')+r.toFixed(1)+'%</div></div>'+
 '<div style="width:46px;text-align:right;color:var(--t2);font-size:13px">'+w.toFixed(1)+'%</div></div>';
}).join('');

// 추이
if(D.history.length){
 const L=D.history.map(h=>h.date);
 new Chart(trend,{type:'line',data:{labels:L,datasets:[
   {label:'평가금액',data:D.history.map(h=>h.value),borderColor:'#185fa5',backgroundColor:'rgba(24,95,165,.08)',fill:true,tension:.25},
   {label:'투자원금',data:D.history.map(h=>h.principal),borderColor:'#9aa1ab',borderDash:[5,4],tension:.25}
 ]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{position:'bottom',labels:{boxWidth:12}}},scales:{y:{ticks:{callback:v=>(v/1e6).toFixed(0)+'M'}}}}});
 new Chart(retc,{type:'line',data:{labels:L,datasets:[{label:'수익률',data:D.history.map(h=>+(h.ret*100).toFixed(2)),borderColor:'#0f8a5f',backgroundColor:'rgba(15,138,95,.08)',fill:true,tension:.25}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{y:{ticks:{callback:v=>v+'%'}}}}});
}else{
 trend.parentElement.innerHTML='<div class="muted">주간 히스토리 데이터가 없습니다</div>';
 retc.parentElement.innerHTML='<div class="muted">주간 히스토리 데이터가 없습니다</div>';
}
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_error(404); return
        try:
            body = build_page().encode("utf-8")
        except FileNotFoundError:
            body = f"<h2>엑셀 파일을 찾을 수 없습니다</h2><p>{XLSX}</p>".encode("utf-8")
        except Exception as e:
            body = f"<h2>오류</h2><pre>{e}</pre>".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close()
        return ip
    except Exception:
        return "127.0.0.1"


if __name__ == "__main__":
    ip = lan_ip()
    print("\n  💼  종합 자산 포트폴리오 웹 서버 실행 중")
    print("  ────────────────────────────────────────")
    print(f"   이 PC          :  http://localhost:{PORT}")
    print(f"   집 네트워크 기기:  http://{ip}:{PORT}")
    print("  ────────────────────────────────────────")
    print("   종료하려면 이 창에서 Ctrl + C\n")
    try:
        webbrowser.open(f"http://localhost:{PORT}")
    except Exception:
        pass
    try:
        ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\n  서버를 종료했습니다.")
