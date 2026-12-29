"use client";

import { CalendarCheck, Crosshair, FolderUp, LayoutDashboard, Settings2, Users } from "lucide-react";
import { ShellApp, type GrupoMenu } from "@/components/shell-app";

const MENU: GrupoMenu[] = [
  { grupo: "Exámenes", items: [
    { href: "/armados", texto: "Tablero", icono: LayoutDashboard, permiso: "armados.ver" },
    { href: "/armados/personal", texto: "Personal", icono: Users, permiso: "armados.ver" },
    { href: "/armados/agendamientos", texto: "Agendamientos", icono: CalendarCheck, permiso: "armados.ver" },
  ] },
  { grupo: "Datos", items: [
    { href: "/armados/armas", texto: "Armas", icono: Crosshair, permiso: "armados.ver" },
    { href: "/armados/archivos", texto: "Archivos", icono: FolderUp, permiso: "armados.ver" },
  ] },
  { grupo: "Configuración", items: [{ href: "/armados/configuracion", texto: "Revisión y correo", icono: Settings2, permiso: "armados.ver" }] },
];

export default function ArmadosLayout({ children }: { children: React.ReactNode }) {
  return <ShellApp nombre="Validación Simetric" subtitulo="Personal armado" icono={Crosshair} inicio="/armados" menu={MENU}>{children}</ShellApp>;
}
