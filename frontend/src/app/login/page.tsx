"use client";
import Link from "next/link";
import {FormEvent,useState} from "react";
import {api} from "@/lib/api";

export default function Login(){
 const [email,setEmail]=useState("");
 const [password,setPassword]=useState("");
 const [error,setError]=useState("");
 const [busy,setBusy]=useState(false);
 async function submit(e:FormEvent){
  e.preventDefault();setBusy(true);setError("");
  try{
   await api("/v1/account/login",{method:"POST",body:JSON.stringify({email,password})});
   window.location.assign("/dashboard/");
  }catch(x){setError(x instanceof Error?x.message:"Не удалось войти.");}
  finally{setBusy(false);}
 }
 return <section className="auth"><div className="panel">
  <span className="eyebrow">ЛИЧНЫЙ КАБИНЕТ</span><h1>С возвращением</h1>
  <p>Войдите, чтобы открыть сохранённые поиски, избранное и уведомления.</p>
  <form className="form" onSubmit={submit}>
   <label>Email<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)}/></label>
   <label>Пароль<input type="password" required autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
   {error&&<div className="error-box">{error}</div>}
   <button className="btn primary" disabled={busy}>{busy?"Входим…":"Войти"}</button>
  </form>
  <p><Link className="text" href="/forgot-password/">Забыли пароль?</Link></p>
  <p>Не получили письмо? <Link className="text" href="/verify-email/">Отправить подтверждение ещё раз</Link></p>
  <p>Нет аккаунта? <Link className="text" href="/register/">Зарегистрироваться</Link></p>
 </div></section>;
}
