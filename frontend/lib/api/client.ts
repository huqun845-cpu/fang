import { env } from '@/lib/config/env';
export class ApiError extends Error { constructor(message:string, public status:number, public details?:unknown){super(message);this.name='ApiError';} }
export async function apiFetch<T>(path:string, init:RequestInit={}):Promise<T>{
 const headers=new Headers(init.headers); if(init.body && !headers.has('Content-Type')) headers.set('Content-Type','application/json');
 const response=await fetch(`/api/backend${path.startsWith('/')?path:`/${path}`}`,{...init,headers,cache:'no-store'});
 const text=await response.text(); let payload:unknown=null; try{payload=text?JSON.parse(text):null;}catch{payload=text;}
 if(response.status===401&&typeof window!=='undefined'&&!window.location.pathname.startsWith('/login')){window.location.href=`/login?next=${encodeURIComponent(window.location.pathname+window.location.search)}`;}
 if(!response.ok){const message=typeof payload==='object'&&payload&&'detail' in payload?String((payload as {detail:unknown}).detail):`API request failed (${response.status})`;throw new ApiError(message,response.status,payload);}
 return payload as T;
}
