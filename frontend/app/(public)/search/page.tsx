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
      <span className="badge badge-blue">LIVE LISTINGS. ORIGINAL SOURCES.</span>
      <h1>Find the right home in Malaysia.</h1>
      <p>Search PropertyGuru, iProperty, Mudah, EdgeProp, Speedhome and iBilik at once, filtered to your budget and layout.</p>
      <form className="search-panel search-panel-wide" onSubmit={submit}>
        <div className="field"><label htmlFor="city">CITY</label>
          <select id="city" value={city} onChange={e => setCity(e.target.value)}>
            {CITY_OPTIONS.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}
          </select></div>
        <div className="field"><label htmlFor="deal">RENT OR BUY</label>
          <select id="deal" value={deal} onChange={e => setDeal(e.target.value)}>
            <option value="rent">Rent</option><option value="buy">Buy</option>
          </select></div>
        <div className="field"><label htmlFor="ptype">PROPERTY TYPE</label>
          <select id="ptype" value={propertyType} onChange={e => setPropertyType(e.target.value)}>
            <option value="any">Any</option><option value="condo">Condo / apartment</option>
            <option value="landed">Landed house</option><option value="room">Room</option>
          </select></div>
        <div className="field"><label htmlFor="beds">BEDROOMS</label>
          <select id="beds" value={bedrooms} onChange={e => setBedrooms(e.target.value)}>
            <option value="">Any</option>{[1, 2, 3, 4].map(n => <option key={n} value={n}>{n}+</option>)}
          </select></div>
        <div className="field"><label htmlFor="min">MIN PRICE (RM)</label>
          <input id="min" inputMode="numeric" placeholder="No min" value={minPrice} onChange={e => setMinPrice(e.target.value)}/></div>
        <div className="field"><label htmlFor="max">MAX PRICE (RM)</label>
          <input id="max" inputMode="numeric" placeholder="No max" value={maxPrice} onChange={e => setMaxPrice(e.target.value)}/></div>
        <div className="field"><label htmlFor="kw">AREA OR BUILDING</label>
          <input id="kw" placeholder="e.g. Cheras, Bukit Jalil" value={keyword} onChange={e => setKeyword(e.target.value)}/></div>
        <button className="btn" type="submit">Search listings</button>
        <label className="deep-toggle"><input type="checkbox" checked={deep} onChange={e => setDeep(e.target.checked)}/> Deep search (two pages from the main portals)</label>
      </form>
    </section>
    <section className="public-content" id="how-it-works">
      <div className="feature-grid">
        <div className="feature"><MapPin color="#315efb"/><h3>Search across portals</h3><p>One search reads the major Malaysian property portals and merges duplicates.</p></div>
        <div className="feature"><ShieldCheck color="#16865b"/><h3>Discovered, not verified</h3><p>Results are what each portal shows right now. Confirm availability with the advertiser before you commit.</p></div>
        <div className="feature"><SlidersHorizontal color="#315efb"/><h3>Compare with confidence</h3><p>See price per square foot, layout, furnishing and the original listing link side by side.</p></div>
      </div>
      <p style={{marginTop: 36, color: '#8a96a8', fontSize: 11}}>Only listings read live from the portals are shown. No sample listings or invented prices.</p>
    </section>
  </>;
}
