"use client";

import {useCallback,useEffect,useState} from "react";
import Link from "next/link";
import {api} from "@/lib/api";

type IntegrationItem={configured:boolean;updated_at?:string;username?:string};
type SearchDiagnostics={id:number;user_id:number;name:string;filters:unknown;notifications_enabled:boolean;notifications_enabled_at?:string;cursor?:string;next_poll_at?:string;last_error?:string;last_reconcile_at?:string;last_reconcile_count:number;last_reconcile_error?:string;last_event_at?:string;last_event_count:number};
type QueueItem={id:number;dedup_key:string;search_name:string;status:string;attempts:number;photo_attempts:number;next_attempt_at:string;sent_at?:string;last_error?:string;created_at:string};

export default function Admin(){
 const [integrations,setIntegrations]=useState<Record<string,IntegrationItem>>({});
 const [secrets,setSecrets]=useState({metrapi_api_key:"",telegram_bot_token:"",telegram_proxy:"",telegram_bot_username:""});
 const [searches,setSearches]=useState<SearchDiagnostics[]>([]);
 const [telegramDiagnostic,setTelegramDiagnostic]=useState<unknown>(null);
 const [metrapiDiagnostic,setMetrapiDiagnostic]=useState<unknown>(null);
 const [userId,setUserId]=useState("");
 const [queue,setQueue]=useState<QueueItem[]>([]);
 const [message,setMessage]=useState("");
 const [error,setError]=useState("");
 const [busy,setBusy]=useState(false);

 const load=useCallback(async()=>{
  setBusy(true);setError("");
  try{
   const [i,s]=await Promise.all([
    api<{integrations:Record<string,IntegrationItem>}>("/v1/admin/integrations"),
    api<{items:SearchDiagnostics[]}>("/v1/admin/notifications/searches")
   ]);
   setIntegrations(i.integrations||{});setSearches(s.items||[]);
  }catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить панель администратора.")}finally{setBusy(false)}
 },[]);
 useEffect(()=>{void load()},[load]);

 async function saveSecrets(){
  setError("");setMessage("");
  try{
   const values=Object.fromEntries(Object.entries(secrets).filter(([,v])=>v.trim()!==""));
   await api("/v1/admin/integrations",{method:"PUT",body:JSON.stringify(values)});
   setSecrets({metrapi_api_key:"",telegram_bot_token:"",telegram_proxy:"",telegram_bot_username:""});
   setMessage("Настройки сохранены. Секреты зашифрованы и не возвращаются браузеру.");
   await load();
  }catch(e){setError(e instanceof Error?e.message:"Не удалось сохранить интеграции.")}
 }
 async function diagnose(kind:"telegram"|"metrapi"){
  setError("");setMessage("");
  try{
   const result=await api<unknown>("/v1/admin/diagnostics/"+kind,{method:"POST"});
   if(kind==="telegram")setTelegramDiagnostic(result);else setMetrapiDiagnostic(result);
   setMessage(kind==="telegram"?"Проверка Telegram завершена.":"Проверка Metrapi завершена.");
  }catch(e){const text=e instanceof Error?e.message:"Проверка не прошла.";if(kind==="telegram")setTelegramDiagnostic({ok:false,error:text});else setMetrapiDiagnostic({ok:false,error:text});}
 }
 async function loadQueue(){
  setError("");setMessage("");
  try{const result=await api<{items:QueueItem[]}>("/v1/admin/users/"+encodeURIComponent(userId)+"/notification-queue");setQueue(result.items||[]);setMessage("Очередь пользователя загружена.");}
  catch(e){setError(e instanceof Error?e.message:"Не удалось загрузить очередь.")}
 }
 async function clearQueue(){
  setError("");setMessage("");
  try{const result=await api<{removed:number}>("/v1/admin/users/"+encodeURIComponent(userId)+"/notification-queue",{method:"DELETE"});setQueue([]);setMessage("Удалено заданий: "+result.removed);}
  catch(e){setError(e instanceof Error?e.message:"Не удалось очистить очередь.")}
 }
 const format=(value?:string)=>value?new Date(value).toLocaleString("ru-RU"):"—";
 const renderDiagnostic=(value:unknown)=>value?<pre className="admin-json">{JSON.stringify(value,null,2)}</pre>:null;

 return <section className="admin-page wrap">
  <div className="admin-heading">
   <div><span className="eyebrow">ЗАКРЫТЫЙ РАЗДЕЛ</span><h1>Администрирование</h1><p>Интеграции, уведомления и диагностика серверных процессов.</p></div>
   <div className="admin-actions"><button className="btn quiet" onClick={()=>void load()} disabled={busy}>Обновить</button><Link href="/" className="btn quiet">На сайт</Link></div>
  </div>
  {error&&<div className="error-box">{error}</div>}
  {message&&<div className="success-box">{message}</div>}
  <section className="admin-section">
   <div className="admin-section-head"><div><h2>Интеграции</h2><p>Секреты видны только серверу. При сохранении браузер отправляет новое значение; существующие ключи обратно не выдаются.</p></div></div>
   <div className="admin-grid">
    <div className="admin-card">
     <div className="admin-card-head"><b>Metrapi API</b><span className={integrations.metrapi_api_key?.configured?"status-on":"status-off"}>{integrations.metrapi_api_key?.configured?"Настроен":"Не настроен"}</span></div>
     <label>Новый API-ключ<input type="password" autoComplete="new-password" value={secrets.metrapi_api_key} onChange={e=>setSecrets(v=>({...v,metrapi_api_key:e.target.value}))} placeholder="Вставить ключ"/></label>
     <small>Ключ хранится в MySQL в зашифрованном виде.</small>
     {integrations.metrapi_api_key?.updated_at&&<small>Изменён: {format(integrations.metrapi_api_key.updated_at)}</small>}
    </div>
    <div className="admin-card">
     <div className="admin-card-head"><b>Telegram Bot API</b><span className={integrations.telegram_bot_token?.configured?"status-on":"status-off"}>{integrations.telegram_bot_token?.configured?"Настроен":"Не настроен"}</span></div>
     <label>Новый Bot Token<input type="password" autoComplete="new-password" value={secrets.telegram_bot_token} onChange={e=>setSecrets(v=>({...v,telegram_bot_token:e.target.value}))} placeholder="123456:…"/></label>
     <label>Username бота<input value={secrets.telegram_bot_username} onChange={e=>setSecrets(v=>({...v,telegram_bot_username:e.target.value}))} placeholder="@your_bot"/></label>
     <small>Username используется для ссылок привязки. Токен зашифрован на сервере.</small>
    </div>
    <div className="admin-card">
     <div className="admin-card-head"><b>Telegram Proxy</b><span className={integrations.telegram_proxy?.configured?"status-on":"status-off"}>{integrations.telegram_proxy?.configured?"Настроен":"Не настроен"}</span></div>
     <label>Прокси URL<input type="password" autoComplete="new-password" value={secrets.telegram_proxy} onChange={e=>setSecrets(v=>({...v,telegram_proxy:e.target.value}))} placeholder="socks5://user:pass@host:port"/></label>
     <small>Поддерживаются SOCKS5/SOCKS5h, HTTP и HTTPS.</small>
    </div>
   </div>
   <div className="admin-row-actions"><button className="btn primary" onClick={saveSecrets}>Сохранить настройки</button><button className="btn quiet" onClick={()=>void diagnose("telegram")}>Проверить Telegram · getMe</button><button className="btn quiet" onClick={()=>void diagnose("metrapi")}>Проверить Metrapi · feed</button></div>
   <div className="admin-grid">
    <div className="admin-card"><h3>Диагностика Telegram</h3>{renderDiagnostic(telegramDiagnostic)||<small>Проверка не запускалась.</small>}</div>
    <div className="admin-card"><h3>Диагностика Metrapi</h3>{renderDiagnostic(metrapiDiagnostic)||<small>Проверка не запускалась.</small>}</div>
   </div>
  </section>
  <section className="admin-section">
   <div className="admin-section-head"><div><h2>Состояние мониторинга</h2><p>Срез сохранённых поисков, курсоров и последней сверки.</p></div><b>{searches.length} поисков</b></div>
   <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>Поиск / пользователь</th><th>Telegram</th><th>Следующая проверка</th><th>Последнее событие</th><th>Сверка</th><th>Ошибка</th></tr></thead><tbody>
    {searches.map(s=><tr key={s.id}><td><b>{s.name}</b><small>ID {s.id} · пользователь {s.user_id}</small><small>Курсор: {s.cursor||"начальный since"}</small></td><td>{s.notifications_enabled?"Включены":"Выключены"}<small>{format(s.notifications_enabled_at)}</small></td><td>{format(s.next_poll_at)}</td><td>{s.last_event_count} событий<small>{format(s.last_event_at)}</small></td><td>{s.last_reconcile_count} совпадений<small>{format(s.last_reconcile_at)}</small></td><td className="admin-error">{s.last_error||s.last_reconcile_error||"—"}</td></tr>)}
    {!searches.length&&<tr><td colSpan={6}>Поисков, подходящих для уведомлений, пока нет.</td></tr>}
   </tbody></table></div>
  </section>
  <section className="admin-section">
   <div className="admin-section-head"><div><h2>Очередь пользователя</h2><p>Статусы, попытки, ближайшая отправка и последняя ошибка.</p></div></div>
   <div className="queue-lookup"><label>ID пользователя<input inputMode="numeric" value={userId} onChange={e=>setUserId(e.target.value)} placeholder="Например, 42"/></label><button className="btn primary" disabled={!userId.trim()} onClick={loadQueue}>Показать очередь</button><button className="btn quiet danger" disabled={!userId.trim()||!queue.length} onClick={clearQueue}>Очистить ожидающие</button></div>
   <div className="admin-table-wrap"><table className="admin-table"><thead><tr><th>ID / Поиск</th><th>Статус</th><th>Попытки</th><th>Следующая попытка</th><th>Отправлено</th><th>Причина задержки</th></tr></thead><tbody>
    {queue.map(q=><tr key={q.id}><td>#{q.id}<small>{q.search_name}</small><small>{q.dedup_key}</small></td><td>{q.status}</td><td>{q.attempts} / фото {q.photo_attempts}</td><td>{format(q.next_attempt_at)}</td><td>{format(q.sent_at)}</td><td className="admin-error">{q.last_error||"—"}</td></tr>)}
    {!queue.length&&<tr><td colSpan={6}>Очередь не загружена или в ней нет заданий.</td></tr>}
   </tbody></table></div>
  </section>
 </section>;
}
