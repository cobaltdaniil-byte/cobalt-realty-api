"use client";

import {useEffect,useRef,useState} from "react";
import Link from "next/link";
import "leaflet/dist/leaflet.css";
import {api,ApiError,Listing,ListingPage,money} from "@/lib/api";

type GeoListing=Listing;
type LeafletModule=typeof import("leaflet");
const labels:Record<string,string>={
 city:"Город",region:"Регион",address:"Адрес",property_type:"Тип объекта",deal_type:"Сделка",
 rooms:"Комнаты",min_price:"Цена от",max_price:"Цена до",min_area:"Площадь от",max_area:"Площадь до",
 year_from:"Год от",year_to:"Год до",source:"Площадка",seller_type:"Продавец",
 government:"Подходит под ГОС",latitude:"Широта",longitude:"Долгота",radius_km:"Радиус, км"
};
const pretty:Record<string,string>={
 apartment:"Квартиры",flat:"Квартиры",house:"Дома",land:"Земельные участки",commercial:"Коммерческая",
 sale:"Продажа",rent:"Долгосрочная аренда",avito:"Авито",youla:"Юла",cian:"ЦИАН",domclick:"Домклик",
 yandex:"Яндекс Недвижимость",private_owner:"Частник",agent:"Агент",agency:"Агентство",developer:"Застройщик"
};
function safePoint(item:GeoListing):[number,number]|null{
 if(typeof item.latitude!=="number"||typeof item.longitude!=="number")return null;
 if(!Number.isFinite(item.latitude)||!Number.isFinite(item.longitude))return null;
 if(Math.abs(item.latitude)>90||Math.abs(item.longitude)>180)return null;
 return [item.latitude,item.longitude];
}
function routeURL(from:[number,number],to:[number,number]){
 return "https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route="+
  encodeURIComponent(from[0]+","+from[1])+";"+encodeURIComponent(to[0]+","+to[1]);
}
const emptyFilters:Record<string,string>={};

