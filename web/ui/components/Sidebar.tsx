"use client";

import {
  Activity, Sparkles, Target, Sprout, Zap, BookOpen, Compass, Contact, ChartLine, FlaskConical, LayoutGrid, List, Map, Menu, Power, Receipt, Settings2, SlidersHorizontal, Wrench, X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { StatusBadge } from "@/components/StatusBadge";
import { ThemeToggle } from "@/components/ThemeToggle";
import { fetchErrors } from "@/lib/api";
import { useConnected } from "@/lib/useEventStream";
import { useAccountSelection } from "@/lib/AccountSelection";
import { cn } from "@/lib/utils";

type Item = { href: string; label: string; icon: typeof Activity };

const GROUPS: { label: string; items: Item[] }[] = [
 {label:'Watch',items:[
  {href:'/',label:'Overview',icon:Activity}, {href:'/runs/',label:'Runs',icon:List},
  {href:'/farming/',label:'Farming',icon:Sprout}, {href:'/stats/',label:'Stats',icon:ChartLine},
  {href:'/history/',label:'History',icon:List}, {href:'/ledger/',label:'Ledger',icon:Receipt},
  {href:'/account/',label:'Account',icon:Contact},
 ]},
 {label:'Progression',items:[
  {href:'/planner/',label:'Planner',icon:Target}, {href:'/workshop/',label:'Workshop',icon:Wrench},
  {href:'/labs/',label:'Labs',icon:FlaskConical}, {href:'/cards/',label:'Cards',icon:LayoutGrid},
  {href:'/ultimate-weapons/',label:'Ultimate Weapons',icon:Zap}, {href:'/perks/',label:'Perks',icon:Sparkles},
  {href:'/milestones/',label:'Milestones',icon:Map},
 ]},
 {label:'Configure',items:[
  {href:'/strategy/',label:'Strategy Studio',icon:SlidersHorizontal},
  {href:'/director/',label:'Director',icon:Compass}, {href:'/control/',label:'Control',icon:Power},
 ]},
];

const GUIDE: Item = { href: "/guide/", label: "Guide", icon: BookOpen };

export function Sidebar(): React.JSX.Element {
  const { selected } = useAccountSelection();
  const selectedKey = selected?.key;
  const selectedRunning = selected?.running;
  const pathname = usePathname();
  // Read from the shared stream rather than opening one here: this component
  // is on every page, including the two that already subscribe via
  // useControlSync.
  const connected = useConnected();
  const [errorCount, setErrorCount] = useState<number | null>(null);
  // Phone only: the rail collapses to a one-line bar and opens as a list.
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [pathname]);

  // Slow polls: neither of these changes often, and the rail is on every page.
  useEffect(() => {
    let active = true;
    setErrorCount(null);
    const load = () => {
      if (selectedKey) fetchErrors(100).then((rows) => { if (active) setErrorCount(rows.length); }).catch(() => {});
    };
    load();
    const id = setInterval(load, 30_000);
    return () => { active = false; clearInterval(id); };
  }, [selectedKey, selectedRunning]);

  function link({ href, label, icon: Icon }: Item) {
    const isActive = pathname.replace(/\/$/, "") === href.replace(/\/$/, "");
    const isSettings = href === "/settings/";
    return (
      <Link
        key={href}
        href={href}
        aria-current={isActive ? "page" : undefined}
        className={cn(
          "flex items-center gap-2.5 rounded-md border-l-2 border-transparent px-2.5 py-2.5 text-sm transition-colors md:py-1.5",
          isActive
            ? "border-l-primary bg-primary/12 font-medium text-foreground"
            : "text-muted-foreground hover:bg-accent/50 hover:text-foreground",
        )}
      >
        <Icon className="size-4 shrink-0" aria-hidden="true" />
        <span className="truncate">{label}</span>
        {/* On a second monitor this badge is most of the point of having a
            rail: it is the only thing that reports trouble from a page that
            is not about trouble. */}
        {isSettings && errorCount ? (
          <span className="ml-auto rounded-full bg-danger-surface px-1.5 font-mono text-[10px] font-bold text-danger">
            {errorCount > 99 ? "99+" : errorCount}
          </span>
        ) : null}
      </Link>
    );
  }

  const settings: Item = { href: "/settings/", label: "Settings", icon: Settings2 };
  const current = [...GROUPS.flatMap((group) => group.items), settings, GUIDE]
    .find((item) => pathname.replace(/\/$/, "") === item.href.replace(/\/$/, ""));
  const status = <StatusBadge state={selected?.running && connected ? "live" : "warn"}>
    {selected?.running && connected ? "live" : "no bot"}
  </StatusBadge>;

  return (
    <nav className="flex max-h-dvh shrink-0 flex-col border-b bg-sidebar md:h-full md:w-52 md:border-b-0 md:border-r">
      {/* Phone bar: where you are, whether anything is wrong, and the way out.
          The full list would not fit across a phone, and a sideways strip
          hides most of it. */}
      <div className="flex items-center gap-2 px-2 py-1.5 md:hidden">
        <button type="button" onClick={() => setOpen((value) => !value)}
          aria-expanded={open} aria-controls="nav-panel" aria-label={open ? "Close menu" : "Open menu"}
          className="flex size-11 shrink-0 items-center justify-center rounded-md hover:bg-accent/50">
          {open ? <X className="size-5" aria-hidden="true" /> : <Menu className="size-5" aria-hidden="true" />}
        </button>
        <span className="truncate text-sm font-medium">{current?.label ?? "The Tower"}</span>
        {errorCount ? (
          <Link href="/settings/#diagnostics" className="rounded-full bg-danger-surface px-2 py-0.5 font-mono text-[11px] font-bold text-danger">
            {errorCount > 99 ? "99+" : errorCount} errors
          </Link>
        ) : null}
        <div className="ml-auto flex items-center gap-2">
          {status}
          <ThemeToggle />
        </div>
      </div>

      <div id="nav-panel" className={cn("min-h-0 flex-col overflow-y-auto border-t p-3 md:flex md:h-full md:border-t-0", open ? "flex" : "hidden")}>
        <div className="hidden pb-4 pl-2.5 md:block">
          <div className="font-mono text-xs font-bold uppercase tracking-[0.14em] text-primary">
            The Tower
          </div>
        </div>

        {GROUPS.map((group) => (
          <div key={group.label}>
            <div className="px-2.5 pb-1.5 pt-3 text-[9.5px] font-semibold uppercase tracking-[0.14em] text-faint-foreground">
              {group.label}
            </div>
            {group.items.map(link)}
          </div>
        ))}

        <div className="mt-3 md:mt-auto">
          {link(settings)}
          {link(GUIDE)}
          <div className="mt-3 hidden items-center gap-2 md:flex">
            {status}
            <ThemeToggle />
          </div>
        </div>
      </div>
    </nav>
  );
}
