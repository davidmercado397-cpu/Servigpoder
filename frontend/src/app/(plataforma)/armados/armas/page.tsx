"use client";

import { Check } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { Paginador, metaDe, usePaginacion, type MetaPagina } from "@/components/paginacion";
import { Alerta, Insignia, Pestanas, Titulo } from "@/components/ui";
import { api, apiEnvelope, mensajeError } from "@/lib/api";
import type { Alcance, Arma, UbicacionBase } from "@/lib/armados";
import { usePermiso } from "@/lib/sesion";

type Vista = "por_resolver" | "sin_puesto" | "asignada" | "armerillo" | "";

type PuestoOpcion = { id: number; codigo: string; descripcion: string };

/** Decir dónde está un arma: la ubicación de la base comercial y, si se quiere, el puesto exacto */
function ElegirLugar({ arma, conPuesto, onElegir, onCancelar }: {
  arma: Arma; conPuesto: boolean; onElegir: (ubicacion: number | null, puesto?: number | null) => void; onCancelar: () => void;
}) {
  const [q, setQ] = useState("");
  const [lista, setLista] = useState<UbicacionBase[]>([]);
  // Si ya tiene ubicación, se empieza por el puesto
  const [ubicacion, setUbicacion] = useState<UbicacionBase | null>(conPuesto ? arma.ubicacion : null);
  const [puestos, setPuestos] = useState<PuestoOpcion[] | null>(null);
  useEffect(() => {
    if (!q.trim()) { setLista([]); return; }
    const t = setTimeout(() => api<UbicacionBase[]>(`/armados/ubicaciones?q=${encodeURIComponent(q)}`).then(setLista).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    if (!ubicacion) return;
    setPuestos(null);
    api<PuestoOpcion[]>(`/armados/armas/${arma.id}/puestos?ubicacion_id=${ubicacion.id}`).then(setPuestos).catch(() => setPuestos([]));
  }, [ubicacion, arma.id]);
  const fila = "block w-full px-2 py-1.5 text-left hover:bg-marca-50";
  if (ubicacion) {
    const f = q.trim().toUpperCase();
    const visibles = (puestos ?? []).filter((p) => !f || `${p.codigo} ${p.descripcion}`.toUpperCase().includes(f));
    return (
      <div className="min-w-80 space-y-1">
        <p className="text-sm"><b className="font-mono">{ubicacion.codigo}</b> · {ubicacion.nombre} <button className="text-xs text-marca-600 hover:underline" onClick={() => { setUbicacion(null); setQ(""); }}>cambiar</button></p>
        <input autoFocus className="input" placeholder="¿En qué puesto? Código o descripción…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && onCancelar()} />
        <ul className="max-h-52 overflow-y-auto rounded-md border border-slate-200 bg-white text-sm">
          {puestos === null && <li className="px-2 py-1.5 text-slate-500">Cargando…</li>}
          {visibles.map((p) => <li key={p.id}><button className={fila} onClick={() => onElegir(ubicacion.id, p.id)}><b className="font-mono">{p.codigo}</b> · {p.descripcion}</button></li>)}
        </ul>
        <div className="flex gap-3 text-xs"><button className="text-marca-600 hover:underline" onClick={() => onElegir(ubicacion.id, null)}>No sé el puesto</button>
          <button className="text-slate-500 hover:underline" onClick={onCancelar}>Cancelar</button></div>
      </div>
    );
  }
  return (
    <div className="min-w-72 space-y-1">
      <input autoFocus className="input" placeholder="Código o nombre de la ubicación…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Escape" && onCancelar()} />
      {lista.length > 0 && <ul className="max-h-48 overflow-y-auto rounded-md border border-slate-200 bg-white text-sm">
        {lista.map((u) => <li key={u.id}><button className={fila} onClick={() => { if (conPuesto) { setQ(""); setUbicacion(u); } else onElegir(u.id); }}>
          <b className="font-mono">{u.codigo}</b> · {u.nombre} <span className="text-slate-400">{u.ciudad}</span></button></li>)}</ul>}
      <div className="flex gap-3 text-xs"><button className="text-marca-600 hover:underline" onClick={() => onElegir(null)}>Está en armerillo</button>
        <button className="text-slate-500 hover:underline" onClick={onCancelar}>Cancelar</button></div>
    </div>
  );
}

