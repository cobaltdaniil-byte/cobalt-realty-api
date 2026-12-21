"use client";

import Link from "next/link";
import {useCallback,useEffect,useState} from "react";
import {api} from "@/lib/api";
import {statusLabel} from "@/lib/status-labels";

type Me={id:number;email:string;name:string;city?:string;theme?:string;balance_cents:number;subscription?:{status:string;active:boolean;expires_at?:string}};
type Favorite={id:number;property_object_id:number;created_at:string};
type Ticket={id:number;subject:string;status:string;created_at:string;updated_at:string};
type Message={id:number;author_id:number;body:string;created_at:string};

export default function ProfilePage(){
 const [me,setMe]=useState<Me|null>(null),[favorites,setFavorites]=useState<Favorite[]>([]),[tickets,setTickets]=useState<Ticket[]>([]);
 const [name,setName]=useState(""),[city,setCity]=useState(""),[theme,setTheme]=useState("system");
 const [ticketId,setTicketId]=useState<number|null>(null),[messages,setMessages]=useState<Message[]>([]),[reply,setReply]=useState("");
 const [error,setError]=useState(""),[notice,setNotice]=useState(""),[busy,setBusy]=useState(false);
 const load=useCallback(async()=>{
  setBusy(true);setError("");
  try{
   const [u,f,t]=await Promise.all([
    api<Me>("/v1/account/me"),api<{items:Favorite[]}>("/v1/account/favorites"),api<{items:Ticket[]}>("/v1/account/tickets")
   ]);
   setMe(u);setName(u.name||"");setCity(u.city||"");setTheme(u.theme||"system");
   setFavorites(f.items||[]);setTickets(t.items||[]);
   document.documentElement.dataset.theme=u.theme||"system";
  }catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить профиль.");}
  finally{setBusy(false);}
 },[]);
 useEffect(()=>{void load()},[load]);
 const date=(v?:string)=>v?new Date(v).toLocaleString("ru-RU"):"—";
 const money=(c:number)=>new Intl.NumberFormat("ru-RU",{style:"currency",currency:"RUB",maximumFractionDigits:2}).format((c||0)/100);
 async function save(){
  setError("");setNotice("");
  try{
   const result=await api<Me>("/v1/account/profile",{method:"PATCH",body:JSON.stringify({name,city,theme})});
   setMe(v=>v?{...v,...result}:result);document.documentElement.dataset.theme=theme;setNotice("Профиль сохранён.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось сохранить профиль.");}
 }
 async function openTicket(id:number){
  setTicketId(id);setMessages([]);
  try{const result=await api<{items:Message[]}>("/v1/account/tickets/"+id+"/messages");setMessages(result.items||[]);}
  catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить переписку.");}
 }
 async function sendReply(){
  if(!ticketId||!reply.trim())return;
  try{const row=await api<Message>("/v1/account/tickets/"+ticketId+"/messages",{method:"POST",body:JSON.stringify({message:reply})});setMessages(v=>[...v,row]);setReply("");}
  catch(e){setError(e instanceof Error?e.message:"Не удалось отправить сообщение.");}
 }
 return <section className="account-page wrap">
  <div className="account-heading"><div><span className="eyebrow">АККАУНТ</span><h1>Профиль и настройки</h1><p>Личные данные, избранные объекты и переписка с поддержкой.</p></div><div className="account-tools"><Link className="btn quiet" href="/dashboard/">Кабинет</Link><Link className="btn quiet" href="/partner/">Партнёрская программа</Link></div></div>
  {error&&<div className="error-box">{error}</div>}{notice&&<div className="success-box">{notice}</div>}
  {!me?<div className="panel">{busy?"Загрузка…":"Чтобы открыть настройки, войдите в аккаунт."}</div>:<>
   <div className="account-overview">
    <div className="account-card"><small>Пользователь</small><b>{me.name}</b><span>{me.email}</span></div>
    <div className="account-card"><small>Баланс</small><b>{money(me.balance_cents)}</b><span>Текущий доступный остаток</span></div>
    <div className="account-card"><small>Подписка</small><b>{me.subscription?.active?"Активна":"Не активна"}</b><span>{date(me.subscription?.expires_at)}</span></div>
   </div>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Данные профиля</h2><p>Имя, основной город и оформление.</p></div></div>
    <div className="profile-form">
     <label>Имя<input value={name} onChange={e=>setName(e.target.value)} maxLength={120}/></label>
     <label>Город<input value={city} onChange={e=>setCity(e.target.value)} maxLength={160} placeholder="Ваш город"/></label>
     <label>Тема<select value={theme} onChange={e=>setTheme(e.target.value)}><option value="system">Системная</option><option value="light">Светлая</option><option value="dark">Тёмная</option></select></label>
     <button className="btn primary" onClick={save}>Сохранить</button>
    </div>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Избранное</h2><p>Сохранённые объявления из каталога.</p></div><b>{favorites.length}</b></div>
    <div className="favorite-links">{favorites.map(item=><Link className="favorite-link" key={item.id} href={"/listing/?id="+item.property_object_id}>Объект #{item.property_object_id}<span>Открыть →</span></Link>)}{!favorites.length&&<div className="empty-account">Избранных объектов пока нет.</div>}</div>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Обращения в поддержку</h2><p>Откройте тикет, чтобы прочитать ответы и продолжить переписку.</p></div><b>{tickets.length}</b></div>
    <div className="support-conversation">
     <div className="ticket-list">{tickets.map(t=><button type="button" className={"ticket-row ticket-select"+(ticketId===t.id?" active":"")} key={t.id} onClick={()=>void openTicket(t.id)}><b>#{t.id} · {t.subject}</b><span>{statusLabel("ticket",t.status)}</span><small>{date(t.updated_at)}</small></button>)}{!tickets.length&&<div className="empty-account">Обращений пока нет.</div>}</div>
     <div className="conversation-panel">
      <b>{ticketId?"Обращение #"+ticketId:"Выберите обращение"}</b>
      {ticketId&&<>
       <div className="conversation-messages">{messages.map(m=><div key={m.id} className={"conversation-message"+(m.author_id===me.id?" own":"")}><small>{m.author_id===me.id?"Вы":"Поддержка"} · {date(m.created_at)}</small><p>{m.body}</p></div>)}</div>
       {tickets.find(t=>t.id===ticketId)?.status!=="closed"?<div className="conversation-compose"><textarea value={reply} onChange={e=>setReply(e.target.value)} placeholder="Ваш ответ"/><button className="btn primary" onClick={sendReply} disabled={!reply.trim()}>Отправить</button></div>:<small className="account-hint">Обращение закрыто.</small>}
      </>}
     </div>
    </div>
   </section>
  </>}
 </section>;
}
