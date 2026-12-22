"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Folder, FolderCog, FolderPlus, HelpCircle, LogOut, Settings } from "lucide-react";
import BrandLogo from "@/components/brand/BrandLogo";
import BrandWordmark from "@/components/landing/BrandWordmark";
import { clearAuthToken } from "@/lib/api";
import { firebaseSignOut } from "@/lib/firebase-auth";
import type { ProjectFolder } from "@/lib/types";

export default function DashboardSidebar({folders,selected,onFolder,onManage}:{folders:ProjectFolder[];selected:"all"|"unfiled"|number;onFolder:(id:number)=>void;onManage:(folder?:ProjectFolder)=>void}) {
  const router = useRouter();
  const signOut = async () => {
    await firebaseSignOut().catch(() => undefined);
    clearAuthToken();
    router.replace("/login");
  };
  return <aside className="hub-sidebar">
    <div className="hub-brand">
      <Link href="/" aria-label="StruvoCivil home">
        <BrandWordmark variant="compact" size="md" className="hub-wordmark" decorative />
        <BrandLogo variant="icon" className="hub-brand-icon w-10" decorative />
      </Link>
    </div>
    <div className="hub-folders"><div className="hub-folder-heading"><span className="hub-sidebar-label">Folders</span><button onClick={()=>onManage()} aria-label="New folder" title="New folder"><FolderPlus size={15}/></button></div>{folders.length===0&&<p>No folders yet. Organize saved projects here.</p>}{folders.map(folder=><div className="hub-folder" key={folder.id}><button title={folder.name} aria-pressed={selected===folder.id} onClick={()=>onFolder(folder.id)}><Folder size={15}/><span>{folder.name}</span></button><button title={`Manage ${folder.name}`} aria-label={`Manage ${folder.name}`} onClick={()=>onManage(folder)}><FolderCog size={14}/></button></div>)}</div>
    <nav className="hub-sidebar-bottom" aria-label="Workspace resources"><Link href="/settings" title="Settings"><Settings size={16}/><span>Settings</span></Link><Link href="/help" title="Help"><HelpCircle size={16}/><span>Help</span></Link><button type="button" onClick={() => void signOut()} title="Sign out"><LogOut size={16}/><span>Sign out</span></button></nav>
  </aside>;
}
