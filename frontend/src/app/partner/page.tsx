"use client";

import {useEffect,useState} from "react";
import Link from "next/link";
import {api} from "@/lib/api";
import {statusLabel} from "@/lib/status-labels";
import {bankLabel} from "@/lib/display-labels";

type Partner={code:string;url:string;referred_count:number;approved_reward_cents:number;pending_reward_cents:number;events:{id:number;referred_id:number;status:string;reward_cents:number;created_at:string}[]};
type Payout={ID:number;id?:number;AmountCents:number;amount_cents?:number;BankCode:string;bank_code?:string;Status:string;status?:string;CreatedAt:string;created_at?:string};
const banks=[["sberbank","Сбербанк"],["tbank","Т-Банк"],["vtb","ВТБ"],["alfa","Альфа-Банк"],["gazprombank","Газпромбанк"],["raiffeisen","Райффайзен"],["other","Другой банк"]];
export default function PartnerPage(){
 const[partner,setPartner]=useState<Partner|null>(null);const[payouts,setPayouts]=useState<Payout[]>([]);
 const[amount,setAmount]=useState("");const[bank,setBank]=useState("sberbank");const[recipient,setRecipient]=useState("");
 const[error,setError]=useState("");const[message,setMessage]=useState("");const[busy,setBusy]=useState(false);
 async function load(){setBusy(true);setError("");try{const [p,r]=await Promise.all([api<Partner>("/v1/account/partner"),api<{items:Payout[]}>("/v1/account/partner/payouts")]);setPartner(p);setPayouts(r.items||[])}catch(e){setError(e instanceof Error?e.message:"Не удалось открыть партнёрский кабинет.")}finally{setBusy(false)}}
 useEffect(()=>{void load()},[]);
 async function requestPayout(){
  setError("");setMessage("");
  const rubles=Number(amount);if(!Number.isFinite(rubles)||rubles<=0){setError("Укажите положительную сумму.");return}
  try{
   const result=await api<{item:Payout;duplicate:boolean}>("/v1/account/partner/payouts",{method:"POST",body:JSON.stringify({amount_cents:Math.round(rubles*100),bank_code:bank,recipient,idempotency_key:crypto.randomUUID()})});
   setPayouts(v=>[result.item,...v]);setAmount("");setRecipient("");setMessage(result.duplicate?"Заявка уже была создана ранее.":"Заявка на выплату отправлена.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось создать заявку.")}
 }
 const money=(cents:number)=>new Intl.NumberFormat("ru-RU",{style:"currency",currency:"RUB",maximumFractionDigits:2}).format(cents/100);
 const fmt=(v:string)=>v?new Date(v).toLocaleString("ru-RU"):"—";
 return <section className="account-page wrap">
  <div className="account-heading"><div><span className="eyebrow">ПАРТНЁРСКАЯ ПРОГРАММА</span><h1>Партнёрский кабинет</h1><p>Реферальные ссылки, начисления и заявки на вывод средств.</p></div><Link href="/dashboard/" className="btn quiet">Личный кабинет</Link></div>
  {error&&<div className="error-box">{error}</div>}{message&&<div className="success-box">{message}</div>}
  {!partner?<div className="panel">{busy?"Загрузка партнёрской статистики…":"Партнёрский профиль недоступен."}</div>:<>
   <div className="account-overview">
    <div className="account-card"><small>Приглашённые пользователи</small><b>{partner.referred_count}</b><span>По вашей ссылке</span></div>
    <div className="account-card"><small>Одобренные начисления</small><b>{money(partner.approved_reward_cents)}</b><span>Зачислены на баланс</span></div>
    <div className="account-card"><small>Ожидающие начисления</small><b>{money(partner.pending_reward_cents)}</b><span>На проверке</span></div>
   </div>
   <section className="account-section"><div className="account-section-head"><div><h2>Ваша реферальная ссылка</h2><p>Поделитесь ссылкой. Регистрация нового пользователя будет закреплена за вашим кодом.</p></div><b>{partner.code}</b></div><div className="referral-link"><input readOnly value={partner.url}/><button className="btn primary" onClick={()=>{void navigator.clipboard.writeText(partner.url);setMessage("Ссылка скопирована.")}}>Копировать</button></div></section>
   <section className="account-section"><div className="account-section-head"><div><h2>Заявка на выплату</h2><p>Сумма резервируется при создании заявки. При отклонении средства возвращаются на баланс.</p></div></div><div className="payout-form">
    <label>Сумма, ₽<input type="number" min="1" step="0.01" value={amount} onChange={e=>setAmount(e.target.value)} placeholder="Например, 5000"/></label>
    <label>Банк<select value={bank} onChange={e=>setBank(e.target.value)}>{banks.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
    <label className="recipient-field">Реквизиты для выплаты<input value={recipient} onChange={e=>setRecipient(e.target.value)} placeholder="Номер карты, счёта или телефон СБП"/></label>
    <button className="btn primary" onClick={requestPayout} disabled={!amount||!recipient.trim()}>Отправить заявку</button>
   </div><small className="account-hint">Реквизиты шифруются на сервере и не показываются обратно в кабинете.</small></section>
   <section className="account-section"><div className="account-section-head"><div><h2>История начислений</h2><p>Регистрации по реферальной ссылке и статус начисления.</p></div></div><div className="ticket-list">{partner.events.map(e=><div className="ticket-row" key={e.id}><b>Пользователь #{e.referred_id}</b><span>{statusLabel("referral",e.status)}</span><small>{money(e.reward_cents)} · {fmt(e.created_at)}</small></div>)}{!partner.events.length&&<div className="empty-account">Пока нет приглашённых пользователей.</div>}</div></section>
   <section className="account-section"><div className="account-section-head"><div><h2>Заявки на выплату</h2><p>История статусов заявок.</p></div></div><div className="ticket-list">{payouts.map((p,i)=>{const id=p.id??p.ID;const cents=p.amount_cents??p.AmountCents;const status=p.status??p.Status;const created=p.created_at??p.CreatedAt;return <div className="ticket-row" key={id??i}><b>Заявка #{id} · {money(cents)}</b><span>{statusLabel("payout",status)}</span><small>{bankLabel(p.bank_code??p.BankCode)} · {fmt(created)}</small></div>})}{!payouts.length&&<div className="empty-account">Заявок на выплату пока нет.</div>}</div></section>
  </>}
 </section>;
}
