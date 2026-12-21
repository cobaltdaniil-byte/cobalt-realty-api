"use client";
import {useCallback,useEffect,useState} from "react";
import Link from "next/link";
import {api} from "@/lib/api";

type IntegrationItem={configured:boolean;updated_at?:string;username?:string};
type SearchDiag={id:number;user_id:number;name:string;notifications_enabled:boolean;notifications_enabled_at?:string;since_at?:string;cursor?:string;next_poll_at?:string;last_successful_poll_at?:string;feed_lease_until?:string;reconcile_lease_until?:string;last_error?:string;last_reconcile_at?:string;last_reconcile_count:number;last_reconcile_error?:string;last_event_at?:string;last_event_count:number};
type QueueItem={id:number;dedup_key:string;saved_search_id:number;search_name:string;listing_title?:string;source?:string;original_url?:string;photo_count:number;notifications_enabled_at?:string;lease_until?:string;status:string;attempts:number;photo_attempts:number;next_attempt_at:string;sent_at?:string;last_error?:string};
type UserRow={id:number;email:string;name:string;is_active:boolean;balance_cents:number;subscription_status:string;subscription_expires_at?:string};
type Payout={id:number;user_id:number;amount_cents:number;bank_code:string;status:string;created_at:string};
type Referral={id:number;referrer_id:number;referred_id:number;status:string;reward_cents:number;created_at:string};
type Ticket={id:number;user_id:number;subject:string;status:string;created_at:string};
type TicketMessage={id:number;author_id:number;body:string;created_at:string};

