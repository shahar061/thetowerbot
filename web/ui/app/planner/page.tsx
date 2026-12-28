 'use client';
import Link from 'next/link';
import {useState} from 'react';
import {useAccountSelection} from '@/lib/AccountSelection';
import {usePlanning} from '@/lib/usePlanning';
import {PlanningHeader} from '@/components/planning/PlanningHeader';
import type {ExportContext} from '@/lib/gameExport';
const categories:Record<string,string>={workshop:'Workshop',labs:'Labs',cards:'Cards',runs:'Runs',ultimate_weapons:'Ultimate Weapons',dissonance:'Dissonance',perks:'Perks'};
function Workspace({context}:{context:ExportContext}):React.JSX.Element {
 const {data:response,error,loading,selection,setSelection,refresh}=usePlanning(context);
 const data=response?.account_id===context.accountId?response:null;
 const [filter,setFilter]=useState('all');
 const rows=data?.recommendations.filter(row=>filter==='all'||row.category===filter)??[];
 return <div className="space-y-6"><PlanningHeader title="Planner" description="Next moves from the selected strategy and your saved account evidence. Recommendations are advisory; review them before changing your setup." data={data} selection={selection} onSelection={setSelection} refresh={refresh}/>
 {error&&<p role="alert" className="rounded-xl border border-danger/30 p-4 text-sm text-danger">Could not refresh planning: {error}. Saved advice may be outdated.</p>}
 {loading&&<p role="status">Loading account plan…</p>}
 {data&&!data.selected_strategy&&<p role="status" className="rounded-xl border border-dashed p-6">Choose a saved strategy above, or assign one in Strategy Studio, to see next moves.</p>}
 {data?.selected_strategy&&<><div className="flex flex-wrap gap-2" aria-label="Recommendation categories">{['all',...Object.keys(categories)].map(category=><button key={category} aria-pressed={filter===category} onClick={()=>setFilter(category)} className={`rounded-full border px-3 py-2 text-sm ${filter===category?'border-primary/40 bg-primary/10 text-primary':'text-muted-foreground'}`}>{category==='all'?'All moves':categories[category]}</button>)}</div>
 <section aria-label="Recommended next moves" className="grid gap-4 xl:grid-cols-2">{rows.map(row=><article key={row.id} className="rounded-2xl border bg-card p-5"><div className="flex items-center justify-between gap-3 text-xs"><span className="text-muted-foreground">{row.priority}. {categories[row.category]}</span><span className={`rounded-full border px-2 py-1 ${row.status==='blocked'?'border-warn/30 text-warn':row.status==='ready'?'border-success/30 text-success':'text-muted-foreground'}`}>{row.status==='ready'?'Ready to review':row.status==='blocked'?'Needs evidence / resources':row.status==='complete'?'Goal met':'Review'}</span></div><h2 className="mt-3 font-semibold">{row.title}</h2><p className="mt-2 text-sm leading-relaxed text-muted-foreground">{row.reason}</p><details className="mt-4 text-xs text-muted-foreground"><summary className="cursor-pointer">Evidence</summary><ul className="mt-2 space-y-2">{row.evidence.map((item,index)=><li key={index}>{item}</li>)}</ul></details><Link href={row.category==='perks'&&data.selected_strategy?`${row.href}?${new URLSearchParams({strategy_id:data.selected_strategy.id,strategy_version:String(data.selected_strategy.version)})}`:row.href} className="mt-4 inline-block text-sm text-primary underline">Open {categories[row.category]}</Link></article>)}</section>{!rows.length&&<p role="status" className="rounded-xl border border-dashed p-6 text-sm">No recommendations in this category.</p>}</>}
 <aside className="rounded-xl border bg-card p-5"><h2 className="font-semibold">Learn from your farming runs</h2><p className="mt-2 text-sm text-muted-foreground">Compare tier yields, high scores and observed perk patterns before adjusting priorities. Small samples remain uncertain.</p><Link href="/farming/#insights" className="mt-3 inline-block text-sm text-primary underline">View farming insights</Link></aside>
 </div>;
}
export default function PlannerPage():React.JSX.Element {
 const {selected,loading}=useAccountSelection();
 if(loading)return <p role="status">Loading account…</p>;
 if(!selected?.account_id)return <p role="status">Select a verified account to view Planner.</p>;
 return <Workspace key={`${selected.key}:${selected.account_id}`} context={{scope:selected.key,accountId:selected.account_id}}/>;
}
