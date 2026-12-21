export type Listing={id:number;title:string;city:string;address?:string;property_type:string;deal_type:string;price:number;currency:string;area?:number;rooms?:number;year_built?:number;floor?:number;floors_total?:number;latitude?:number;longitude?:number;source:string;seller_type:string;photos:string[];original_url?:string;status:string;government_eligible?:boolean;price_history?:{price:number;observed_at:string}[]};
export type ListingPage={items:Listing[];total:number;limit:number;offset:number};

export class ApiError extends Error {
 readonly status:number;
 readonly code?:string;
 constructor(message:string,status:number,code?:string){
  super(message);
  this.name="ApiError";
  this.status=status;
  this.code=code;
 }
}

const base=(process.env.NEXT_PUBLIC_API_BASE_URL||"/api").replace(/\/$/,"");
export async function api<T>(path:string,init:RequestInit={}):Promise<T>{
 const headers=new Headers(init.headers);
 if(init.body&&!headers.has("Content-Type"))headers.set("Content-Type","application/json");
 const response=await fetch(base+path,{...init,credentials:"include",headers});
 const body=await response.json().catch(()=>({})) as {error?:unknown;code?:unknown};
 if(!response.ok){
  const message=typeof body.error==="string"?body.error:"Не удалось выполнить запрос.";
  const code=typeof body.code==="string"?body.code:undefined;
  throw new ApiError(message,response.status,code);
 }
 return body as T;
}
export function money(value:number,currency="RUB"){return new Intl.NumberFormat("ru-RU",{style:"currency",currency,maximumFractionDigits:0}).format(value);}
