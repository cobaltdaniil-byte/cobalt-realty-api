"use client";

import {useEffect} from "react";
import {api} from "@/lib/api";
type Profile={theme?:string};
export default function ThemeSync(){
 useEffect(()=>{
  let mounted=true;
  api<Profile>("/v1/account/me").then(p=>{if(mounted)document.documentElement.dataset.theme=p.theme||"system";})
   .catch(()=>{if(mounted)document.documentElement.dataset.theme="system";});
  return()=>{mounted=false;};
 },[]);
 return null;
}
