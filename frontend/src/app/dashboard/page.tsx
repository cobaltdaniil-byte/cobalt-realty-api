"use client";

import Link from "next/link";
import {useCallback,useEffect,useState} from "react";
import {api} from "@/lib/api";
import {statusLabel} from "@/lib/status-labels";
import {displayFilterName,displayFilterValue} from "@/lib/display-labels";

type Me={id:number;email:string;name:string;city?:string;theme?:string;balance_cents?:number;is_admin?:boolean;subscription?:{status?:string;active:boolean;expires_at?:string|null}};
type Saved={id:number;name:string;filters:Record<string,unknown>;notifications_enabled:boolean;notifications_enabled_at?:string};
type TelegramStatus={connected:boolean;username?:string;first_name?:string;notifications_enabled:boolean;bot_username?:string;linked_at?:string};
type Ticket={id:number;subject:string;status:string;created_at:string;updated_at:string};
type Favorite={id:number;property_object_id:number;created_at:string};
type APIKeyRow={id:number;name:string;prefix:string;created_at:string;last_used_at?:string;revoked_at?:string};

export default function Dashboard(){
 const [me,setMe]=useState<Me|null>(null);
 const [searches,setSearches]=useState<Saved[]>([]);
 const [telegram,setTelegram]=useState<TelegramStatus|null>(null);
 const [tickets,setTickets]=useState<Ticket[]>([]);
 const [favorites,setFavorites]=useState<Favorite[]>([]);
 const [apiKeys,setApiKeys]=useState<APIKeyRow[]>([]);
 const [apiKeyName,setApiKeyName]=useState("");
 const [createdApiKey,setCreatedApiKey]=useState("");
 const [ticketSubject,setTicketSubject]=useState("");
 const [ticketMessage,setTicketMessage]=useState("");
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState("");
 const [message,setMessage]=useState("");
 const [telegramLinkUrl,setTelegramLinkUrl]=useState("");

 const load=useCallback(async()=>{
  setBusy(true);setError("");
  try{
   const [u,s,t,k,f,a]=await Promise.all([
    api<Me>("/v1/account/me"),
    api<{items:Saved[]}>("/v1/account/saved-searches"),
    api<TelegramStatus>("/v1/account/telegram"),
    api<{items:Ticket[]}>("/v1/account/tickets"),
    api<{items:Favorite[]}>("/v1/account/favorites"),
    api<{items:APIKeyRow[]}>("/v1/account/api-keys")
   ]);
   setMe(u);setSearches(s.items||[]);setTelegram(t);setTickets(k.items||[]);setFavorites(f.items||[]);setApiKeys(a.items||[]);
  }catch(e){setError(e instanceof Error?e.message:"Не удалось открыть кабинет.")}finally{setBusy(false)}
 },[]);
 useEffect(()=>{void load()},[load]);

 function savedSearchHref(row:Saved,edit=false){
  const params=new URLSearchParams();
  Object.entries(row.filters||{}).forEach(([key,value])=>{
   if(value!==undefined&&value!==null&&String(value)!==""){params.set(key,String(value));}
  });
  if(edit){
   params.set("edit_saved_id",String(row.id));
   params.set("edit_saved_name",row.name);
  }
  return "/?"+params.toString()+"#catalog";
 }

 async function toggleSearch(row:Saved,enabled:boolean){
  setError("");setMessage("");
  try{
   const result=await api<{notifications_enabled:boolean;notifications_enabled_at?:string}>("/v1/account/saved-searches/"+row.id+"/notifications",{method:"PATCH",body:JSON.stringify({enabled})});
   setSearches(v=>v.map(s=>s.id===row.id?{...s,notifications_enabled:result.notifications_enabled,notifications_enabled_at:result.notifications_enabled_at}:s));
   setMessage(enabled?"Уведомления для поиска включены. Отсчёт начинается с текущего времени.":"Уведомления для поиска выключены.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось изменить уведомления.")}
 }
 async function toggleTelegram(enabled:boolean){
  setError("");setMessage("");
  try{
   const result=await api<{connected:boolean;notifications_enabled:boolean}>("/v1/account/telegram/notifications",{method:"PATCH",body:JSON.stringify({enabled})});
   setTelegram(v=>({...v,connected:result.connected,notifications_enabled:result.notifications_enabled} as TelegramStatus));
   if(enabled) await load();
   setMessage(enabled?"Уведомления Telegram включены. Новые поиски отслеживаются с текущего времени.":"Уведомления Telegram выключены.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось изменить Telegram.")}
 }
 async function connectTelegram(){
  setError("");setMessage("");setTelegramLinkUrl("");
  // Open the tab synchronously in the click handler so popup blockers do not
  // discard the Telegram link after the network request completes.
  const popup=window.open("about:blank","_blank");
  if(popup)popup.opener=null;
  try{
   const result=await api<{url:string;expires_at:string}>("/v1/account/telegram/link-code",{method:"POST"});
   setTelegramLinkUrl(result.url);
   if(popup&&!popup.closed){popup.location.href=result.url;popup.focus();}
   setMessage("Ссылка привязки действует до "+new Date(result.expires_at).toLocaleTimeString("ru-RU")+". Откройте Telegram и нажмите Start.");
  }catch(e){
   if(popup&&!popup.closed)popup.close();
   setError(e instanceof Error?e.message:"Не удалось создать ссылку подключения.");
  }
 }
 async function unlinkTelegram(){
  setError("");setMessage("");
  try{await api("/v1/account/telegram",{method:"DELETE"});setTelegram({connected:false,notifications_enabled:false});setSearches(v=>v.map(s=>({...s,notifications_enabled:false})));setMessage("Telegram отключён.");}
  catch(e){setError(e instanceof Error?e.message:"Не удалось отключить Telegram.")}
 }
 async function deleteSearch(id:number){
  setError("");try{await api("/v1/account/saved-searches/"+id,{method:"DELETE"});setSearches(v=>v.filter(s=>s.id!==id));}
  catch(e){setError(e instanceof Error?e.message:"Не удалось удалить поиск.")}
 }
 async function createAPIKey(){
  setError("");setMessage("");setCreatedApiKey("");
  if(!apiKeyName.trim()){setError("Укажите название API-ключа.");return}
  try{
   const result=await api<{item:APIKeyRow;key:string}>("/v1/account/api-keys",{method:"POST",body:JSON.stringify({name:apiKeyName})});
   setApiKeys(v=>[result.item,...v]);setCreatedApiKey(result.key);setApiKeyName("");
   setMessage("API-ключ создан. Скопируйте полное значение — повторно оно не будет показано.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось создать API-ключ.")}
 }
 async function revokeAPIKey(id:number){
  setError("");setMessage("");
  try{
   const result=await api<{revoked_at:string}>("/v1/account/api-keys/"+id,{method:"DELETE"});
   setApiKeys(v=>v.map(k=>k.id===id?{...k,revoked_at:result.revoked_at}:k));
   setMessage("API-ключ отозван.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось отозвать API-ключ.")}
 }
 async function createTicket(){
  setError("");setMessage("");
  try{const row=await api<Ticket>("/v1/account/tickets",{method:"POST",body:JSON.stringify({subject:ticketSubject,message:ticketMessage})});setTickets(v=>[row,...v]);setTicketSubject("");setTicketMessage("");setMessage("Обращение создано.");}
  catch(e){setError(e instanceof Error?e.message:"Не удалось создать обращение.")}
 }
 async function logout(){await api("/v1/account/logout",{method:"POST"});window.location.assign("/")}
 const fmt=(v?:string)=>v?new Date(v).toLocaleString("ru-RU"):"—";
 const displayFilters=(f:Record<string,unknown>)=>Object.entries(f||{}).filter(([,v])=>String(v??"")!=="").slice(0,4).map(([k,v])=>displayFilterName(k)+": "+displayFilterValue(k,v)).join(" · ");

 return <section className="account-page wrap">
  <div className="account-heading"><div><span className="eyebrow">ВАШ ПРОФИЛЬ</span><h1>Личный кабинет</h1><p>Сохранённые условия, уведомления и обращения в поддержку.</p></div><Link href="/profile/" className="btn quiet">Настройки профиля</Link><div className="account-tools"><Link href="/partner/" className="btn quiet">Партнёрский кабинет</Link><button className="btn quiet" onClick={()=>void load()} disabled={busy}>Обновить</button><button className="btn quiet" onClick={logout}>Выйти</button></div></div>
  {error&&<div className="error-box">{error}</div>}{message&&<div className="success-box">{message}</div>}
  {!me?<div className="panel">Проверяем сессию…</div>:<>
   <div className="account-overview">
    <div className="account-card"><small>Аккаунт</small><b>{me.name}</b><span>{me.email}</span></div>
    <div className="account-card"><small>Баланс</small><b>{new Intl.NumberFormat("ru-RU",{style:"currency",currency:"RUB",maximumFractionDigits:0}).format((me.balance_cents||0)/100)}</b><span>Информация загружается из личного счёта</span></div>
    <div className="account-card"><small>Избранное</small><b>{favorites.length}</b><span>Сохранённых объектов</span></div>
    <div className="account-card"><small>Подписка</small><b className={me.subscription?.active?"status-on":"status-off"}>{me.subscription?.active?"Активна":"Не активна"}</b><span>{me.subscription?.active?(me.subscription.expires_at?"До "+new Date(me.subscription.expires_at).toLocaleDateString("ru-RU"):"Без срока действия"):"Уведомления и автоматический мониторинг отключены"}</span></div>
   </div>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Telegram-уведомления</h2><p>Новые объявления по вашим сохранённым поискам.</p></div><span className={telegram?.connected?"status-on":"status-off"}>{telegram?.connected?"Подключён":"Не подключён"}</span></div>
    {telegram?.connected?<div className="telegram-connected"><div><b>{telegram.username?"@"+telegram.username:telegram.first_name||"Telegram"}</b><small>Подключён: {fmt(telegram.linked_at)}</small></div><div className="account-tools"><button className="btn quiet" onClick={()=>void toggleTelegram(!telegram.notifications_enabled)}>{telegram.notifications_enabled?"Выключить уведомления":"Включить уведомления"}</button><button className="btn quiet danger" onClick={unlinkTelegram}>Отключить Telegram</button></div></div>:<div className="telegram-connect"><p>Привяжите Telegram через одноразовую ссылку. Код действует 10 минут.</p><button className="btn primary" onClick={connectTelegram}>Подключить Telegram →</button>{telegramLinkUrl&&<a className="btn quiet" href={telegramLinkUrl} target="_blank" rel="noopener noreferrer">Открыть Telegram ↗</a>}</div>}
    <small className="account-hint">Для автоматической доставки нужна действующая подписка. Повторное включение уведомлений начинает мониторинг с момента включения. Подключение и продление подписки сейчас выполняются администратором; онлайн-оплата будет добавлена после выбора платёжного провайдера.</small>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Сохранённые поиски</h2><p>Фильтры мониторятся независимо. Один объект в нескольких поисках не создаёт дубликат для пользователя.</p></div><b>{searches.length} поисков</b></div>
    <div className="save-search-row"><Link className="btn quiet" href="/#catalog">Создать поиск в каталоге</Link><small>Сохранение и редактирование выполняются рядом с фильтрами каталога.</small></div>
    <div className="saved-search-list">{searches.map(row=><article className="saved-search-card" key={row.id}>
     <div className="saved-search-main"><b>{row.name}</b><small>{displayFilters(row.filters)}</small><small>Создан: {fmt((row as any).created_at)}</small></div>
     <label className="switch-row"><input type="checkbox" checked={!!row.notifications_enabled} onChange={e=>void toggleSearch(row,e.target.checked)} disabled={!telegram?.connected||!telegram.notifications_enabled}/><span>Telegram</span></label>
     <div className="saved-search-actions"><Link href={savedSearchHref(row)}>Открыть</Link><Link href={savedSearchHref(row,true)}>Изменить</Link><button onClick={()=>void deleteSearch(row.id)}>Удалить</button></div>
    </article>)}{!searches.length&&<div className="empty-account">Пока нет сохранённых поисков. Создайте поиск в каталоге и сохраните его здесь.</div>}</div>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>CRM и API-интеграции</h2><p>Ключи дают read-only доступ к каталогу и фильтрам. Полный ключ показывается только один раз.</p></div><b>{apiKeys.filter(k=>!k.revoked_at).length} / 10 активных</b></div>
    <div className="save-search-row"><input value={apiKeyName} onChange={e=>setApiKeyName(e.target.value)} maxLength={80} placeholder="Например, CRM основной сайт"/><button className="btn primary" disabled={!apiKeyName.trim()} onClick={()=>void createAPIKey()}>Создать API-ключ</button></div>
    {createdApiKey&&<div className="created-api-key"><b>Новый ключ — скопируйте сейчас</b><code>{createdApiKey}</code><button className="btn quiet" onClick={()=>{void navigator.clipboard.writeText(createdApiKey).then(()=>setMessage("API-ключ скопирован."),()=>setError("Не удалось скопировать ключ."))}}>Копировать ключ</button></div>}
    <div className="saved-search-list">{apiKeys.map(key=><article className="saved-search-card" key={key.id}><div className="saved-search-main"><b>{key.name}</b><small>{key.prefix}••••••</small><small>Создан: {fmt(key.created_at)} · Последнее использование: {fmt(key.last_used_at)}</small></div><span className={key.revoked_at?"status-off":"status-on"}>{key.revoked_at?"Отозван":"Активен"}</span><div className="saved-search-actions">{!key.revoked_at&&<button onClick={()=>void revokeAPIKey(key.id)}>Отозвать</button>}</div></article>)}{!apiKeys.length&&<div className="empty-account">API-ключей пока нет.</div>}</div>
    <small className="account-hint">Запросы выполняются на сервере интеграции с заголовком X-API-Key. Не вставляйте секретный ключ в публичный JavaScript.</small>
   </section>
   <section className="account-section">
    <div className="account-section-head"><div><h2>Поддержка</h2><p>Создайте обращение и следите за его статусом.</p></div><b>{tickets.length} обращений</b></div>
    <div className="ticket-compose"><input value={ticketSubject} onChange={e=>setTicketSubject(e.target.value)} placeholder="Тема обращения"/><textarea value={ticketMessage} onChange={e=>setTicketMessage(e.target.value)} placeholder="Опишите вопрос или проблему"/><button className="btn primary" disabled={!ticketSubject.trim()||!ticketMessage.trim()} onClick={createTicket}>Создать обращение</button></div>
    <div className="ticket-list">{tickets.map(t=><div className="ticket-row" key={t.id}><b>#{t.id} · {t.subject}</b><span>{statusLabel("ticket",t.status)}</span><small>Создано: {fmt(t.created_at)}</small></div>)}{!tickets.length&&<div className="empty-account">Обращений пока нет.</div>}</div>
   </section>
  </>}
 </section>;
}
