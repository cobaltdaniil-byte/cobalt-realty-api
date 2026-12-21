"use client";
import Link from "next/link";
import {FormEvent,useEffect,useState} from "react";
import {api} from "@/lib/api";

export default function ResetPassword(){
 const [token,setToken]=useState("");
 const [password,setPassword]=useState("");
 const [repeat,setRepeat]=useState("");
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const [busy,setBusy]=useState(false);
 useEffect(()=>{setToken(new URLSearchParams(window.location.search).get("token")||"");},[]);
 async function submit(e:FormEvent){
  e.preventDefault();setError("");setNotice("");
  if(password!==repeat){setError("Пароли не совпадают.");return;}
  setBusy(true);
  try{
   const result=await api<{message:string}>("/v1/account/password/reset",{method:"POST",body:JSON.stringify({token,password})});
   setNotice(result.message||"Пароль изменён.");
  }catch(e){setError(e instanceof Error?e.message:"Не удалось изменить пароль.");}
  finally{setBusy(false);}
 }
 return <section className="auth"><div className="panel">
  <span className="eyebrow">НОВЫЙ ПАРОЛЬ</span><h1>Сброс пароля</h1>
  <form className="form" onSubmit={submit}>
   <label>Новый пароль<input type="password" required minLength={10} maxLength={200} autoComplete="new-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
   <label>Повторите пароль<input type="password" required minLength={10} maxLength={200} autoComplete="new-password" value={repeat} onChange={e=>setRepeat(e.target.value)}/></label>
   {error&&<div className="error-box">{error}</div>}
   {notice&&<div className="success-box">{notice}</div>}
   <button className="btn primary" disabled={busy||!token}>{busy?"Сохраняем…":"Сохранить новый пароль"}</button>
  </form>
  {!token&&<div className="error-box">В ссылке отсутствует токен. Запросите сброс пароля ещё раз.</div>}
  <p><Link className="text" href="/login/">Вернуться ко входу</Link></p>
 </div></section>;
}
