"use client";

import { CalendarPlus, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Alerta, Insignia, Modal } from "@/components/ui";
import { api, mensajeError } from "@/lib/api";
import { COLOR, COLOR_CITA, TEXTO, TEXTO_CITA, fecha, hoyISO, plazo, type Cita, type EstadoExamen, type Examen, type Persona } from "@/lib/armados";
import { usePermiso } from "@/lib/sesion";

export function ChipExamen({ estado }: { estado: EstadoExamen }) {
  return <Insignia color={`whitespace-nowrap ${COLOR[estado]}`}>{TEXTO[estado]}</Insignia>;
}

export function ChipCita({ cita }: { cita: Cita }) {
  return cita.sin_resultado
    ? <Insignia color="whitespace-nowrap bg-orange-100 text-orange-900">{fecha(cita.fecha)} · falta el resultado</Insignia>
    : <Insignia color={COLOR_CITA[cita.estado]}>{fecha(cita.fecha)}{cita.hora && ` ${cita.hora}`}</Insignia>;
}

function Cabecera({ titulo, onCerrar }: { titulo: string; onCerrar: () => void }) {
  return (
    <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
      <h2 className="text-lg font-semibold text-marca-900">{titulo}</h2>
      <button onClick={onCerrar} aria-label="Cerrar"><X className="h-5 w-5 text-slate-400 hover:text-slate-700" /></button>
    </div>
  );
}

/** Agendar a una o varias personas, o reprogramar una cita */
export function ModalAgendar({ personas, cita, onCerrar, onListo }: {
  personas: { cedula: string; nombre: string }[]; cita?: Cita; onCerrar: () => void; onListo: (mensaje: string) => void;
}) {
  const [f, setF] = useState({ fecha: cita && !cita.sin_resultado ? cita.fecha : "", hora: cita?.hora ?? "", sede: cita?.sede ?? "", nota: cita?.nota ?? "" });
  const [error, setError] = useState("");
  const [guardando, setGuardando] = useState(false);
  async function guardar() {
    setError("");
    setGuardando(true);
    try {
      if (cita) {
        await api(`/armados/citas/${cita.id}`, { method: "PUT", json: f });
        onListo(`La cita de ${cita.nombre} quedó para el ${fecha(f.fecha)}.`);
      } else {
        const r = await api<{ creadas: number; omitidas: { nombre: string; cedula: string; motivo: string }[] }>("/armados/citas", {
          method: "POST", json: { ...f, cedulas: personas.map((p) => p.cedula) } });
        const omitidas = r.omitidas.map((o) => `${o.nombre || o.cedula} (${o.motivo.toLowerCase()})`).join(", ");
        onListo(`${r.creadas} ${r.creadas === 1 ? "persona agendada" : "personas agendadas"} para el ${fecha(f.fecha)}.${omitidas ? ` No se agendó a: ${omitidas}.` : ""}`);
      }
    } catch (e) { setError(mensajeError(e)); } finally { setGuardando(false); }
  }
  return (
    <Modal onCerrar={onCerrar}>
      <Cabecera titulo={cita ? "Reprogramar la cita" : `Agendar examen · ${personas.length} ${personas.length === 1 ? "persona" : "personas"}`} onCerrar={onCerrar} />
      <div className="space-y-4 p-5">
        <p className="max-h-28 overflow-y-auto text-sm text-slate-600">{personas.map((p) => p.nombre).join(", ")}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <div><label className="label">Fecha</label><input type="date" className="input" min={hoyISO()} value={f.fecha} onChange={(e) => setF({ ...f, fecha: e.target.value })} /></div>
          <div><label className="label">Hora (opcional)</label><input type="time" className="input" value={f.hora} onChange={(e) => setF({ ...f, hora: e.target.value })} /></div>
          <div><label className="label">Lugar</label>
            <input className="input" list="sedes-examen" placeholder="Ej. CRC Remegen Cali" value={f.sede} onChange={(e) => setF({ ...f, sede: e.target.value })} />
            <datalist id="sedes-examen">{["CRC REMEGEN CALI", "SIMETRIC PASTO", "SIMETRIC JAMUNDI", "SIMETRIC PEREIRA", "SIMETRIC POPAYAN", "SIMETRIC TUNJA", "SIMETRIC RESTREPO"]
              .map((s) => <option key={s} value={s} />)}</datalist></div>
          <div><label className="label">Nota (opcional)</label><input className="input" value={f.nota} onChange={(e) => setF({ ...f, nota: e.target.value })} /></div>
        </div>
        {error && <Alerta>{error}</Alerta>}
        <div className="flex justify-end gap-2">
          <button className="btn-secundario" onClick={onCerrar}>Cancelar</button>
          <button className="btn-primario" disabled={!f.fecha || guardando} onClick={guardar}>{guardando ? "Guardando…" : cita ? "Reprogramar" : "Agendar"}</button>
        </div>
      </div>
    </Modal>
  );
}

