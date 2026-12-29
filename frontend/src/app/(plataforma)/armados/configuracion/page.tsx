"use client";

import { Send } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Alerta, Titulo } from "@/components/ui";
import { api, mensajeError } from "@/lib/api";
import { fechaHora } from "@/lib/armados";
import { usePermiso } from "@/lib/sesion";

type Config = { dias_aviso: number; dias_programacion: number; correos: string; correo_activo: boolean; correo_dia: number; correo_hora: number; proximo_envio: string | null; correo_configurado: boolean };
type Envio = { id: number; destinatarios: string; automatico: boolean; error: string; enviado_en: string };
const DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
const hora12 = (h: number) => `${h % 12 || 12}:00 ${h < 12 ? "a. m." : "p. m."}`;

export default function ConfiguracionArmados() {
  const puede = usePermiso("armados.configurar");
  const [g, setG] = useState<Config | null>(null); // lo guardado
  const [c, setC] = useState<Config | null>(null);
  const [envios, setEnvios] = useState<Envio[]>([]);
  const [msg, setMsg] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const cargarEnvios = useCallback(() => { api<Envio[]>("/armados/correo/envios").then(setEnvios).catch(() => {}); }, []);
  useEffect(() => {
    api<Config>("/armados/config").then((x) => { setG(x); setC(x); }).catch((e) => setMsg({ tipo: "error", texto: mensajeError(e) }));
    cargarEnvios();
  }, [cargarEnvios]);
  if (!c || !g) return msg ? <Alerta>{msg.texto}</Alerta> : <p className="text-sm text-slate-500">Cargando…</p>;
  const cambios = JSON.stringify(c) !== JSON.stringify(g);
  async function guardar() {
    setMsg(null);
    setOcupado(true);
    try {
      const x = await api<Config>("/armados/config", { method: "PUT", json: c });
      setG(x); setC(x);
      setMsg({ tipo: "ok", texto: "Configuración guardada." });
    } catch (e) { setMsg({ tipo: "error", texto: mensajeError(e) }); } finally { setOcupado(false); }
  }
  async function enviar() {
    if (!confirm(`¿Enviar ahora el resumen a ${g!.correos}?`)) return;
    setMsg(null);
    setOcupado(true);
    try {
      const r = await api<{ destinatarios: string }>("/armados/correo/enviar", { method: "POST" });
      setMsg({ tipo: "ok", texto: `Resumen enviado a ${r.destinatarios}.` });
    } catch (e) { setMsg({ tipo: "error", texto: mensajeError(e) }); } finally { setOcupado(false); cargarEnvios(); }
  }
  return (
    <div className="max-w-3xl space-y-5">
      <Titulo>Alertas y correo</Titulo>
      {msg && <Alerta tipo={msg.tipo}>{msg.texto}</Alerta>}
      <fieldset disabled={!puede} className="space-y-5">
        <section className="tarjeta grid gap-4 p-5 sm:grid-cols-2">
          <div><label className="label">Avisar con cuántos días de anticipación</label>
            <input type="number" min={1} max={180} className="input w-28" value={c.dias_aviso} onChange={(e) => setC({ ...c, dias_aviso: Number(e.target.value) })} />
            <p className="mt-1 text-xs text-slate-500">Un examen que vence en ese plazo sale como «Por vencer».</p></div>
          <div><label className="label">Contar los turnos desde hace cuántos días</label>
            <input type="number" min={0} max={60} className="input w-28" value={c.dias_programacion} onChange={(e) => setC({ ...c, dias_programacion: Number(e.target.value) })} />
            <p className="mt-1 text-xs text-slate-500">Más toda la programación que venga por delante.</p></div>
        </section>
        <section className="tarjeta space-y-4 p-5">
          <h2 className="font-semibold text-slate-900">Resumen semanal por correo</h2>
          <p className="text-sm text-slate-500">Un solo correo con los vencidos, los no aptos, los próximos a vencer y los que no tienen examen, con el Excel completo adjunto.</p>
          {!c.correo_configurado && <Alerta>El correo de la plataforma no está configurado en el servidor (SMTP_USUARIO y SMTP_CLAVE): no saldrá ningún envío.</Alerta>}
          <div><label className="label">Destinatarios</label>
            <textarea className="input" rows={2} placeholder="correo1@empresa.co, correo2@empresa.co" value={c.correos} onChange={(e) => setC({ ...c, correos: e.target.value })} /></div>
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex items-center gap-2 pb-2 text-sm text-slate-700"><input type="checkbox" checked={c.correo_activo} onChange={(e) => setC({ ...c, correo_activo: e.target.checked })} /> Enviarlo cada semana</label>
            <div><label className="label">Día</label><select className="input w-36" value={c.correo_dia} onChange={(e) => setC({ ...c, correo_dia: Number(e.target.value) })}>{DIAS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></div>
            <div><label className="label">Hora</label><select className="input w-32" value={c.correo_hora} onChange={(e) => setC({ ...c, correo_hora: Number(e.target.value) })}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{hora12(h)}</option>)}</select></div>
          </div>
          {!cambios && c.proximo_envio && <p className="text-sm text-slate-600">Próximo envío: <b>{fechaHora(c.proximo_envio)}</b></p>}
        </section>
        {puede && <div className="flex flex-wrap gap-2">
          <button className="btn-primario" disabled={!cambios || ocupado} onClick={guardar}>Guardar</button>
          <button className="btn-secundario" disabled={cambios || ocupado || !g.correos} title={cambios ? "Guarde primero los cambios" : ""} onClick={enviar}><Send className="h-4 w-4" /> Enviar el resumen ahora</button>
        </div>}
      </fieldset>
      {envios.length > 0 && <section className="tarjeta overflow-x-auto"><h2 className="p-4 pb-2 font-semibold text-slate-900">Últimos envíos</h2>
        <table className="tabla"><thead><tr><th>Fecha</th><th>Destinatarios</th><th>Resultado</th></tr></thead><tbody>
          {envios.map((e) => <tr key={e.id}><td className="whitespace-nowrap">{fechaHora(e.enviado_en)}<p className="text-xs text-slate-500">{e.automatico ? "Automático" : "Manual"}</p></td><td>{e.destinatarios || "—"}</td>
            <td>{e.error ? <span className="text-red-700">{e.error}</span> : <span className="text-green-700">Enviado</span>}</td></tr>)}</tbody></table></section>}
    </div>
  );
}
