"use client";

import { CalendarPlus, Download } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { ChipCita, ChipExamen, FichaPersona, ModalAgendar } from "@/components/armados";
import { Paginador, metaDe, usePaginacion, type MetaPagina } from "@/components/paginacion";
import { Alerta, Titulo } from "@/components/ui";
import { apiEnvelope, mensajeError } from "@/lib/api";
import { ESTADOS, TEXTO, fecha, plazo, type Persona } from "@/lib/armados";
import { usePermiso } from "@/lib/sesion";

const INICIAL = { estado: "", ciudad: "", ubicacion: "", q: "", cita: "", contrato: "" };

function Personal() {
  const url = useSearchParams();
  const agendar = usePermiso("armados.agendar");
  const [f, setF] = useState(() => Object.fromEntries(Object.keys(INICIAL).map((k) => [k, url.get(k) ?? ""])) as typeof INICIAL);
  const query = new URLSearchParams(f).toString();
  const pag = usePaginacion([query]);
  const [lista, setLista] = useState<Persona[] | null>(null);
  const [meta, setMeta] = useState<MetaPagina | null>(null);
  const [opciones, setOpciones] = useState<{ ciudades: string[]; clientes: { ubicacion: string; cliente: string }[] }>({ ciudades: [], clientes: [] });
  // Se conservan al pasar de página, para agendar a todos juntos
  const [marcados, setMarcados] = useState<Map<string, string>>(new Map());
  const [agendando, setAgendando] = useState(false);
  const [ficha, setFicha] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);

  const cargar = useCallback(() => {
    apiEnvelope<Persona[]>(`/armados/personal?${query}&${pag.query}`).then((r) => {
      setLista(r.data ?? []);
      setMeta(metaDe(r));
      setOpciones(r.meta.extra as unknown as typeof opciones);
    }).catch((e) => setMsg({ tipo: "error", texto: mensajeError(e) }));
  }, [query, pag.query]);
  useEffect(() => { const t = setTimeout(cargar, 250); return () => clearTimeout(t); }, [cargar]);

  const libres = (lista ?? []).filter((p) => !p.cita);
  function marcar(personas: Persona[], si: boolean) {
    setMarcados((m) => { const n = new Map(m); personas.forEach((p) => (si ? n.set(p.cedula, p.nombre) : n.delete(p.cedula))); return n; });
  }
  const filtrado = Object.values(f).some(Boolean);
  return (
    <div className="max-w-7xl space-y-4">
      <Titulo accion={<a className="btn-secundario" href={`/api/armados/personal/excel?${query}`}><Download className="h-4 w-4" /> Excel</a>}>Personal en puestos armados</Titulo>
      <div className="flex flex-wrap items-center gap-2">
        <input className="input w-64" placeholder="Nombre, cédula, cliente o puesto…" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
        <select className="input w-44" aria-label="Estado del examen" value={f.estado} onChange={(e) => setF({ ...f, estado: e.target.value })}>
          <option value="">Todos los estados</option>{ESTADOS.map((e) => <option key={e} value={e}>{TEXTO[e]}</option>)}</select>
        <select className="input w-40" aria-label="Ciudad" value={f.ciudad} onChange={(e) => setF({ ...f, ciudad: e.target.value })}>
          <option value="">Todas las ciudades</option>{opciones.ciudades.map((c) => <option key={c}>{c}</option>)}</select>
        <select className="input w-56" aria-label="Cliente" value={f.ubicacion} onChange={(e) => setF({ ...f, ubicacion: e.target.value })}>
          <option value="">Todos los clientes</option>{opciones.clientes.map((c) => <option key={c.ubicacion} value={c.ubicacion}>{c.cliente} ({c.ubicacion})</option>)}</select>
        <select className="input w-36" aria-label="Cita" value={f.cita} onChange={(e) => setF({ ...f, cita: e.target.value })}>
          <option value="">Con y sin cita</option><option value="si">Con cita</option><option value="no">Sin cita</option></select>
        <label className="flex items-center gap-1.5 text-sm text-slate-600"><input type="checkbox" checked={f.contrato === "no"} onChange={(e) => setF({ ...f, contrato: e.target.checked ? "no" : "" })} /> Sin contrato activo</label>
        {filtrado && <button className="text-sm text-marca-600 hover:underline" onClick={() => setF(INICIAL)}>Quitar filtros</button>}
      </div>
      {msg && <Alerta tipo={msg.tipo}>{msg.texto}</Alerta>}
      {agendar && marcados.size > 0 && (
        <div className="tarjeta sticky top-2 z-10 flex flex-wrap items-center gap-3 border-marca-200 bg-marca-50 p-3 text-sm">
          <b className="text-marca-900">{marcados.size} {marcados.size === 1 ? "persona seleccionada" : "personas seleccionadas"}</b>
          <button className="btn-primario" onClick={() => setAgendando(true)}><CalendarPlus className="h-4 w-4" /> Agendar examen</button>
          <button className="btn-secundario" onClick={() => setMarcados(new Map())}>Quitar selección</button>
        </div>
      )}
      <div className="tarjeta overflow-x-auto">
        <table className="tabla">
          <thead><tr>
            {agendar && <th className="w-8"><input type="checkbox" title="Seleccionar a los de esta página que no tienen cita" checked={libres.length > 0 && libres.every((p) => marcados.has(p.cedula))}
              onChange={(e) => marcar(libres, e.target.checked)} /></th>}
            <th>Persona</th><th>Examen</th><th>Vence</th><th>Puesto con arma</th><th>Ciudad</th><th>Cita</th></tr></thead>
          <tbody>
            {lista === null && <tr><td colSpan={7} className="py-8 text-center text-slate-500">Cargando…</td></tr>}
            {lista?.length === 0 && <tr><td colSpan={7} className="py-8 text-center text-slate-500">{filtrado ? "Nadie coincide con estos filtros." : "Nadie está programado en un puesto con arma."}</td></tr>}
            {lista?.map((p) => (
              <tr key={p.cedula} className={marcados.has(p.cedula) ? "bg-marca-50/60" : ""}>
                {agendar && <td><input type="checkbox" aria-label={`Seleccionar a ${p.nombre}`} disabled={!!p.cita} checked={marcados.has(p.cedula)} onChange={(e) => marcar([p], e.target.checked)} /></td>}
                <td><button className="text-left font-medium text-marca-700 hover:underline" onClick={() => setFicha(p.cedula)}>{p.nombre}</button>
                  <p className="text-xs text-slate-500">{p.cedula}{p.cargo && ` · ${p.cargo}`}{p.contrato === false && <span className="font-medium text-red-700"> · sin contrato activo</span>}</p></td>
                <td><ChipExamen estado={p.estado} /></td>
                <td className="whitespace-nowrap">{p.estado === "sin_vigente" && !p.vence ? <span className="text-slate-500">Sin registro</span> : fecha(p.vence)}{p.dias !== null && <p className="text-xs text-slate-500">{plazo(p.dias)}</p>}</td>
                <td><span className="font-mono font-semibold">{p.puestos[0].puesto}</span> · {p.puestos[0].cliente}
                  <p className="text-xs text-slate-500">{p.puestos[0].descripcion}{p.puestos.length > 1 && ` · y ${p.puestos.length - 1} más`}</p></td>
                <td>{p.ciudad || "—"}</td>
                <td>{p.cita ? <ChipCita cita={p.cita} /> : <span className="text-slate-300">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <Paginador meta={meta} onPagina={pag.setPagina} onTamano={pag.setTamano} />
      </div>
      {agendando && <ModalAgendar personas={[...marcados].map(([cedula, nombre]) => ({ cedula, nombre }))} onCerrar={() => setAgendando(false)}
        onListo={(texto) => { setAgendando(false); setMarcados(new Map()); setMsg({ tipo: "ok", texto }); cargar(); }} />}
      {ficha && <FichaPersona cedula={ficha} onCerrar={() => setFicha(null)} onCambio={cargar} />}
    </div>
  );
}

export default function PersonalPage() {
  return <Suspense><Personal /></Suspense>;
}
