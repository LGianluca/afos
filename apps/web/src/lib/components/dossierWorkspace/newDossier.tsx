"use client";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi } from "@/lib/api/afosApiClient";
export function NewDossier({o,w,p}:{o:string;w:string;p:string}){const [name,setName]=useState("");const router=useRouter();async function submit(e:FormEvent){e.preventDefault();const d=await afosApi.intake.createDossier(o,w,p,{display_name:name});router.push(`/projects/${p}/dossiers/${d.dossier_id}`);router.refresh()}return <form onSubmit={submit}><h1>Nuovo dossier</h1><label>Nome <input value={name} onChange={e=>setName(e.target.value)} required maxLength={200}/></label><button>Crea</button></form>}
