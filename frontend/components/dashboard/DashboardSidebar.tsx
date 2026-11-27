"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Activity, Folder, FolderCog, FolderPlus, HelpCircle, LayoutDashboard, Layers, LogOut, PanelLeftClose, PanelLeftOpen, Settings } from "lucide-react";
import BrandLogo from "@/components/brand/BrandLogo";
import BrandWordmark from "@/components/landing/BrandWordmark";
import { clearAuthToken } from "@/lib/api";
import { firebaseSignOut } from "@/lib/firebase-auth";
import type { ProjectFolder } from "@/lib/types";

export default function DashboardSidebar({folders,selected,collapsed,onCollapse,onFolder,onManage,onNavigate,section}:{folders:ProjectFolder[];selected:"all"|"unfiled"|number;collapsed:boolean;onCollapse:()=>void;onFolder:(id:number)=>void;onManage:(folder?:ProjectFolder)=>void;onNavigate:(section:"overview"|"concepts")=>void;section:string}) {
  const router = useRouter();
  const signOut = async () => {
    await firebaseSignOut().catch(() => undefined);
    clearAuthToken();
    router.replace("/login");
  };
  return <aside className="hub-sidebar">
    <div className="hub-brand"><Link href="/" title="StruvoCivil home">{collapsed?<BrandLogo variant="submark" tone="light" className="h-8 w-auto"/>:<BrandWordmark size="sm" tone="light"/>}</Link><button onClick={onCollapse} title={collapsed?"Expand sidebar":"Collapse sidebar"} aria-label={collapsed?"Expand sidebar":"Collapse sidebar"}>{collapsed?<PanelLeftOpen size={16}/>:<PanelLeftClose size={16}/>}</button></div>
    <span className="hub-sidebar-label">Workspace</span>
    <nav aria-label="Dashboard navigation">{([["overview","Overview",LayoutDashboard],["concepts","Projects",Layers]] as const).map(([id,label,Icon])=><button key={id} title={label} aria-current={section===id?"page":undefined} onClick={()=>onNavigate(id)}><Icon size={16}/><span>{label}</span></button>)}</nav>
    <div className="hub-folders"><div className="hub-folder-heading"><span className="hub-sidebar-label">Folders</span><button onClick={()=>onManage()} aria-label="New folder" title="New folder"><FolderPlus size={15}/></button></div>{folders.length===0&&!collapsed&&<p>No folders yet. Organize saved projects here.</p>}{folders.map(folder=><div className="hub-folder" key={folder.id}><button title={folder.name} aria-pressed={selected===folder.id} onClick={()=>onFolder(folder.id)}><Folder size={15}/><span>{folder.name}</span></button>{!collapsed&&<button title={`Manage ${folder.name}`} aria-label={`Manage ${folder.name}`} onClick={()=>onManage(folder)}><FolderCog size={14}/></button>}</div>)}</div>
    <nav className="hub-sidebar-bottom" aria-label="Workspace resources"><Link href="/diagnostics" title="Diagnostics"><Activity size={16}/><span>Diagnostics</span></Link><Link href="/settings" title="Settings"><Settings size={16}/><span>Settings</span></Link><Link href="/#faq" title="Help"><HelpCircle size={16}/><span>Help</span></Link><button type="button" onClick={() => void signOut()} title="Sign out"><LogOut size={16}/><span>Sign out</span></button></nav>
  </aside>;
}
