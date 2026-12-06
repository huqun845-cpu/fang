"""Export collected stays to Excel (with photos) and a standalone HTML gallery."""
import html
import io
import json

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.stays.models import Stay

PLATFORM_LABEL = {"booking": "Booking.com", "airbnb": "Airbnb", "agoda": "Agoda"}


def _sheet_name(beds: int | None) -> str:
    if beds is None:
        return "房数未知"
    return "4房及以上" if beds >= 4 else f"{beds}房" if beds else "开间"


def to_xlsx(stays: list[Stay], check_outs: list[str], check_in: str) -> bytes:
    wb = Workbook()
    notes = wb.active
    notes.title = "说明"
    for row in [
        ["吉隆坡日租（整套）全网汇总", ""],
        ["入住", check_in],
        ["退房", "、".join(check_outs)],
        ["房源数", len(stays)],
        ["平台", "Booking.com、Airbnb、Agoda"],
        ["价格", "人民币以外均为马币 MYR，已含平台列出的税费；每晚价 = 总价 ÷ 晚数"],
        ["离站距离", "到最近的 LRT、MRT、单轨站的直线距离；步行分钟按直线 × 1.3 ÷ 80 米/分钟估算"],
        ["同楼比价", "不同平台在同一栋楼、同样房数的房源归为一组，组内最便宜的标“最便宜”。同楼不一定是同一套。"],
        ["照片", "照片列用 =IMAGE() 公式，需要 Excel 365 或 WPS 新版才能显示"],
    ]:
        notes.append(row)
    notes.column_dimensions["A"].width = 14
    notes.column_dimensions["B"].width = 90
    notes["A1"].font = Font(bold=True, size=14)

    head = ["照片", "平台", "名称", "房", "床", "卫"]
    for c in check_outs:
        head += [f"{c[5:]}退房 每晚", f"{c[5:]}退房 总价"]
    head += ["最近车站", "线路", "距离(米)", "步行(分)", "评分/10", "评价数", "免费取消",
             "无需预付", "同楼其他平台", "同楼最便宜", "标签", "区域/地址", "链接"]
    by_sheet: dict[str, list[Stay]] = {}
    for s in stays:
        by_sheet.setdefault(_sheet_name(s.bedrooms), []).append(s)
    order = ["开间", "1房", "2房", "3房", "4房及以上", "房数未知"]
    fill = PatternFill("solid", fgColor="E8EEFF")
    for name in sorted(by_sheet, key=lambda n: order.index(n) if n in order else 99):
        ws = wb.create_sheet(name)
        ws.append(head)
        for cell in ws[1]:
            cell.font, cell.fill = Font(bold=True), fill
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        rows = sorted(by_sheet[name], key=lambda s: min(p.per_night for p in s.prices.values()))
        for s in rows:
            photo = f'=IMAGE("{s.photos[0]}")' if s.photos and '"' not in s.photos[0] else ""
            row = [photo, PLATFORM_LABEL[s.platform], s.name, s.bedrooms, s.beds, s.bathrooms]
            for c in check_outs:
                p = s.prices.get(c)
                row += [round(p.per_night) if p else None, round(p.total) if p else None]
            others = [PLATFORM_LABEL[p] for p in s.group_platforms if p != s.platform] if s.group else []
            row += [s.station, s.station_line, s.station_m, s.walk_min, s.rating, s.reviews,
                    _yes(s.free_cancellation), _yes(s.no_prepayment), "、".join(others),
                    ("最便宜" if s.cheapest_in_group else "") if s.group else "",
                    "、".join(s.tags), s.address or s.area, s.url]
            ws.append(row)
            ws.row_dimensions[ws.max_row].height = 75
            link = ws.cell(row=ws.max_row, column=len(row))
            link.hyperlink, link.style = s.url, "Hyperlink"
        widths = [16, 11, 42, 5, 5, 5] + [11, 11] * len(check_outs) + [20, 9, 9, 8, 8, 8, 8, 8, 16, 10, 24, 30, 40]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "C2"
        ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _yes(v: bool | None) -> str:
    return "" if v is None else ("是" if v else "否")


