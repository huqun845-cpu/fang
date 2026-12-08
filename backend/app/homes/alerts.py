"""Rent and buy alerts: new listings and price cuts that match a watch, and sites that broke."""
from collections import defaultdict
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.homes.models import HomeAlert, HomeListing, HomeWatch

MAX_ITEMS = 10
DEAL_ZH = {"rent": "长租", "buy": "买房"}


def matches(rec: HomeListing, w: HomeWatch) -> bool:
    if rec.city != w.city or rec.deal != w.deal:
        return False
    if w.bedrooms and (rec.bedrooms is None or rec.bedrooms < w.bedrooms):
        return False
    if w.min_price and rec.price < w.min_price:
        return False
    if w.max_price and rec.price > w.max_price:
        return False
    if w.keyword:
        hay = f"{rec.name} {rec.title} {rec.area}".lower()
        if not any(k.strip().lower() in hay for k in w.keyword.replace("，", ",").split(",") if k.strip()):
            return False
    return True


def evaluate_watches(db: Session, sweep_id: int, new: list[str], drops: list[tuple[str, int, int]]
                     ) -> list[HomeAlert]:
    watches = db.scalars(select(HomeWatch).where(HomeWatch.active.is_(True))).all()
    if not watches or not (new or drops):
        return []
    keys = set(new) | {k for k, _, _ in drops}
    recs = {r.key: r for r in db.scalars(select(HomeListing).where(HomeListing.key.in_(keys)))}
    out = []
    for w in watches:
        if w.notify_new:
            out += [HomeAlert(watch_id=w.id, sweep_id=sweep_id, kind="new", key=k,
                              new_price=recs[k].price)
                    for k in new if k in recs and matches(recs[k], w)]
        if w.notify_drop:
            for k, old, price in drops:
                if k in recs and matches(recs[k], w) and (old - price) / old * 100 >= (w.drop_pct or 0):
                    out.append(HomeAlert(watch_id=w.id, sweep_id=sweep_id, kind="drop", key=k,
                                         old_price=old, new_price=price))
    return out


def money(v: int | None) -> str:
    return f"RM{v:,}" if v is not None else "?"


def format_message(title: str, alerts: list[HomeAlert], recs: dict[str, HomeListing]) -> str:
    lines = [f"<b>{escape(title)}</b>"]
    for a in alerts[:MAX_ITEMS]:
        if a.kind == "health":
            lines.append(f"⚠️ {escape(a.note)}")
            continue
        r = recs.get(a.key)
        if not r:
            continue
        beds = f"{r.bedrooms}房 " if r.bedrooms else ""
        size = f"{int(r.size_sqft)}尺 " if r.size_sqft else ""
        if a.kind == "drop":
            head = f"⬇️ 降价 {money(a.old_price)} → {money(a.new_price)}"
        else:
            head = f"🆕 新房源 {money(a.new_price)}"
        lines.append(f'{head}\n{beds}{size}<a href="{escape(r.url, quote=True)}">'
                     f"{escape(r.name or r.title)[:80]}</a> · {escape(r.source)}")
    if len(alerts) > MAX_ITEMS:
        lines.append(f"还有 {len(alerts) - MAX_ITEMS} 条，到网页里看全部。")
    return "\n\n".join(lines)


async def send_alerts(db: Session, alerts: list[HomeAlert], send) -> None:
    by_watch: dict[int | None, list[HomeAlert]] = defaultdict(list)
    for a in alerts:
        by_watch[a.watch_id].append(a)
    keys = {a.key for a in alerts if a.kind != "health"}
    recs = {r.key: r for r in db.scalars(select(HomeListing).where(HomeListing.key.in_(keys)))} if keys else {}
    for watch_id, group in by_watch.items():
        if watch_id is None:
            title = "采集异常"
        else:
            w = db.get(HomeWatch, watch_id)
            title = f"{DEAL_ZH.get(w.deal, '')}提醒：{w.name or w.city}" if w else "房源提醒"
        err = await send(format_message(title, group, recs))
        for a in group:
            a.sent, a.send_error = not err, err
