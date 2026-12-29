"use client";

import { ClipboardCheck } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { FichaPersona, ModalAgendar, ModalResultado } from "@/components/armados";
import { Paginador, metaDe, usePaginacion, type MetaPagina } from "@/components/paginacion";
import { Alerta, Insignia, Pestanas, Titulo } from "@/components/ui";
import { api, apiEnvelope, mensajeError } from "@/lib/api";
import { COLOR_CITA, TEXTO_CITA, fecha, type Cita } from "@/lib/armados";
import { usePermiso } from "@/lib/sesion";

type Vista = "pendientes" | "sin_resultado" | "historia";

function Agendamientos() {
  const url = useSearchParams();
  const agendar = usePermiso("armados.agendar");
  const [vista, setVista] = useState<Vista>(url.get("vista") === "sin_resultado" ? "sin_resultado" : "pendientes");
  const [q, setQ] = useState("");
  const pag = usePaginacion([vista, q]);
  const [lista, setLista] = useState<Cita[] | null>(null);
  const [meta, setMeta] = useState<MetaPagina | null>(null);
  const [marcadas, setMarcadas] = useState<Map<number, Cita>>(new Map());
  const [resultado, setResultado] = useState<Cita[] | null>(null);
  const [mover, setMover] = useState<Cita | null>(null);
  const [ficha, setFicha] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  const cargar = useCallback(() => {
    apiEnvelope<Cita[]>(`/armados/citas?vista=${vista}&q=${encodeURIComponent(q)}&${pag.query}`).then((r) => { setLista(r.data ?? []); setMeta(metaDe(r)); })
      .catch((e) => setMsg({ tipo: "error", texto: mensajeError(e) }));
  }, [vista, q, pag.query]);
  useEffect(() => { const t = setTimeout(cargar, 200); return () => clearTimeout(t); }, [cargar]);
  function listo(texto: string) { setResultado(null); setMover(null); setMarcadas(new Map()); setMsg({ tipo: "ok", texto }); cargar(); }
  async function accion(fn: () => Promise<unknown>, texto: string) {
    try { await fn(); listo(texto); } catch (e) { setMsg({ tipo: "error", texto: mensajeError(e) }); }
  }
  const marcar = (cs: Cita[], si: boolean) => setMarcadas((m) => { const n = new Map(m); cs.forEach((c) => (si ? n.set(c.id, c) : n.delete(c.id))); return n; });
  const abiertas = vista !== "historia" && agendar;
  return (
    <div className="max-w-6xl space-y-4">
      <Titulo>Agendamientos</Titulo>
      <p className="-mt-4 text-sm text-slate-500">Para agendar, seleccione a las personas en Personal. Cuando salgan los resultados, confírmelos aquí.</p>
      <Pestanas<Vista> opciones={[["pendientes", "Agendados"], ["sin_resultado", "Falta el resultado"], ["historia", "Historial"]]} valor={vista}
        onChange={(v) => { setVista(v); setMarcadas(new Map()); setLista(null); }} />
      <div className="flex flex-wrap items-center gap-3">
        <input className="input w-72" placeholder="Buscar por nombre, cédula o lugar…" value={q} onChange={(e) => setQ(e.target.value)} />
        {abiertas && marcadas.size > 0 && <button className="btn-primario" onClick={() => setResultado([...marcadas.values()])}><ClipboardCheck className="h-4 w-4" /> Registrar resultado de {marcadas.size}</button>}
      </div>
      {msg && <Alerta tipo={msg.tipo}>{msg.texto}</Alerta>}
      <div className="tarjeta overflow-x-auto">
        <table className="tabla">
          <thead><tr>{abiertas && <th className="w-8"><input type="checkbox" title="Seleccionar los de esta página" checked={!!lista?.length && lista.every((c) => marcadas.has(c.id))}
            onChange={(e) => marcar(lista ?? [], e.target.checked)} /></th>}<th>Fecha</th><th>Persona</th><th>Lugar</th><th>Nota</th><th>Estado</th><th /></tr></thead>
          <tbody>
            {lista === null && <tr><td colSpan={7} className="py-8 text-center text-slate-500">Cargando…</td></tr>}
            {lista?.length === 0 && <tr><td colSpan={7} className="py-8 text-center text-slate-500">{vista === "sin_resultado" ? "Todas las citas que ya pasaron tienen resultado." : "No hay agendamientos."}</td></tr>}
            {lista?.map((c) => (
              <tr key={c.id}>
                {abiertas && <td><input type="checkbox" aria-label={`Seleccionar a ${c.nombre}`} checked={marcadas.has(c.id)} onChange={(e) => marcar([c], e.target.checked)} /></td>}
                <td className="whitespace-nowrap">{fecha(c.fecha)} {c.hora}</td>
                <td><button className="text-left font-medium text-marca-700 hover:underline" onClick={() => setFicha(c.cedula)}>{c.nombre}</button><p className="text-xs text-slate-500">{c.cedula}</p></td>
                <td>{c.sede || "—"}</td><td className="text-sm text-slate-600">{c.nota}{c.origen === "archivo" && <span className="text-xs text-slate-400">{c.nota && " · "}orden de Simetric</span>}</td>
                <td>{c.sin_resultado ? <Insignia color="whitespace-nowrap bg-orange-100 text-orange-900">Falta el resultado</Insignia> : <Insignia color={COLOR_CITA[c.estado]}>{TEXTO_CITA[c.estado]}</Insignia>}</td>
                <td className="whitespace-nowrap text-right text-sm">
                  {abiertas && <><button className="text-marca-600 hover:underline" onClick={() => setResultado([c])}>Resultado</button>
                    <button className="ml-3 text-marca-600 hover:underline" onClick={() => setMover(c)}>Reprogramar</button>
                    <button className="ml-3 text-slate-500 hover:text-red-700 hover:underline" onClick={() => confirm(`¿Cancelar la cita de ${c.nombre}?`)
                      && accion(() => api(`/armados/citas/${c.id}/cancelar`, { method: "POST" }), `Se canceló la cita de ${c.nombre}.`)}>Cancelar</button></>}
                  {vista === "historia" && agendar && <button className="text-slate-500 hover:text-marca-700 hover:underline" onClick={() => confirm(`¿Deshacer el resultado de ${c.nombre}? La cita vuelve a quedar abierta.`)
                    && accion(() => api(`/armados/citas/${c.id}/deshacer`, { method: "POST" }), `La cita de ${c.nombre} volvió a quedar abierta.`)}>Deshacer</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <Paginador meta={meta} onPagina={pag.setPagina} onTamano={pag.setTamano} />
      </div>
      {resultado && <ModalResultado citas={resultado} onCerrar={() => setResultado(null)} onListo={listo} />}
      {mover && <ModalAgendar personas={[mover]} cita={mover} onCerrar={() => setMover(null)} onListo={listo} />}
      {ficha && <FichaPersona cedula={ficha} onCerrar={() => setFicha(null)} onCambio={cargar} />}
    </div>
  );
}

export default function AgendamientosPage() {
  return <Suspense><Agendamientos /></Suspense>;
}