def to_html(stays: list[Stay], check_outs: list[str], check_in: str) -> str:
    """A single self-contained page: photos load straight from the platforms."""
    data = [{
        "p": s.platform, "n": s.name, "u": s.url, "b": s.bedrooms, "bd": s.beds, "ba": s.bathrooms,
        "ph": s.photos[:8], "st": s.station, "ln": s.station_line, "m": s.station_m, "w": s.walk_min,
        "r": s.rating, "rc": s.reviews, "fc": s.free_cancellation, "np": s.no_prepayment,
        "t": s.tags[:4], "a": s.address or s.area, "g": s.group, "c": s.cheapest_in_group,
        "gp": s.group_platforms,
        "pr": {c: [round(p.per_night), round(p.total), p.url] for c, p in s.prices.items()},
    } for s in stays]
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    title = f"吉隆坡日租 {check_in} 入住"
    return (_PAGE.replace("__TITLE__", html.escape(title))
            .replace("__CHECKOUTS__", json.dumps(check_outs))
            .replace("__DATA__", payload))


_PAGE = """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>__TITLE__</title>
<style>
body{margin:0;font-family:system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;background:#f5f7fb;color:#18213a}
header{padding:18px 20px 6px}h1{font-size:22px;margin:0 0 4px}.sub{color:#5b6787;font-size:14px}
.bar{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid #e3e8f2;padding:10px 20px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.bar select,.bar input{padding:7px 9px;border:1px solid #cfd6e4;border-radius:8px;font-size:14px;background:#fff}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:16px;padding:16px 20px}
.card{background:#fff;border:1px solid #e3e8f2;border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.ph{position:relative;aspect-ratio:4/3;background:#dde3ee}.ph img{width:100%;height:100%;object-fit:cover;display:block}
.nav{position:absolute;top:50%;transform:translateY(-50%);border:0;background:#0008;color:#fff;width:30px;height:30px;border-radius:50%;cursor:pointer}
.nav.l{left:8px}.nav.r{right:8px}.cnt{position:absolute;right:8px;bottom:8px;background:#0009;color:#fff;font-size:12px;padding:2px 7px;border-radius:10px}
.pl{position:absolute;left:8px;top:8px;color:#fff;font-size:12px;font-weight:600;padding:3px 8px;border-radius:6px}
.booking{background:#003b95}.airbnb{background:#e0484e}.agoda{background:#5a2d91}
.body{padding:12px 14px;display:flex;flex-direction:column;gap:6px;flex:1}.nm{font-weight:600;font-size:15px;line-height:1.35}
.meta{font-size:13px;color:#5b6787}.price{display:flex;gap:12px;flex-wrap:wrap}.price b{font-size:18px;color:#315efb}
.tags{display:flex;gap:5px;flex-wrap:wrap}.tag{font-size:11px;background:#eef2fb;color:#3a4a73;padding:2px 7px;border-radius:10px}
.best{background:#e5f7ec;color:#137a3c}.go{margin-top:auto;display:flex;gap:8px;flex-wrap:wrap}.go a{font-size:13px;color:#315efb;text-decoration:none;font-weight:600}
.more{display:block;margin:6px auto 30px;padding:10px 26px;border:1px solid #315efb;color:#315efb;background:#fff;border-radius:8px;font-size:15px;cursor:pointer}
@media(max-width:600px){.bar{position:static}}
</style></head><body>
<header><h1>__TITLE__</h1><div class="sub" id="sum"></div></header>
<div class="bar">
<select id="co"></select>
<select id="bd"><option value="">全部房数</option><option value="2">2 房</option><option value="3">3 房</option><option value="4">4 房以上</option></select>
<select id="pf"><option value="">全部平台</option><option value="booking">Booking</option><option value="airbnb">Airbnb</option><option value="agoda">Agoda</option></select>
<select id="dm"><option value="300">离站 300 米内</option><option value="500">500 米内</option><option value="800" selected>800 米内</option><option value="1500">1.5 公里内</option><option value="99999">不限</option></select>
<input id="mx" type="number" placeholder="每晚最高 RM" style="width:120px">
<select id="so"><option value="price">价格从低到高</option><option value="value">性价比</option><option value="distance">离站最近</option><option value="rating">评分最高</option></select>
<label style="font-size:14px"><input type="checkbox" id="ch"> 同楼只看最便宜</label>
<input id="q" placeholder="搜楼名或车站" style="flex:1;min-width:140px">
</div>
<div class="grid" id="grid"></div><button class="more" id="more">显示更多</button>
<script>
const D=__DATA__,CO=__CHECKOUTS__,L={booking:"Booking",airbnb:"Airbnb",agoda:"Agoda"};
const $=id=>document.getElementById(id);let shown=60,list=[];
CO.forEach(c=>{const o=document.createElement("option");o.value=c;o.textContent=c.slice(5)+" 退房";$("co").appendChild(o)});
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const safe=u=>/^https:\\/\\//.test(u||"")?u:"#";
function run(){const co=$("co").value,bd=+$("bd").value,pf=$("pf").value,dm=+$("dm").value,mx=+$("mx").value,q=$("q").value.trim().toLowerCase(),ch=$("ch").checked;
list=D.filter(x=>x.pr[co]&&(!bd||Math.min(x.b??-1,4)===bd)&&(!pf||x.p===pf)&&(x.m??1e9)<=dm&&(!mx||x.pr[co][0]<=mx)&&(!ch||!x.g||x.c)&&(!q||(x.n+" "+x.st+" "+x.a).toLowerCase().includes(q)));
const k=$("so").value,n=x=>x.pr[co][0];
list.sort(k==="distance"?(a,b)=>(a.m-b.m)||n(a)-n(b):k==="rating"?(a,b)=>(b.r||0)-(a.r||0)||n(a)-n(b):k==="value"?(a,b)=>v(a)-v(b):(a,b)=>n(a)-n(b));
function v(x){return n(x)/Math.pow(Math.max(.5,(x.r||7)/10),2)*(1+(x.m||800)/2000)}
shown=60;draw();}
function draw(){const co=$("co").value;$("sum").textContent=`共 ${D.length} 套整套房源，符合条件 ${list.length} 套 · 价格为马币，含平台列出的税费`;
$("grid").innerHTML=list.slice(0,shown).map((x,i)=>{const p=x.pr[co];const others=CO.filter(c=>c!==co&&x.pr[c]).map(c=>`${c.slice(5)}退房 RM${x.pr[c][0]}/晚`).join(" · ");
const tags=[x.fc?"免费取消":"",x.np?"无需预付":"",...x.t].filter(Boolean).map(t=>`<span class="tag">${esc(t)}</span>`).join("")+(x.g?`<span class="tag ${x.c?"best":""}">同楼在 ${x.gp.map(g=>L[g]).join("/")}${x.c?" · 最便宜":""}</span>`:"");
return `<div class="card"><div class="ph" data-i="${i}" data-k="0"><img loading="lazy" referrerpolicy="no-referrer" src="${esc(safe(x.ph[0]))}" alt="">${x.ph.length>1?`<button class="nav l">‹</button><button class="nav r">›</button><span class="cnt">1/${x.ph.length}</span>`:""}<span class="pl ${x.p}">${L[x.p]}</span></div>
<div class="body"><div class="nm">${esc(x.n)}</div><div class="meta">${x.b??"?"} 房${x.bd?` · ${x.bd} 床`:""}${x.ba?` · ${x.ba} 卫`:""} · ${esc(x.ln)} ${esc(x.st)} ${x.m} 米（步行约 ${x.w} 分）</div>
<div class="price"><span><b>RM ${p[0]}</b>/晚</span><span class="meta">共 RM ${p[1]}</span>${x.r?`<span class="meta">评分 ${x.r}/10${x.rc?` (${x.rc})`:""}</span>`:""}</div>
${others?`<div class="meta">${others}</div>`:""}<div class="tags">${tags}</div><div class="meta">${esc(x.a)}</div>
<div class="go"><a target="_blank" rel="noopener" href="${esc(safe(p[2]))}">去 ${L[x.p]} 预订 ›</a></div></div></div>`}).join("");
$("more").style.display=list.length>shown?"block":"none";}
$("grid").addEventListener("click",e=>{const b=e.target.closest(".nav");if(!b)return;const ph=b.parentElement,x=list[+ph.dataset.i];let k=(+ph.dataset.k+(b.classList.contains("r")?1:-1)+x.ph.length)%x.ph.length;ph.dataset.k=k;ph.querySelector("img").src=safe(x.ph[k]);ph.querySelector(".cnt").textContent=`${k+1}/${x.ph.length}`;});
["co","bd","pf","dm","mx","so","ch","q"].forEach(id=>$(id).addEventListener("input",run));$("more").onclick=()=>{shown+=60;draw()};run();
</script></body></html>"""
