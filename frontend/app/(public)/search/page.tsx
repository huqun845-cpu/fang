'use client';
import {useState} from 'react';
import {useRouter} from 'next/navigation';
import {MapPin, ShieldCheck, SlidersHorizontal} from 'lucide-react';
import {CITY_OPTIONS} from '@/lib/search/criteria';

export default function SearchPage() {
  const router = useRouter();
  const [city, setCity] = useState('kl');
  const [deal, setDeal] = useState('rent');
  const [propertyType, setPropertyType] = useState('any');
  const [minPrice, setMinPrice] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [bedrooms, setBedrooms] = useState('');
  const [keyword, setKeyword] = useState('');
  const [deep, setDeep] = useState(false);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const q = new URLSearchParams({city, deal, property_type: propertyType});
    const digits = (v: string) => v.replace(/[^\d]/g, '');
    if (digits(minPrice)) q.set('min_price', digits(minPrice));
    if (digits(maxPrice)) q.set('max_price', digits(maxPrice));
    if (bedrooms) q.set('bedrooms', bedrooms);
    if (keyword.trim()) q.set('keyword', keyword.trim());
    if (deep) q.set('deep', 'true');
    router.push(`/search/results?${q.toString()}`);
  }

  return <>
    <section className="hero">
      <span className="badge badge-blue">实时房源 · 原始出处</span>
      <h1>在马来西亚找到合适的房子。</h1>
      <p>一次搜索 PropertyGuru、iProperty、Mudah、EdgeProp、Speedhome 和 iBilik，按你的预算和房型筛选。</p>
      <form className="search-panel search-panel-wide" onSubmit={submit}>
        <div className="field"><label htmlFor="city">城市</label>
          <select id="city" value={city} onChange={e => setCity(e.target.value)}>
            {CITY_OPTIONS.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}
          </select></div>
        <div className="field"><label htmlFor="deal">租房还是买房</label>
          <select id="deal" value={deal} onChange={e => setDeal(e.target.value)}>
            <option value="rent">租房</option><option value="buy">买房</option>
          </select></div>
        <div className="field"><label htmlFor="ptype">房屋类型</label>
          <select id="ptype" value={propertyType} onChange={e => setPropertyType(e.target.value)}>
            <option value="any">不限</option><option value="condo">公寓</option>
            <option value="landed">有地房产</option><option value="room">单间</option>
          </select></div>
        <div className="field"><label htmlFor="beds">卧室数</label>
          <select id="beds" value={bedrooms} onChange={e => setBedrooms(e.target.value)}>
            <option value="">不限</option>{[1, 2, 3, 4].map(n => <option key={n} value={n}>{n} 房及以上</option>)}
          </select></div>
        <div className="field"><label htmlFor="min">最低价（RM）</label>
          <input id="min" inputMode="numeric" placeholder="不限" value={minPrice} onChange={e => setMinPrice(e.target.value)}/></div>
        <div className="field"><label htmlFor="max">最高价（RM）</label>
          <input id="max" inputMode="numeric" placeholder="不限" value={maxPrice} onChange={e => setMaxPrice(e.target.value)}/></div>
        <div className="field"><label htmlFor="kw">区域或楼盘</label>
          <input id="kw" placeholder="例如 蕉赖、武吉加里尔、Cheras" value={keyword} onChange={e => setKeyword(e.target.value)}/></div>
        <button className="btn" type="submit">搜索房源</button>
        <label className="deep-toggle"><input type="checkbox" checked={deep} onChange={e => setDeep(e.target.checked)}/> 深度搜索（主要网站各读两页）</label>
      </form>
    </section>
    <section className="public-content" id="how-it-works">
      <div className="feature-grid">
        <div className="feature"><MapPin color="#315efb"/><h3>多个网站一起搜</h3><p>一次搜索读取马来西亚主要房产网站，并合并重复房源。</p></div>
        <div className="feature"><ShieldCheck color="#16865b"/><h3>采集到的，不等于核实过</h3><p>结果是各网站此刻显示的内容。决定之前请先向发布者确认房子还在。</p></div>
        <div className="feature"><SlidersHorizontal color="#315efb"/><h3>放在一起比</h3><p>每平方尺价格、房型、家具和原帖链接一目了然。</p></div>
      </div>
      <p style={{marginTop: 36, color: '#8a96a8', fontSize: 11}}>只显示从各网站实时读取的房源，没有示例房源，也没有编造的价格。</p>
    </section>
  </>;
}
