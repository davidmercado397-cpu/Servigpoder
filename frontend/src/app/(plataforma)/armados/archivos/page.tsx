"use client";

import { FileSpreadsheet, Loader2, Upload } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Alerta, Titulo } from "@/components/ui";
import { aligerarXlsx } from "@/lib/aligerar-xlsx";
import { api, mensajeError, subirArchivo } from "@/lib/api";
import { fecha, fechaHora, type Tablero, type TipoCarga } from "@/lib/armados";
import { usePermiso } from "@/lib/sesion";

type R = Record<string, number>;
const n = (v: number | undefined) => (v ?? 0).toLocaleString("es-CO");
const ARCHIVOS: { tipo: TipoCarga; titulo: string; ayuda: string; acepta: string; resumen: (r: R) => string }[] = [
  { tipo: "armas", titulo: "Control de armamento", acepta: ".xlsx",
    ayuda: "La hoja con la serie, el PODER y el cliente de cada arma. Las fotos se quitan en su computador antes de subirlo, así que no importa el peso.",
    resumen: (r) => `${n(r.armas)} armas: ${n(r.asignadas)} ubicadas, ${n(r.armerillo)} en armerillo y ${n(r.por_resolver)} por resolver. Nuevas ${n(r.nuevas)}, movidas ${n(r.movidas)}, retiradas ${n(r.retiradas)}.` },
  { tipo: "contratos", titulo: "Contratos activos", acepta: ".xlsx", ayuda: "El listado de SIESA. Reemplaza al anterior. Solo se toman la cédula, el nombre, el cargo, la ciudad y las fechas del contrato.",
    resumen: (r) => `${n(r.contratos)} contratos activos. Nuevos ${n(r.nuevos)}, retirados ${n(r.retirados)}.` },
  { tipo: "examenes", titulo: "Exámenes Simetric", acepta: ".xls,.xlsx", ayuda: "El listado de órdenes de Simetric. Suma los exámenes nuevos sin borrar la historia y cierra las citas que ya tienen resultado.",
    resumen: (r) => `${n(r.aptos)} aptos y ${n(r.no_aptos)} no aptos (${n(r.nuevos)} nuevos). ${n(r.pendientes)} órdenes pendientes, ${n(r.citas_cerradas)} citas cerradas con su resultado.` },
];

function Tarjeta({ a, ultima, puede, onListo }: { a: (typeof ARCHIVOS)[number]; ultima?: { archivo: string; cargado_en: string; resumen: R }; puede: boolean; onListo: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [paso, setPaso] = useState("");
  const [msg, setMsg] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  async function subir(f: File | undefined) {
    if (!f || paso) return;
    setMsg(null);
    try {
      setPaso("Preparando el archivo…");
      const liviano = await aligerarXlsx(f);
      setPaso("Procesando…");
      const r = await subirArchivo<R>(`/armados/cargas/${a.tipo}`, liviano);
      setMsg({ tipo: "ok", texto: a.resumen(r) });
      onListo();
    } catch (e) { setMsg({ tipo: "error", texto: mensajeError(e) }); } finally { setPaso(""); }
  }
  return (
    <section className="tarjeta space-y-3 p-5">
      <div className="flex flex-wrap items-start gap-4">
        <FileSpreadsheet className={`h-8 w-8 shrink-0 ${ultima ? "text-emerald-600" : "text-slate-300"}`} />
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold text-slate-900">{a.titulo}</h2>
          <p className="text-sm text-slate-500">{a.ayuda}</p>
          <p className="mt-2 text-sm text-slate-600">{ultima ? <>Última carga: <b>{fechaHora(ultima.cargado_en)}</b> · {ultima.archivo}<br />{a.resumen(ultima.resumen)}</> : "Todavía no se ha subido."}</p>
        </div>
        {puede && <><input ref={input} type="file" accept={a.acepta} className="hidden" onChange={(e) => { subir(e.target.files?.[0]); e.target.value = ""; }} />
          <button className="btn-primario" disabled={!!paso} onClick={() => input.current?.click()}>
            {paso ? <><Loader2 className="h-4 w-4 animate-spin" /> {paso}</> : <><Upload className="h-4 w-4" /> {ultima ? "Subir uno nuevo" : "Subir"}</>}</button></>}
      </div>
      {msg && <Alerta tipo={msg.tipo}>{msg.texto}</Alerta>}
    </section>
  );
}

export default function ArchivosPage() {
  const puede = usePermiso("armados.cargar");
  const [t, setT] = useState<Tablero | null>(null);
  const [error, setError] = useState("");
  const cargar = useCallback(() => { api<Tablero>("/armados/tablero").then(setT).catch((e) => setError(mensajeError(e))); }, []);
  useEffect(() => cargar(), [cargar]);
  return (
    <div className="max-w-4xl space-y-4">
      <Titulo>Archivos</Titulo>
      <p className="-mt-4 text-sm text-slate-500">Suba uno nuevo cada vez que cambie. Se leen y se descartan: no quedan guardados.</p>
      {error && <Alerta>{error}</Alerta>}
      {ARCHIVOS.map((a) => <Tarjeta key={a.tipo} a={a} ultima={t?.cargas[a.tipo]} puede={puede} onListo={cargar} />)}
      <section className="tarjeta space-y-2 p-5 text-sm text-slate-600">
        <h2 className="font-semibold text-slate-900">Lo que se toma en vivo de Capacidad operativa</h2>
        <p><b>Base comercial:</b> las ubicaciones y los puestos. En <Link className="text-marca-700 hover:underline" href="/capacidad/maestros">Maestros → Ubicaciones y puestos</Link> también se marca si un puesto lleva arma o no.</p>
        <p><b>Programación:</b> {t?.programacion.hasta ? <>del {fecha(t.programacion.desde)} al {fecha(t.programacion.hasta)}, cargada el {fechaHora(t.programacion.cargada_en)}.</> : "todavía no hay una cargada."}{" "}
          Se actualiza en <Link className="text-marca-700 hover:underline" href="/capacidad/programacion">Programación</Link>.</p>
      </section>
    </div>
  );
}
