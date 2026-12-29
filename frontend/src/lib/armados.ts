/** Tipos y utilidades de Validación Simetric. */
export type EstadoExamen = "no_apto" | "vencido" | "sin_examen" | "por_vencer" | "vigente";
export type Cita = {
  id: number; cedula: string; nombre: string; fecha: string; hora: string; sede: string; nota: string;
  estado: "agendada" | "apto" | "no_apto" | "no_asistio" | "cancelada"; origen: "archivo" | "plataforma"; sin_resultado: boolean;
};
export type PuestoArmado = { puesto: string; descripcion: string; ubicacion: string; cliente: string; ciudad: string; turnos: number };
export type Persona = {
  cedula: string; nombre: string; cargo: string; contrato: boolean | null; contrato_hasta: string | null; puestos: PuestoArmado[]; ciudad: string;
  cliente: string; ubicacion: string; estado: EstadoExamen; examen: string | null; vence: string | null; dias: number | null; cita: Cita | null;
};
export type Examen = { id: number; fecha: string; vence: string | null; resultado: "apto" | "no_apto"; sede: string; certificado: string; origen: "archivo" | "plataforma" };
export type UbicacionBase = { id: number; codigo: string; nombre: string; ciudad: string | null };
export type Arma = {
  id: number; codigo: string; serie: string; clase: string; marca: string; calibre: string; tipo_permiso: string; vence_permiso: string | null;
  ciudad: string; poder: string; cliente: string; lugar: string; estado: "asignada" | "armerillo" | "por_resolver"; origen: "" | "poder" | "manual";
  ubicacion: UbicacionBase | null; puesto: string | null; sugerida: UbicacionBase | null; aviso: string;
};
export type Alcance = "ubicacion" | "puesto";
export type TipoCarga = "armas" | "contratos" | "examenes";
export type Conteo = Record<EstadoExamen, number> & { total: number };
export type Tablero = {
  personas: number; estados: Record<EstadoExamen, number>; agendados: number; sin_contrato: number; hoy: string; dias_aviso: number;
  ciudades: (Conteo & { ciudad: string })[]; clientes: (Conteo & { ubicacion: string; cliente: string })[];
  programacion: { desde: string | null; hasta: string | null; cargada_en: string | null; vieja: boolean };
  /** A quién le exige el examen un arma: a toda su ubicación o solo a su puesto exacto */
  alcance: Alcance;
  /** sin_puesto: ubicadas de las que falta decir el puesto exacto */
  armas: { sin_puesto: number; total: number; asignadas: number; armerillo: number; por_resolver: number }; citas_sin_resultado: number;
  cargas: Partial<Record<TipoCarga, { archivo: string; cargado_en: string; resumen: Record<string, number> }>>;
};

export const ESTADOS: EstadoExamen[] = ["no_apto", "vencido", "sin_examen", "por_vencer", "vigente"];
export const TEXTO: Record<EstadoExamen, string> = { no_apto: "No apto", vencido: "Vencido", sin_examen: "Sin examen", por_vencer: "Por vencer", vigente: "Vigente" };
export const COLOR: Record<EstadoExamen, string> = {
  no_apto: "bg-red-200 text-red-900", vencido: "bg-red-100 text-red-800", sin_examen: "bg-rose-50 text-rose-700 ring-1 ring-rose-200",
  por_vencer: "bg-amber-100 text-amber-900", vigente: "bg-green-100 text-green-800",
};
export const TEXTO_CITA: Record<Cita["estado"], string> = { agendada: "Agendada", apto: "Apto", no_apto: "No apto", no_asistio: "No asistió", cancelada: "Cancelada" };
export const COLOR_CITA: Record<Cita["estado"], string> = {
  agendada: "bg-sky-100 text-sky-800", apto: "bg-green-100 text-green-800", no_apto: "bg-red-100 text-red-800", no_asistio: "bg-amber-100 text-amber-900",
  cancelada: "bg-slate-200 text-slate-600",
};

export function fecha(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [a, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${a}`;
}
export function fechaHora(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString("es-CO", { timeZone: "America/Bogota", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";
}
/** «vence en 12 días», «venció hace 3 días» */
export function plazo(dias: number | null): string {
  if (dias === null) return "";
  if (dias === 0) return "vence hoy";
  const n = Math.abs(dias), t = `${n.toLocaleString("es-CO")} ${n === 1 ? "día" : "días"}`;
  return dias > 0 ? `en ${t}` : `hace ${t}`;
}
export function hoyISO(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "America/Bogota" });
}