type Resultado = "apto" | "no_apto" | "no_asistio";

/** Confirmar cómo les fue a uno o varios agendados */
export function ModalResultado({ citas, onCerrar, onListo }: { citas: Cita[]; onCerrar: () => void; onListo: (mensaje: string) => void }) {
  const [resultado, setResultado] = useState<Resultado | "">("");
  const una = citas.length === 1;
  const hoy = hoyISO();
  const [dia, setDia] = useState(!una ? "" : citas[0].fecha <= hoy ? citas[0].fecha : hoy);
  const [certificado, setCertificado] = useState("");
  const [error, setError] = useState("");
  const [guardando, setGuardando] = useState(false);
  async function guardar() {
    setError("");
    setGuardando(true);
    try {
      await api("/armados/citas/resultado", { method: "POST", json: { citas: citas.map((c) => c.id), resultado, fecha: dia || null, certificado } });
      onListo(`Resultado registrado: ${citas.length} ${TEXTO_CITA[resultado as Resultado].toLowerCase()}.`);
    } catch (e) { setError(mensajeError(e)); } finally { setGuardando(false); }
  }
  const opciones: [Resultado, string, string][] = [["apto", "Apto", "El examen queda vigente un año desde la fecha"],
    ["no_apto", "No apto", "Sale en rojo mientras siga en un puesto armado"], ["no_asistio", "No asistió", "Vuelve a la lista para agendar otra vez"]];
  return (
    <Modal onCerrar={onCerrar}>
      <Cabecera titulo={una ? `Resultado de ${citas[0].nombre}` : `Resultado de ${citas.length} personas`} onCerrar={onCerrar} />
      <div className="space-y-4 p-5">
        {!una && <p className="max-h-28 overflow-y-auto text-sm text-slate-600">{citas.map((c) => c.nombre).join(", ")}</p>}
        <div className="grid gap-2 sm:grid-cols-3">
          {opciones.map(([v, t, ayuda]) => (
            <button key={v} type="button" onClick={() => setResultado(v)} aria-pressed={resultado === v}
              className={`rounded-lg border p-3 text-left ${resultado === v ? "border-marca-600 bg-marca-50 ring-1 ring-marca-600" : "border-slate-200 hover:bg-slate-50"}`}>
              <span className="font-semibold text-slate-800">{t}</span><span className="mt-0.5 block text-xs text-slate-500">{ayuda}</span>
            </button>
          ))}
        </div>
        {resultado && resultado !== "no_asistio" && (
          <div className="grid gap-3 sm:grid-cols-2">
            <div><label className="label">Fecha del examen</label><input type="date" className="input" max={hoy} value={dia} onChange={(e) => setDia(e.target.value)} />
              {!una && <p className="mt-1 text-xs text-slate-500">Vacía = la fecha de la cita de cada uno.</p>}</div>
            {una && <div><label className="label">Número del certificado (opcional)</label><input className="input" value={certificado} onChange={(e) => setCertificado(e.target.value)} /></div>}
          </div>
        )}
        {error && <Alerta>{error}</Alerta>}
        <div className="flex justify-end gap-2">
          <button className="btn-secundario" onClick={onCerrar}>Cancelar</button>
          <button className="btn-primario" disabled={!resultado || guardando} onClick={guardar}>{guardando ? "Guardando…" : "Guardar resultado"}</button>
        </div>
      </div>
    </Modal>
  );
}

type Ficha = { cedula: string; nombre: string; ficha: Persona | null; contrato: { cargo: string; centro: string; hasta: string | null } | null; examenes: Examen[]; citas: Cita[] };

