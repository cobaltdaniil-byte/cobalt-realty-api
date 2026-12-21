"use client";

import Link from "next/link";
import {Suspense,useEffect,useState} from "react";
import {useSearchParams} from "next/navigation";
import {api,Listing,money} from "@/lib/api";

type Detail=Listing&{price_history?:{price:number;observed_at:string}[]};

function Content(){
 const query=useSearchParams();
 const id=query.get("id");
 const [item,setItem]=useState<Detail|null>(null);
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [isFavorite,setIsFavorite]=useState(false);

 useEffect(()=>{
  if(!id){setError("Не указан объект.");return}
  api<{items:{property_object_id:number}[]}>("/v1/account/favorites")
   .then(result=>setIsFavorite((result.items||[]).some(row=>row.property_object_id===Number(id))))
   .catch(()=>{});
  api<Detail>("/v1/listings/"+encodeURIComponent(id))
   .then(setItem)
   .catch(e=>setError(e instanceof Error?e.message:"Объявление недоступно."));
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

 if(error)return <section className="auth"><div className="panel"><h1>Объявление недоступно</h1><p>{error}</p><Link className="text" href="/">Вернуться в каталог</Link></div></section>;
 if(!item)return <section className="auth"><div className="panel">Загружаем объявление…</div></section>;

 return <section className="auth">
  <div className="panel">
   <Link className="text" href="/">← Каталог</Link>
   <h1>{item.title}</h1>
   <p>{item.address||item.city}</p>
   {item.photos?.[0]&&<img src={item.photos[0]} alt="" style={{width:"100%",maxHeight:330,objectFit:"cover",borderRadius:12}}/>}
   <h2>{money(item.price,item.currency)}</h2>
   <div className="detail-grid">
    <div><small>Объект</small><b>{item.property_type}</b></div>
    <div><small>Сделка</small><b>{item.deal_type}</b></div>
    <div><small>Площадь</small><b>{item.area?item.area+" м²":"—"}</b></div>
    <div><small>Комнаты</small><b>{item.rooms??"—"}</b></div>
    <div><small>Год постройки</small><b>{item.year_built??"—"}</b></div>
    <div><small>Площадка</small><b>{item.source}</b></div>
   </div>
   <p>Продавец: {item.seller_type}. Статус: {item.status}.</p>
   {item.original_url&&<a className="btn primary" href={item.original_url} target="_blank" rel="noreferrer">Открыть оригинал ↗</a>}
   <p><button className="btn quiet" onClick={()=>void toggleFavorite()}>{isFavorite?"Убрать из избранного ♥":"Добавить в избранное ♡"}</button></p>
   {notice&&<p role="status">{notice}</p>}
   <h3>История цены</h3>
   {item.price_history?.length?item.price_history.map((entry,index)=><p key={index}>{money(entry.price,item.currency)} · {new Date(entry.observed_at).toLocaleDateString("ru-RU")}</p>):<p>История цены пока не поступила.</p>}
  </div>
 </section>;
}
export default function ListingPage(){
 return <Suspense fallback={<section className="auth"><div className="panel">Загрузка…</div></section>}><Content/></Suspense>;
}
