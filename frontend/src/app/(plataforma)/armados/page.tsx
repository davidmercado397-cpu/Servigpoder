"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Alerta, Pestanas, Titulo } from "@/components/ui";
import { api, mensajeError } from "@/lib/api";
import { ESTADOS, TEXTO, fecha, type Conteo, type EstadoExamen, type Tablero } from "@/lib/armados";

const BARRA: Record<EstadoExamen, string> = { no_apto: "bg-red-800", vencido: "bg-red-500", sin_examen: "bg-rose-300", por_vencer: "bg-amber-400", vigente: "bg-green-500" };

export default function TableroArmados() {
  const [t, setT] = useState<Tablero | null>(null);
  const [error, setError] = useState("");
  const [vista, setVista] = useState<"clientes" | "ciudades">("clientes");
  useEffect(() => { api<Tablero>("/armados/tablero").then(setT).catch((e) => setError(mensajeError(e))); }, []);
  if (!t) return error ? <Alerta>{error}</Alerta> : <p className="text-sm text-slate-500">Cargando…</p>;
  const p = t.programacion;
  const filas: (Conteo & { clave: string; nombre: string; enlace: string })[] = vista === "clientes"
    ? t.clientes.map((c) => ({ ...c, clave: c.ubicacion, nombre: `${c.ubicacion} · ${c.cliente}`, enlace: `ubicacion=${encodeURIComponent(c.ubicacion)}` }))
    : t.ciudades.map((c) => ({ ...c, clave: c.ciudad, nombre: c.ciudad, enlace: `ciudad=${encodeURIComponent(c.ciudad)}` }));
  return (
    <div className="max-w-6xl space-y-5">
      <Titulo>Personal en puestos armados</Titulo>
      <p className="-mt-4 text-sm text-slate-500">
        {p.hasta ? <>Personas con turno en {t.alcance === "puesto" ? "los puestos exactos que tienen arma" : "ubicaciones con arma"}, según la programación del {fecha(p.desde)} al {fecha(p.hasta)} de Capacidad operativa.</>
          : "Todavía no hay programación cargada en Capacidad operativa."}
      </p>

      <div className="space-y-2">
        {p.vieja && <Alerta>La última programación llega hasta el {fecha(p.hasta)}. Cargue la nueva en Capacidad operativa para ver a las personas de hoy.</Alerta>}
        {!t.cargas.armas && <Alerta tipo="info">Empiece por subir el control de armamento en <Link className="font-semibold underline" href="/armados/archivos">Archivos</Link>.</Alerta>}
        {t.armas.por_resolver > 0 && <Alerta tipo="info">Hay <b>{t.armas.por_resolver}</b> armas sin ubicación: sus puestos no se están controlando.{" "}
          <Link className="font-semibold underline" href="/armados/armas?estado=por_resolver">Resolverlas</Link></Alerta>}
        {t.alcance === "puesto" && t.armas.sin_puesto > 0 && <Alerta tipo="info">A <b>{t.armas.sin_puesto}</b> armas les falta el puesto exacto: mientras tanto cuentan para toda su ubicación.{" "}
          <Link className="font-semibold underline" href="/armados/armas?estado=sin_puesto">Decir el puesto</Link></Alerta>}
        {t.citas_sin_resultado > 0 && <Alerta tipo="info"><b>{t.citas_sin_resultado}</b> citas ya pasaron y no tienen resultado.{" "}
          <Link className="font-semibold underline" href="/armados/agendamientos?vista=sin_resultado">Registrar los resultados</Link></Alerta>}
        {t.sin_contrato > 0 && <Alerta tipo="info"><b>{t.sin_contrato}</b> personas programadas en puestos armados no aparecen en los contratos activos.{" "}
          <Link className="font-semibold underline" href="/armados/personal?contrato=no">Verlas</Link></Alerta>}
      </div>

      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {ESTADOS.map((e) => (
          <Link key={e} href={`/armados/personal?estado=${e}`} className="tarjeta overflow-hidden p-4 transition hover:shadow-md">
            <div className={`-mx-4 -mt-4 mb-3 h-1.5 ${BARRA[e]}`} />
            <p className="text-sm text-slate-500">{TEXTO[e]}</p>
            <p className="text-3xl font-bold tabular-nums text-slate-800">{t.estados[e].toLocaleString("es-CO")}</p>
            {e === "por_vencer" && <p className="text-xs text-slate-500">en {t.dias_aviso} días o menos</p>}
          </Link>
        ))}
        <Link href="/armados/personal?cita=si" className="tarjeta overflow-hidden p-4 transition hover:shadow-md">
          <div className="-mx-4 -mt-4 mb-3 h-1.5 bg-sky-400" />
          <p className="text-sm text-slate-500">Con cita</p>
          <p className="text-3xl font-bold tabular-nums text-slate-800">{t.agendados.toLocaleString("es-CO")}</p>
          <p className="text-xs text-slate-500">de {t.personas.toLocaleString("es-CO")} personas</p>
        </Link>
      </div>

      <div>
        <Pestanas opciones={[["clientes", "Por cliente"], ["ciudades", "Por ciudad"]]} valor={vista} onChange={setVista} />
        <div className="tarjeta overflow-x-auto">
          <table className="tabla">
            <thead><tr><th>{vista === "clientes" ? "Ubicación" : "Ciudad"}</th><th className="w-1/4">Distribución</th>{ESTADOS.map((e) => <th key={e} className="text-right">{TEXTO[e]}</th>)}<th className="text-right">Total</th></tr></thead>
            <tbody>
              {filas.length === 0 && <tr><td colSpan={8} className="py-8 text-center text-slate-500">Nadie está programado en un puesto con arma.</td></tr>}
              {filas.map((f) => (
                <tr key={f.clave}>
                  <td><Link className="text-marca-700 hover:underline" href={`/armados/personal?${f.enlace}`}>{f.nombre}</Link></td>
                  <td><div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100" aria-hidden>
                    {ESTADOS.map((e) => f[e] > 0 && <div key={e} className={BARRA[e]} style={{ width: `${(f[e] / f.total) * 100}%` }} title={`${TEXTO[e]}: ${f[e]}`} />)}</div></td>
                  {ESTADOS.map((e) => <td key={e} className={`text-right tabular-nums ${f[e] ? "" : "text-slate-300"}`}>{f[e]}</td>)}
                  <td className="text-right font-semibold tabular-nums">{f.total}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
