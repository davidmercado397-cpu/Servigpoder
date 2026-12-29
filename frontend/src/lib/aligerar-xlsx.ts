/**
 * Quita las fotos de un Excel antes de subirlo. El control de armamento pesa más de 100 MB por las imágenes y la
 * plataforma solo necesita la tabla: aquí, en el navegador, se arma una copia sin imágenes ni dibujos (las fotos nunca
 * salen del computador). Un .xlsx es un ZIP: se copian tal cual, sin descomprimir, las partes que sirven.
 */

const FIRMA_LOCAL = 0x04034b50, FIRMA_CENTRAL = 0x02014b50, FIRMA_FIN = 0x06054b50;
const SOBRA = /^xl\/(media|drawings|embeddings|activeX|ctrlProps|printerSettings|threadedComments)\/|^xl\/comments|^docProps\/thumbnail/i;
/** Por debajo de esto se sube como viene */
const LIVIANO = 5 * 1024 * 1024;

export async function aligerarXlsx(archivo: File): Promise<File> {
  if (archivo.size < LIVIANO || !/\.xlsx$/i.test(archivo.name)) return archivo;
  const leer = async (desde: number, hasta: number) => new DataView(await archivo.slice(desde, hasta).arrayBuffer());

  // Fin del directorio: está en los últimos bytes (puede llevar un comentario de hasta 64 KB)
  const cola = await leer(Math.max(0, archivo.size - 65_557), archivo.size);
  let fin = cola.byteLength - 22;
  while (fin >= 0 && cola.getUint32(fin, true) !== FIRMA_FIN) fin--;
  if (fin < 0) return archivo;
  const partes = cola.getUint16(fin + 10, true), tamDir = cola.getUint32(fin + 12, true), iniDir = cola.getUint32(fin + 16, true);
  if (iniDir === 0xffffffff || partes === 0xffff) return archivo; // ZIP64: no es un Excel de este tamaño
  const dir = await leer(iniDir, iniDir + tamDir);

  const salida: BlobPart[] = [], central: ArrayBuffer[] = [];
  const texto = new TextDecoder();
  let p = 0, posicion = 0, cuantas = 0;
  for (let i = 0; i < partes; i++) {
    if (dir.getUint32(p, true) !== FIRMA_CENTRAL) return archivo;
    const comprimido = dir.getUint32(p + 20, true);
    const nNombre = dir.getUint16(p + 28, true), nExtra = dir.getUint16(p + 30, true), nComentario = dir.getUint16(p + 32, true);
    const origen = dir.getUint32(p + 42, true);
    const nombre = new Uint8Array(dir.buffer, dir.byteOffset + p + 46, nNombre);
    if (!SOBRA.test(texto.decode(nombre))) {
      const cab = await leer(origen, origen + 30);
      if (cab.getUint32(0, true) !== FIRMA_LOCAL) return archivo;
      const datos = origen + 30 + cab.getUint16(26, true) + cab.getUint16(28, true);
      const banderas = dir.getUint16(p + 8, true) & ~0x0008; // los tamaños van en la cabecera, no después de los datos

      const local = new Uint8Array(30 + nNombre), l = new DataView(local.buffer);
      l.setUint32(0, FIRMA_LOCAL, true);
      l.setUint16(4, 20, true);
      l.setUint16(6, banderas, true);
      // método, hora, fecha, CRC y tamaños: iguales a los del directorio (18 bytes desde el método)
      local.set(new Uint8Array(dir.buffer, dir.byteOffset + p + 10, 18), 8);
      l.setUint16(26, nNombre, true);
      local.set(nombre, 30);
      salida.push(local.buffer, archivo.slice(datos, datos + comprimido));

      const c = new Uint8Array(46 + nNombre), v = new DataView(c.buffer);
      c.set(new Uint8Array(dir.buffer, dir.byteOffset + p, 46));
      v.setUint16(8, banderas, true);
      v.setUint16(30, 0, true);
      v.setUint16(32, 0, true);
      v.setUint32(42, posicion, true);
      c.set(nombre, 46);
      central.push(c.buffer);
      posicion += local.byteLength + comprimido;
      cuantas++;
    }
    p += 46 + nNombre + nExtra + nComentario;
  }
  const f = new DataView(new ArrayBuffer(22));
  f.setUint32(0, FIRMA_FIN, true);
  f.setUint16(8, cuantas, true);
  f.setUint16(10, cuantas, true);
  f.setUint32(12, central.reduce((s, x) => s + x.byteLength, 0), true);
  f.setUint32(16, posicion, true);
  return new File([...salida, ...central, f.buffer], archivo.name, { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
}