/** Historia de una persona: puestos con arma, exámenes y agendamientos */
export function FichaPersona({ cedula, onCerrar, onCambio }: { cedula: string; onCerrar: () => void; onCambio: () => void }) {
  const agendar = usePermiso("armados.agendar");
  const [d, setD] = useState<Ficha | null>(null);
  const [error, setError] = useState("");
  const [nuevo, setNuevo] = useState<{ fecha: string; resultado: "apto" | "no_apto"; sede: string; certificado: string } | null>(null);
  const [agendando, setAgendando] = useState(false);
  const cargar = useCallback(() => { api<Ficha>(`/armados/personal/${cedula}`).then(setD).catch((e) => setError(mensajeError(e))); }, [cedula]);
  useEffect(() => cargar(), [cargar]);
  async function accion(fn: () => Promise<unknown>) {
    setError("");
    try { await fn(); setNuevo(null); cargar(); onCambio(); } catch (e) { setError(mensajeError(e)); }
  }
  if (agendando && d) return <ModalAgendar personas={[d]} onCerrar={() => setAgendando(false)} onListo={() => { setAgendando(false); cargar(); onCambio(); }} />;
  const f = d?.ficha;
  return (
    <Modal onCerrar={onCerrar}>
      <Cabecera titulo={d?.nombre ?? "Cargando…"} onCerrar={onCerrar} />
      <div className="space-y-5 p-5">
        {error && <Alerta>{error}</Alerta>}
        {d && (<>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-slate-600">
            <span>C.C. <b className="text-slate-800">{d.cedula}</b></span>
            <span>{d.contrato ? `${d.contrato.cargo} · ${d.contrato.centro}` : "No está en los contratos activos"}</span>
            {f && <><ChipExamen estado={f.estado} />{f.vence && <span>{fecha(f.vence)} ({plazo(f.dias)})</span>}</>}
            {agendar && f && !f.cita && <button className="btn-primario ml-auto" onClick={() => setAgendando(true)}><CalendarPlus className="h-4 w-4" /> Agendar</button>}
          </div>
          <section>
            <h3 className="mb-1 font-semibold text-slate-700">Puestos con arma en la programación</h3>
            {f ? <ul className="text-sm text-slate-600">{f.puestos.map((p) => (
              <li key={p.puesto + p.ubicacion}><b className="font-mono">{p.puesto}</b> · {p.cliente} · {p.descripcion} <span className="text-slate-400">({p.turnos} {p.turnos === 1 ? "turno" : "turnos"})</span></li>
            ))}</ul> : <p className="text-sm text-slate-500">Hoy no está programada en ningún puesto con arma.</p>}
          </section>
          <section>
            <div className="mb-1 flex items-center justify-between"><h3 className="font-semibold text-slate-700">Exámenes</h3>
              {agendar && !nuevo && <button className="text-sm text-marca-600 hover:underline" onClick={() => setNuevo({ fecha: "", resultado: "apto", sede: "", certificado: "" })}>Registrar un examen</button>}</div>
            {nuevo && (
              <div className="mb-3 flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-3">
                <div><label className="label">Fecha</label><input type="date" className="input" max={hoyISO()} value={nuevo.fecha} onChange={(e) => setNuevo({ ...nuevo, fecha: e.target.value })} /></div>
                <div><label className="label">Resultado</label><select className="input" value={nuevo.resultado} onChange={(e) => setNuevo({ ...nuevo, resultado: e.target.value as "apto" })}>
                  <option value="apto">Apto</option><option value="no_apto">No apto</option></select></div>
                <div><label className="label">Lugar</label><input className="input w-44" value={nuevo.sede} onChange={(e) => setNuevo({ ...nuevo, sede: e.target.value })} /></div>
                <div><label className="label">Certificado</label><input className="input w-32" value={nuevo.certificado} onChange={(e) => setNuevo({ ...nuevo, certificado: e.target.value })} /></div>
                <button className="btn-primario" disabled={!nuevo.fecha} onClick={() => accion(() => api("/armados/examenes", { method: "POST", json: { ...nuevo, cedula: d.cedula } }))}>Guardar</button>
                <button className="btn-secundario" onClick={() => setNuevo(null)}>Cancelar</button>
              </div>
            )}
            {d.examenes.length === 0 ? <p className="text-sm text-slate-500">Sin exámenes registrados.</p> : (
              <table className="w-full text-sm"><thead><tr className="text-left text-xs text-slate-500"><th className="py-1">Fecha</th><th>Resultado</th><th>Vence</th><th>Lugar</th><th>Certificado</th><th /></tr></thead>
                <tbody>{d.examenes.map((e) => (
                  <tr key={e.id} className="border-t border-slate-100"><td className="py-1.5">{fecha(e.fecha)}</td>
                    <td><Insignia color={COLOR_CITA[e.resultado]}>{TEXTO_CITA[e.resultado]}</Insignia></td><td>{fecha(e.vence)}</td><td>{e.sede || "—"}</td><td>{e.certificado || "—"}</td>
                    <td className="text-right">{agendar && e.origen === "plataforma" && !d.citas.some((c) => c.estado === e.resultado) && (
                      <button title="Eliminar examen" onClick={() => confirm("¿Eliminar este examen?") && accion(() => api(`/armados/examenes/${e.id}`, { method: "DELETE" }))}>
                        <Trash2 className="h-4 w-4 text-slate-400 hover:text-red-600" /></button>)}</td></tr>
                ))}</tbody></table>
            )}
          </section>
          {d.citas.length > 0 && <section>
            <h3 className="mb-1 font-semibold text-slate-700">Agendamientos</h3>
            <ul className="space-y-1 text-sm text-slate-600">{d.citas.map((c) => (
              <li key={c.id}><Insignia color={COLOR_CITA[c.estado]}>{TEXTO_CITA[c.estado]}</Insignia> {fecha(c.fecha)} {c.hora} {c.sede && `· ${c.sede}`} {c.nota && `· ${c.nota}`}
                {c.sin_resultado && <span className="text-orange-700"> · falta el resultado</span>}</li>
            ))}</ul>
          </section>}
        </>)}
      </div>
    </Modal>
  );
}