function Armas() {
  const url = useSearchParams();
  const puede = usePermiso("armados.cargar");
  const [vista, setVista] = useState<Vista>((url.get("estado") as Vista) ?? "por_resolver");
  const [q, setQ] = useState("");
  const pag = usePaginacion([vista, q]);
  const [lista, setLista] = useState<Arma[] | null>(null);
  const [meta, setMeta] = useState<MetaPagina | null>(null);
  const [marcadas, setMarcadas] = useState<Set<number>>(new Set());
  const [extra, setExtra] = useState<{ alcance: Alcance; sin_puesto: number } | null>(null);
  const porPuesto = extra?.alcance === "puesto";
  const [editando, setEditando] = useState<number | null>(null);
  const [msg, setMsg] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  const cargar = useCallback(() => {
    apiEnvelope<Arma[]>(`/armados/armas?estado=${vista}&q=${encodeURIComponent(q)}&${pag.query}`).then((r) => { setLista(r.data ?? []); setMeta(metaDe(r)); setExtra(r.meta.extra as unknown as typeof extra); })
      .catch((e) => setMsg({ tipo: "error", texto: mensajeError(e) }));
  }, [vista, q, pag.query]);
  useEffect(() => { const t = setTimeout(cargar, 200); return () => clearTimeout(t); }, [cargar]);
  async function accion(fn: () => Promise<string>) {
    setMsg(null);
    try { const texto = await fn(); setEditando(null); setMarcadas(new Set()); setMsg({ tipo: "ok", texto }); cargar(); } catch (e) { setMsg({ tipo: "error", texto: mensajeError(e) }); }
  }
  const ubicar = (a: Arma, id: number | null, puesto: number | null = null) => accion(async () => {
    const r = await api<Arma>(`/armados/armas/${a.id}`, { method: "PUT", json: { ubicacion_id: id, puesto_id: puesto } });
    return `${a.codigo} quedó en ${r.ubicacion ? `${r.puesto ?? r.ubicacion.codigo} · ${r.ubicacion.nombre}` : "armerillo"}.`;
  });
  const sugeridas = (lista ?? []).filter((a) => a.estado === "por_resolver" && a.sugerida);
  const resolviendo = vista === "por_resolver" && puede;
  return (
    <div className="max-w-7xl space-y-4">
      <Titulo>Armas</Titulo>
      <p className="-mt-4 text-sm text-slate-500">{porPuesto ? "Un arma exige el examen solo en su puesto exacto." : "Un arma en una ubicación hace que todos los puestos de esa ubicación exijan el examen."} Lo que confirme aquí se recuerda en la próxima carga.</p>
      <Pestanas<Vista> opciones={[["por_resolver", "Por resolver"], ...(porPuesto || vista === "sin_puesto" ? [["sin_puesto", `Falta el puesto${extra?.sin_puesto ? ` (${extra.sin_puesto})` : ""}`] as [Vista, string]] : []), ["asignada", "Ubicadas"], ["armerillo", "En armerillo"], ["", "Todas"]]} valor={vista}
        onChange={(v) => { setVista(v); setMarcadas(new Set()); setEditando(null); setLista(null); }} />
      <div className="flex flex-wrap items-center gap-3">
        <input className="input w-80" placeholder="Buscar por código, serie, cliente, ciudad o PODER…" value={q} onChange={(e) => setQ(e.target.value)} />
        {resolviendo && marcadas.size > 0 && <button className="btn-primario" onClick={() => accion(async () => {
          const r = await api<{ confirmadas: number }>("/armados/armas/confirmar", { method: "POST", json: { ids: [...marcadas] } });
          return `${r.confirmadas} ubicaciones confirmadas.`;
        })}><Check className="h-4 w-4" /> Confirmar {marcadas.size} sugeridas</button>}
      </div>
      {resolviendo && sugeridas.length > 0 && <Alerta tipo="info">Compare el cliente del archivo con la ubicación sugerida. Marque las correctas y confírmelas juntas; en las demás, elija la ubicación.</Alerta>}
      {vista === "sin_puesto" && <Alerta tipo="info">De estas armas solo se sabe la ubicación, así que cuentan para todos sus puestos. Diga el puesto exacto; primero salen los de código más cercano al PODER y luego los de nombre parecido.</Alerta>}
      {msg && <Alerta tipo={msg.tipo}>{msg.texto}</Alerta>}
      <div className="tarjeta overflow-x-auto">
        <table className="tabla">
          <thead><tr>
            {resolviendo && <th className="w-8"><input type="checkbox" title="Seleccionar las que tienen sugerencia" checked={sugeridas.length > 0 && sugeridas.every((a) => marcadas.has(a.id))}
              onChange={(e) => setMarcadas(new Set(e.target.checked ? sugeridas.map((a) => a.id) : []))} /></th>}
            <th>Arma</th><th>PODER en el archivo</th><th>Cliente en el archivo</th><th>Ciudad</th><th>{resolviendo ? "Ubicación sugerida" : "Ubicación en la base comercial"}</th><th /></tr></thead>
          <tbody>
            {lista === null && <tr><td colSpan={7} className="py-8 text-center text-slate-500">Cargando…</td></tr>}
            {lista?.length === 0 && <tr><td colSpan={7} className="py-8 text-center text-slate-500">{vista === "por_resolver" ? "No hay armas por resolver." : vista === "sin_puesto" ? "Todas las armas ubicadas tienen su puesto exacto." : "No hay armas para mostrar."}</td></tr>}
            {lista?.map((a) => {
              const u = a.ubicacion ?? (a.estado === "por_resolver" ? a.sugerida : null);
              return (
                <tr key={a.id}>
                  {resolviendo && <td>{a.sugerida && <input type="checkbox" aria-label={`Confirmar ${a.codigo}`} checked={marcadas.has(a.id)}
                    onChange={(e) => setMarcadas((m) => { const n = new Set(m); if (e.target.checked) n.add(a.id); else n.delete(a.id); return n; })} />}</td>}
                  <td><b>{a.codigo}</b><p className="text-xs text-slate-500">{a.clase} {a.marca} · {a.serie}</p></td>
                  <td className="font-mono">{a.poder || <span className="font-sans text-slate-400">vacío</span>}</td>
                  <td>{a.cliente || "—"}<p className="text-xs text-slate-500">{a.lugar}</p></td><td>{a.ciudad}</td>
                  <td>{editando === a.id ? <ElegirLugar arma={a} conPuesto={porPuesto} onElegir={(id, puesto) => ubicar(a, id, puesto)} onCancelar={() => setEditando(null)} /> : (<>
                    {a.estado === "armerillo" ? <Insignia>Armerillo</Insignia> : u ? <span className={a.estado === "por_resolver" ? "text-slate-600" : ""}>
                      <b className="font-mono">{a.puesto ?? u.codigo}</b> · {u.nombre} <span className="text-slate-400">{u.ciudad}</span></span> : <span className="text-slate-400">Sin sugerencia</span>}
                    {a.aviso && <p className="text-xs text-amber-700">{a.aviso}</p>}</>)}</td>
                  <td className="whitespace-nowrap text-right text-sm">{puede && editando !== a.id && <>
                    {a.estado === "por_resolver" && a.sugerida && <button className="text-marca-600 hover:underline" onClick={() => ubicar(a, a.sugerida!.id)}>Confirmar</button>}
                    <button className="ml-3 text-marca-600 hover:underline" onClick={() => setEditando(a.id)}>{vista === "sin_puesto" ? "Elegir puesto" : a.estado !== "por_resolver" ? "Cambiar" : a.sugerida ? "Elegir otra" : "Elegir"}</button></>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <Paginador meta={meta} onPagina={pag.setPagina} onTamano={pag.setTamano} />
      </div>
    </div>
  );
}

export default function ArmasPage() {
  return <Suspense><Armas /></Suspense>;
}
