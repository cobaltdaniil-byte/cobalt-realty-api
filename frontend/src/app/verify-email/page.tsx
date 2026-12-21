"use client";
import Link from "next/link";
import {FormEvent,useEffect,useState} from "react";
import {api} from "@/lib/api";

export default function VerifyEmail(){
 const [token,setToken]=useState("");
 const [email,setEmail]=useState("");
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);
 const [verified,setVerified]=useState(false);
 useEffect(()=>{
  const value=new URLSearchParams(window.location.search).get("token")||"";
  setToken(value);
  if(value){
   setBusy(true);
   void api("/v1/account/email/verify",{method:"POST",body:JSON.stringify({token:value})})
    .then(()=>{setVerified(true);setNotice("Email подтверждён. Теперь можно войти в аккаунт.");})
    .catch(e=>setError(e instanceof Error?e.message:"Не удалось подтвердить email."))
    .finally(()=>setBusy(false));
  }
 },[]);
 async function resend(e:FormEvent){
  e.preventDefault();setBusy(true);setError("");setNotice("");
  try{
   const result=await api<{message:string}>("/v1/account/email/verification/send",{method:"POST",body:JSON.stringify({email})});
   setNotice(result.message||"Если аккаунт существует, письмо будет отправлено.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось отправить письмо.");}
  finally{setBusy(false);}
 }
 return <section className="auth"><div className="panel">
  <span className="eyebrow">ПОДТВЕРЖДЕНИЕ EMAIL</span><h1>{token?"Проверяем ссылку":"Не получили письмо?"}</h1>
  {busy&&<p>Проверяем ссылку…</p>}
  {verified&&<p>{notice}</p>}
  {error&&<div className="error-box">{error}</div>}
  {!token&&<form className="form" onSubmit={resend}>
   <p>Укажите адрес, который использовали при регистрации. Если аккаунт существует и ещё не подтверждён, отправим новую ссылку.</p>
   <label>Email<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)}/></label>
   {notice&&<div className="success-box">{notice}</div>}
   <button className="btn primary" disabled={busy}>{busy?"Отправляем…":"Отправить письмо ещё раз"}</button>
  </form>}
  {verified&&<Link className="btn primary" href="/login/">Перейти ко входу</Link>}
  {!verified&&<p><Link className="text" href="/login/">Вернуться ко входу</Link></p>}
 </div></section>;
}
