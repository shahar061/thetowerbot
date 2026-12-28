 'use client';
import {useEffect,useState} from 'react';
import type {ExportContext} from './gameExport';
import {fetchPlanning,type AccountPlanning,type PlanningSelection} from './planning';
export function usePlanning(context: ExportContext|null): {data:AccountPlanning|null;error:string|null;loading:boolean;selection:PlanningSelection|null;setSelection:(value:PlanningSelection|null)=>void;refresh:()=>void} {
 const scope=context?.scope??null, accountId=context?.accountId??null;
 const accountKey=JSON.stringify([scope,accountId]);
 const [choice,setChoice]=useState<{accountKey:string;value:PlanningSelection|null}>({accountKey,value:null});
 const selection=choice.accountKey===accountKey?choice.value:null;
 const key=JSON.stringify([accountKey,selection]);
 const [initialized,setInitialized]=useState<string|null>(null);
 useEffect(()=>{
  const query=new URLSearchParams(window.location.search);
  const id=query.get('strategy_id'),version=Number(query.get('strategy_version'));
  if(id&&Number.isSafeInteger(version)&&version>0)setChoice({accountKey,value:{id,version}});
  setInitialized(accountKey);
 },[accountKey]);
 const [revision,bump]=useState(0);
 const [state,setState]=useState<{key:string;data:AccountPlanning|null;error:string|null}>({key,data:null,error:null});
 useEffect(()=>{
  const abort=new AbortController();let pending=false;
  const poll=async():Promise<void>=>{
   if(pending||!scope||!accountId||initialized!==accountKey)return;pending=true;
   try{const data=await fetchPlanning({scope,accountId},selection,abort.signal);if(!abort.signal.aborted)setState({key,data,error:null});}
   catch(error){if(!abort.signal.aborted)setState(old=>({key,data:old.key===key?old.data:null,error:error instanceof Error?error.message:'Planning unavailable'}));}
   finally{pending=false;}
  };
  void poll();const timer=setInterval(()=>void poll(),15000);
  return()=>{abort.abort();clearInterval(timer);};
 },[scope,accountId,key,revision,selection,initialized,accountKey]);
 const current=state.key===key?state:{data:null,error:null};
 return {...current,loading:!!scope&&!!accountId&&!current.data&&!current.error,selection,setSelection:value=>setChoice({accountKey,value}),refresh:()=>bump(value=>value+1)};
}
