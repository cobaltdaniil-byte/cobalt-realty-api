"use client";

import Link from "next/link";
import {Suspense,useEffect,useState} from "react";
import {useSearchParams} from "next/navigation";
import {api,ApiError,Listing,money} from "@/lib/api";
import {dealTypeLabel,propertyTypeLabel,sellerTypeLabel,sourceLabel} from "@/lib/display-labels";

type Detail=Listing&{price_history?:{price:number;observed_at:string}[]};
function directionsURL(lat:number,lon:number){
 return "https://www.google.com/maps/dir/?api=1&destination="+encodeURIComponent(lat+","+lon);
}

function Content(){
 const query=useSearchParams();
 const id=query.get("id");
 const [item,setItem]=useState<Detail|null>(null);
 const [activePhoto,setActivePhoto]=useState(0);
 const [error,setError]=useState("");
 const [authRequired,setAuthRequired]=useState(false);
 const [notice,setNotice]=useState("");
 const [isFavorite,setIsFavorite]=useState(false);

 useEffect(()=>{
  if(!id){setError("Не указан объект.");return}
  api<{items:{property_object_id:number}[]}>("/v1/account/favorites")
   .then(result=>setIsFavorite((result.items||[]).some(row=>row.property_object_id===Number(id))))
   .catch(()=>{});
  api<Detail>("/v1/listings/"+encodeURIComponent(id))
   .then(value=>{setItem(value);setActivePhoto(0);})
   .catch(e=>{if(e instanceof ApiError&&e.status===401){setAuthRequired(true);setError("")}else{setError(e instanceof Error?e.message:"Объявление недоступно.")}});
 },[id]);

 async function toggleFavorite(){
  if(!item)return;
  try{
   if(isFavorite){
    await api("/v1/account/favorites/"+item.id,{method:"DELETE"});
    setIsFavorite(false);setNotice("Удалено из избранного.");
   }else{
    await api("/v1/account/favorites/"+item.id,{method:"POST"});
    setIsFavorite(true);setNotice("Добавлено в избранное.");
   }
  }catch(e){setNotice(e instanceof Error?e.message:"Войдите в аккаунт, чтобы сохранять избранное.")}
 }

 if(authRequired)return <section className="auth"><div className="panel"><span className="eyebrow">COBALT REALTY</span><h1>Войдите, чтобы открыть объявление</h1><p>Карточки объектов, фотографии и цены доступны только зарегистрированным пользователям.</p><div className="access-gate-actions"><Link className="btn primary" href="/register/">Создать аккаунт</Link><Link className="btn quiet" href="/login/">Войти</Link></div><p><Link className="text" href="/">Вернуться в каталог</Link></p></div></section>;
 if(error)return <section className="auth"><div className="panel"><h1>Объявление недоступно</h1><p>{error}</p><Link className="text" href="/">Вернуться в каталог</Link></div></section>;
 if(!item)return <section className="auth"><div className="panel">Загружаем объявление…</div></section>;

 const photos=item.photos||[];
 const hasCoordinates=typeof item.latitude==="number"&&typeof item.longitude==="number";
 const lat=hasCoordinates?item.latitude!:0;
 const lon=hasCoordinates?item.longitude!:0;
 const delta=0.008;
 const mapEmbed=hasCoordinates
  ?"https://www.openstreetmap.org/export/embed.html?bbox="+[lon-delta,lat-delta,lon+delta,lat+delta].join("%2C")+"&layer=mapnik&marker="+lat+"%2C"+lon
  :"";
 const mapLink=hasCoordinates?"https://www.openstreetmap.org/?mlat="+lat+"&mlon="+lon+"#map=16/"+lat+"/"+lon:"";
 const routeLink=hasCoordinates?directionsURL(lat,lon):"";

 return <section className="listing-detail-page wrap">
  <div className="detail-topline"><Link className="text" href="/">← Каталог</Link><span>{item.status==="active"?"Объявление активно":"Объявление снято с публикации"}</span></div>
  {item.status!=="active"&&<div className="error-box">Это объявление больше не активно на исходной площадке. Историческая карточка сохранена.</div>}
  <div className="detail-layout">
   <div className="detail-main">
    <div className="detail-gallery">
     {photos.length>0?<><div className="detail-main-photo"><img src={photos[Math.min(activePhoto,photos.length-1)]} alt={item.title} /></div><div className="detail-thumbnails">{photos.map((photo,index)=><button type="button" className={index===activePhoto?"active":""} key={photo+"-"+index} onClick={()=>setActivePhoto(index)} aria-label={"Фотография "+(index+1)}><img src={photo} alt="" loading="lazy"/></button>)}</div></>:<div className="detail-no-photo">Фотографии объявления не поступили</div>}
    </div>
    <div className="detail-content">
     <div className="detail-badges"><span>{sourceLabel(item.source)}</span><span>{dealTypeLabel(item.deal_type)}</span><span>{propertyTypeLabel(item.property_type)}</span>{item.government_eligible&&<span className="government-badge">Подходит под ГОС</span>}</div>{item.government_eligible&&<p className="government-note">По данным источника, объект соответствует выбранным критериям. Метка не гарантирует одобрение государственной программы.</p>}
     <h1>{item.title}</h1>
     <p className="detail-address">{item.address||item.city}</p>
     <div className="detail-price">{money(item.price,item.currency)}</div>
     <div className="detail-actions">
      <button className="btn quiet" onClick={()=>void toggleFavorite()}>{isFavorite?"Убрать из избранного ♥":"Добавить в избранное ♡"}</button>
      {item.original_url&&<a className="btn primary" href={item.original_url} target="_blank" rel="noreferrer">Открыть оригинал ↗</a>}
     </div>
     {notice&&<p role="status" className="account-hint">{notice}</p>}
     <section className="detail-section">
      <h2>Параметры объекта</h2>
      <div className="detail-facts">
       <div><small>Площадь</small><b>{item.area?item.area+" м²":"—"}</b></div>
       <div><small>Комнаты</small><b>{item.rooms??"—"}</b></div>
       <div><small>Этаж</small><b>{item.floor!==undefined&&item.floor!==null?(item.floors_total?item.floor+" из "+item.floors_total:item.floor):"—"}</b></div>
       <div><small>Год постройки</small><b>{item.year_built??"—"}</b></div>
       <div><small>Продавец</small><b>{sellerTypeLabel(item.seller_type)}</b></div>
       <div><small>Площадка</small><b>{sourceLabel(item.source)}</b></div>
      </div>
     </section>
     {hasCoordinates&&<section className="detail-section">
      <h2>Расположение и маршрут</h2>
      <div className="detail-map"><iframe title="Карта расположения объекта" src={mapEmbed} loading="lazy" referrerPolicy="no-referrer-when-downgrade"/></div>
      <a className="btn quiet" href={mapLink} target="_blank" rel="noreferrer">Открыть карту</a>
      <a className="btn quiet" href={routeLink} target="_blank" rel="noreferrer">Построить маршрут ↗</a>
      <small className="account-hint">На публичной карточке показывается приблизительное расположение объекта.</small>
     </section>}
     <section className="detail-section">
      <h2>История цены</h2>
      {item.price_history?.length?item.price_history.map((entry,index)=><div className="price-history-row" key={index}><b>{money(entry.price,item.currency)}</b><span>{new Date(entry.observed_at).toLocaleDateString("ru-RU")}</span></div>):<p className="account-hint">История цены пока не поступила.</p>}
     </section>
    </div>
   </div>
   <aside className="detail-aside"><small>ТЕКУЩАЯ ЦЕНА</small><b>{money(item.price,item.currency)}</b><span>{item.city}</span>{item.status==="active"?<span className="status-on">В публикации</span>:<span className="status-off">Снято с публикации</span>}<button className="btn primary" onClick={()=>void toggleFavorite()}>{isFavorite?"В избранном ♥":"Сохранить объект ♡"}</button></aside>
  </div>
 </section>;
}
export default function ListingPage(){
 return <Suspense fallback={<section className="auth"><div className="panel">Загрузка…</div></section>}><Content/></Suspense>;
}
