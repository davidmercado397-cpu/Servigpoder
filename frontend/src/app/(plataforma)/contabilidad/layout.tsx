"use client";

import { BookOpenCheck, FileSpreadsheet, HandCoins, Inbox, Mail, Settings2, SlidersHorizontal } from "lucide-react";
import { useEffect, useState } from "react";
import { ShellApp, type GrupoMenu } from "@/components/shell-app";
import { api } from "@/lib/api";

const MENU: GrupoMenu[] = [
  {
    grupo: "Compras",
    items: [
      { href: "/contabilidad", texto: "Facturas recibidas", icono: Inbox, permiso: "contabilidad.ver" },
      { href: "/contabilidad/plano", texto: "Plano World Office", icono: FileSpreadsheet, permiso: "contabilidad.ver" },
      { href: "/contabilidad/correos", texto: "Correos leídos", icono: Mail, permiso: "contabilidad.ver" },
    ],
  },
  {
    grupo: "Legalizaciones",
    items: [
      { href: "/contabilidad/legalizaciones", texto: "Legalizaciones", icono: HandCoins, permiso: "contabilidad.ver" },
      { href: "/contabilidad/legalizaciones/plano", texto: "Plano de legalizaciones", icono: FileSpreadsheet, permiso: "contabilidad.ver" },
      { href: "/contabilidad/legalizaciones/configuracion", texto: "Cuentas y personas", icono: SlidersHorizontal, permiso: "contabilidad.ver" },
    ],
  },
  { grupo: "Agente contable", items: [{ href: "/contabilidad/reglas", texto: "Reglas de la empresa", icono: BookOpenCheck, permiso: "contabilidad.ver" }] },
  { grupo: "Configuración", items: [{ href: "/contabilidad/configuracion", texto: "Buzón y catálogos", icono: Settings2, permiso: "contabilidad.ver" }] },
];

export default function ContabilidadLayout({ children }: { children: React.ReactNode }) {
  // En la empresa cuyas facturas llegan del Excel de la DIAN no hay buzón: no se muestran los correos leídos
  const [dian, setDian] = useState(false);
  useEffect(() => { api<{ fuente: string }>("/contabilidad/resumen").then((r) => setDian(r.fuente === "dian")).catch(() => {}); }, []);
  const menu = dian
    ? MENU.map((g) => ({ ...g, items: g.items.filter((i) => i.href !== "/contabilidad/correos") }))
    : MENU;
  return (
    <ShellApp nombre="Contabilidad" subtitulo="Compras y legalizaciones → World Office" icono={FileSpreadsheet} inicio="/contabilidad" menu={menu}>
      {children}
    </ShellApp>
  );
}
