"use client";

import {useEffect,useState} from "react";
import Link from "next/link";
import {api} from "@/lib/api";

type PartnerEvent={id:number;referred_id:number;status:string;reward_cents:number;created_at:string};
type Partner={code:string;url:string;referred_count:number;approved_reward_cents:number;pending_reward_cents:number;events:PartnerEvent[]};
type Payout={id:number;amount_cents:number;bank_code:string;status:string;created_at:string};
const banks=[["sberbank","Сбербанк"],["tbank","Т-Банк"],["vtb","ВТБ"],["alfa","Альфа-Банк"],["gazprombank","Газпромбанк"],["raiffeisen","Райффайзен"],["other","Другой банк"]];
const rubles=(cents:number)=>new Intl.NumberFormat("ru-RU",{style:"currency",currency:"RUB",maximumFractionDigits:2}).format(cents/100);
const date=(v?:string)=>v?new Date(v).toLocaleString("ru-RU"):"—";

export default function PartnerPage(){
 const [profile,setProfile]=useState<Partner|null>(null);
 const [payouts,setPayouts]=useState<Payout[]>([]);
 const [amount,setAmount]=useState("");
 const [bank,setBank]=useState("sberbank");
 const [recipient,setRecipient]=useState("");
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);

 async function load(){
  setBusy(true);setError("");
  try{
   const [p,r]=await Promise.all([
    api<Partner>("/v1/account/partner"),
    api<{items:Payout[]}>("/v1/account/partner/payouts")
   ]);
   setProfile(p);setPayouts(r.items||[]);
  }catch(e){setError(e instanceof Error?e.message:"Не удалось открыть партнёрский кабинет.");}
  finally{setBusy(false);}
 }
 useEffect(()=>{void load();},[]);

 async function createPayout(){
  setError("");setNotice("");
  const value=Number(amount);
  if(!Number.isFinite(value)||value<=0){setError("Введите положительную сумму.");return;}
  if(!recipient.trim()){setError("Введите реквизиты для выплаты.");return;}
  try{
   const result=await api<{item:Payout;duplicate:boolean}>("/v1/account/partner/payouts",{
    method:"POST",
    body:JSON.stringify({amount_cents:Math.round(value*100),bank_code:bank,recipient,idempotency_key:crypto.randomUUID()})
   });
   setPayouts(v=>[result.item,...v]);setAmount("");setRecipient("");
   setNotice(result.duplicate?"Эта заявка уже существует.":"Заявка на выплату создана. Сумма зарезервирована на балансе.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось создать заявку на выплату.");}
 }

 return <section className="account-page wrap">
  <div className="account-heading">
   <div><span className="eyebrow">ПАРТНЁРСКАЯ ПРОГРАММА</span><h1>Партнёрский кабинет</h1><p>Реферальные ссылки, статистика приглашений и выплаты.</p></div>
   <Link href="/dashboard/" className="btn quiet">Личный кабинет</Link>
  </div>
  {error&&<div className="error-box">{error}</div>}
  {notice&&<div className="success-box">{notice}</div>}
  {!profile?<div className="panel">{busy?"Загрузка партнёрских данных…":"Партнёрский кабинет недоступен."}</div>:<>
   <div className="account-overview">
    <div className="account-card"><small>Приглашённые пользователи</small><b>{profile.referred_count}</b><span>Регистрации по ссылке</span></div>
    <div className="account-card"><small>Одобренные начисления</small><b>{rubles(profile.approved_reward_cents)}</b><span>На балансе партнёра</span></div>
    <div className="account-card"><small>Ожидающие начисления</small><b>{rubles(profile.pending_reward_cents)}</b><span>На проверке администратора</span></div>
   </div>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Ваша ссылка</h2><p>Регистрация по этой ссылке привяжется к вашему партнёрскому коду.</p></div><b>{profile.code}</b></div>
    <div className="referral-link"><input readOnly value={profile.url}/><button className="btn primary" onClick={()=>{void navigator.clipboard.writeText(profile.url);setNotice("Реферальная ссылка скопирована.");}}>Копировать</button></div>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Заявка на выплату</h2><p>При создании заявки сумма резервируется. При отклонении возвращается на баланс.</p></div></div>
    <div className="payout-form">
     <label>Сумма, ₽<input type="number" min="1" step="0.01" value={amount} onChange={e=>setAmount(e.target.value)} placeholder="5000"/></label>
     <label>Банк<select value={bank} onChange={e=>setBank(e.target.value)}>{banks.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
     <label className="recipient-field">Реквизиты для выплаты<input value={recipient} onChange={e=>setRecipient(e.target.value)} placeholder="Номер счёта, карты или телефон СБП"/></label>
     <button className="btn primary" onClick={createPayout} disabled={!amount||!recipient.trim()}>Создать заявку</button>
    </div>
    <small className="account-hint">Реквизиты шифруются на сервере и не отображаются после сохранения.</small>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Приглашённые пользователи</h2><p>Статус проверки партнёрского начисления.</p></div></div>
    <div className="ticket-list">{profile.events.map(item=><div className="ticket-row" key={item.id}><b>Пользователь #{item.referred_id}</b><span>{item.status}</span><small>{rubles(item.reward_cents)} · {date(item.created_at)}</small></div>)}{!profile.events.length&&<div className="empty-account">Приглашённых пока нет.</div>}</div>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>История выплат</h2><p>Текущий статус каждой заявки.</p></div></div>
    <div className="ticket-list">{payouts.map(item=><div className="ticket-row" key={item.id}><b>Заявка #{item.id} · {rubles(item.amount_cents)}</b><span>{item.status}</span><small>{item.bank_code} · {date(item.created_at)}</small></div>)}{!payouts.length&&<div className="empty-account">Заявок на выплату пока нет.</div>}</div>
   </section>
  </>}
 </section>;
}
