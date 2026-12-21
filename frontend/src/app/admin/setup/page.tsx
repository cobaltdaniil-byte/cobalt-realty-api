"use client";

import Link from "next/link";
import {FormEvent,useState} from "react";
import {api} from "@/lib/api";

export default function AdminSetup(){
 const [name,setName]=useState("");
 const [email,setEmail]=useState("");
 const [password,setPassword]=useState("");
 const [token,setToken]=useState("");
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);
 async function submit(event:FormEvent){
  event.preventDefault();setBusy(true);setError("");setNotice("");
  try{
   const result=await api<{message:string}>("/v1/admin/bootstrap",{
    method:"POST",body:JSON.stringify({name,email,password,token})
   });
   setNotice(result.message||"Администратор создан. Подтвердите email.");
   setPassword("");setToken("");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось создать первого администратора.");}
  finally{setBusy(false);}
 }
 return <section className="auth"><div className="panel">
  <span className="eyebrow">ПЕРВИЧНАЯ НАСТРОЙКА</span>
  <h1>Создать администратора</h1>
  <p>Эта форма работает только пока в базе ещё нет администраторов и только с одноразовым секретом сервера.</p>
  <form className="form" onSubmit={submit}>
   <label>Имя<input required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></label>
   <label>Email<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)}/></label>
   <label>Пароль<input type="password" required minLength={12} maxLength={200} autoComplete="new-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
   <label>Токен первичной настройки<input type="password" required autoComplete="off" value={token} onChange={e=>setToken(e.target.value)}/></label>
   {error&&<div className="error-box">{error}</div>}
   {notice&&<div className="success-box">{notice}</div>}
   <button className="btn primary" disabled={busy}>{busy?"Создаём…":"Создать первого администратора"}</button>
  </form>
  <p><Link className="text" href="/admin/login/">Перейти ко входу администратора</Link></p>
 </div></section>;
}
