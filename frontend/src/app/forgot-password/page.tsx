"use client";
import Link from "next/link";
import {FormEvent,useState} from "react";
import {api} from "@/lib/api";

export default function ForgotPassword(){
 const [email,setEmail]=useState("");
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);
 async function submit(e:FormEvent){
  e.preventDefault();setBusy(true);setError("");setNotice("");
  try{
   const result=await api<{message:string}>("/v1/account/password/forgot",{method:"POST",body:JSON.stringify({email})});
   setNotice(result.message||"Если аккаунт существует, инструкция отправлена.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось отправить письмо.");}
  finally{setBusy(false);}
 }
 return <section className="auth"><div className="panel">
  <span className="eyebrow">ВОССТАНОВЛЕНИЕ ДОСТУПА</span><h1>Забыли пароль?</h1>
  <p>Укажите email аккаунта. Мы отправим одноразовую ссылку для создания нового пароля.</p>
  <form className="form" onSubmit={submit}>
   <label>Email<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)}/></label>
   {error&&<div className="error-box">{error}</div>}
   {notice&&<div className="success-box">{notice}</div>}
   <button className="btn primary" disabled={busy}>{busy?"Отправляем…":"Отправить ссылку"}</button>
  </form>
  <p><Link className="text" href="/login/">Вернуться ко входу</Link></p>
 </div></section>;
}
