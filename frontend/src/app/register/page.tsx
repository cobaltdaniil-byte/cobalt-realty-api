"use client";
import Link from "next/link";
import {FormEvent,useState} from "react";
import {api} from "@/lib/api";

export default function Register(){
 const [name,setName]=useState("");
 const [email,setEmail]=useState("");
 const [password,setPassword]=useState("");
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);
 async function submit(e:FormEvent){
  e.preventDefault();setBusy(true);setError("");setNotice("");
  try{
   const referralCode=new URLSearchParams(window.location.search).get("ref")||"";
   const result=await api<{email_sent:boolean;message:string}>("/v1/account/register",{
    method:"POST",body:JSON.stringify({name,email,password,referral_code:referralCode})
   });
   setNotice(result.message||"Аккаунт создан. Проверьте почту.");
   setPassword("");
  }catch(x){setError(x instanceof Error?x.message:"Не удалось зарегистрироваться.");}
  finally{setBusy(false);}
 }
 return <section className="auth"><div className="panel">
  <span className="eyebrow">COBALT REALTY</span><h1>Создать аккаунт</h1>
  <p>Сохраняйте фильтры и получайте подходящие предложения.</p>
  <form className="form" onSubmit={submit}>
   <label>Имя<input required maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></label>
   <label>Email<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)}/></label>
   <label>Пароль<input type="password" required minLength={10} autoComplete="new-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
   {error&&<div className="error-box">{error}</div>}
   {notice&&<div className="success-box">{notice}</div>}
   <button className="btn primary" disabled={busy}>{busy?"Создаём…":"Зарегистрироваться"}</button>
  </form>
  <p>Уже есть аккаунт? <Link className="text" href="/login/">Войти</Link></p>
 </div></section>;
}
