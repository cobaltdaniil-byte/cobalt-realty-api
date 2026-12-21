"use client";

import {useEffect,useRef,useState} from "react";
import Link from "next/link";
import "leaflet/dist/leaflet.css";
import {api,Listing,ListingPage,money} from "@/lib/api";

type GeoListing=Listing&{latitude?:number;longitude?:number};
type LeafletModule=typeof import("leaflet");
function safePoint(item:GeoListing):[number,number]|null{
 if(typeof item.latitude!=="number"||typeof item.longitude!=="number")return null;
 if(!Number.isFinite(item.latitude)||!Number.isFinite(item.longitude))return null;
 if(Math.abs(item.latitude)>90||Math.abs(item.longitude)>180)return null;
 return [item.latitude,item.longitude];
}
export default function CatalogMap(){
 const mapRef=useRef<import("leaflet").Map|null>(null);
 const markers=useRef<Map<number,import("leaflet").Marker>>(new Map());
 const leafletRef=useRef<LeafletModule|null>(null);
 const [mapReady,setMapReady]=useState(false);
 const [items,setItems]=useState<GeoListing[]>([]);
 const [selected,setSelected]=useState<number|null>(null);
 const [error,setError]=useState("");
 const [centerLat,setCenterLat]=useState("");
 const [centerLon,setCenterLon]=useState("");
 const [radius,setRadius]=useState("");
 const [query,setQuery]=useState("");
 const [routeFrom,setRouteFrom]=useState<[number,number]|null>(null);
 const [routeTo,setRouteTo]=useState<[number,number]|null>(null);

 useEffect(()=>{
  let disposed=false;
  void import("leaflet").then(leaflet=>{
   if(disposed)return;
   const L=(leaflet as unknown as {default?:LeafletModule}).default??leaflet;
   leafletRef.current=L;
   const map=L.map("catalog-map",{center:[54.7,55.0],zoom:9,scrollWheelZoom:true});
   L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(map);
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

 async function load(){
  setError("");
  const p=new URLSearchParams();
  if(query)p.set("q",query);
  if(centerLat)p.set("latitude",centerLat);
  if(centerLon)p.set("longitude",centerLon);
  if(radius)p.set("radius_km",radius);
  p.set("limit","100");
  try{
   const result=await api<ListingPage>("/v1/listings?"+p.toString());
   const rows=result.items as GeoListing[];
   setItems(rows);
   const map=mapRef.current;const L=leafletRef.current;if(!map||!L)return;
   markers.current.forEach(m=>m.remove());markers.current.clear();
   const bounds:import("leaflet").LatLngExpression[]=[];
   rows.forEach(item=>{
    const point=safePoint(item);if(!point)return;
    const marker=L.marker(point).addTo(map);
    const popup=document.createElement("div");
    const title=document.createElement("b");title.textContent=item.title||"Объявление";
    const price=document.createElement("p");price.textContent=money(item.price,item.currency);
    const link=document.createElement("a");link.href="/listing/?id="+item.id;link.textContent="Открыть объявление";
    const route=document.createElement("button");route.type="button";route.textContent="Построить маршрут";
    route.addEventListener("click",()=>{setRouteTo(point);setSelected(item.id)});
    popup.append(title,price,link,route);
    marker.bindPopup(popup);
    marker.on("click",()=>{setSelected(item.id)});
    markers.current.set(item.id,marker);bounds.push(point);
   });
   if(bounds.length)map.fitBounds(bounds as import("leaflet").LatLngBoundsExpression,{padding:[28,28],maxZoom:13});
  }catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить объекты на карту.");}
 }
 useEffect(()=>{if(mapReady)void load()},[mapReady]);
 function buildRoute(){
  if(!routeTo||!centerLat||!centerLon){setError("Укажите координаты начальной точки и выберите объект.");return;}
  const lat=Number(centerLat),lon=Number(centerLon);
  if(!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>90||Math.abs(lon)>180){setError("Координаты начальной точки некорректны.");return;}
  const url="https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route="+encodeURIComponent(lat+","+lon)+";"+encodeURIComponent(routeTo[0]+","+routeTo[1]);
  window.open(url,"_blank","noopener,noreferrer");
 }
 const picked=items.find(i=>i.id===selected);
 return <section className="map-page wrap">
  <div className="heading"><div><span className="eyebrow">ГЕОПОИСК</span><h2>Карта объявлений</h2><p>Объекты с координатами, фильтр по радиусу и переход к маршруту.</p></div><Link className="link" href="/">Вернуться в каталог →</Link></div>
  <div className="map-layout">
   <div className="map-panel"><h2>Область поиска</h2>
    <label>Поиск по адресу или названию<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Улица, город, объект"/></label>
    <div className="pair"><label>Широта<input type="number" step="0.000001" value={centerLat} onChange={e=>setCenterLat(e.target.value)} placeholder="54.9"/></label><label>Долгота<input type="number" step="0.000001" value={centerLon} onChange={e=>setCenterLon(e.target.value)} placeholder="55.0"/></label></div>
    <label>Радиус, км<input type="number" min="1" max="500" value={radius} onChange={e=>setRadius(e.target.value)} placeholder="Без радиуса"/></label>
    <button className="btn primary" onClick={()=>void load()}>Найти на карте</button>
    <div className="map-legend">Показано объектов: {items.length}. Маркеры доступны только при наличии координат в исходном объявлении.</div>
    {picked&&<div className="admin-card"><b>{picked.title}</b><small>{picked.city} · {money(picked.price,picked.currency)}</small><button className="btn quiet" onClick={buildRoute}>Маршрут к объекту</button></div>}
    <div className="map-listings">{items.filter(i=>safePoint(i)).map(item=><button key={item.id} className="map-listing" onClick={()=>{setSelected(item.id);markers.current.get(item.id)?.openPopup()}}><b>{item.title}</b><span>{money(item.price,item.currency)}</span></button>)}</div>
   </div>
   <div className="map-canvas"><div id="catalog-map" className="map-instance"/></div>
  </div>
  {error&&<div className="error-box">{error}</div>}
 </section>;
}