export default function Admin(){
 const [integrations,setIntegrations]=useState<Record<string,IntegrationItem>>({});
 const [secrets,setSecrets]=useState({metrapi_api_key:"",telegram_bot_token:"",telegram_proxy:"",telegram_bot_username:""});
 const [searches,setSearches]=useState<SearchDiag[]>([]);
 const [tgDiag,setTgDiag]=useState<unknown>(null);const [metrapiDiag,setMetrapiDiag]=useState<unknown>(null);
 const [userId,setUserId]=useState("");const [queue,setQueue]=useState<QueueItem[]>([]);
 const [users,setUsers]=useState<UserRow[]>([]);const [userQuery,setUserQuery]=useState("");const [topupAmount,setTopupAmount]=useState("");const [topupReason,setTopupReason]=useState("");
 const [payouts,setPayouts]=useState<Payout[]>([]);const [referrals,setReferrals]=useState<Referral[]>([]);const [refReward,setRefReward]=useState("1000");
 const [tickets,setTickets]=useState<Ticket[]>([]);const [activeTicket,setActiveTicket]=useState<Ticket|null>(null);const [ticketMessages,setTicketMessages]=useState<TicketMessage[]>([]);const [reply,setReply]=useState("");
 const [error,setError]=useState("");const [message,setMessage]=useState("");const [busy,setBusy]=useState(false);
 const load=useCallback(async()=>{setBusy(true);setError("");try{const [i,s]=await Promise.all([api<{integrations:Record<string,IntegrationItem>}>("/v1/admin/integrations"),api<{items:SearchDiag[]}>("/v1/admin/notifications/searches")]);setIntegrations(i.integrations||{});setSearches(s.items||[])}catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить панель.")}finally{setBusy(false)}},[]);
 useEffect(()=>{void load()},[load]);
 const fmt=(v?:string)=>v?new Date(v).toLocaleString("ru-RU"):"—";
 const money=(c:number)=>new Intl.NumberFormat("ru-RU",{style:"currency",currency:"RUB",maximumFractionDigits:2}).format(c/100);
 const showDiag=(v:unknown)=>v?<pre className="admin-json">{JSON.stringify(v,null,2)}</pre>:<small>Проверка не запускалась.</small>;
 async function saveSecrets(){try{const values=Object.fromEntries(Object.entries(secrets).filter(([,v])=>v.trim()));await api("/v1/admin/integrations",{method:"PUT",body:JSON.stringify(values)});setSecrets({metrapi_api_key:"",telegram_bot_token:"",telegram_proxy:"",telegram_bot_username:""});setMessage("Настройки сохранены. Секреты зашифрованы и скрыты от браузера.");await load()}catch(e){setError(e instanceof Error?e.message:"Не удалось сохранить интеграции.")}}
 async function diagnose(kind:"telegram"|"metrapi"){try{const v=await api<unknown>("/v1/admin/diagnostics/"+kind,{method:"POST"});if(kind==="telegram")setTgDiag(v);else setMetrapiDiag(v);setMessage("Проверка завершена.")}catch(e){const v={ok:false,error:e instanceof Error?e.message:"Ошибка"};if(kind==="telegram")setTgDiag(v);else setMetrapiDiag(v)}}
 async function loadQueue(){try{const v=await api<{items:QueueItem[]}>("/v1/admin/users/"+userId+"/notification-queue");setQueue(v.items||[])}catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить очередь.")}}
 async function clearQueue(){try{const v=await api<{removed:number}>("/v1/admin/users/"+userId+"/notification-queue",{method:"DELETE"});setQueue([]);setMessage("Удалено заданий: "+v.removed)}catch(e){setError(e instanceof Error?e.message:"Не удалось очистить очередь.")}}
 async function loadUsers(){try{const v=await api<{items:UserRow[];total:number}>("/v1/admin/users?q="+encodeURIComponent(userQuery));setUsers(v.items||[]);setMessage("Найдено пользователей: "+v.total)}catch(e){setError(e instanceof Error?e.message:"Не удалось найти пользователей.")}}
 async function topup(id:number){const amount=Number(topupAmount);if(!Number.isFinite(amount)||amount<=0){setError("Укажите сумму пополнения.");return}try{await api("/v1/admin/users/"+id+"/topups",{method:"POST",body:JSON.stringify({amount_cents:Math.round(amount*100),reason:topupReason,idempotency_key:crypto.randomUUID()})});setTopupAmount("");setTopupReason("");setMessage("Баланс пользователя #"+id+" пополнен.");await loadUsers()}catch(e){setError(e instanceof Error?e.message:"Не удалось пополнить баланс.")}}
 async function userActive(u:UserRow){try{await api("/v1/admin/users/"+u.id+"/active",{method:"PATCH",body:JSON.stringify({active:!u.is_active})});setUsers(v=>v.map(x=>x.id===u.id?{...x,is_active:!u.is_active}:x))}catch(e){setError(e instanceof Error?e.message:"Не удалось изменить доступ.")}}
 async function subscription(u:UserRow,status:"active"|"inactive"){try{await api("/v1/admin/users/"+u.id+"/subscription",{method:"PUT",body:JSON.stringify({status,expires_at:null})});await loadUsers()}catch(e){setError(e instanceof Error?e.message:"Не удалось изменить подписку.")}}
 async function loadPayouts(){try{const v=await api<{items:Payout[]}>("/v1/admin/payouts");setPayouts(v.items||[])}catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить выплаты.")}}
 async function payout(id:number,status:"paid"|"rejected"){try{await api("/v1/admin/payouts/"+id+"/status",{method:"PATCH",body:JSON.stringify({status,reason:"Решение администратора"})});await loadPayouts()}catch(e){setError(e instanceof Error?e.message:"Не удалось изменить выплату.")}}
 async function loadReferrals(){try{const v=await api<{items:Referral[]}>("/v1/admin/referrals");setReferrals(v.items||[])}catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить начисления.")}}
 async function referral(id:number,status:"approved"|"rejected"){try{await api("/v1/admin/referrals/"+id+"/status",{method:"PATCH",body:JSON.stringify({status,reward_cents:status==="approved"?Math.round(Number(refReward)*100):0})});await loadReferrals()}catch(e){setError(e instanceof Error?e.message:"Не удалось обработать начисление.")}}
 async function loadTickets(){try{const v=await api<{items:Ticket[]}>("/v1/admin/tickets");setTickets(v.items||[])}catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить обращения.")}}
 async function openTicket(t:Ticket){setActiveTicket(t);try{const v=await api<{items:TicketMessage[]}>("/v1/admin/tickets/"+t.id+"/messages");setTicketMessages(v.items||[])}catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить переписку.")}}
 async function sendReply(){if(!activeTicket||!reply.trim())return;try{const v=await api<TicketMessage>("/v1/admin/tickets/"+activeTicket.id+"/messages",{method:"POST",body:JSON.stringify({message:reply})});setTicketMessages(x=>[...x,v]);setReply("");await loadTickets()}catch(e){setError(e instanceof Error?e.message:"Не удалось отправить ответ.")}}
 async function ticketStatus(status:"open"|"pending"|"closed"){if(!activeTicket)return;try{const v=await api<Ticket>("/v1/admin/tickets/"+activeTicket.id+"/status",{method:"PATCH",body:JSON.stringify({status})});setActiveTicket(v);setTickets(x=>x.map(t=>t.id===v.id?v:t))}catch(e){setError(e instanceof Error?e.message:"Не удалось изменить статус.")}}

 return <section className="admin-page wrap">
  <div className="admin-heading"><div><span className="eyebrow">ЗАКРЫТЫЙ РАЗДЕЛ</span><h1>Администрирование</h1><p>Пользователи, баланс, выплаты, интеграции, поддержка и мониторинг.</p></div><div className="admin-actions"><button className="btn quiet" onClick={()=>void load()} disabled={busy}>Обновить</button><Link href="/" className="btn quiet">На сайт</Link></div></div>
  {error&&<div className="error-box">{error}</div>}{message&&<div className="success-box">{message}</div>}
  <section className="admin-section"><div className="admin-section-head"><div><h2>Интеграции</h2><p>Секреты сохраняются зашифрованными и не показываются повторно.</p></div></div>
   <div className="admin-grid">
    <div className="admin-card"><div className="admin-card-head"><b>Metrapi</b><span className={integrations.metrapi_api_key?.configured?"status-on":"status-off"}>{integrations.metrapi_api_key?.configured?"Настроен":"Не настроен"}</span></div><label>Новый API-ключ<input type="password" autoComplete="new-password" value={secrets.metrapi_api_key} onChange={e=>setSecrets(v=>({...v,metrapi_api_key:e.target.value}))}/></label></div>
    <div className="admin-card"><div className="admin-card-head"><b>Telegram</b><span className={integrations.telegram_bot_token?.configured?"status-on":"status-off"}>{integrations.telegram_bot_token?.configured?"Настроен":"Не настроен"}</span></div><label>Новый Bot Token<input type="password" autoComplete="new-password" value={secrets.telegram_bot_token} onChange={e=>setSecrets(v=>({...v,telegram_bot_token:e.target.value}))}/></label><label>Username бота<input value={secrets.telegram_bot_username} onChange={e=>setSecrets(v=>({...v,telegram_bot_username:e.target.value}))} placeholder="@bot"/></label></div>
    <div className="admin-card"><div className="admin-card-head"><b>Telegram Proxy</b><span className={integrations.telegram_proxy?.configured?"status-on":"status-off"}>{integrations.telegram_proxy?.configured?"Настроен":"Не настроен"}</span></div><label>Proxy URL<input type="password" autoComplete="new-password" value={secrets.telegram_proxy} onChange={e=>setSecrets(v=>({...v,telegram_proxy:e.target.value}))} placeholder="socks5://host:port"/></label></div>
   </div>
   <div className="admin-row-actions"><button className="btn primary" onClick={saveSecrets}>Сохранить интеграции</button><button className="btn quiet" onClick={()=>void diagnose("telegram")}>Проверить Telegram</button><button className="btn quiet" onClick={()=>void diagnose("metrapi")}>Проверить Metrapi</button></div>
   <div className="admin-grid"><div className="admin-card"><h3>Telegram · getMe</h3>{showDiag(tgDiag)}</div><div className="admin-card"><h3>Metrapi · feed</h3>{showDiag(metrapiDiag)}</div></div>
  </section>
  <section className="admin-section"><div className="admin-section-head"><div><h2>Пользователи и доступ</h2><p>Поиск по ID, email или имени; управление подпиской и балансом.</p></div></div>
   <div className="queue-lookup"><label>Поиск<input value={userQuery} onChange={e=>setUserQuery(e.target.value)} placeholder="ID, email, имя"/></label><button className="btn primary" onClick={()=>void loadUsers()}>Найти</button></div>
   <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>Аккаунт</th><th>Доступ</th><th>Баланс</th><th>Подписка</th><th>Действия</th><th>Пополнение, ₽</th></tr></thead><tbody>
    {users.map(u=><tr key={u.id}><td><b>#{u.id} · {u.name}</b><small>{u.email}</small></td><td><button className="text-button" onClick={()=>void userActive(u)}>{u.is_active?"Активен":"Заблокирован"}</button></td><td>{money(u.balance_cents)}</td><td>{u.subscription_status||"—"}<small>{fmt(u.subscription_expires_at)}</small></td><td><div className="table-actions"><button onClick={()=>void subscription(u,"active")}>Включить</button><button onClick={()=>void subscription(u,"inactive")}>Отключить</button></div></td><td><div className="table-actions"><input className="mini-input" type="number" min="1" step="0.01" value={topupAmount} onChange={e=>setTopupAmount(e.target.value)} placeholder="Сумма"/><button onClick={()=>void topup(u.id)}>Зачислить</button></div></td></tr>)}
    {!users.length&&<tr><td colSpan={6}>Сначала выполните поиск пользователей.</td></tr>}
   </tbody></table></div><input className="wide-mini-input" value={topupReason} onChange={e=>setTopupReason(e.target.value)} placeholder="Причина ручного пополнения"/>
  </section>
  <section className="admin-section"><div className="admin-section-head"><div><h2>Выплаты</h2><p>Отклонение заявки возвращает резервированную сумму на баланс.</p></div><button className="btn quiet" onClick={()=>void loadPayouts()}>Обновить</button></div>
   <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>Заявка</th><th>Пользователь</th><th>Сумма</th><th>Банк</th><th>Статус</th><th>Действие</th></tr></thead><tbody>
    {payouts.map(p=><tr key={p.id}><td>#{p.id}<small>{fmt(p.created_at)}</small></td><td>#{p.user_id}</td><td>{money(p.amount_cents)}</td><td>{p.bank_code}</td><td>{p.status}</td><td>{p.status==="pending"?<div className="table-actions"><button onClick={()=>void payout(p.id,"paid")}>Выплачена</button><button onClick={()=>void payout(p.id,"rejected")}>Отклонить</button></div>:"—"}</td></tr>)}
    {!payouts.length&&<tr><td colSpan={6}>Нажмите «Обновить» для загрузки заявок.</td></tr>}
   </tbody></table></div>
  </section>
  <section className="admin-section"><div className="admin-section-head"><div><h2>Партнёрские начисления</h2><p>Одобрение начисления с идемпотентным зачислением на баланс.</p></div><button className="btn quiet" onClick={()=>void loadReferrals()}>Обновить</button></div>
   <div className="queue-lookup"><label>Начисление, ₽<input type="number" min="0.01" step="0.01" value={refReward} onChange={e=>setRefReward(e.target.value)}/></label></div>
   <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>Событие</th><th>Партнёр</th><th>Приглашённый</th><th>Статус</th><th>Сумма</th><th>Решение</th></tr></thead><tbody>
    {referrals.map(r=><tr key={r.id}><td>#{r.id}<small>{fmt(r.created_at)}</small></td><td>#{r.referrer_id}</td><td>#{r.referred_id}</td><td>{r.status}</td><td>{money(r.reward_cents)}</td><td>{r.status==="registered"?<div className="table-actions"><button onClick={()=>void referral(r.id,"approved")}>Одобрить</button><button onClick={()=>void referral(r.id,"rejected")}>Отклонить</button></div>:"—"}</td></tr>)}
    {!referrals.length&&<tr><td colSpan={6}>Нажмите «Обновить» для загрузки начислений.</td></tr>}
   </tbody></table></div>
  </section>
  <section className="admin-section"><div className="admin-section-head"><div><h2>Поддержка</h2><p>Тикеты, ответы и статусы обращений.</p></div><button className="btn quiet" onClick={()=>void loadTickets()}>Обновить</button></div>
   <div className="admin-support-grid"><div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>Тикет</th><th>Пользователь</th><th>Статус</th></tr></thead><tbody>{tickets.map(t=><tr key={t.id} className="click-row" onClick={()=>void openTicket(t)}><td>#{t.id}<small>{t.subject}</small></td><td>#{t.user_id}</td><td>{t.status}</td></tr>)}{!tickets.length&&<tr><td colSpan={3}>Нажмите «Обновить».</td></tr>}</tbody></table></div>
    <div className="admin-card"><h3>{activeTicket?"#"+activeTicket.id+" · "+activeTicket.subject:"Выберите тикет"}</h3>{activeTicket&&<><div className="ticket-messages">{ticketMessages.map(m=><div key={m.id} className="ticket-message"><b>#{m.author_id}</b><p>{m.body}</p><small>{fmt(m.created_at)}</small></div>)}</div><textarea className="reply-textarea" value={reply} onChange={e=>setReply(e.target.value)} placeholder="Ответ пользователю"/><button className="btn primary" disabled={!reply.trim()} onClick={()=>void sendReply()}>Ответить</button><div className="table-actions"><button onClick={()=>void ticketStatus("open")}>Открыть</button><button onClick={()=>void ticketStatus("pending")}>Ожидает</button><button onClick={()=>void ticketStatus("closed")}>Закрыть</button></div></>}</div>
   </div>
  </section>
  <section className="admin-section"><div className="admin-section-head"><div><h2>Состояние мониторинга</h2><p>Курсоры, события, сверка и ошибки.</p></div><b>{searches.length} поисков</b></div>
   <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>Поиск / пользователь</th><th>Telegram</th><th>Следующая проверка</th><th>Последнее событие</th><th>Сверка</th><th>Ошибка</th></tr></thead><tbody>
    {searches.map(s=><tr key={s.id}><td><b>{s.name}</b><small>ID {s.id} · пользователь {s.user_id}</small><small>Курсор: {s.cursor||"начальный since"}</small><small>С начала: {fmt(s.since_at)}</small><small>Успешное чтение: {fmt(s.last_successful_poll_at)}</small><small>Аренда ленты: {fmt(s.feed_lease_until)}</small><small>Аренда сверки: {fmt(s.reconcile_lease_until)}</small></td><td>{s.notifications_enabled?"Включены":"Выключены"}<small>{fmt(s.notifications_enabled_at)}</small></td><td>{fmt(s.next_poll_at)}</td><td>{s.last_event_count} событий<small>{fmt(s.last_event_at)}</small></td><td>{s.last_reconcile_count} совпадений<small>{fmt(s.last_reconcile_at)}</small></td><td className="admin-error">{s.last_error||s.last_reconcile_error||"—"}</td></tr>)}
    {!searches.length&&<tr><td colSpan={6}>Подходящих поисков нет.</td></tr>}
   </tbody></table></div>
  </section>
  <section className="admin-section"><div className="admin-section-head"><div><h2>Очередь пользователя</h2><p>Ближайшая попытка и причина задержки.</p></div></div>
   <div className="queue-lookup"><label>ID пользователя<input inputMode="numeric" value={userId} onChange={e=>setUserId(e.target.value)} placeholder="Например, 42"/></label><button className="btn primary" disabled={!userId.trim()} onClick={()=>void loadQueue()}>Показать</button><button className="btn quiet danger" disabled={!userId.trim()||!queue.length} onClick={()=>void clearQueue()}>Очистить ожидающие</button></div>
   <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>ID / Поиск</th><th>Статус</th><th>Попытки</th><th>Следующая попытка</th><th>Отправлено</th><th>Ошибка</th></tr></thead><tbody>
    {queue.map(q=><tr key={q.id}><td>#{q.id}<small>{q.search_name} · поиск #{q.saved_search_id}</small><small>{q.listing_title||"Объявление"} · {q.source||"площадка не указана"} · фото {q.photo_count}</small><small>{q.dedup_key}</small><small>Включено: {fmt(q.notifications_enabled_at)} · аренда: {fmt(q.lease_until)}</small>{q.original_url&&<small><a href={q.original_url} target="_blank" rel="noreferrer">Оригинал</a></small>}</td><td>{q.status}</td><td>{q.attempts} / фото {q.photo_attempts}</td><td>{fmt(q.next_attempt_at)}</td><td>{fmt(q.sent_at)}</td><td className="admin-error">{q.last_error||"—"}</td></tr>)}
    {!queue.length&&<tr><td colSpan={6}>Очередь не загружена или пуста.</td></tr>}
   </tbody></table></div>
  </section>
 </section>;
}