export default function CatalogMap(){
 const mapRef=useRef<import("leaflet").Map|null>(null);
 const markers=useRef<Map<number,import("leaflet").Marker>>(new Map());
 const leafletRef=useRef<LeafletModule|null>(null);
 const [mapReady,setMapReady]=useState(false);
 const [filtersReady,setFiltersReady]=useState(false);
 const [filters,setFilters]=useState<Record<string,string>>(emptyFilters);
 const [query,setQuery]=useState("");
 const [items,setItems]=useState<GeoListing[]>([]);
 const [total,setTotal]=useState(0);
 const [offset,setOffset]=useState(0);
 const [selected,setSelected]=useState<number|null>(null);
 const [error,setError]=useState("");
 const [authRequired,setAuthRequired]=useState(false);
 const [busy,setBusy]=useState(false);
 const [routeTo,setRouteTo]=useState<[number,number]|null>(null);

 useEffect(()=>{
  const params=new URLSearchParams(window.location.search);
  const initial:Record<string,string>={};
  ["city","region","address","property_type","deal_type","rooms","min_price","max_price",
   "min_area","max_area","year_from","year_to","source","seller_type","government",
   "latitude","longitude","radius_km"].forEach(key=>{
    const value=params.get(key);
    if(value)initial[key]=value;
   });
  setFilters(initial);
  setQuery(params.get("q")||"");
  setFiltersReady(true);
 },[]);

 useEffect(()=>{
  let disposed=false;
  void import("leaflet").then(leaflet=>{
   if(disposed)return;
   const L=(leaflet as unknown as {default?:LeafletModule}).default??leaflet;
   leafletRef.current=L;
   const map=L.map("catalog-map",{center:[54.7,55.0],zoom:9,scrollWheelZoom:true});
   L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{
    maxZoom:19,attribution:'&copy; OpenStreetMap contributors'
   }).addTo(map);
   mapRef.current=map;
   setMapReady(true);
  }).catch(()=>setError("Не удалось загрузить карту."));
  return()=>{
   disposed=true;
   mapRef.current?.remove();
   mapRef.current=null;
   leafletRef.current=null;
   markers.current.clear();
  };
 },[]);

 function setFilter(key:string,value:string){
  setFilters(current=>({...current,[key]:value}));
 }
 async function load(nextOffset=0,overrideFilters?:Record<string,string>,overrideQuery?:string){
  setBusy(true);setError("");setAuthRequired(false);
  const applied=overrideFilters??filters;
  const searchText=overrideQuery===undefined?query:overrideQuery;
  const params=new URLSearchParams();
  Object.entries(applied).forEach(([key,value])=>{if(value)params.set(key,value)});
  if(searchText.trim())params.set("q",searchText.trim());
  params.set("limit","100");
  params.set("offset",String(nextOffset));
  try{
   const result=await api<ListingPage>("/v1/listings?"+params.toString());
   const rows=result.items as GeoListing[];
   setItems(rows);setTotal(result.total);setOffset(nextOffset);
   setSelected(null);setRouteTo(null);
   const map=mapRef.current;const L=leafletRef.current;
   if(!map||!L)return;
   markers.current.forEach(marker=>marker.remove());
   markers.current.clear();
   const bounds:import("leaflet").LatLngExpression[]=[];
   rows.forEach(item=>{
    const point=safePoint(item);if(!point)return;
    const marker=L.marker(point).addTo(map);
    const popup=document.createElement("div");
    const title=document.createElement("b");title.textContent=item.title||"Объявление";
    const price=document.createElement("p");price.textContent=money(item.price,item.currency);
    const link=document.createElement("a");link.href="/listing/?id="+item.id;link.textContent="Открыть объявление";
    popup.append(title,price,link);
    marker.bindPopup(popup);
    marker.on("click",()=>setSelected(item.id));
    markers.current.set(item.id,marker);
    bounds.push(point);
   });
   if(bounds.length){
    map.fitBounds(bounds as import("leaflet").LatLngBoundsExpression,{padding:[28,28],maxZoom:13});
   }else if(applied.latitude&&applied.longitude){
    const lat=Number(applied.latitude),lon=Number(applied.longitude);
    if(Number.isFinite(lat)&&Number.isFinite(lon))map.setView([lat,lon],11);
   }
  }catch(e){if(e instanceof ApiError&&e.status===401){setAuthRequired(true);setItems([]);setTotal(0);setSelected(null);setRouteTo(null);setError("")}else{setError(e instanceof Error?e.message:"Не удалось загрузить объекты на карту.");}}
  finally{setBusy(false);}
 }
 useEffect(()=>{
  if(mapReady&&filtersReady)void load(0);
 },[mapReady,filtersReady]);

 function buildRoute(){
  if(!routeTo){setError("Сначала выберите объект на карте.");return;}
  const lat=Number(filters.latitude),lon=Number(filters.longitude);
  if(!filters.latitude||!filters.longitude||!Number.isFinite(lat)||!Number.isFinite(lon)||
   Math.abs(lat)>90||Math.abs(lon)>180){
   setError("Укажите координаты начальной точки.");return;
  }
  window.open(routeURL([lat,lon],routeTo),"_blank","noopener,noreferrer");
 }
 const picked=items.find(item=>item.id===selected);
 const activeFilters=Object.entries(filters).filter(([,value])=>value!=="");
 const pages=Math.max(1,Math.ceil(total/100));
 return <section className="map-page wrap">
  <div className="heading"><div><span className="eyebrow">ГЕОПОИСК</span><h2>Карта объявлений</h2><p>Карта использует те же фильтры, что каталог, включая регион, адрес, продавца и режим «Подходит под ГОС».</p></div><Link className="link" href="/">Вернуться в каталог →</Link></div>
  {!authRequired&&<div className="map-layout">
   <div className="map-panel">
    <h2>Фильтры карты</h2>
    <label>Город<input value={filters.city||""} onChange={e=>setFilter("city",e.target.value)} placeholder="Салават, Ишимбай…"/></label>
    <label>Регион<input value={filters.region||""} onChange={e=>setFilter("region",e.target.value)} placeholder="Республика Башкортостан"/></label>
    <label>Адрес<input value={filters.address||""} onChange={e=>setFilter("address",e.target.value)} placeholder="Улица, дом"/></label>
    <label>Поиск по названию<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Название или описание"/></label>
    <label>Тип объекта<select value={filters.property_type||""} onChange={e=>setFilter("property_type",e.target.value)}>
     <option value="">Любой</option><option value="apartment">Квартиры</option><option value="house">Дома</option><option value="land">Земельные участки</option><option value="commercial">Коммерческая</option>
    </select></label>
    <div className="seg">
     <button type="button" className={(filters.deal_type||"")==="sale"?"selected":""} onClick={()=>setFilter("deal_type","sale")}>Продажа</button>
     <button type="button" className={(filters.deal_type||"")==="rent"?"selected":""} onClick={()=>setFilter("deal_type","rent")}>Аренда</button>
    </div>
    <div className="pair"><label>Цена от<input type="number" min="0" value={filters.min_price||""} onChange={e=>setFilter("min_price",e.target.value)}/></label><label>Цена до<input type="number" min="0" value={filters.max_price||""} onChange={e=>setFilter("max_price",e.target.value)}/></label></div>
    <div className="pair"><label>Площадь от<input type="number" min="0" value={filters.min_area||""} onChange={e=>setFilter("min_area",e.target.value)}/></label><label>Площадь до<input type="number" min="0" value={filters.max_area||""} onChange={e=>setFilter("max_area",e.target.value)}/></label></div>
    <div className="pair"><label>Комнат<input type="number" min="1" value={filters.rooms||""} onChange={e=>setFilter("rooms",e.target.value)}/></label><label>Площадка<select value={filters.source||""} onChange={e=>setFilter("source",e.target.value)}><option value="">Все</option><option value="avito">Авито</option><option value="youla">Юла</option><option value="cian">ЦИАН</option><option value="domclick">Домклик</option><option value="yandex">Яндекс</option></select></label></div>
    <div className="pair"><label>Год от<input type="number" min="1800" value={filters.year_from||""} onChange={e=>setFilter("year_from",e.target.value)}/></label><label>Год до<input type="number" min="1800" value={filters.year_to||""} onChange={e=>setFilter("year_to",e.target.value)}/></label></div>
    <label>Продавец<select value={filters.seller_type||""} onChange={e=>setFilter("seller_type",e.target.value)}><option value="">Любой</option><option value="private_owner">Частник</option><option value="agent">Агент</option><option value="agency">Агентство</option><option value="developer">Застройщик</option></select></label>
    <label className="gov"><input type="checkbox" checked={filters.government==="true"} onChange={e=>setFilter("government",e.target.checked?"true":"")}/><span><b>Подходит под ГОС</b><small>Однокомнатная квартира на продажу от частника, дом 2000–текущий год</small></span></label>
    <div className="pair"><label>Широта<input type="number" step="0.000001" value={filters.latitude||""} onChange={e=>setFilter("latitude",e.target.value)} placeholder="55.0"/></label><label>Долгота<input type="number" step="0.000001" value={filters.longitude||""} onChange={e=>setFilter("longitude",e.target.value)} placeholder="53.0"/></label></div>
    <label>Радиус, км<input type="number" min="1" max="500" value={filters.radius_km||""} onChange={e=>setFilter("radius_km",e.target.value)} placeholder="Без радиуса"/></label>
    <button className="btn primary" onClick={()=>void load(0)} disabled={busy}>{busy?"Загружаем…":"Найти на карте"}</button>
    <button className="btn quiet" onClick={()=>{setFilters({});setQuery("");void load(0,{},"")}}>Сбросить фильтры</button>
    <div className="map-legend">Совпадений: {total}. На странице карты показывается до 100 объектов. Публичные координаты приблизительные.</div>
    {activeFilters.length>0&&<div className="map-active-filters">{activeFilters.map(([key,value])=><span key={key}>{labels[key]||key}: {pretty[value]||value}</span>)}</div>}
    {picked&&<div className="admin-card"><b>{picked.title}</b><small>{picked.city} · {money(picked.price,picked.currency)}</small>
     {safePoint(picked)&&<button className="btn quiet" onClick={()=>setRouteTo(safePoint(picked))}>Построить маршрут к объекту</button>}
     {routeTo&&<button className="btn primary" onClick={buildRoute}>Открыть маршрут</button>}
     <Link href={"/listing/?id="+picked.id}>Подробнее →</Link>
    </div>}
    <div className="map-listings">{items.filter(item=>safePoint(item)).map(item=><button key={item.id} className={"map-listing"+(selected===item.id?" selected":"")} onClick={()=>{setSelected(item.id);const point=safePoint(item);if(point){setRouteTo(point);markers.current.get(item.id)?.openPopup();mapRef.current?.panTo(point);}}}><b>{item.title}</b><span>{money(item.price,item.currency)}</span>{item.government_eligible&&<small className="government-map-note">Подходит под ГОС</small>}</button>)}</div>
    {total>100&&<div className="map-pagination"><button className="btn quiet" disabled={offset<=0||busy} onClick={()=>void load(Math.max(0,offset-100))}>Назад</button><small>{Math.floor(offset/100)+1} / {pages}</small><button className="btn quiet" disabled={offset+100>=total||busy} onClick={()=>void load(offset+100)}>Дальше</button></div>}
   </div>
   <div className="map-canvas"><div id="catalog-map" className="map-instance"/></div>
  </div>}
  {authRequired&&<div className="access-gate" role="status"><div className="access-gate-mark">C</div><div className="access-gate-copy"><b>Карта объявлений доступна после регистрации</b><p>Войдите в аккаунт или создайте его, чтобы просматривать объекты и пользоваться геопоиском.</p></div><div className="access-gate-actions"><Link className="btn primary" href="/register/">Зарегистрироваться</Link><Link className="btn quiet" href="/login/">Войти</Link></div></div>}
  {error&&<div className="error-box">{error}</div>}
 </section>;
}
