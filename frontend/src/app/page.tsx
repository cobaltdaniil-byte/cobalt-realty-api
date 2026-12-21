"use client";
import Link from "next/link";
import {FormEvent,useEffect,useState} from "react";
import {api,Listing,ListingPage,money} from "@/lib/api";
const sources=["Авито","Юла","ЦИАН","Домклик","Яндекс Недвижимость"];
const ru:Record<string,string>={apartment:"Квартира",house:"Дом",land:"Участок",commercial:"Коммерческая недвижимость",sale:"Продажа",rent:"Долгосрочная аренда",private_owner:"Собственник",agent:"Агент",agency:"Агентство",developer:"Застройщик",unknown:"Продавец не подтверждён"};
export default function Home(){const [city,setCity]=useState("");const [region,setRegion]=useState("");const [address,setAddress]=useState("");const [type,setType]=useState("apartment");const [deal,setDeal]=useState("sale");const [rooms,setRooms]=useState("");const [minPrice,setMinPrice]=useState("");const [maxPrice,setMaxPrice]=useState("");const [minArea,setMinArea]=useState("");const [maxArea,setMaxArea]=useState("");const [yearFrom,setYearFrom]=useState("");const [yearTo,setYearTo]=useState("");const [source,setSource]=useState("");const [seller,setSeller]=useState("");const [government,setGovernment]=useState(false);const [latitude,setLatitude]=useState("");const [longitude,setLongitude]=useState("");const [radius,setRadius]=useState("");const [page,setPage]=useState(0);const [data,setData]=useState<ListingPage|null>(null);const [busy,setBusy]=useState(false);const [error,setError]=useState("");const [favoriteIDs,setFavoriteIDs]=useState<number[]>([]);const [favoriteError,setFavoriteError]=useState("");const [saveName,setSaveName]=useState("");const [saveNotice,setSaveNotice]=useState("");const [editSearchId,setEditSearchId]=useState<number|null>(null);
function currentFilters():Record<string,string>{
 return {city,region,address,property_type:type,deal_type:deal,rooms,min_price:minPrice,max_price:maxPrice,min_area:minArea,max_area:maxArea,year_from:yearFrom,year_to:yearTo,source,seller_type:seller,government:government?"true":"",latitude,longitude,radius_km:radius};
}
function applyFilters(f:Record<string,string>){
 setCity(f.city||"");setRegion(f.region||"");setAddress(f.address||"");setType(f.property_type||"apartment");setDeal(f.deal_type||"sale");
 setRooms(f.rooms||"");setMinPrice(f.min_price||"");setMaxPrice(f.max_price||"");
 setMinArea(f.min_area||"");setMaxArea(f.max_area||"");setYearFrom(f.year_from||"");setYearTo(f.year_to||"");
 setSource(f.source||"");setSeller(f.seller_type||"");setGovernment(f.government==="true");
 setLatitude(f.latitude||"");setLongitude(f.longitude||"");setRadius(f.radius_km||"");
}
async function load(offset=0,override?:Record<string,string>,preserveEdit?:{id:number;name:string}|null){
 setBusy(true);setError("");
 const values=override||currentFilters();
 const p=new URLSearchParams();
 Object.entries(values).forEach(([k,v])=>{if(v)p.set(k,v)});
 p.set("limit","24");p.set("offset",String(offset));
 try{
  const result=await api<ListingPage>("/v1/listings?"+p.toString());
  setData(result);setPage(offset);
  try{const fav=await api<{items:{property_object_id:number}[]}>("/v1/account/favorites");setFavoriteIDs((fav.items||[]).map(x=>x.property_object_id));}catch{}
  const visibleURL=new URLSearchParams(p);
  const edit=preserveEdit===undefined?(editSearchId!==null?{id:editSearchId,name:saveName}:null):preserveEdit;
  if(edit){visibleURL.set("edit_saved_id",String(edit.id));visibleURL.set("edit_saved_name",edit.name);}
  window.history.replaceState(null,"","/?"+visibleURL.toString()+"#catalog");
 }catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить каталог.");setData(null)}
 finally{setBusy(false)}
}
useEffect(()=>{
 const q=new URLSearchParams(window.location.search);
 const filters:Record<string,string>={
  city:q.get("city")||"",region:q.get("region")||"",address:q.get("address")||"",property_type:q.get("property_type")||"apartment",deal_type:q.get("deal_type")||"sale",
  rooms:q.get("rooms")||"",min_price:q.get("min_price")||"",max_price:q.get("max_price")||"",
  min_area:q.get("min_area")||"",max_area:q.get("max_area")||"",year_from:q.get("year_from")||"",year_to:q.get("year_to")||"",
  source:q.get("source")||"",seller_type:q.get("seller_type")||"",government:q.get("government")||"",
  latitude:q.get("latitude")||"",longitude:q.get("longitude")||"",radius_km:q.get("radius_km")||""
 };
 applyFilters(filters);
 const editRaw=q.get("edit_saved_id")||"";
 const editID=Number.parseInt(editRaw,10);
 const editName=q.get("edit_saved_name")||"";
 if(Number.isSafeInteger(editID)&&editID>0){
  setEditSearchId(editID);setSaveName(editName);void load(0,filters,{id:editID,name:editName});
 }else{void load(0,filters,null);}
},[]);
function submit(e:FormEvent){e.preventDefault();void load(0)}
async function saveCurrentSearch(){
 setError("");setSaveNotice("");
 const name=saveName.trim();
 if(!name){setError("Укажите название сохранённого поиска.");return}
 const filters=Object.fromEntries(Object.entries(currentFilters()).filter(([,v])=>v!==""));
 try{
  if(editSearchId!==null){
   await api("/v1/account/saved-searches/"+editSearchId,{method:"PUT",body:JSON.stringify({name,filters})});
   setSaveNotice("Сохранённый поиск обновлён.");
   setEditSearchId(null);
   const url=new URLSearchParams(window.location.search);url.delete("edit_saved_id");url.delete("edit_saved_name");
   window.history.replaceState(null,"","/?"+url.toString()+"#catalog");
  }else{
   await api("/v1/account/saved-searches",{method:"POST",body:JSON.stringify({name,filters})});
   setSaveNotice("Поиск сохранён в личном кабинете.");
  }
 }catch(e){setError(e instanceof Error?e.message:"Не удалось сохранить поиск. Войдите в аккаунт и попробуйте снова.")}
}

async function toggleFavorite(id:number){setFavoriteError("");try{if(favoriteIDs.includes(id)){await api("/v1/account/favorites/"+id,{method:"DELETE"});setFavoriteIDs(v=>v.filter(x=>x!==id));}else{await api("/v1/account/favorites/"+id,{method:"POST"});setFavoriteIDs(v=>[...v,id]);}}catch(e){setFavoriteError(e instanceof Error?e.message:"Войдите, чтобы пользоваться избранным.");}}
return <><section className="hero wrap"><div><span className="eyebrow"><i/> ЕДИНЫЙ РЫНОК НЕДВИЖИМОСТИ</span><h1>Пять площадок.<br/><em>Одно место.</em></h1><p>Сравнивайте предложения, смотрите историю цены и находите нужный объект — без переключения между сайтами.</p><div className="hero-buttons"><a className="btn primary big" href="#catalog">Открыть каталог <b>↘</b></a><Link className="btn quiet big" href="/register/">Сохранить поиск</Link></div><small className="proof">● Единые фильтры · История цены · Уведомления</small></div><div className="visual"><div className="glow one"/><div className="glow two"/><div className="visual-card"><small>БЫСТРЫЙ ПОИСК</small><div className="search-mock">⌕ <span>Квартира в вашем городе</span><b>→</b></div><div className="chips">{sources.map((s,i)=><i key={s} className={"chip c"+i}>{s}</i>)}</div><div className="stat-row"><div><b>5</b><span>площадок</span></div><div><b>1</b><span>каталог</span></div><div><b>24/7</b><span>мониторинг</span></div></div></div><div className="float f1">↗ <span><b>История цены</b><small>Динамика в одном месте</small></span></div><div className="float f2">⌁ <span><b>Новое объявление</b><small>Уведомление по фильтру</small></span></div></div></section>
<section id="sources" className="source-strip wrap"><small>ИСТОЧНИКИ</small>{sources.map((s,i)=><b key={s}><i className={"dot d"+i}/>{s}</b>)}</section>
<section id="catalog" className="catalog wrap"><div className="heading"><div><span className="eyebrow">ПОИСК И ПОДБОР</span><h2>Каталог недвижимости</h2><p>Один набор фильтров для ленты и сохранённых поисков.</p></div><div className="catalog-heading-actions"><Link href="/dashboard/" className="link">Мои поиски →</Link><Link href={"/map/?"+new URLSearchParams(Object.entries(currentFilters()).filter(([,value])=>value!=="")).toString()} className="link">Показать на карте →</Link></div></div><div className="catalog-grid"><form className="filters" onSubmit={submit}><div className="filter-head"><b>Фильтры</b><button type="button" onClick={()=>{setCity("");setRegion("");setAddress("");setType("apartment");setDeal("sale");setRooms("");setMinPrice("");setMaxPrice("");setMinArea("");setMaxArea("");setYearFrom("");setYearTo("");setSource("");setSeller("");setGovernment(false)}}>Сбросить</button></div><label>Город<input value={city} onChange={e=>setCity(e.target.value)} placeholder="Салават, Ишимбай…"/></label><label>Регион<input value={region} onChange={e=>setRegion(e.target.value)} placeholder="Республика Башкортостан"/></label><label>Адрес или улица<input value={address} onChange={e=>setAddress(e.target.value)} placeholder="Ленина, дом 10"/></label><label>Тип объекта<select value={type} onChange={e=>setType(e.target.value)}><option value="apartment">Квартиры</option><option value="house">Дома</option><option value="land">Земельные участки</option><option value="commercial">Коммерческая</option></select></label><div className="seg"><button type="button" className={deal==="sale"?"selected":""} onClick={()=>setDeal("sale")}>Продажа</button><button type="button" className={deal==="rent"?"selected":""} onClick={()=>setDeal("rent")}>Аренда</button></div><div className="pair"><label>Цена от<input type="number" min="0" value={minPrice} onChange={e=>setMinPrice(e.target.value)} placeholder="0"/></label><label>Цена до<input type="number" min="0" value={maxPrice} onChange={e=>setMaxPrice(e.target.value)} placeholder="Без лимита"/></label></div><div className="pair"><label>Площадь от<input type="number" min="0" value={minArea} onChange={e=>setMinArea(e.target.value)} placeholder="м²"/></label><label>Площадь до<input type="number" min="0" value={maxArea} onChange={e=>setMaxArea(e.target.value)} placeholder="м²"/></label></div><div className="pair"><label>Комнат<input type="number" min="1" value={rooms} onChange={e=>setRooms(e.target.value)} placeholder="Любое"/></label><label>Площадка<select value={source} onChange={e=>setSource(e.target.value)}><option value="">Все площадки</option><option value="avito">Авито</option><option value="youla">Юла</option><option value="cian">ЦИАН</option><option value="domclick">Домклик</option><option value="yandex">Яндекс</option></select></label></div><div className="pair"><label>Год от<input type="number" min="1800" value={yearFrom} onChange={e=>setYearFrom(e.target.value)} placeholder="Любой"/></label><label>Год до<input type="number" min="1800" value={yearTo} onChange={e=>setYearTo(e.target.value)} placeholder="Любой"/></label></div><div className="pair"><label>Широта<input type="number" step="0.000001" value={latitude} onChange={e=>setLatitude(e.target.value)} placeholder="55.0"/></label><label>Долгота<input type="number" step="0.000001" value={longitude} onChange={e=>setLongitude(e.target.value)} placeholder="53.0"/></label></div><label>Радиус, км<input type="number" min="1" max="500" value={radius} onChange={e=>setRadius(e.target.value)} placeholder="Без ограничения"/></label><label>Тип продавца<select value={seller} onChange={e=>setSeller(e.target.value)}><option value="">Любой</option><option value="private_owner">Частник</option><option value="agent">Агент</option><option value="agency">Агентство</option><option value="developer">Застройщик</option></select></label><label className="gov"><input type="checkbox" checked={government} onChange={e=>setGovernment(e.target.checked)}/><span><b>Подходит под ГОС</b><small>1-комнатная квартира, продажа, частник, дом от 2000 года</small></span></label><button className="btn primary search-btn" type="submit">Показать объявления →</button><div className="save-search-row"><input value={saveName} onChange={e=>setSaveName(e.target.value)} placeholder="Название сохранённого поиска"/><button className="btn quiet" type="button" disabled={!saveName.trim()} onClick={()=>void saveCurrentSearch()}>{editSearchId!==null?"Обновить поиск":"Сохранить поиск"}</button></div>{saveNotice&&<div className="success-box">{saveNotice}</div>}<Link className="link" href="/dashboard/">Управлять сохранёнными поисками →</Link></form><div className="results"><div className="results-head"><b>Предложения</b><span>{data?data.total.toLocaleString("ru-RU")+" объектов":"Каталог"}</span></div>{favoriteError&&<div className="error-box">{favoriteError}</div>}{busy&&<div className="state"><i className="spinner"/>Загружаем объявления…</div>}{!busy&&error&&<div className="state error"><b>Каталог временно недоступен</b><span>{error}</span><button className="btn quiet" onClick={()=>void load(page)}>Повторить</button></div>}{!busy&&!error&&data&&data.items.length===0&&<div className="state"><b>Пока нет подходящих объявлений</b><span>В локальном каталоге нет совпадений. Попробуйте изменить фильтры.</span></div>}{!busy&&!error&&data&&data.items.length>0&&<><div className="cards">{data.items.map((item:Listing)=><article className="listing" key={item.id}><Link href={"/listing/?id="+item.id} className="photo">{item.photos?.[0]?<img src={item.photos[0]} alt="" loading="lazy"/>:<span>⌂<small>Нет фотографии</small></span>}<i>{ru[item.source]||item.source}</i></Link><div className="listing-body"><b className="price">{money(item.price,item.currency)}</b><Link href={"/listing/?id="+item.id} className="listing-title">{item.title}</Link><small>{item.rooms?item.rooms+" комн. · ":""}{item.area?item.area+" м² · ":""}{item.year_built?item.year_built+" г.":""}</small><small>{item.address||item.city}</small><div className="listing-bottom"><span>{ru[item.seller_type]||"Не подтверждён"}</span><button type="button" onClick={()=>void toggleFavorite(item.id)}>{favoriteIDs.includes(item.id)?"В избранном ♥":"В избранное ♡"}</button><Link href={"/listing/?id="+item.id}>Подробнее ↗</Link></div></div></article>)}</div><div className="pagination"><button disabled={page===0} className="btn quiet" onClick={()=>void load(Math.max(0,page-24))}>Назад</button><small>{Math.min(page+data.items.length,data.total)} из {data.total}</small><button disabled={page+data.items.length>=data.total} className="btn primary" onClick={()=>void load(page+24)}>Дальше</button></div></>}</div></div></section>
<section id="how" className="how wrap"><span className="eyebrow">ПРОСТОЙ ПРОЦЕСС</span><h2>Весь рынок — в одном потоке</h2><div className="how-grid"><div><b>01</b><h3>Настройте поиск</h3><p>Выберите город, параметры объекта и тип продавца.</p></div><div><b>02</b><h3>Сохраните фильтр</h3><p>Откройте сохранённые условия в личном кабинете.</p></div><div><b>03</b><h3>Получайте совпадения</h3><p>Новые объявления будут приходить в Telegram.</p></div></div></section></>}
